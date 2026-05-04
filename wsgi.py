"""WSGI entry point for Gunicorn / uWSGI."""
from app import create_app

app = create_app()
