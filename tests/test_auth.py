"""Tests for US-1.1 (Sign Up), US-1.2 (Login), US-1.3 (Forgot Password)."""
import pytest
from tests.conftest import login, signup, signup_and_login


# ---------------------------------------------------------------------------
# US-1.1 — Admin Sign Up
# ---------------------------------------------------------------------------

class TestSignup:
    def test_success_returns_201(self, client):
        resp = signup(client)
        assert resp.status_code == 201
        assert resp.get_json()['success'] is True

    def test_duplicate_email_returns_409(self, client):
        signup(client, email='dup@test.com')
        resp = signup(client, email='dup@test.com')
        assert resp.status_code == 409
        data = resp.get_json()
        assert data['success'] is False
        assert 'already exists' in data['message'].lower()

    def test_missing_full_name_returns_400(self, client):
        resp = client.post('/api/auth/signup', json={
            'fullName': '',
            'email': 'x@test.com',
            'password': 'password123',
        })
        assert resp.status_code == 400

    def test_missing_email_returns_400(self, client):
        resp = client.post('/api/auth/signup', json={
            'fullName': 'Alice',
            'email': '',
            'password': 'password123',
        })
        assert resp.status_code == 400

    def test_short_password_returns_400(self, client):
        resp = client.post('/api/auth/signup', json={
            'fullName': 'Alice',
            'email': 'alice@test.com',
            'password': 'abc',
        })
        assert resp.status_code == 400
        assert '8' in resp.get_json()['message']

    def test_empty_body_returns_400(self, client):
        resp = client.post('/api/auth/signup', json={})
        assert resp.status_code == 400

    def test_response_contains_success_message(self, client):
        resp = signup(client)
        data = resp.get_json()
        assert 'message' in data


# ---------------------------------------------------------------------------
# US-1.2 — Admin Login
# ---------------------------------------------------------------------------

class TestLogin:
    def test_success_returns_200_with_admin_info(self, client):
        signup(client, email='bob@test.com')
        resp = login(client, email='bob@test.com')
        assert resp.status_code == 200
        data = resp.get_json()
        assert data['success'] is True
        assert 'admin' in data
        assert data['admin']['email'] == 'bob@test.com'

    def test_wrong_password_returns_401(self, client):
        signup(client, email='bob@test.com')
        resp = login(client, email='bob@test.com', password='wrongpassword')
        assert resp.status_code == 401
        data = resp.get_json()
        assert data['success'] is False
        # Must NOT reveal which field is wrong
        assert data['message'] == 'Invalid email or password'

    def test_nonexistent_email_returns_401(self, client):
        resp = login(client, email='nobody@test.com')
        assert resp.status_code == 401
        assert resp.get_json()['message'] == 'Invalid email or password'

    def test_session_set_after_login(self, client):
        signup_and_login(client)
        resp = client.get('/api/auth/check', follow_redirects=True)
        assert resp.status_code == 200
        data = resp.get_json()
        assert data['authenticated'] is True

    def test_remember_me_flag_accepted(self, client):
        signup(client)
        resp = login(client, remember_me=True)
        assert resp.status_code == 200
        assert resp.get_json()['success'] is True

    def test_admin_name_returned_on_login(self, client):
        signup(client, name='John Doe')
        resp = login(client)
        assert resp.get_json()['admin']['name'] == 'John Doe'


# ---------------------------------------------------------------------------
# US-1.2 — Logout
# ---------------------------------------------------------------------------

class TestLogout:
    def test_logout_clears_session(self, client):
        signup_and_login(client)
        client.post('/api/auth/logout')
        resp = client.get('/api/auth/check')
        assert resp.status_code == 401

    def test_logout_without_session_still_200(self, client):
        resp = client.post('/api/auth/logout')
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# US-1.3 — Forgot Password
# ---------------------------------------------------------------------------

