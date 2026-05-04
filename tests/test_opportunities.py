"""Tests for US-2.1 through US-2.6 (Opportunity Management)."""
import pytest
from tests.conftest import SAMPLE_OPP, signup_and_login, signup, login


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def create_opp(client, overrides=None):
    payload = {**SAMPLE_OPP, **(overrides or {})}
    return client.post('/api/opportunities', json=payload)


# ---------------------------------------------------------------------------
# US-2.1 — View All Opportunities (auth guard)
# ---------------------------------------------------------------------------

class TestGetOpportunities:
    def test_unauthenticated_returns_401(self, client):
        resp = client.get('/api/opportunities')
        assert resp.status_code == 401

    def test_empty_list_for_new_admin(self, client):
        signup_and_login(client)
        resp = client.get('/api/opportunities')
        assert resp.status_code == 200
        data = resp.get_json()
        assert data['success'] is True
        assert data['opportunities'] == []

    def test_returns_list_after_creation(self, client):
        signup_and_login(client)
        create_opp(client)
        resp = client.get('/api/opportunities')
        assert resp.status_code == 200
        assert len(resp.get_json()['opportunities']) == 1

    def test_opportunities_sorted_newest_first(self, client):
        signup_and_login(client)
        create_opp(client, {'name': 'First Opp'})
        create_opp(client, {'name': 'Second Opp'})
        opps = client.get('/api/opportunities').get_json()['opportunities']
        assert opps[0]['name'] == 'Second Opp'
        assert opps[1]['name'] == 'First Opp'


# ---------------------------------------------------------------------------
# US-2.2 — Add a New Opportunity
# ---------------------------------------------------------------------------

class TestCreateOpportunity:
    def test_unauthenticated_returns_401(self, client):
        resp = create_opp(client)
        assert resp.status_code == 401

    def test_success_returns_201_with_opportunity(self, client):
        signup_and_login(client)
        resp = create_opp(client)
        assert resp.status_code == 201
        data = resp.get_json()
        assert data['success'] is True
        assert 'opportunity' in data
        assert data['opportunity']['name'] == SAMPLE_OPP['name']

    def test_returned_opportunity_has_id(self, client):
        signup_and_login(client)
        data = create_opp(client).get_json()
        assert isinstance(data['opportunity']['id'], int)

    def test_skills_stored_as_list(self, client):
        signup_and_login(client)
        data = create_opp(client).get_json()
        assert isinstance(data['opportunity']['skills'], list)
        assert 'Python' in data['opportunity']['skills']

    def test_optional_max_applicants_null_by_default(self, client):
        signup_and_login(client)
        data = create_opp(client).get_json()
        assert data['opportunity']['maxApplicants'] is None

    def test_optional_max_applicants_stored(self, client):
        signup_and_login(client)
        data = create_opp(client, {'maxApplicants': 50}).get_json()
        assert data['opportunity']['maxApplicants'] == 50

    def test_missing_required_field_returns_400(self, client):
        signup_and_login(client)
        payload = {**SAMPLE_OPP}
        del payload['name']
        resp = client.post('/api/opportunities', json=payload)
        assert resp.status_code == 400

    def test_all_required_fields_validated(self, client):
        signup_and_login(client)
        required_fields = ['name', 'duration', 'startDate', 'description', 'skills', 'category', 'futureOpportunities']
        for field in required_fields:
            payload = {**SAMPLE_OPP}
            del payload[field]
            resp = client.post('/api/opportunities', json=payload)
            assert resp.status_code == 400, f'Expected 400 when {field} is missing'

    def test_skills_accepted_as_comma_string(self, client):
        signup_and_login(client)
        resp = create_opp(client, {'skills': 'Python, Django, REST APIs'})
        assert resp.status_code == 201
        skills = resp.get_json()['opportunity']['skills']
        assert 'Python' in skills
        assert 'Django' in skills


# ---------------------------------------------------------------------------
# US-2.3 — Opportunities Persist After Login
# ---------------------------------------------------------------------------

class TestOpportunitiesPersist:
    def test_opportunities_visible_after_re_login(self, client):
        signup_and_login(client, email='persist@test.com')
        create_opp(client, {'name': 'Persistent Opportunity'})

        # Logout then log back in
        client.post('/api/auth/logout')
        login(client, email='persist@test.com')

        opps = client.get('/api/opportunities').get_json()['opportunities']
        assert any(o['name'] == 'Persistent Opportunity' for o in opps)


# ---------------------------------------------------------------------------
# US-2.4 — View Opportunity Details
# ---------------------------------------------------------------------------

class TestGetOpportunityDetail:
    def test_get_by_id_returns_full_data(self, client):
        signup_and_login(client)
        opp_id = create_opp(client).get_json()['opportunity']['id']
        resp = client.get(f'/api/opportunities/{opp_id}')
        assert resp.status_code == 200
        data = resp.get_json()['opportunity']
        assert data['name'] == SAMPLE_OPP['name']
        assert data['description'] == SAMPLE_OPP['description']
        assert data['futureOpportunities'] == SAMPLE_OPP['futureOpportunities']

    def test_nonexistent_id_returns_404(self, client):
        signup_and_login(client)
        resp = client.get('/api/opportunities/99999')
        assert resp.status_code == 404

    def test_unauthenticated_returns_401(self, client):
        resp = client.get('/api/opportunities/1')
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# US-2.5 — Edit an Opportunity
# ---------------------------------------------------------------------------

