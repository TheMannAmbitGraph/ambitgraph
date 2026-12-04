"""FastAPI mount ALIAS matrix (ALIAS -> IDENTITY): a bare mount
identifier imported under a local alias, a bare identifier imported with
no alias at all, and an attribute-form mount whose head is a plain module
import."""
from fastapi import FastAPI
from .auth import router as auth_router
from .public import router
import routers.admin as admin_mod

app = FastAPI()

app.include_router(auth_router, prefix="/auth")
app.include_router(router, prefix="/public")
app.include_router(admin_mod.router, prefix="/admin")
