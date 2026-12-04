"""FastAPI mount matrix: literal prefix, non-literal prefix, no prefix, a
computed router expression."""
from fastapi import FastAPI, APIRouter

app = FastAPI()
admin_router = APIRouter()
public_router = APIRouter()

app.include_router(admin_router, prefix="/admin")
app.include_router(public_router, prefix=settings.PUBLIC_PREFIX)
app.include_router(admin_router)
app.include_router(get_router(), prefix="/computed")
app.include_router(admin_router, prefix="")
app.include_router(admin_router, prefix="noslash")
app.include_router(mod.attr_router, prefix="/attr")
