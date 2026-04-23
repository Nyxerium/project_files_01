# test_auth.py
# Tests fuer den Login-Endpunkt /api/auth/login.
# Prueft vier Szenarien: Erfolg, falsches Passwort, unbekannter User, Viewer-Rolle.
#
# Die Testfaelle stammen aus meinem Testkonzept. Umsetzung mit Claude (AI) als
# Co-Pilot, vor allem beim Mocking via unittest.mock.patch.
# Ausserdem wurde die KI-Code-Vervollstaendigung von PyCharm genutzt wenn die
# Vorschlaege inhaltlich passten.

from unittest.mock import patch
from fastapi.testclient import TestClient

from main import app
from config import MSG_INVALID_CREDENTIALS, MSG_NOT_AUTHORIZED

# TestClient simuliert einen HTTP-Client direkt gegen die FastAPI-App
client = TestClient(app)

# Drei Test-User die fuer alle Auth-Tests als Mock-Daten dienen
TEST_USERS = {
    "agent_mueller":  {"password": "agent123",  "role": "agent"},
    "viewer_schmidt": {"password": "viewer123", "role": "viewer"},
}


def test_login_success():
    # Agent mit korrekten Daten -> 200 + Token + username + role
    with patch("auth.MOCK_USERS", TEST_USERS):
        res = client.post(
            "/api/auth/login",
            json={"username": "agent_mueller", "password": "agent123"},
        )
    assert res.status_code == 200
    data = res.json()
    assert "token" in data
    assert data["username"] == "agent_mueller"
    assert data["role"] == "agent"


def test_login_wrong_password():
    # Richtiger User, falsches Passwort -> 401
    with patch("auth.MOCK_USERS", TEST_USERS):
        res = client.post(
            "/api/auth/login",
            json={"username": "agent_mueller", "password": "wrong"},
        )
    assert res.status_code == 401
    assert res.json()["detail"] == MSG_INVALID_CREDENTIALS


def test_login_unknown_user():
    # Unbekannter User -> exakt gleiche Fehlermeldung wie bei falschem Passwort.
    # Sonst koennte man durch Ausprobieren rausfinden welche User existieren.
    with patch("auth.MOCK_USERS", TEST_USERS):
        res = client.post(
            "/api/auth/login",
            json={"username": "ghost_user", "password": "anything"},
        )
    assert res.status_code == 401
    assert res.json()["detail"] == MSG_INVALID_CREDENTIALS


def test_login_not_authorized():
    # Viewer darf sich einloggen (Passwort stimmt) aber bekommt 403
    # weil nur User mit Rolle "agent" die App nutzen duerfen.
    with patch("auth.MOCK_USERS", TEST_USERS):
        res = client.post(
            "/api/auth/login",
            json={"username": "viewer_schmidt", "password": "viewer123"},
        )
    assert res.status_code == 403
    assert res.json()["detail"] == MSG_NOT_AUTHORIZED
