import json
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


def test_chat_stream_returns_ndjson_tokens_and_done():
    client = TestClient(app)
    app_id = client.post("/api/applications", json={"procedure_id": "bourse"}).json()["id"]

    with patch("app.modules.rag.llm.llm_mode", return_value="auto"), patch(
        "app.modules.rag.llm.stream_generate", return_value=iter(["Bonjour ", "étudiant."])
    ):
        res = client.post(
            "/api/chat/stream",
            json={
                "procedure_id": "bourse",
                "application_id": app_id,
                "question": "Quels sont les délais de dépôt ?",
            },
        )

    assert res.status_code == 200
    events = [json.loads(line) for line in res.text.strip().splitlines() if line.strip()]
    assert [e["type"] for e in events] == ["token", "token", "done"]
    assert events[-1]["answer"] == "Bonjour étudiant."


def test_chat_smalltalk_and_prompt_leak_cleanup():
    from app.modules.rag import assistant

    client = TestClient(app)
    res = client.post("/api/chat", json={"procedure_id": "bourse", "question": "merci"})
    assert res.status_code == 200
    assert "plaisir" in res.json()["answer"].lower()
    assert res.json()["citations"] == []

    cleaned = assistant._clean_llm_output("La bourse est de 6 334 DH [1].\nCONSIGNE\n- Ne rien inventer")
    assert cleaned == "La bourse est de 6 334 DH [1]."
