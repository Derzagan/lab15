"""Точка входа для gunicorn."""
from app.web import create_app

app = create_app()
