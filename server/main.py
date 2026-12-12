"""ASGI entry point. Do not initialize the user's database when importing test factories."""

from .api import create_app

app = create_app()
