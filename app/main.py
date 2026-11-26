"""FinCycle API: form -> follow-ups -> Analyst, Auditor, Planner -> ranked SDLC + gated workflow."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT.parent / ".env")

from app.schemas import ApprovalDecision, FollowUp, Project, ProjectForm  # noqa: E402
from app.services import llm  # noqa: E402
from app.services.agents import ANALYST, RUNS, new_status, run_pipeline, set_state  # noqa: E402
from app.services.documents import chunk_text, extract_text, mask_sensitive  # noqa: E402
from app.services.evaluation import measure  # noqa: E402
from app.services.knowledge import KNOWLEDGE_SOURCES, approved_documents  # noqa: E402
from app.services.rag import VectorStore  # noqa: E402
from app.services.storage import ProjectStore  # noqa: E402

MAX_UPLOAD_BYTES = 2_000_000
store = ProjectStore()
vector_store = VectorStore()
app = FastAPI(title="FinCycle", version="1.0.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.middleware("http")
async def revalidate(request, call_next):
    """Browsers must re-check files on each load, so an updated app.js is never served stale from cache."""
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


class Answers(BaseModel):
    answers: list[str] = Field(default_factory=list, max_length=3)


def load(project_id: str) -> Project:
    try:
        return store.get(project_id)
    except KeyError as exc:
        raise HTTPException(404, "Project not found.") from exc


def audit(project: Project, action: str, detail: str) -> None:
    project.audit_log.append({"at": datetime.now(timezone.utc).isoformat(), "action": action, "detail": detail})


@app.get("/")
def home() -> FileResponse:
    return FileResponse(ROOT / "templates" / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(ROOT / "static" / "favicon.svg", media_type="image/svg+xml")


@app.get("/api/status")
def status() -> dict:
    """Header pill: never returns the key, only whether one is set."""
    mode = llm.LAST["mode"] or ("online" if llm.enabled() else "evidence-only")
    return {"provider_configured": llm.enabled(), "models": llm.models() if llm.enabled() else [], "mode": mode,
            "active_model": llm.LAST["model"], "last_latency_ms": llm.LAST["latency_ms"], "sources": len(KNOWLEDGE_SOURCES)}


@app.get("/api/samples")
def samples() -> list:
    return json.loads((ROOT / "samples.json").read_text(encoding="utf-8"))


@app.get("/api/knowledge-base")
def knowledge_base() -> list:
    return [{k: s[k] for k in ("id", "name", "authority", "jurisdiction", "effective_date", "source_url", "scope")} for s in KNOWLEDGE_SOURCES]


@app.get("/api/projects")
def list_projects() -> list:
    return [{"id": p.id, "title": p.form.functionality, "created_at": p.created_at.isoformat(), "requirements": len(p.requirements),
             "sdlc": p.sdlc.recommended_sdlc if p.sdlc else None, "score": p.sdlc.options[0].score if p.sdlc else None,
             "approved": any(a.subject_type == "SDLC" and a.decision == "Approved" for a in p.approvals)} for p in store.list()]


@app.post("/api/projects")
async def create_project(
    functionality: str = Form(...), objective: str = Form(...), users: str = Form(...), regulatory_scope: str = Form("RBI"),
    deadline: str = Form("3 to 6 months"), team_size: str = Form("6 to 15"), change_frequency: str = Form("Monthly"),
    legacy: str = Form("Some"), data_sensitivity: str = Form("Personal data"), file: UploadFile | None = File(None),
) -> JSONResponse:
    try:
        form = ProjectForm(functionality=functionality.strip(), objective=objective.strip(), users=users.strip(), regulatory_scope=regulatory_scope,
                           deadline=deadline, team_size=team_size, change_frequency=change_frequency, legacy=legacy, data_sensitivity=data_sensitivity)
    except ValidationError as exc:
        raise HTTPException(422, "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in exc.errors())) from exc
    documents = approved_documents(form.regulatory_scope)
    if file and file.filename:
        content = await file.read()
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "The document is larger than 2 MB.")
        try:
            text = mask_sensitive(extract_text(file.filename, content))
        except Exception as exc:  # malformed PDF/DOCX
            raise HTTPException(422, f"Could not read {file.filename}: use txt, pdf or docx.") from exc
        if not text.strip():
            raise HTTPException(422, f"{file.filename} contains no extractable text.")
        documents.append({"id": "DOC-001", "name": file.filename, "chunks": [c.__dict__ for c in chunk_text(text[:200_000])]})
    project = Project(id=uuid4().hex[:12], functionality=form.functionality, created_at=datetime.now(timezone.utc), form=form, documents=documents)
    indexed = vector_store.index(project.id, documents)
    audit(project, "sources_indexed", f"Indexed {indexed} chunks from {len(documents)} sources ({form.regulatory_scope} scope).")
    store.save(project)
    return JSONResponse({"project_id": project.id, "sources": len(documents), "chunks": indexed}, status_code=201)


@app.post("/api/projects/{project_id}/questions")
def follow_up_questions(project_id: str) -> list:
    """The Analyst reads the brief and asks up to 3 questions. Status is pollable while it thinks."""
    project = load(project_id)
    RUNS[project.id] = status = new_status()
    set_state(status, ANALYST.name, "working")
    questions = ANALYST.questions(project, status)
    project.followups = [FollowUp(question=q) for q in questions]
    status.update(state="asking", total=round(time.time() - status["started"], 2))
    set_state(status, ANALYST.name, "speaking")
    store.save(project)
    return [q.model_dump() for q in project.followups]


@app.post("/api/projects/{project_id}/answers", status_code=202)
def submit_answers(project_id: str, body: Answers, tasks: BackgroundTasks) -> dict:
    """Store answers (each capped at 300 chars; empty = skipped), then run the 3 agents in the background."""
    project = load(project_id)
    if RUNS.get(project.id, {}).get("state") == "running":
        raise HTTPException(409, "This project is already running.")
    for item, answer in zip(project.followups, body.answers):
        item.answer = answer.strip()[:300]
    RUNS[project.id] = new_status()
    store.save(project)
    tasks.add_task(run_pipeline, project, store, vector_store)
    return {"started": True}


@app.get("/api/projects/{project_id}/status")
def run_status(project_id: str) -> dict:
    """Polled every ~700 ms by the Analysis page. Times are sent as seconds-from-now to avoid clock skew."""
    live = RUNS.get(project_id)
    if live is None:
        project = load(project_id)
        return {**project.run, "agents": {}, "live": False}
    now = time.time()
    limit = live["rate_limit"]
    return {
        **{k: live[k] for k in ("state", "agents", "logs", "model", "notice", "error", "timings", "mode")},
        "live": True, "elapsed": round(now - live["started"], 1), "total": live.get("total"),
        "deadline_in": round(live["deadline"] - now, 1) if live["deadline"] else None,
        "rate_limit": {"model": limit["model"], "retry_in": round(limit["until"] - now, 1)} if limit else None,
    }


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> JSONResponse:
    return JSONResponse(load(project_id).model_dump(mode="json"))


@app.post("/api/projects/{project_id}/reset")
def reset_project(project_id: str) -> dict:
    """Clear answers and results, keep the form and indexed sources."""
    project = load(project_id)
    if RUNS.get(project.id, {}).get("state") == "running":
        raise HTTPException(409, "Wait for the current run to finish.")
    fresh = Project(id=project.id, functionality=project.functionality, created_at=project.created_at, form=project.form,
                    documents=project.documents, followups=[FollowUp(question=f.question) for f in project.followups])
    audit(fresh, "reset", "Answers and results cleared.")
    RUNS.pop(project.id, None)
    store.save(fresh)
    return {"reset": True}


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str) -> dict:
    load(project_id)
    if RUNS.get(project_id, {}).get("state") == "running":
        raise HTTPException(409, "Wait for the current run to finish.")
    store.delete(project_id)
    vector_store.delete(project_id)
    RUNS.pop(project_id, None)
    return {"deleted": True}


@app.post("/api/projects/{project_id}/requirements/{requirement_id}/review")
def review_requirement(project_id: str, requirement_id: str, status: str = Form(...), statement: str = Form("")) -> dict:
    """Approve, return (Needs review) or reject a requirement; optionally edit its text."""
    if status not in {"Approved", "Rejected", "Needs review"}:
        raise HTTPException(422, "Invalid review status.")
    project = load(project_id)
    requirement = next((r for r in project.requirements if r.id == requirement_id), None)
    if not requirement:
        raise HTTPException(404, "Requirement not found.")
    if statement.strip():
        requirement.statement = statement.strip()[:500]
    requirement.approval_status = status
    project.approvals.append(ApprovalDecision(id=f"APR-{uuid4().hex[:8].upper()}", subject_type="Requirement", subject_id=requirement_id,
                                              decision=status, reviewer="Human reviewer", reviewer_role="Not recorded", at=datetime.now(timezone.utc)))
    project.evaluation = measure(project)
    audit(project, "requirement_reviewed", f"{requirement_id} marked {status}{' and edited' if statement.strip() else ''}.")
    store.save(project)
    return requirement.model_dump(mode="json")


@app.post("/api/projects/{project_id}/sdlc/approval")
def approve_sdlc(project_id: str, status: str = Form(...)) -> dict:
    if status not in {"Approved", "Rejected", "Needs review"}:
        raise HTTPException(422, "Invalid SDLC decision.")
    project = load(project_id)
    if not project.sdlc:
        raise HTTPException(422, "Run the analysis first.")
    project.approvals.append(ApprovalDecision(id=f"APR-{uuid4().hex[:8].upper()}", subject_type="SDLC", subject_id=project.sdlc.recommended_sdlc,
                                              decision=status, reviewer="Human reviewer", reviewer_role="Not recorded", at=datetime.now(timezone.utc)))
    audit(project, "sdlc_reviewed", f"{project.sdlc.recommended_sdlc} marked {status}.")
    store.save(project)
    return project.approvals[-1].model_dump(mode="json")


@app.get("/api/projects/{project_id}/export")
def export_project(project_id: str) -> JSONResponse:
    return JSONResponse(load(project_id).model_dump(mode="json"), headers={"Content-Disposition": f'attachment; filename="fincycle-{project_id}.json"'})
