"""Planner logic: score 10 factors from the form and the requirements, then rank 9 SDLC models.

Scores are deterministic and transparent. Each model score is a base plus weighted factor
deviations from neutral (3 on a 1-5 scale). The LLM only writes the justification text.
"""
from __future__ import annotations

from app.schemas import Category, ProjectForm, Requirement, SdlcFactor, SdlcOption, SdlcRecommendation, WorkflowPhase

CHANGE = {"Weekly": 5, "Monthly": 4, "Quarterly": 2, "Rarely": 1}
DEADLINE = {"Under 3 months": 5, "3 to 6 months": 4, "6 to 12 months": 2, "Over 12 months": 1}
SENSITIVITY = {"Card and bank data": 5, "Personal data": 4, "Internal only": 2}
LEGACY = {"None": 1, "Some": 3, "Heavy": 5}
TEAM = {"1 to 5": 1, "6 to 15": 2, "16 to 40": 4, "40+": 5}
NOVEL_TECH = ("machine learning", "artificial intelligence", " ai ", " ml ", "model")

# model: (base score, {factor key: weight}, one-line suitability)
MODELS = {
    "Waterfall": (50, {"stability": 7, "clarity": 6, "change": -5, "prototype": -4, "complexity": -2}, "Stable, fully specified scope with controlled change."),
    "V-Shape": (52, {"stability": 5, "clarity": 3, "risk": 5, "risk_analysis": 3, "change": -4, "time": -2, "prototype": -3}, "Each specification stage has a linked verification stage; suits audited, stable scope."),
    "Prototyping": (46, {"prototype": 8, "clarity": -4, "involvement": 3, "risk": -3}, "Validate unclear workflows and screens before the full build."),
    "RAD": (44, {"time": 7, "involvement": 4, "risk": -6, "complexity": -4}, "Time-boxed delivery of modular, lower-risk scope with users on hand."),
    "Spiral": (48, {"risk_analysis": 6, "prototype": 5, "complexity": 3, "time": -3}, "Repeated risk-reduction cycles with prototypes; suits novel, high-risk work."),
    "Incremental": (50, {"complexity": 3, "iterative": 3, "time": 3, "stability": 1}, "Independently testable increments that each add value."),
    "Agile": (50, {"change": 6, "involvement": 4, "iterative": 3, "risk": -4, "time": 2}, "Frequent feedback and evolving requirements."),
    "DevSecOps": (48, {"change": 5, "risk": 5, "iterative": 3, "time": 3, "complexity": 1}, "Fast iterations with automated security and compliance checks in the pipeline."),
    "Agile–V-Model hybrid": (48, {"risk": 5, "iterative": 3, "stability": 2, "complexity": 2, "clarity": 1}, "Iterative delivery with formal verification gates for regulated scope."),
}

COMPLIANCE_GATE = {
    "Card and bank data": "PCI DSS scope review and RBI payment-data localisation check",
    "Personal data": "DPDP consent, purpose and retention review",
    "Internal only": "Internal audit sign-off",
}
SEQUENTIAL = ["Specify and baseline", "Design and threat model", "Build and verify", "Release and audit"]
ITERATIVE = ["Plan backlog and controls", "Iterate in short cycles", "Harden and verify", "Release and monitor"]
RISK_DRIVEN = ["Explore and prototype", "Analyse risk", "Build next cycle", "Evaluate and release"]
FAMILY = {"Waterfall": SEQUENTIAL, "V-Shape": SEQUENTIAL, "Spiral": RISK_DRIVEN, "Prototyping": RISK_DRIVEN}
MODEL_ACTIVITY = {
    "V-Shape": "Write the test plan for each specification level as it is baselined",
    "DevSecOps": "Run SAST, dependency and secret scans on every pipeline build",
    "Agile–V-Model hybrid": "Hold a verification and validation gate at the end of every release",
    "Spiral": "Re-score the top risks at the start of each cycle",
    "Prototyping": "Show a clickable prototype to users before each build decision",
    "Agile": "Review the backlog with the product owner every sprint",
    "Incremental": "Ship each increment only after its acceptance tests pass",
    "RAD": "Time-box each module and demo it to users at the end",
    "Waterfall": "Freeze the baseline and route changes through a change board",
}


def _clamp(value: float, low: int = 1, high: int = 5) -> int:
    return max(low, min(high, int(value + 0.5)))  # round half up