class TestForgotPassword:
    def test_always_returns_200_for_registered_email(self, client):
        signup(client, email='reg@test.com')
        resp = client.post('/api/auth/forgot-password', json={'email': 'reg@test.com'})
        assert resp.status_code == 200
        assert resp.get_json()['success'] is True

    def test_always_returns_200_for_unregistered_email(self, client):
        resp = client.post('/api/auth/forgot-password', json={'email': 'ghost@test.com'})
        assert resp.status_code == 200
        assert resp.get_json()['success'] is True

    def test_same_message_regardless_of_email_existence(self, client):
        signup(client, email='real@test.com')
        r1 = client.post('/api/auth/forgot-password', json={'email': 'real@test.com'})
        r2 = client.post('/api/auth/forgot-password', json={'email': 'fake@test.com'})
        assert r1.get_json()['message'] == r2.get_json()['message']

    def test_missing_email_returns_400(self, client):
        resp = client.post('/api/auth/forgot-password', json={})
        assert resp.status_code == 400

    def test_expired_reset_token_returns_400(self, client):
        from datetime import datetime, timedelta
        from models import Admin, PasswordResetToken, db
        import secrets

        signup(client, email='exp@test.com')
        with client.application.app_context():
            admin = Admin.query.filter_by(email='exp@test.com').first()
            token_val = secrets.token_urlsafe(48)
            expired_token = PasswordResetToken(
                admin_id=admin.id,
                token=token_val,
                expires_at=datetime.utcnow() - timedelta(hours=2),  # already expired
            )
            db.session.add(expired_token)
            db.session.commit()

        resp = client.post(f'/api/auth/reset-password/{token_val}', json={'password': 'newpassword123'})
        assert resp.status_code == 400
        assert 'expired' in resp.get_json()['message'].lower()

    def test_valid_reset_token_changes_password(self, client):
        from datetime import datetime, timedelta
        from models import Admin, PasswordResetToken, db
        import secrets

        signup(client, email='reset@test.com', password='oldpassword1')
        with client.application.app_context():
            admin = Admin.query.filter_by(email='reset@test.com').first()
            token_val = secrets.token_urlsafe(48)
            valid_token = PasswordResetToken(
                admin_id=admin.id,
                token=token_val,
                expires_at=datetime.utcnow() + timedelta(hours=1),
            )
            db.session.add(valid_token)
            db.session.commit()

        resp = client.post(f'/api/auth/reset-password/{token_val}', json={'password': 'newpassword999'})
        assert resp.status_code == 200
        assert resp.get_json()['success'] is True

        # Old password should no longer work
        old_resp = login(client, email='reset@test.com', password='oldpassword1')
        assert old_resp.status_code == 401

        # New password should work
        new_resp = login(client, email='reset@test.com', password='newpassword999')
        assert new_resp.status_code == 200

    def test_invalid_token_returns_400(self, client):
        resp = client.post('/api/auth/reset-password/definitely-not-a-real-token', json={'password': 'newpass123'})
        assert resp.status_code == 400

    def test_used_token_cannot_be_reused(self, client):
        from datetime import datetime, timedelta
        from models import Admin, PasswordResetToken, db
        import secrets

        signup(client, email='once@test.com')
        with client.application.app_context():
            admin = Admin.query.filter_by(email='once@test.com').first()
            token_val = secrets.token_urlsafe(48)
            tok = PasswordResetToken(
                admin_id=admin.id,
                token=token_val,
                expires_at=datetime.utcnow() + timedelta(hours=1),
            )
            db.session.add(tok)
            db.session.commit()

        client.post(f'/api/auth/reset-password/{token_val}', json={'password': 'firstnewpass'})
        resp2 = client.post(f'/api/auth/reset-password/{token_val}', json={'password': 'secondnewpass'})
        assert resp2.status_code == 400


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

def test_health_check(client):
    resp = client.get('/api/health')
    assert resp.status_code == 200
    assert resp.get_json()['status'] == 'ok'
