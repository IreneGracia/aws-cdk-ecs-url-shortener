from pathlib import Path
import json
from typing import Dict


MAPPINGS_FILE_PATH = Path("/data/mappings.json")

def load_url_mapping_file() -> dict:
    if not MAPPINGS_FILE_PATH.exists():
        return {}
    with open (MAPPINGS_FILE_PATH, "r") as file:
        return json.load(file)


def save_url_mapping(url_mapping: dict) -> None:
    with open(MAPPINGS_FILE_PATH, "w") as file:
        json.dump(url_mapping, file)
