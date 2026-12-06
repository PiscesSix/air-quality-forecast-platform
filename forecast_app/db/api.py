"""Gom các router database để main.py include một lần."""
from fastapi import APIRouter

from . import auth, explorer, export, history

router = APIRouter()
for r in (auth.router, history.router, export.router, explorer.router):
    router.include_router(r)
