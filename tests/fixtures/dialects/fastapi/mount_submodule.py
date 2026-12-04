"""FastAPI mount SUBMODULE shape: the form most real repositories use
-- a multi-line parenthesized `from .routers import (a, b, ...)` clause,
then each name used as an attribute-form mount head (`members.router`).
Python's own `from package import name` is ambiguous between "name is an
object inside package" and "name is a submodule of package";
attribute_head_module_spec resolves that the only way an attribute head
can."""
from fastapi import FastAPI
from .routers import (
    members,
    studios,
)

app = FastAPI()

app.include_router(members.router)
app.include_router(studios.router, prefix="/studios")