def factors(requirements: list[Requirement], form: ProjectForm, answered: int) -> dict[str, tuple[str, int, str, str]]:
    """Return {key: (name, score 1-5, value label, rationale)}."""
    ids = lambda cats: [r.id for r in requirements if cats & set(r.categories)]  # noqa: E731
    measurable = sum(bool(r.acceptance_criteria) and not any("reviewer" in c.lower() for c in r.acceptance_criteria) for r in requirements)
    clarity = 5 if requirements and measurable == len(requirements) else 2 if measurable == 0 else 3
    change = CHANGE[form.change_frequency]
    risk = _clamp(max(SENSITIVITY[form.data_sensitivity], 5 if form.regulatory_scope == "Multiple" else 4)
                  + (1 if any(r.risk_level == "High" for r in requirements) else 0))
    complexity = _clamp((LEGACY[form.legacy] + TEAM[form.team_size]) / 2 + (1 if ids({Category.INTEGRATION}) else 0))
    novel = any(word in f"{form.functionality} {form.objective}".lower() for word in NOVEL_TECH)
    prototype = 5 if clarity <= 2 and change >= 4 else 4 if clarity <= 2 or answered < 2 or novel else 2
    involvement = 2 + min(answered, 3)
    label = lambda s: ["Very low", "Low", "Medium", "High", "Very high"][s - 1]  # noqa: E731
    return {
        "stability": ("Requirement stability", 6 - change, label(6 - change), f"Expected change frequency is {form.change_frequency.lower()}."),
        "clarity": ("Requirement clarity", clarity, label(clarity), f"{measurable} of {len(requirements)} requirements have measurable acceptance criteria."),
        "risk": ("Risk", risk, label(risk), f"Data sensitivity is {form.data_sensitivity.lower()}; regulatory scope is {form.regulatory_scope}."),
        "complexity": ("Complexity", complexity, label(complexity), f"Legacy integration is {form.legacy.lower()}; team size is {form.team_size}."),
        "prototype": ("Need for early prototype", prototype, label(prototype), "Unproven technology (ML/AI) is in scope." if novel else "High when requirements are unclear, change often, or follow-ups were skipped."),
        "time": ("Time constraints", DEADLINE[form.deadline], label(DEADLINE[form.deadline]), f"Deadline is {form.deadline.lower()}."),
        "involvement": ("Customer involvement", involvement, label(involvement), f"{answered} of the follow-up questions were answered."),
        "change": ("Frequency of changes", change, label(change), f"Stakeholders expect {form.change_frequency.lower()} changes."),
        "iterative": ("Need for iterative development", _clamp((change + 6 - clarity) / 2), label(_clamp((change + 6 - clarity) / 2)), "Frequent change or unclear requirements favour short cycles."),
        "risk_analysis": ("Need for risk analysis", _clamp((risk + complexity) / 2 + novel), label(_clamp((risk + complexity) / 2 + novel)), "Combines risk, complexity and unproven technology."),
    }


def workflow(model: str, form: ProjectForm) -> list[WorkflowPhase]:
    names = FAMILY.get(model, ITERATIVE)
    gate = COMPLIANCE_GATE[form.data_sensitivity]
    return [
        WorkflowPhase(phase=names[0], activities=["Confirm requirements and acceptance criteria", "Map controls to each requirement", MODEL_ACTIVITY[model]],
                      roles=["Business analyst", "Compliance officer"], deliverables=["Approved requirement baseline", "Control matrix"], gate=f"Compliance sign-off: {gate}"),
        WorkflowPhase(phase=names[1], activities=["Design data flows and threat model", "Plan tests for each requirement"],
                      roles=["Architect", "Security engineer"], deliverables=["Design and threat model", "Test plan"], gate="Security design review"),
        WorkflowPhase(phase=names[2], activities=["Build planned scope", "Run tests against acceptance criteria", "Keep traceability current"],
                      roles=["Developers", "QA"], deliverables=["Tested build", "Traceability matrix"], gate="Quality gate: all Must requirements pass"),
        WorkflowPhase(phase=names[3], activities=["User acceptance testing", "Collect audit evidence", "Plan monitoring and incident response"],
                      roles=["Product owner", "Operations", "Internal audit"], deliverables=["Release record", "Audit evidence pack"], gate="Change advisory board approval"),
    ]


def recommend(requirements: list[Requirement], form: ProjectForm, answered: int = 0, justification: str | None = None) -> SdlcRecommendation:
    table = factors(requirements, form, answered)
    score = {key: value[1] for key, value in table.items()}
    options = sorted(
        (SdlcOption(name=name, score=max(0, min(100, base + sum(w * (score[k] - 3) for k, w in weights.items()))), suitability=why)
         for name, (base, weights, why) in MODELS.items()),
        key=lambda option: option.score, reverse=True,
    )
    top = options[0]
    strongest = sorted(MODELS[top.name][1].items(), key=lambda item: -abs(item[1] * (score[item[0]] - 3)))[:3]
    default = f"{top.name} scores {top.score}/100, ahead of {options[1].name} ({options[1].score}). Biggest drivers: " + "; ".join(
        f"{table[k][0].lower()} is {table[k][2].lower()}" for k, _ in strongest) + "."
    return SdlcRecommendation(
        recommended_sdlc=top.name, options=options, justification=justification or default, workflow=workflow(top.name, form),
        factors=[SdlcFactor(name=n, score=s, value=v, rationale=r) for n, s, v, r in table.values()],
    )
