"""ASGI entrypoint: ``uvicorn agenthive.main:app``."""

from agenthive.api.app import create_app

app = create_app()