class TestUpdateOpportunity:
    def test_update_returns_200_with_new_data(self, client):
        signup_and_login(client)
        opp_id = create_opp(client).get_json()['opportunity']['id']

        updated = {**SAMPLE_OPP, 'name': 'Updated Name', 'duration': '6 Months'}
        resp = client.put(f'/api/opportunities/{opp_id}', json=updated)
        assert resp.status_code == 200
        data = resp.get_json()['opportunity']
        assert data['name'] == 'Updated Name'
        assert data['duration'] == '6 Months'

    def test_update_persists_in_db(self, client):
        signup_and_login(client)
        opp_id = create_opp(client).get_json()['opportunity']['id']
        client.put(f'/api/opportunities/{opp_id}', json={**SAMPLE_OPP, 'name': 'Saved Update'})

        fetched = client.get(f'/api/opportunities/{opp_id}').get_json()['opportunity']
        assert fetched['name'] == 'Saved Update'

    def test_update_nonexistent_returns_404(self, client):
        signup_and_login(client)
        resp = client.put('/api/opportunities/99999', json=SAMPLE_OPP)
        assert resp.status_code == 404

    def test_update_missing_required_field_returns_400(self, client):
        signup_and_login(client)
        opp_id = create_opp(client).get_json()['opportunity']['id']
        payload = {**SAMPLE_OPP}
        del payload['description']
        resp = client.put(f'/api/opportunities/{opp_id}', json=payload)
        assert resp.status_code == 400

    def test_update_does_not_affect_other_opportunities(self, client):
        signup_and_login(client)
        id1 = create_opp(client, {'name': 'Opp One'}).get_json()['opportunity']['id']
        id2 = create_opp(client, {'name': 'Opp Two'}).get_json()['opportunity']['id']

        client.put(f'/api/opportunities/{id1}', json={**SAMPLE_OPP, 'name': 'Modified One'})

        other = client.get(f'/api/opportunities/{id2}').get_json()['opportunity']
        assert other['name'] == 'Opp Two'

    def test_unauthenticated_returns_401(self, client):
        resp = client.put('/api/opportunities/1', json=SAMPLE_OPP)
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# US-2.6 — Delete an Opportunity
# ---------------------------------------------------------------------------

class TestDeleteOpportunity:
    def test_delete_returns_200(self, client):
        signup_and_login(client)
        opp_id = create_opp(client).get_json()['opportunity']['id']
        resp = client.delete(f'/api/opportunities/{opp_id}')
        assert resp.status_code == 200
        assert resp.get_json()['success'] is True

    def test_deleted_opportunity_returns_404_on_get(self, client):
        signup_and_login(client)
        opp_id = create_opp(client).get_json()['opportunity']['id']
        client.delete(f'/api/opportunities/{opp_id}')
        resp = client.get(f'/api/opportunities/{opp_id}')
        assert resp.status_code == 404

    def test_deleted_opportunity_not_in_list(self, client):
        signup_and_login(client)
        opp_id = create_opp(client).get_json()['opportunity']['id']
        client.delete(f'/api/opportunities/{opp_id}')
        opps = client.get('/api/opportunities').get_json()['opportunities']
        assert not any(o['id'] == opp_id for o in opps)

    def test_delete_nonexistent_returns_404(self, client):
        signup_and_login(client)
        resp = client.delete('/api/opportunities/99999')
        assert resp.status_code == 404

    def test_unauthenticated_returns_401(self, client):
        resp = client.delete('/api/opportunities/1')
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Admin isolation (US-2.3 requirement: one admin cannot see another's data)
# ---------------------------------------------------------------------------

class TestAdminIsolation:
    def test_admin_cannot_see_other_admins_opportunities(self, client):
        # Admin A creates an opportunity
        signup_and_login(client, email='admin_a@test.com', name='Admin A')
        opp_id = create_opp(client, {'name': 'Admin A Only'}).get_json()['opportunity']['id']

        # Switch to Admin B
        client.post('/api/auth/logout')
        signup(client, email='admin_b@test.com', name='Admin B')
        login(client, email='admin_b@test.com')

        # Admin B's list should be empty
        opps_b = client.get('/api/opportunities').get_json()['opportunities']
        assert all(o['id'] != opp_id for o in opps_b)

    def test_admin_cannot_get_other_admins_opportunity_by_id(self, client):
        signup_and_login(client, email='a@test.com', name='A')
        opp_id = create_opp(client).get_json()['opportunity']['id']

        client.post('/api/auth/logout')
        signup(client, email='b@test.com', name='B')
        login(client, email='b@test.com')

        resp = client.get(f'/api/opportunities/{opp_id}')
        assert resp.status_code == 404

    def test_admin_cannot_update_other_admins_opportunity(self, client):
        signup_and_login(client, email='a@test.com', name='A')
        opp_id = create_opp(client).get_json()['opportunity']['id']

        client.post('/api/auth/logout')
        signup(client, email='b@test.com', name='B')
        login(client, email='b@test.com')

        resp = client.put(f'/api/opportunities/{opp_id}', json={**SAMPLE_OPP, 'name': 'Hijacked'})
        assert resp.status_code == 404

    def test_admin_cannot_delete_other_admins_opportunity(self, client):
        signup_and_login(client, email='a@test.com', name='A')
        opp_id = create_opp(client).get_json()['opportunity']['id']

        client.post('/api/auth/logout')
        signup(client, email='b@test.com', name='B')
        login(client, email='b@test.com')

        resp = client.delete(f'/api/opportunities/{opp_id}')
        assert resp.status_code == 404

        # Original still exists
        client.post('/api/auth/logout')
        login(client, email='a@test.com')
        resp = client.get(f'/api/opportunities/{opp_id}')
        assert resp.status_code == 200
