# FinCycle

An agentic RAG-based SDLC ranker for financial systems. You fill a short brief and answer up to three follow-up questions. Then three agents retrieve regulation, draft cited requirements, map controls and rank nine SDLC models, and you get a gated workflow at the end.

NITK SE mini project, U Venkatesh (241CS161).

## Run (Windows)

Double-click `run.bat`, or:

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

The first run creates `.venv` (Python 3.10+, 3.12 preferred), installs `requirements.txt`, creates `.env` from `.env.example`, starts the app on http://127.0.0.1:8000 and opens the browser. Use `-Port 8010` if 8000 is busy.

Manual start: `.venv\Scripts\python -m uvicorn app.main:app --port 8000`

## `.env`

| Key | Meaning |
|---|---|
| `LLM_API_KEY` | Groq key. Blank = evidence-only mode, no LLM calls |
| `LLM_MODEL` / `LLM_MODEL_FALLBACK` | Chain: `openai/gpt-oss-120b`, then `openai/gpt-oss-20b`, then evidence-only |
| `APP_DATA_DIR` | Project JSON and ChromaDB folder (default `data`) |

The key is never logged, returned or committed.

## Architecture

```mermaid
flowchart LR
    UI["Browser UI<br/>vanilla HTML/CSS/JS"] -->|HTTP| API["FastAPI<br/>app/main.py"]
    UI -.->|poll status| API
    API -->|background task| A
    subgraph Agents["3 agents"]
        A["Analyst<br/>questions, retrieval, drafts"] --> U["Auditor<br/>controls, risks, traceability"]
        U --> P["Planner<br/>ranks 9 SDLC models"]
    end
    A -->|retrieve| KB[("ChromaDB<br/>16-source KB")]
    A -->|prompts| LLM["Groq chain<br/>120b > 20b > evidence-only"]
    P -->|justify| LLM
    P -->|save| DB[("data/ JSON")]
```

## Use cases

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/usecase-dark.svg">
  <img alt="FinCycle use-case diagram" src="docs/usecase-light.svg">
</picture>

## Sequence of one analysis

```mermaid
sequenceDiagram
    actor User
    participant UI
    participant API
    participant Analyst
    participant Auditor
    participant Planner
    participant Groq
    User->>UI: fill brief
    UI->>API: POST /projects (index KB)
    UI->>API: POST /questions
    API->>Analyst: ask
    Analyst->>Groq: brief
    Groq-->>Analyst: up to 3 questions
    API-->>UI: questions
    User->>UI: answer or skip
    UI->>API: POST /answers (202)
    API->>Analyst: run in background
    Analyst->>Groq: evidence + brief
    Groq-->>Analyst: cited drafts
    Analyst->>Auditor: requirements
    Auditor->>Planner: controls + risks
    Planner->>Groq: justify ranking
    loop every 700 ms
        UI->>API: GET /status
    end
    UI-->>User: ranking + gated workflow
```

The same three diagrams are on the app's About page and follow its light or dark theme. Regenerate the SVGs with `.venv\Scripts\python docs\make_diagrams.py`.

## Pages

Home (brief and 3 template projects), Follow-ups, Analysis (live agent status, timeout countdown, rate-limit banner, fallback notice), Results (ranking, cited requirements with approve, edit, return or reject, gated workflow, Export PDF), Projects (open, reset, delete), About (diagrams and evidence base).

## Agents

| Agent | Does |
|---|---|
| Analyst | Follow-up questions, ChromaDB retrieval, cited requirement drafts, quality checks |
| Auditor | Maps requirements to the 16 knowledge-base controls, builds the risk register and traceability |
| Planner | Scores 10 factors from the brief and the requirements, ranks 9 SDLC models, builds the gated workflow |

The ranking is deterministic (`app/services/sdlc.py`). The LLM only writes requirement drafts, questions and the justification text. Every requirement must cite a retrieved chunk, or it is dropped.

## Layout

```
Fincycle/
|-- run.bat / run.ps1      start the app
|-- app/
|   |-- __init__.py
|   |-- main.py                 FastAPI routes
|   |-- schemas.py              Pydantic models (form caps live here)
|   |-- knowledge_base.json     16 paraphrased regulation summaries
|   |-- samples.json            3 template projects
|   |-- prompts/                LLM prompt templates
|   |-- services/               Backend agents and supporting logic
|   |-- static/                 CSS, JavaScript and visual assets
|   `-- templates/              HTML page templates
|-- docs/                  diagram generator + use-case SVGs
|-- tests/                 pytest suite
|-- data/                  saved projects (gitignored)
```

## Tests

```powershell
.venv\Scripts\python -m pytest -q
```

Outputs are advisory. A compliance reviewer must confirm regulatory applicability.
