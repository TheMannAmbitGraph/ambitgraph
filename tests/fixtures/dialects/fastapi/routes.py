"""FastAPI route matrix: app and router, every verb."""
from fastapi import FastAPI, APIRouter

app = FastAPI()
router = APIRouter()


@app.get("/")
def index():
    return "ok"


@router.post("/widgets")
def create_widget():
    return "ok"


@app.delete("/widgets/{widget_id}")
def delete_widget(widget_id):
    return "ok"


@router.put("/widgets/{widget_id}")
def update_widget(widget_id):
    return "ok"


@app.patch("/widgets/{widget_id}")
def patch_widget(widget_id):
    return "ok"
