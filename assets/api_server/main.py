import uvicorn
import os
import boto3
import hashlib
from methods import save_url_mapping, load_url_mapping_file
from models import LongURL

from fastapi import FastAPI, HTTPException, responses


HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8080"))

app = FastAPI(title="URL Shortener", version="1.0.0")


@app.get("/")
def root():
    return {
        "message": "Root page. If coming from short URL: successfully redirected."
    }


@app.get("/health")
def root():
    return {
        "status": "healthy"
    }

@app.get("/hello")
def root():
    return {"message": "Welcome to the Simple URL shortener server!"}


#url shortener
@app.post("/shorten")
def shorten(payload: LongURL):

    long_url = payload.url

    short_url = hashlib.sha256(long_url.encode()).hexdigest()[:8]
    #hex removes dashes, etc. , encode converts the python string into bytes which hashlib needs for hashingg

    loaded_mappings_file = load_url_mapping_file() #this is a dict

    if short_url not in loaded_mappings_file:
        loaded_mappings_file[short_url] = long_url
        save_url_mapping(loaded_mappings_file)

    return {"long_URL": long_url, "short_url": short_url}



#retrieve long equivalent of short url
@app.get("/{short_url}")
def retrieve_long_URL(short_url: str):
    loaded_mappings_file = load_url_mapping_file()
    if short_url not in loaded_mappings_file:
        raise HTTPException(status_code=404, detail="Short URL not on record")
    return responses.RedirectResponse(url=loaded_mappings_file[short_url], status_code=302)



@app.delete("/{short_url}")
def delete_mapping(short_url: str):

    loaded_mappings_file = load_url_mapping_file()

    if short_url not in loaded_mappings_file:
        raise HTTPException(status_code=404, detail="Short URL not on record")

    del_val = loaded_mappings_file.pop(short_url)
    save_url_mapping(loaded_mappings_file)

    return {"Message": f"{del_val} was deleted from records"}



#triggering monitoring task
@app.post("/monitor")
def monitoring():
    ecs = boto3.client("ecs")

    ecs.run_task(
        cluster=os.environ["CLUSTER_NAME"],
        taskDefinition=os.environ["MONITORING_TASK_ARN"],
        launchType="EC2"
    )
    return {"status": "monitoring task launched"}


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)
