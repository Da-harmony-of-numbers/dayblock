"""SSH/SFTP persistence, remote locking, and deterministic payload merging."""

from __future__ import annotations

import json
import posixpath
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from markdown_notes import render_index, render_task_markdown, task_note_filename
from workflow_model import Workflow, render_drawio, render_workflow_json, workflow_file_stem


@dataclass
class SyncConfig:
    enabled: bool = False
    host: str = ""
    port: int = 22
    username: str = ""
    remote_folder: str = ".dayblock-sync"
    key_path: str = ""
    interval_seconds: int = 30

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SyncConfig":
        return cls(
            enabled=bool(raw.get("enabled", False)),
            host=str(raw.get("host", "")).strip(),
            port=max(1, min(65535, int(raw.get("port", 22)))),
            username=str(raw.get("username", "")).strip(),
            remote_folder=str(raw.get("remote_folder", ".dayblock-sync")).strip() or ".dayblock-sync",
            key_path=str(raw.get("key_path", "")).strip(),
            interval_seconds=max(10, min(3600, int(raw.get("interval_seconds", 30)))),
        )


def load_sync_config(path: Path) -> SyncConfig:
    if not path.exists():
        return SyncConfig()
    try:
        return SyncConfig.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return SyncConfig()


def save_sync_config(path: Path, config: SyncConfig) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(asdict(config), ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def merge_payloads(local: dict[str, Any], remote: dict[str, Any]) -> dict[str, Any]:
    """Merge ontology objects and action events deterministically."""

    def merge_records(key: str) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        for source in (remote.get(key, []), local.get(key, [])):
            if not isinstance(source, list):
                continue
            for raw in source:
                if not isinstance(raw, dict) or not raw.get("id"):
                    continue
                record_id = str(raw["id"])
                candidate = dict(raw)
                current = merged.get(record_id)
                if current is None:
                    merged[record_id] = candidate
                    continue
                candidate_key = (int(candidate.get("updated_at", 0)), json.dumps(candidate, ensure_ascii=False, sort_keys=True))
                current_key = (int(current.get("updated_at", 0)), json.dumps(current, ensure_ascii=False, sort_keys=True))
                if candidate_key > current_key:
                    merged[record_id] = candidate
        return sorted(merged.values(), key=lambda item: str(item.get("id", "")))

    action_log = sorted(merge_records("action_log"), key=lambda item: int(item.get("updated_at", 0)))[-1000:]
    return {
        "version": 5,
        "device_id": str(local.get("device_id") or remote.get("device_id") or uuid.uuid4()),
        "tasks": merge_records("tasks"),
        "objectives": merge_records("objectives"),
        "workflows": merge_records("workflows"),
        "action_log": action_log,
    }


def _ensure_remote_dir(sftp, remote_folder: str) -> str:
    remote_folder = remote_folder.replace("\\", "/").rstrip("/") or ".dayblock-sync"
    if remote_folder == "~":
        remote_folder = sftp.normalize(".")
    elif remote_folder.startswith("~/"):
        remote_folder = posixpath.join(sftp.normalize("."), remote_folder[2:])

    absolute = remote_folder.startswith("/")
    current = "/" if absolute else ""
    for part in remote_folder.split("/"):
        if not part:
            continue
        current = posixpath.join(current, part) if current else part
        try:
            sftp.stat(current)
        except OSError:
            sftp.mkdir(current)
    return remote_folder


def _acquire_lock(sftp, lock_path: str) -> None:
    for _ in range(12):
        try:
            sftp.mkdir(lock_path)
            return
        except OSError:
            try:
                attrs = sftp.stat(lock_path)
                if time.time() - int(attrs.st_mtime) > 90:
                    sftp.rmdir(lock_path)
                    continue
            except OSError:
                continue
            time.sleep(0.5)
    raise TimeoutError("다른 기기가 동기화 중이라 원격 잠금을 얻지 못했습니다.")


def _replace_remote_file(sftp, final_path: str, content: str) -> None:
    """Atomically replace a UTF-8 text file where the SFTP server permits it."""
    directory = posixpath.dirname(final_path)
    temporary = posixpath.join(directory, f".dayblock-{uuid.uuid4().hex}.tmp")
    try:
        with sftp.open(temporary, "wb") as remote_file:
            remote_file.write(content.encode("utf-8"))
            remote_file.flush()
        try:
            sftp.posix_rename(temporary, final_path)
        except (AttributeError, OSError):
            try:
                sftp.remove(final_path)
            except OSError:
                pass
            sftp.rename(temporary, final_path)
        temporary = ""
    finally:
        if temporary:
            try:
                sftp.remove(temporary)
            except OSError:
                pass


def _write_remote_markdown_mirror(sftp, remote_dir: str, payload: dict[str, Any]) -> None:
    """Mirror merged active Tasks into the server's controlled ``tasks`` folder."""
    task_dir = _ensure_remote_dir(sftp, posixpath.join(remote_dir, "tasks"))
    tasks = [
        task for task in payload.get("tasks", [])
        if isinstance(task, dict) and not bool(task.get("deleted", False))
    ]
    objectives = {
        str(objective.get("id", "")): str(objective.get("title", ""))
        for objective in payload.get("objectives", [])
        if isinstance(objective, dict) and not bool(objective.get("deleted", False))
    }
    expected = {"_index.md", *(task_note_filename(task) for task in tasks)}
    try:
        existing_names = sftp.listdir(task_dir)
    except OSError:
        existing_names = []
    _replace_remote_file(sftp, posixpath.join(task_dir, "_index.md"), render_index(tasks))
    for task in tasks:
        objective_title = objectives.get(str(task.get("objective_id", "")), "")
        _replace_remote_file(
            sftp,
            posixpath.join(task_dir, task_note_filename(task)),
            render_task_markdown(task, objective_title),
        )
    for name in existing_names:
        if name.endswith(".md") and name not in expected:
            sftp.remove(posixpath.join(task_dir, name))


def _write_remote_workflow_mirror(sftp, remote_dir: str, payload: dict[str, Any]) -> None:
    """Write editable Workflow JSON and draw.io files beside the remote Task mirror."""
    workflow_dir = _ensure_remote_dir(sftp, posixpath.join(remote_dir, "workflows"))
    workflows = [
        Workflow.from_dict(item) for item in payload.get("workflows", [])
        if isinstance(item, dict) and not bool(item.get("deleted", False))
    ]
    expected: set[str] = set()
    try:
        existing_names = sftp.listdir(workflow_dir)
    except OSError:
        existing_names = []
    for workflow in workflows:
        stem = workflow_file_stem(workflow)
        json_name, drawio_name = f"{stem}.workflow.json", f"{stem}.drawio"
        expected.update({json_name, drawio_name})
        _replace_remote_file(sftp, posixpath.join(workflow_dir, json_name), render_workflow_json(workflow))
        _replace_remote_file(sftp, posixpath.join(workflow_dir, drawio_name), render_drawio(workflow))
    for name in existing_names:
        if name not in expected and (name.endswith(".workflow.json") or name.endswith(".drawio")):
            sftp.remove(posixpath.join(workflow_dir, name))


def sync_payload(
    local_payload: dict[str, Any],
    config: SyncConfig,
    password: str,
    known_hosts_path: Path,
) -> dict[str, Any]:
    try:
        import paramiko
    except ImportError as exc:
        raise RuntimeError("SSH 모듈이 포함되지 않았습니다. 앱을 다시 패키징해 주세요.") from exc

    if not config.host or not config.username:
        raise ValueError("SSH 호스트와 사용자 이름이 필요합니다.")

    client = paramiko.SSHClient()
    sftp = None
    lock_path = ""
    lock_acquired = False
    try:
        client.load_system_host_keys()
        if known_hosts_path.exists():
            client.load_host_keys(str(known_hosts_path))
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        key_path = str(Path(config.key_path).expanduser()) if config.key_path else None
        client.connect(
            hostname=config.host,
            port=config.port,
            username=config.username,
            password=password or None,
            key_filename=key_path,
            timeout=12,
            auth_timeout=12,
            banner_timeout=12,
            look_for_keys=True,
            allow_agent=True,
        )
        known_hosts_path.parent.mkdir(parents=True, exist_ok=True)
        client.save_host_keys(str(known_hosts_path))

        sftp = client.open_sftp()
        remote_dir = _ensure_remote_dir(sftp, config.remote_folder)
        final_path = posixpath.join(remote_dir, "dayblock.json")
        lock_path = posixpath.join(remote_dir, ".dayblock.lock")
        _acquire_lock(sftp, lock_path)
        lock_acquired = True

        try:
            with sftp.open(final_path, "r") as remote_file:
                raw = remote_file.read()
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8")
                remote_payload = json.loads(raw)
        except OSError:
            remote_payload = {"version": 5, "tasks": [], "objectives": [], "workflows": [], "action_log": []}

        merged = merge_payloads(local_payload, remote_payload)
        _replace_remote_file(sftp, final_path, json.dumps(merged, ensure_ascii=False, indent=2))
        _write_remote_markdown_mirror(sftp, remote_dir, merged)
        _write_remote_workflow_mirror(sftp, remote_dir, merged)
        return merged
    finally:
        if sftp is not None:
            if lock_acquired:
                try:
                    sftp.rmdir(lock_path)
                except OSError:
                    pass
            try:
                sftp.close()
            except Exception:
                pass
        try:
            client.close()
        except Exception:
            pass
