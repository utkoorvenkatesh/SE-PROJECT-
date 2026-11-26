from __future__ import annotations

import os
from pathlib import Path
from threading import Lock

from app.schemas import Project


class ProjectStore:
    """One JSON file per project under data/ (gitignored)."""

    def __init__(self) -> None:
        self.root = Path(os.getenv("APP_DATA_DIR", "data"))
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()

    def _path(self, project_id: str) -> Path:
        if not project_id.isalnum():  # ids are hex; blocks path tricks like ../
            raise KeyError(project_id)
        return self.root / f"{project_id}.json"

    def save(self, project: Project) -> None:
        with self._lock:
            self._path(project.id).write_text(project.model_dump_json(indent=1), encoding="utf-8")

    def get(self, project_id: str) -> Project:
        path = self._path(project_id)
        if not path.exists():
            raise KeyError(project_id)
        return Project.model_validate_json(path.read_text(encoding="utf-8"))

    def list(self) -> list[Project]:
        return sorted((Project.model_validate_json(p.read_text(encoding="utf-8")) for p in self.root.glob("*.json")),
                      key=lambda project: project.created_at, reverse=True)

    def delete(self, project_id: str) -> None:
        self._path(project_id).unlink(missing_ok=True)
