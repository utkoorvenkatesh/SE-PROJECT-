"""FinCycle checks: caps, ranker, LLM fallback chain, full flow without a key, reset/delete, status."""
import json
import os
import tempfile
from io import BytesIO
from urllib.error import HTTPError, URLError

os.environ["APP_DATA_DIR"] = tempfile.mkdtemp()
os.environ["LLM_API_KEY"] = ""  # set before app import so .env cannot switch tests to the live API

from fastapi.testclient import TestClient  # noqa: E402

from app.main import ROOT, app  # noqa: E402
from app.schemas import Category, ProjectForm, Requirement  # noqa: E402
from app.services import llm  # noqa: E402
from app.services.sdlc import recommend  # noqa: E402

client = TestClient(app)
SAMPLES = json.loads((ROOT / "samples.json").read_text(encoding="utf-8"))


def clear_requirements():
    return [Requirement(id=f"REQ-{i}", statement="The system shall log every decision.", categories=[Category.SECURITY, Category.INTEGRATION],
                        business_justification="b", acceptance_criteria=["Pass when the log entry exists within 2 s"], risk_level="High",
                        confidence=0.8, reasoning="r") for i in range(4)]


def test_samples_rank_three_different_models():
    winners = [recommend(clear_requirements(), ProjectForm(**s["form"]), answered=2).recommended_sdlc for s in SAMPLES]
    assert winners == ["V-Shape", "DevSecOps", "Spiral"]


def test_ranker_reacts_to_change_frequency():
    form = ProjectForm(**SAMPLES[0]["form"])
    stable = recommend(clear_requirements(), form, 2)
    weekly = recommend(clear_requirements(), form.model_copy(update={"change_frequency": "Weekly", "deadline": "Under 3 months"}), 2)
    score = lambda rec, name: next(o.score for o in rec.options if o.name == name)  # noqa: E731
    assert score(weekly, "Agile") > score(stable, "Agile")
    assert score(weekly, "Waterfall") < score(stable, "Waterfall")
    assert len(stable.options) == 9 and len(stable.factors) == 10 and len(stable.workflow) == 4


def test_form_caps_and_choices_are_enforced():
    form = dict(SAMPLES[0]["form"])
    assert client.post("/api/projects", data={**form, "functionality": "x" * 201}).status_code == 422
    assert client.post("/api/projects", data={**form, "deadline": "Tomorrow"}).status_code == 422
    big = BytesIO(b"a" * 2_000_001)
    assert client.post("/api/projects", data=form, files={"file": ("p.txt", big, "text/plain")}).status_code == 413


def test_chain_falls_back_then_goes_evidence_only(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls, events = [], []

    def fake_post(model, prompt):
        calls.append(model)
        if model.endswith("120b"):
            raise HTTPError("u", 429, "rate", {"retry-after": "2"}, None)
        raise URLError("offline")

    monkeypatch.setattr(llm, "_post", fake_post)
    data, mode = llm.chat_json("p", lambda kind, **info: events.append(kind))
    assert (data, mode) == (None, "evidence-only")
    assert calls == ["openai/gpt-oss-120b", "openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-20b"]
    assert "rate_limited" in events and "fallback" in events and events[-1] == "evidence_only"

    monkeypatch.setattr(llm, "_post", lambda model, prompt: (_ for _ in ()).throw(HTTPError("u", 429, "r", {"retry-after": "1"}, None)) if model.endswith("120b") else {"ok": 1})
    assert llm.chat_json("p") == ({"ok": 1}, "openai/gpt-oss-20b") and llm.LAST["mode"] == "fallback"


def test_full_flow_without_key_then_reset_and_delete():
    created = client.post("/api/projects", data=SAMPLES[1]["form"])
    assert created.status_code == 201
    pid = created.json()["project_id"]
    questions = client.post(f"/api/projects/{pid}/questions").json()
    assert 1 <= len(questions) <= 3
    assert client.post(f"/api/projects/{pid}/answers", json={"answers": ["Core banking over ISO 8583", ""]}).status_code == 202
    status = client.get(f"/api/projects/{pid}/status").json()
    assert status["state"] == "done" and all(status["logs"][a] for a in ("Analyst", "Auditor", "Planner"))
    project = client.get(f"/api/projects/{pid}").json()
    assert project["requirements"] and all(r["evidence"] for r in project["requirements"])
    assert project["sdlc"]["recommended_sdlc"] and project["run"]["mode"] == "evidence-only"
    kb_ids = {s["id"] for s in client.get("/api/knowledge-base").json()}
    assert {e["document_id"] for r in project["requirements"] for e in r["evidence"]} <= kb_ids

    assert client.post(f"/api/projects/{pid}/reset").status_code == 200
    reset = client.get(f"/api/projects/{pid}").json()
    assert reset["sdlc"] is None and reset["form"]["functionality"] == SAMPLES[1]["form"]["functionality"]
    assert all(f["answer"] == "" for f in reset["followups"])

    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_status_never_leaks_key_and_ids_are_safe(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "gsk_secret_value")
    assert "gsk_secret_value" not in client.get("/api/status").text
    assert client.get("/api/projects/..%2F..%2Fsecret").status_code == 404
