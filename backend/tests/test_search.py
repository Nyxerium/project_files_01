# test_search.py
# Tests fuer den Such-Endpunkt /api/search und die Hilfsfunktion fuer
# die Umrechnung Distance -> Similarity-Prozent.
#
# Umsetzung mit Claude (AI) als Co-Pilot, besonders bei den Mocks und der
# Parametrisierung. Zwei Erwartungswerte musste ich nachkorrigieren weil sie
# auf einer alten Cosine-Formel basierten.
# Ausserdem wurde die KI-Code-Vervollstaendigung von PyCharm genutzt wenn die
# Vorschlaege inhaltlich passten.

import pytest
from datetime import datetime
from unittest.mock import patch
from fastapi.testclient import TestClient

from main import app
from auth import create_access_token
from search import distance_to_similarity_pct
from config import MSG_SERVICE_UNAVAILABLE

client = TestClient(app)

# BGE-M3 liefert 1024-dim Vektoren — fuer Tests reicht ein Dummy-Vektor
FAKE_EMBEDDING = [0.0] * 1024


def _auth_header():
    # Baut einen gueltigen JWT-Token fuer einen Test-Agent und gibt den
    # Authorization-Header zurueck. So muss nicht bei jedem Test eingeloggt werden.
    token = create_access_token("agent_test", "agent")
    return {"Authorization": f"Bearer {token}"}


# KI HINWEIS: Helper fuer Mock-DB-Zeilen. Struktur zusammen mit Claude erarbeitet.
def _mock_row(ticket_id, distance):
    # Baut eine einzelne DB-Zeile wie sie query_similar_tickets() liefern wuerde.
    # Nur die Felder die perform_search() wirklich liest.
    return {
        "ticket_id":     ticket_id,
        "ticket_number": f"TN-{ticket_id:04d}",
        "title":         f"Test Ticket {ticket_id}",
        "queue_name":    "Support",
        "branch":        None,
        "customer_id":   None,
        "create_time":   datetime(2026, 1, 1, 12, 0, 0),
        "combined_text": "Lorem ipsum dolor sit amet",
        "distance":      distance,
    }


def test_search_happy_path_returns_top3_ordered():
    # Drei Treffer mit unterschiedlicher Distance:
    #   0.0 -> 100%, 0.5 -> 50%... Moment: 1 - 0.5 = 0.5 -> 50%
    # Schwellwert liegt bei 55%, also muss ich bessere Distanzen nehmen:
    # 0.0 -> 100%, 0.2 -> 80%, 0.4 -> 60% — alle ueber 55%.
    rows = [_mock_row(1, 0.0), _mock_row(2, 0.2), _mock_row(3, 0.4)]

    with patch("search.get_embedding", return_value=FAKE_EMBEDDING), \
         patch("search.query_similar_tickets", return_value=rows):
        res = client.post(
            "/api/search",
            json={"query": "login problem Dynamics"},
            headers=_auth_header(),
        )

    assert res.status_code == 200
    data = res.json()
    assert data["no_match"] is False
    assert len(data["top_results"]) == 3
    # Scores muessen absteigend sortiert sein
    scores = [t["score_pct"] for t in data["top_results"]]
    assert scores == sorted(scores, reverse=True)


def test_search_below_threshold_returns_no_match():
    # Alle Distanzen ergeben Similarity unter dem Schwellwert (55%):
    # 0.5 -> 50%, 0.6 -> 40%, 0.7 -> 30%
    rows = [_mock_row(1, 0.5), _mock_row(2, 0.6), _mock_row(3, 0.7)]

    with patch("search.get_embedding", return_value=FAKE_EMBEDDING), \
         patch("search.query_similar_tickets", return_value=rows):
        res = client.post(
            "/api/search",
            json={"query": "xkjhqwerty obscure"},
            headers=_auth_header(),
        )

    assert res.status_code == 200
    data = res.json()
    assert data["no_match"] is True
    assert data["top_results"] == []
    assert data["more_results"] == []
    assert data["total_matches"] == 0


# FastAPI/Pydantic gibt bei Input-Validierungsfehlern immer 422 zurueck
# KI HINWEIS: parametrize-Syntax mit Claude erarbeitet. Laesst denselben Test
# mit mehreren Eingaben durchlaufen ohne ihn zu duplizieren.
@pytest.mark.parametrize("invalid_query", ["", "x" * 2001])
def test_search_validates_input(invalid_query):
    res = client.post(
        "/api/search",
        json={"query": invalid_query},
        headers=_auth_header(),
    )
    assert res.status_code == 422


def test_search_requires_auth():
    # Kein Authorization-Header -> 401
    res = client.post("/api/search", json={"query": "test"})
    assert res.status_code == 401


def test_similarity_conversion():
    # Unit-Test fuer die Hilfsfunktion:
    # distance 0  -> 100% (identisch)
    # distance 1  -> 50%  (orthogonal)
    # distance 2  -> 0%   (maximal entgegengesetzt, geklippt)
    assert distance_to_similarity_pct(0) == 100
    assert distance_to_similarity_pct(1) == 0
    assert distance_to_similarity_pct(2) == 0


def test_search_ollama_unreachable_returns_503():
    # Wenn Ollama nicht antwortet wirft Client.embed() eine Exception.
    # get_embedding() faengt das ab und gibt 503 zurueck.
    # KI HINWEIS: side_effect=Exception zum Simulieren eines Service-Ausfalls
    # mit Claude erarbeitet.
    with patch("search.Client") as mock_client:
        mock_client.return_value.embed.side_effect = Exception("Connection refused")
        res = client.post(
            "/api/search",
            json={"query": "test"},
            headers=_auth_header(),
        )
    assert res.status_code == 503
    assert res.json()["detail"] == MSG_SERVICE_UNAVAILABLE


def test_search_db_unreachable_returns_503():
    # Ollama laeuft (gemockt), aber die DB-Verbindung schlaegt fehl.
    # query_similar_tickets() faengt die Exception ab und gibt 503 zurueck.
    with patch("search.get_embedding", return_value=FAKE_EMBEDDING), \
         patch("search.connect", side_effect=Exception("Connection refused")):
        res = client.post(
            "/api/search",
            json={"query": "test"},
            headers=_auth_header(),
        )
    assert res.status_code == 503
    assert res.json()["detail"] == MSG_SERVICE_UNAVAILABLE
