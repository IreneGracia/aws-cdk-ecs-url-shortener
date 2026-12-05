from pydantic import BaseModel

class LongURL(BaseModel):
    url: str

