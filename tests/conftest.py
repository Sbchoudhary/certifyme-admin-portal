"""Shared pytest fixtures.

Each test function gets a brand-new in-memory SQLite database so tests are
fully isolated from one another with zero cleanup overhead.
"""
import sys
import os

# Ensure the project root is on the path so we can import app / models
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import pytest

from app import create_app
from config import TestingConfig
from models import db as _db


@pytest.fixture()
def app():
    """Create a fresh application with an in-memory database."""
    _app = create_app(TestingConfig)
    with _app.app_context():
        _db.create_all()
        yield _app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app):
    """Flask test client."""
    return app.test_client()


# ---------------------------------------------------------------------------
# Convenience helpers (not fixtures — called directly in tests)
# ---------------------------------------------------------------------------

def signup(client, *, email='admin@test.com', password='password123', name='Test Admin'):
    return client.post('/api/auth/signup', json={
        'fullName': name,
        'email': email,
        'password': password,
    })


def login(client, *, email='admin@test.com', password='password123', remember_me=False):
    return client.post('/api/auth/login', json={
        'email': email,
        'password': password,
        'rememberMe': remember_me,
    })


def signup_and_login(client, *, email='admin@test.com', password='password123', name='Test Admin'):
    signup(client, email=email, password=password, name=name)
    return login(client, email=email, password=password)


SAMPLE_OPP = {
    'name': 'Python Bootcamp',
    'duration': '3 Months',
    'startDate': '2026-09-01',
    'description': 'Intensive Python course covering fundamentals to advanced topics.',
    'skills': ['Python', 'Django', 'REST APIs'],
    'category': 'technology',
    'futureOpportunities': 'Software Engineer, Backend Developer, Data Engineer roles.',
}
