import os
from fastapi import FastAPI

app = FastAPI(title="Sample Deployment Application", version="1.0.0")
VERSION_FILE = os.getenv("VERSION_FILE", "data/current_version.txt")


def read_version() -> str:
    try:
        with open(VERSION_FILE, "r", encoding="utf-8") as file:
            return file.read().strip() or "v1"
    except FileNotFoundError:
        return "v1"


@app.get("/")
def home():
    return {
        "application": "Sample Application",
        "version": read_version()
    }


@app.get("/health")
def health():
    return {
        "status": "UP",
        "version": read_version()
    }
