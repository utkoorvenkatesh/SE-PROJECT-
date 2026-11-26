r"""Draw FinCycle's architecture, use-case and sequence diagrams as plain SVG (stdlib only).

Run from Fincycle/:  .venv\Scripts\python docs\make_diagrams.py
Writes docs/usecase-light.svg and docs/usecase-dark.svg (README, GitHub picks by theme)
and app/static/diagrams/<name>.svg (About page; colours follow the app theme via CSS variables).
"""
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
THEMES = {
    "light": dict(fg="#1a1a19", mu="#63635f", bd="#c9c9c5", box="#fbfbfa", hi="#7fff00", ink="#0b140e", bg="#ffffff"),
    "dark": dict(fg="#ececea", mu="#a3a39c", bd="#4a4a4f", box="#1a1a1c", hi="#7fff00", ink="#0b140e", bg="#0d1117"),
    "app": dict(fg="var(--tx)", mu="var(--mu)", bd="var(--bd)", box="var(--sf)", hi="var(--hi)", ink="var(--hi-ink)", bg="none"),
}
FONT = "font-family:'Plus Jakarta Sans',system-ui,sans-serif"


class Svg:
    def __init__(self, name: str, w: int, h: int, t: dict):
        self.name, self.t = name, t
        self.parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" role="img" aria-label="FinCycle {name} diagram" style="max-width:100%;height:auto;{FONT}">',
                      f'<defs><marker id="arr-{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                      f'<path d="M0 0L10 5L0 10z" style="fill:{t["mu"]}"/></marker></defs>',
                      # solid background, so each file stays readable even when a viewer shows it on the other theme
                      f'<rect width="{w}" height="{h}" rx="14" style="fill:{t["bg"]}"/>']

    def text(self, x, y, s, size=12, color="fg", weight=400, anchor="middle"):
        self.parts.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" style="font-size:{size}px;font-weight:{weight};fill:{self.t[color]}">{escape(s)}</text>')

    def box(self, x, y, w, h, label, sub="", hi=False):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" style="fill:{self.t["box"]};stroke:{self.t["hi" if hi else "bd"]};stroke-width:{2 if hi else 1.2}"/>')
        self.text(x + w / 2, y + h / 2 - (3 if sub else -4), label, 13, weight=600)
        if sub:
            self.text(x + w / 2, y + h / 2 + 14, sub, 10.5, "mu")

    def arrow(self, x1, y1, x2, y2, label="", dashed=False, label_dy=-6):
        dash = "stroke-dasharray:5 4;" if dashed else ""
        self.parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" marker-end="url(#arr-{self.name})" style="stroke:{self.t["mu"]};stroke-width:1.3;{dash}"/>')
        if label:
            self.text((x1 + x2) / 2, (y1 + y2) / 2 + label_dy, label, 10.5, "mu")

    def actor(self, x, y, label):
        s = f'style="fill:none;stroke:{self.t["fg"]};stroke-width:1.5"'
        self.parts.append(f'<circle cx="{x}" cy="{y - 30}" r="9" {s}/><path d="M{x} {y - 21}v26M{x - 14} {y - 10}h28M{x} {y + 5}l-11 16M{x} {y + 5}l11 16" {s}/>')
        self.text(x, y + 38, label, 11.5, weight=500)

    def oval(self, cx, cy, label, rx=98):
        self.parts.append(f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="21" style="fill:{self.t["box"]};stroke:{self.t["bd"]};stroke-width:1.2"/>')
        self.text(cx, cy + 4, label, 11.5)

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(self.parts + ["</svg>"]), encoding="utf-8")


def architecture(t):
    d = Svg("architecture", 820, 320, t)
    d.box(20, 128, 140, 64, "Browser UI", "vanilla HTML/CSS/JS")
    d.box(200, 128, 140, 64, "FastAPI", "app/main.py")
    d.parts.append(f'<rect x="380" y="30" width="200" height="262" rx="16" style="fill:none;stroke:{t["bd"]};stroke-dasharray:6 5"/>')
    d.text(480, 52, "3 agents (background task)", 11, "mu")
    d.box(400, 66, 160, 54, "Analyst", "questions, retrieval, drafts")
    d.box(400, 146, 160, 54, "Auditor", "controls, risks, traceability")
    d.box(400, 226, 160, 54, "Planner", "ranks 9 SDLC models", hi=True)
    d.box(630, 30, 170, 64, "Groq LLM chain", "120b > 20b > evidence")
    d.box(630, 128, 170, 64, "ChromaDB", "16-source KB, local embeddings")
    d.box(630, 226, 170, 64, "data/ JSON", "projects and results")
    d.arrow(160, 160, 200, 160, "HTTP")
    d.arrow(340, 160, 380, 160, "start")
    d.arrow(480, 120, 480, 146)
    d.arrow(480, 200, 480, 226)
    d.arrow(560, 84, 630, 62, "prompts")
    d.arrow(560, 104, 630, 152, "retrieve", label_dy=14)
    d.arrow(560, 238, 630, 80)
    d.arrow(560, 262, 630, 258, "save")
    d.arrow(200, 186, 160, 186, "poll status", label_dy=14)
    return d


def use_case(t):
    d = Svg("usecase", 820, 380, t)
    d.parts.append(f'<rect x="190" y="16" width="440" height="348" rx="18" style="fill:none;stroke:{t["bd"]};stroke-width:1.4"/>')
    d.text(410, 40, "FinCycle", 13, weight=600)
    left = ["Fill brief or use template", "Answer follow-up questions", "Watch live agent status", "Export PDF or JSON", "Manage projects (reset, delete)"]
    for i, label in enumerate(left):
        d.oval(310, 82 + i * 62, label)
    d.oval(520, 112, "Review requirements", 92)
    d.oval(520, 190, "Approve SDLC", 92)
    d.oval(520, 290, "Generate questions and drafts", 100)
    d.actor(90, 170, "Analyst / user")
    for i in range(5):
        d.arrow(110, 170, 212, 82 + i * 62)
    d.actor(740, 130, "Compliance reviewer")
    d.arrow(720, 130, 612, 112)
    d.arrow(720, 140, 612, 190)
    d.actor(740, 300, "Groq LLM")
    d.arrow(720, 298, 620, 290)
    d.arrow(408, 144, 430, 276, "«include»", dashed=True, label_dy=0)
    return d


def sequence(t):
    names = ["User", "UI", "API", "Analyst", "Auditor", "Planner", "Groq"]
    xs = dict(zip(names, (60, 170, 290, 410, 530, 650, 760)))
    steps = [("User", "UI", "fill brief"), ("UI", "API", "POST /projects"), ("UI", "API", "POST /questions"),
             ("API", "Analyst", "ask"), ("Analyst", "Groq", "brief"), ("Groq", "Analyst", "up to 3 questions", True),
             ("API", "UI", "questions", True), ("User", "UI", "answer or skip"), ("UI", "API", "POST /answers (202)"),
             ("API", "Analyst", "run in background"), ("Analyst", "Groq", "evidence + brief"), ("Groq", "Analyst", "cited drafts", True),
             ("Analyst", "Auditor", "requirements"), ("Auditor", "Planner", "controls + risks"), ("Planner", "Groq", "justify ranking"),
             ("UI", "API", "poll /status"), ("UI", "User", "ranking + gated workflow", True)]
    h = 90 + len(steps) * 27 + 20
    d = Svg("sequence", 820, h, t)
    for n, x in xs.items():
        d.parts.append(f'<line x1="{x}" y1="52" x2="{x}" y2="{h - 10}" style="stroke:{t["bd"]};stroke-dasharray:4 4"/>')
        d.box(x - 46, 16, 92, 34, n, hi=n == "Planner")
    for i, (a, b, label, *ret) in enumerate(steps):
        y = 82 + i * 27
        d.arrow(xs[a], y, xs[b] + (-3 if xs[b] > xs[a] else 3), y, label, dashed=bool(ret), label_dy=-5)
    return d


# README draws architecture and sequence with Mermaid, so only the use case needs light and dark files.
for draw in (architecture, use_case, sequence):
    for theme, colours in THEMES.items():
        if theme != "app" and draw is not use_case:
            continue
        svg = draw(colours)
        svg.save(ROOT / "app" / "static" / "diagrams" / f"{svg.name}.svg" if theme == "app" else ROOT / "docs" / f"{svg.name}-{theme}.svg")
print("diagrams written")
