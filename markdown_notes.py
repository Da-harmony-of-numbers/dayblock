"""Markdown serialization and filesystem export for DayBlock tasks.

JSON remains the merge-friendly ontology index.  This module maintains a
human-readable Markdown projection: one file per active Task plus an index.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping


GENERATED_BY = "DayBlock"
INDEX_FILENAME = "_index.md"


def _value(record: Mapping[str, Any] | object, name: str, default: Any = None) -> Any:
    if isinstance(record, Mapping):
        return record.get(name, default)
    return getattr(record, name, default)


def safe_filename(value: str, fallback: str = "task", max_length: int = 72) -> str:
    """Return a readable filename component that is valid on major platforms."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", value).strip().strip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:max_length].rstrip(" .") or fallback)


def task_note_filename(task: Mapping[str, Any] | object) -> str:
    task_id = safe_filename(str(_value(task, "id", "task")), fallback="task", max_length=64)
    title = safe_filename(str(_value(task, "title", "제목 없음")))
    return f"{title}--{task_id}.md"


def render_task_markdown(task: Mapping[str, Any] | object, objective_title: str = "") -> str:
    """Serialize a Task as Markdown with JSON-valued YAML-compatible metadata."""
    fields = {
        "generated_by": GENERATED_BY,
        "schema_version": 1,
        "id": str(_value(task, "id", "")),
        "title": str(_value(task, "title", "제목 없음")),
        "status": str(_value(task, "status", "TODO")),
        "priority": str(_value(task, "priority", "P2")),
        "planned_date": _value(task, "planned_date"),
        "start": _value(task, "start"),
        "duration_minutes": int(_value(task, "duration", 60)),
        "color": str(_value(task, "color", "#4a4a4a")),
        "url": str(_value(task, "url", "")),
        "objective_id": str(_value(task, "objective_id", "")),
        "objective": objective_title,
        "depends_on": list(_value(task, "depends_on", []) or []),
        "workflow_id": str(_value(task, "workflow_id", "")),
        "updated_at": int(_value(task, "updated_at", 0)),
    }
    metadata = "\n".join(
        f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in fields.items()
    )
    title = str(_value(task, "title", "제목 없음"))
    notes = str(_value(task, "notes", "")).strip()
    body = f"# {title}\n"
    if notes:
        body += f"\n{notes}\n"
    return f"---\n{metadata}\n---\n\n{body}"


def parse_front_matter(markdown: str) -> dict[str, Any]:
    """Read DayBlock's JSON-valued front matter without a YAML dependency."""
    normalized = markdown.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return {}
    closing = normalized.find("\n---\n", 4)
    if closing < 0:
        return {}
    result: dict[str, Any] = {}
    for line in normalized[4:closing].splitlines():
        key, separator, raw_value = line.partition(":")
        if not separator:
            continue
        try:
            result[key.strip()] = json.loads(raw_value.strip())
        except json.JSONDecodeError:
            result[key.strip()] = raw_value.strip()
    return result


def render_index(tasks: Iterable[Mapping[str, Any] | object]) -> str:
    active = [task for task in tasks if not bool(_value(task, "deleted", False))]
    active.sort(
        key=lambda task: (
            str(_value(task, "planned_date", "") or "9999-12-31"),
            _value(task, "start") if _value(task, "start") is not None else 24 * 60,
            str(_value(task, "title", "")).casefold(),
        )
    )
    lines = ["# DayBlock Tasks", ""]
    for task in active:
        date_text = str(_value(task, "planned_date", "") or "미지정")
        start = _value(task, "start")
        time_text = f" {int(start) // 60:02d}:{int(start) % 60:02d}" if start is not None else ""
        lines.append(f"- [{_value(task, 'title', '제목 없음')}]({task_note_filename(task)}) — {date_text}{time_text}")
    if not active:
        lines.append("_저장된 과업이 없습니다._")
    return "\n".join(lines) + "\n"


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def write_markdown_collection(
    tasks: Iterable[Mapping[str, Any] | object],
    objectives: Iterable[Mapping[str, Any] | object],
    destination: Path,
    *,
    clean_generated: bool = True,
) -> list[Path]:
    """Write active Tasks and an index, optionally removing stale generated notes."""
    task_list = list(tasks)
    active = [task for task in task_list if not bool(_value(task, "deleted", False))]
    objective_titles = {
        str(_value(objective, "id", "")): str(_value(objective, "title", ""))
        for objective in objectives
        if not bool(_value(objective, "deleted", False))
    }
    destination.mkdir(parents=True, exist_ok=True)
    expected_names = {task_note_filename(task) for task in active}

    written: list[Path] = []
    for task in active:
        objective_id = str(_value(task, "objective_id", ""))
        path = destination / task_note_filename(task)
        _atomic_write(path, render_task_markdown(task, objective_titles.get(objective_id, "")))
        written.append(path)
    index_path = destination / INDEX_FILENAME
    _atomic_write(index_path, render_index(active))

    if clean_generated:
        for existing in destination.glob("*.md"):
            if existing.name == INDEX_FILENAME or existing.name in expected_names:
                continue
            try:
                metadata = parse_front_matter(existing.read_text(encoding="utf-8"))
            except OSError:
                continue
            if metadata.get("generated_by") == GENERATED_BY:
                existing.unlink()
    return [index_path, *written]
