"""Workflow data model and draw.io-compatible file serialization."""

from __future__ import annotations

import json
import time
import uuid
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from markdown_notes import safe_filename


WORKFLOW_GENERATOR = "DayBlock Workflow"


def workflow_now_ms() -> int:
    return time.time_ns() // 1_000_000


@dataclass
class Workflow:
    """A lightweight directed diagram that can be linked to one Task."""

    id: str
    title: str
    task_id: str = ""
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    updated_at: int = field(default_factory=workflow_now_ms)
    deleted: bool = False

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "Workflow":
        nodes: list[dict[str, Any]] = []
        node_ids: set[str] = set()
        for item in raw.get("nodes", []):
            if not isinstance(item, Mapping):
                continue
            node_id = str(item.get("id") or uuid.uuid4())
            node_type = str(item.get("type") or "process")
            if node_type not in {"process", "decision", "terminator"}:
                node_type = "process"
            nodes.append(
                {
                    "id": node_id,
                    "label": str(item.get("label") or "단계"),
                    "type": node_type,
                    "x": max(20, int(item.get("x", 80))),
                    "y": max(20, int(item.get("y", 80))),
                }
            )
            node_ids.add(node_id)

        edges: list[dict[str, Any]] = []
        for item in raw.get("edges", []):
            if not isinstance(item, Mapping):
                continue
            source, target = str(item.get("source") or ""), str(item.get("target") or "")
            if source not in node_ids or target not in node_ids or source == target:
                continue
            edges.append(
                {
                    "id": str(item.get("id") or uuid.uuid4()),
                    "source": source,
                    "target": target,
                    "label": str(item.get("label") or ""),
                }
            )
        return cls(
            id=str(raw.get("id") or uuid.uuid4()),
            title=str(raw.get("title") or "새 Workflow"),
            task_id=str(raw.get("task_id") or ""),
            nodes=nodes,
            edges=edges,
            updated_at=int(raw.get("updated_at") or workflow_now_ms()),
            deleted=bool(raw.get("deleted", False)),
        )


def workflow_file_stem(workflow: Workflow | Mapping[str, Any]) -> str:
    title = workflow.title if isinstance(workflow, Workflow) else str(workflow.get("title") or "Workflow")
    workflow_id = workflow.id if isinstance(workflow, Workflow) else str(workflow.get("id") or "workflow")
    return f"{safe_filename(title)}--{safe_filename(workflow_id, max_length=64)}"


def render_workflow_json(workflow: Workflow) -> str:
    payload = {"generated_by": WORKFLOW_GENERATOR, "schema_version": 1, **asdict(workflow)}
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _node_geometry(node_type: str) -> tuple[int, int, str]:
    if node_type == "decision":
        return 130, 80, "rhombus;whiteSpace=wrap;html=1;strokeWidth=1;"
    if node_type == "terminator":
        return 120, 54, "ellipse;whiteSpace=wrap;html=1;strokeWidth=1;"
    return 150, 60, "rounded=0;whiteSpace=wrap;html=1;strokeWidth=1;"


def render_drawio(workflow: Workflow) -> str:
    """Return an uncompressed mxGraph document that diagrams.net can open."""
    mxfile = ET.Element("mxfile", {"host": "DayBlock", "agent": WORKFLOW_GENERATOR, "version": "1"})
    diagram = ET.SubElement(mxfile, "diagram", {"id": workflow.id, "name": workflow.title})
    model = ET.SubElement(
        diagram,
        "mxGraphModel",
        {"dx": "1200", "dy": "800", "grid": "1", "gridSize": "10", "page": "1", "pageWidth": "1169", "pageHeight": "827"},
    )
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", {"id": "0"})
    ET.SubElement(root, "mxCell", {"id": "1", "parent": "0"})

    for node in workflow.nodes:
        width, height, style = _node_geometry(str(node.get("type") or "process"))
        cell = ET.SubElement(
            root,
            "mxCell",
            {"id": str(node["id"]), "value": str(node.get("label") or "단계"), "style": style, "vertex": "1", "parent": "1"},
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            {"x": str(int(node.get("x", 80))), "y": str(int(node.get("y", 80))), "width": str(width), "height": str(height), "as": "geometry"},
        )
    for edge in workflow.edges:
        cell = ET.SubElement(
            root,
            "mxCell",
            {
                "id": str(edge["id"]),
                "value": str(edge.get("label") or ""),
                "style": "edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;strokeWidth=1;endArrow=block;",
                "edge": "1",
                "parent": "1",
                "source": str(edge["source"]),
                "target": str(edge["target"]),
            },
        )
        ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})
    ET.indent(mxfile, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(mxfile, encoding="unicode") + "\n"


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def write_workflow_files(workflow: Workflow, destination: Path) -> tuple[Path, Path]:
    destination.mkdir(parents=True, exist_ok=True)
    stem = workflow_file_stem(workflow)
    json_path = destination / f"{stem}.workflow.json"
    drawio_path = destination / f"{stem}.drawio"
    _atomic_write(json_path, render_workflow_json(workflow))
    _atomic_write(drawio_path, render_drawio(workflow))
    return json_path, drawio_path


def write_workflow_collection(workflows: Iterable[Workflow], destination: Path) -> list[Path]:
    active = [workflow for workflow in workflows if not workflow.deleted]
    expected: set[str] = set()
    written: list[Path] = []
    for workflow in active:
        json_path, drawio_path = write_workflow_files(workflow, destination)
        expected.update({json_path.name, drawio_path.name})
        written.extend((json_path, drawio_path))
    destination.mkdir(parents=True, exist_ok=True)
    for existing in destination.iterdir():
        if existing.is_file() and existing.name not in expected and (
            existing.name.endswith(".workflow.json") or existing.name.endswith(".drawio")
        ):
            existing.unlink()
    return written
