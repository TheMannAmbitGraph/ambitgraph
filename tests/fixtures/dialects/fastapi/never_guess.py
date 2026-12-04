"""FastAPI never-guess matrix."""
from fastapi import FastAPI

app = FastAPI()
PATH = "/x"


@app.get(f"/x/{1}")
def fstring_path():
    return "no"


@app.get(PATH)
def variable_path():
    return "no"
