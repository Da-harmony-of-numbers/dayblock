"""DayBlock desktop UI, persistence, and user-action orchestration.

Pure ontology rules live in ``ontology.py``; the interactive graph is isolated in
``graph_view.py``; SSH transport and merge behavior live in ``sync_backend.py``.
This module owns Tk widgets and translates UI events into Task/Objective changes.
"""

from __future__ import annotations

import json
import os
import queue
import re
import sys
import threading
import time
import uuid
import webbrowser
from dataclasses import dataclass, asdict, field
from datetime import date, datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from graph_view import OntologyGraph
from markdown_notes import task_note_filename, write_markdown_collection
from ui_helpers import HoverHelp
from ontology import (
    PRIORITIES,
    TASK_STATES,
    TASK_STATE_LABELS,
    blocking_task_ids,
    calculate_daily_metrics,
    conflict_task_ids,
    dependency_cycle,
    effective_state,
)
from sync_backend import SyncConfig, load_sync_config, merge_payloads, save_sync_config, sync_payload
from workflow_editor import WorkflowEditor, WorkflowManager
from workflow_model import Workflow, workflow_now_ms, write_workflow_collection


APP_NAME = "DayBlock"
HOUR_HEIGHT = 72
DAY_MINUTES = 24 * 60
SNAP_MINUTES = 5
TIMELINE_LANE_WIDTH = 230
RESIZE_HANDLE_HIT_HEIGHT = 16

BG = "#101010"
PANEL = "#181818"
INK = "#f1f1f1"
MUTED = "#9a9a9a"
LINE = "#363636"
SOFT = "#262626"
BLOCK = "#4a4a4a"
BLOCK_DONE = "#303030"
WHITE = "#ffffff"
UI_FONT = "Apple SD Gothic Neo" if sys.platform == "darwin" else "Malgun Gothic"
TASK_PALETTE = (
    ("회색", "#4a4a4a"),
    ("파랑", "#3f5f7a"),
    ("청록", "#3f6b67"),
    ("초록", "#526b4b"),
    ("노랑", "#7a6840"),
    ("주황", "#78513b"),
    ("빨강", "#704548"),
    ("보라", "#5e4f72"),
)
TASK_COLORS = {color for _name, color in TASK_PALETTE}
DEFAULT_TASK_COLOR = TASK_PALETTE[0][1]


def enable_high_dpi() -> str:
    """Opt into native per-monitor rendering before Tk creates a window."""
    if sys.platform != "win32":
        return "native"
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_bool
        per_monitor_v2 = ctypes.c_void_p(-4 & ((1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1))
        if user32.SetProcessDpiAwarenessContext(per_monitor_v2):
            return "per-monitor-v2"
    except (AttributeError, OSError, ValueError):
        pass
    try:
        import ctypes

        if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:
            return "per-monitor"
    except (AttributeError, OSError):
        pass
    try:
        import ctypes

        if ctypes.windll.user32.SetProcessDPIAware():
            return "system"
    except (AttributeError, OSError):
        pass
    return "unavailable"


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def snap_minutes(minutes: float) -> int:
    return clamp(round(minutes / SNAP_MINUTES) * SNAP_MINUTES, 0, DAY_MINUTES)


def resize_duration(start: int, pointer_minutes: float) -> int:
    """Convert a bottom-handle position into a valid five-minute Task duration."""
    end = snap_minutes(pointer_minutes)
    return clamp(end - start, SNAP_MINUTES, DAY_MINUTES - start)


def format_time(minutes: int) -> str:
    minutes = clamp(minutes, 0, DAY_MINUTES)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def format_duration(minutes: int) -> str:
    hours, remainder = divmod(minutes, 60)
    if hours and remainder:
        return f"{hours}시간 {remainder}분"
    if hours:
        return f"{hours}시간"
    return f"{remainder}분"


def format_duration_input(minutes: int) -> str:
    hours, remainder = divmod(minutes, 60)
    return f"{hours:02d}:{remainder:02d}"


def parse_duration_input(value: str) -> int:
    text = value.strip().lower().replace(" ", "")
    if re.fullmatch(r"\d{1,2}:\d{1,2}", text):
        hours_text, minutes_text = text.split(":", 1)
        hours, minutes = int(hours_text), int(minutes_text)
        if minutes >= 60:
            raise ValueError("분은 0–59 사이여야 합니다.")
        duration = hours * 60 + minutes
    elif re.fullmatch(r"\d+", text):
        duration = int(text)
    else:
        match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?", text)
        if not match or not any(match.groups()):
            raise ValueError("HH:MM 또는 총 분으로 입력해 주세요.")
        duration = int(match.group(1) or 0) * 60 + int(match.group(2) or 0)
    if duration < 5 or duration > DAY_MINUTES:
        raise ValueError("수행 시간은 5분 이상 24시간 이하로 입력해 주세요.")
    return duration


def contrast_text_color(fill: str) -> str:
    value = fill.lstrip("#")
    if len(value) != 6:
        return WHITE
    red, green, blue = (int(value[index : index + 2], 16) for index in (0, 2, 4))
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return "#111111" if luminance >= 145 else "#f7f7f7"


def app_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    folder = base / APP_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def data_path() -> Path:
    return app_dir() / "tasks.json"


def sync_config_path() -> Path:
    return app_dir() / "sync.json"


def notes_dir() -> Path:
    """Folder containing the automatically maintained Markdown Task mirror."""
    return app_dir() / "tasks"


def workflows_dir() -> Path:
    """Folder containing editable JSON and draw.io Workflow files."""
    return app_dir() / "workflows"


def resource_path(relative_path: str) -> Path:
    """Resolve assets in source runs and inside a PyInstaller bundle."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return bundle_root / relative_path


@dataclass
class Task:
    """Persisted Task object shared by the UI, graph, and SSH payload."""
    id: str
    title: str
    done: bool = False
    url: str = ""
    duration: int = 60
    start: int | None = None
    updated_at: int = field(default_factory=now_ms)
    deleted: bool = False
    status: str = "TODO"
    priority: str = "P2"
    notes: str = ""
    planned_date: str | None = None
    objective_id: str = ""
    depends_on: list[str] = field(default_factory=list)
    color: str = DEFAULT_TASK_COLOR
    workflow_id: str = ""

    @classmethod
    def from_dict(cls, raw: dict) -> "Task":
        duration = clamp(int(raw.get("duration", 60)), 5, DAY_MINUTES)
        start = raw.get("start")
        if start is not None:
            start = snap_minutes(int(start))
            start = min(start, DAY_MINUTES - duration)
        status = str(raw.get("status") or ("DONE" if raw.get("done", False) else "TODO")).upper()
        if status not in TASK_STATES:
            status = "TODO"
        priority = str(raw.get("priority") or "P2").upper()
        if priority not in PRIORITIES:
            priority = "P2"
        color = str(raw.get("color") or DEFAULT_TASK_COLOR).lower()
        if color not in TASK_COLORS:
            color = DEFAULT_TASK_COLOR
        return cls(
            id=str(raw.get("id") or uuid.uuid4()),
            title=str(raw.get("title") or "제목 없음"),
            done=status == "DONE",
            url=str(raw.get("url") or ""),
            duration=clamp(duration, 5, DAY_MINUTES),
            start=start,
            updated_at=int(raw.get("updated_at") or now_ms()),
            deleted=bool(raw.get("deleted", False)),
            status=status,
            priority=priority,
            notes=str(raw.get("notes") or ""),
            planned_date=str(raw["planned_date"]) if raw.get("planned_date") else None,
            objective_id=str(raw.get("objective_id") or ""),
            depends_on=list(dict.fromkeys(str(item) for item in raw.get("depends_on", []) if item)),
            color=color,
            workflow_id=str(raw.get("workflow_id") or ""),
        )


def assign_timeline_lanes(tasks: list[Task]) -> tuple[dict[str, int], int]:
    """Assign overlapping intervals to separate horizontal lanes."""
    scheduled = sorted(
        (task for task in tasks if task.start is not None),
        key=lambda task: (task.start, task.start + task.duration, task.id),
    )
    lane_ends: list[int] = []
    assignments: dict[str, int] = {}
    for task in scheduled:
        assert task.start is not None
        lane = next((index for index, end in enumerate(lane_ends) if end <= task.start), len(lane_ends))
        if lane == len(lane_ends):
            lane_ends.append(task.start + task.duration)
        else:
            lane_ends[lane] = task.start + task.duration
        assignments[task.id] = lane
    return assignments, max(1, len(lane_ends))


@dataclass
class Objective:
    """A lightweight goal object linked from Tasks via ``objective_id``."""
    id: str
    title: str
    updated_at: int = field(default_factory=now_ms)
    deleted: bool = False

    @classmethod
    def from_dict(cls, raw: dict) -> "Objective":
        return cls(
            id=str(raw.get("id") or uuid.uuid4()),
            title=str(raw.get("title") or "목표 없음"),
            updated_at=int(raw.get("updated_at") or now_ms()),
            deleted=bool(raw.get("deleted", False)),
        )


class TaskDialog(tk.Toplevel):
    """Modal editor for all user-editable Task properties and ontology links."""
    def __init__(self, parent: tk.Misc, task: Task, tasks: list[Task], objectives: list[Objective]):
        super().__init__(parent)
        self.task = task
        self.result: dict | None = None
        self.dependency_options = sorted(
            (candidate for candidate in tasks if not candidate.deleted and candidate.id != task.id),
            key=lambda candidate: candidate.title.lower(),
        )
        self.title("Task Object 편집")
        self.configure(bg=PANEL)
        self.geometry("570x740")
        self.minsize(540, 680)
        self.transient(parent)
        self.grab_set()

        body = tk.Frame(self, bg=PANEL, padx=24, pady=20)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(10, weight=1)

        tk.Label(body, text="TASK OBJECT", bg=PANEL, fg=MUTED, font=(UI_FONT, 8, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        self.title_entry = tk.Entry(body, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, font=(UI_FONT, 11))
        self.title_entry.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(5, 13), ipady=7)
        self.title_entry.insert(0, task.title)

        self.state = ttk.Combobox(body, state="readonly", values=tuple(TASK_STATE_LABELS[state] for state in TASK_STATES))
        self.state.set(TASK_STATE_LABELS[task.status])
        self._labeled_widget(body, 2, 0, "상태", self.state)
        self.priority = ttk.Combobox(body, state="readonly", values=PRIORITIES)
        self.priority.set(task.priority)
        self._labeled_widget(body, 2, 1, "우선순위", self.priority)

        self.duration_hours = tk.StringVar(value=str(task.duration // 60))
        self.duration_minutes = tk.StringVar(value=str(task.duration % 60))
        duration_control = tk.Frame(body, bg=PANEL)
        self.duration_hours_entry = tk.Entry(duration_control, textvariable=self.duration_hours, width=4, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, justify="center", font=(UI_FONT, 9))
        self.duration_hours_entry.pack(side="left", ipady=5)
        tk.Label(duration_control, text="시간", bg=PANEL, fg=MUTED, font=(UI_FONT, 8)).pack(side="left", padx=(4, 9))
        self.duration_minutes_entry = tk.Entry(duration_control, textvariable=self.duration_minutes, width=4, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, justify="center", font=(UI_FONT, 9))
        self.duration_minutes_entry.pack(side="left", ipady=5)
        tk.Label(duration_control, text="분", bg=PANEL, fg=MUTED, font=(UI_FONT, 8)).pack(side="left", padx=(4, 0))
        self._labeled_widget(body, 4, 0, "수행 시간 (직접 입력)", duration_control)

        objective_titles = sorted(objective.title for objective in objectives if not objective.deleted)
        objective_by_id = {objective.id: objective.title for objective in objectives if not objective.deleted}
        self.objective = ttk.Combobox(body, values=objective_titles)
        self.objective.set(objective_by_id.get(task.objective_id, ""))
        self._labeled_widget(body, 4, 1, "Objective (입력하여 생성)", self.objective)

        tk.Label(body, text="과업 색상 팔레트", bg=PANEL, fg=MUTED, font=(UI_FONT, 8)).grid(row=6, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self.task_color = tk.StringVar(value=task.color if task.color in TASK_COLORS else DEFAULT_TASK_COLOR)
        palette = tk.Frame(body, bg=PANEL)
        palette.grid(row=7, column=0, columnspan=2, sticky="w", pady=(0, 11))
        for name, color in TASK_PALETTE:
            tk.Radiobutton(
                palette,
                text=name,
                variable=self.task_color,
                value=color,
                indicatoron=False,
                relief="flat",
                offrelief="flat",
                selectcolor=color,
                bg=color,
                fg=contrast_text_color(color),
                activebackground=color,
                activeforeground=contrast_text_color(color),
                font=(UI_FONT, 7),
                padx=5,
                pady=5,
            ).pack(side="left", padx=(0, 4))

        tk.Label(body, text="링크", bg=PANEL, fg=MUTED, font=(UI_FONT, 8)).grid(row=8, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self.url_entry = tk.Entry(body, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, font=(UI_FONT, 9))
        self.url_entry.grid(row=9, column=0, columnspan=2, sticky="ew", ipady=6)
        self.url_entry.insert(0, task.url)

        lower = tk.Frame(body, bg=PANEL)
        lower.grid(row=10, column=0, columnspan=2, sticky="nsew", pady=(13, 0))
        lower.grid_columnconfigure(0, weight=1)
        lower.grid_columnconfigure(1, weight=1)
        lower.grid_rowconfigure(1, weight=1)
        tk.Label(lower, text="메모", bg=PANEL, fg=MUTED, font=(UI_FONT, 8)).grid(row=0, column=0, sticky="w")
        tk.Label(lower, text="depends_on · 선행 과업", bg=PANEL, fg=MUTED, font=(UI_FONT, 8)).grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.notes = tk.Text(lower, width=1, height=9, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, wrap="word", font=(UI_FONT, 9), padx=8, pady=7)
        self.notes.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        self.notes.insert("1.0", task.notes)
        self.dependencies = tk.Listbox(lower, width=1, selectmode="multiple", exportselection=False, relief="flat", bg=SOFT, fg=INK, selectbackground=BLOCK, selectforeground=WHITE, font=(UI_FONT, 9))
        self.dependencies.grid(row=1, column=1, sticky="nsew", padx=(10, 0), pady=(4, 0))
        for index, candidate in enumerate(self.dependency_options):
            self.dependencies.insert("end", candidate.title)
            if candidate.id in task.depends_on:
                self.dependencies.selection_set(index)

        buttons = tk.Frame(body, bg=PANEL)
        buttons.grid(row=12, column=0, columnspan=2, sticky="ew", pady=(18, 0))
        tk.Button(buttons, text="다음 날로 연기", command=lambda: self.save(defer=True), relief="flat", bg=SOFT, fg=INK, padx=13, pady=7).pack(side="left")
        tk.Button(buttons, text="저장", command=self.save, relief="flat", bg=BLOCK, fg=WHITE, activebackground=INK, activeforeground=WHITE, padx=18, pady=7).pack(side="right")
        tk.Button(buttons, text="취소", command=self.destroy, relief="flat", bg=SOFT, fg=INK, padx=16, pady=7).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self.destroy())
        self.title_entry.focus_set()
        self.after(10, self.center)

    @staticmethod
    def _labeled_widget(parent, row: int, column: int, label: str, widget):
        padding = (0, 7) if column == 0 else (7, 0)
        tk.Label(parent, text=label, bg=PANEL, fg=MUTED, font=(UI_FONT, 8)).grid(row=row, column=column, sticky="w", padx=padding, pady=(0, 4))
        widget.grid(row=row + 1, column=column, sticky="ew", padx=padding, pady=(0, 10))

    def center(self):
        self.update_idletasks()
        parent = self.master.winfo_toplevel()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def save(self, defer: bool = False):
        title = self.title_entry.get().strip()
        if not title:
            self.bell()
            return
        try:
            hours = int(self.duration_hours.get())
            minutes = int(self.duration_minutes.get())
        except ValueError:
            messagebox.showerror("입력 확인", "수행 시간은 숫자로 입력해 주세요.", parent=self)
            return
        duration = hours * 60 + minutes
        if hours < 0 or hours > 24 or minutes < 0 or minutes > 59 or duration < 5 or duration > DAY_MINUTES:
            messagebox.showerror("입력 확인", "수행 시간은 5분 이상 24시간 이하로 입력해 주세요.", parent=self)
            return
        state_by_label = {label: state for state, label in TASK_STATE_LABELS.items()}
        selected_dependencies = [self.dependency_options[index].id for index in self.dependencies.curselection()]
        self.result = {
            "title": title,
            "url": self.url_entry.get().strip(),
            "duration": duration,
            "status": state_by_label[self.state.get()],
            "priority": self.priority.get(),
            "color": self.task_color.get(),
            "objective_title": self.objective.get().strip(),
            "notes": self.notes.get("1.0", "end-1c").strip(),
            "depends_on": selected_dependencies,
            "defer": defer,
        }
        self.destroy()


class TaskNoteWindow(tk.Toplevel):
    """A non-modal Markdown editor for one Task's human-readable notes."""

    def __init__(self, parent, task: Task, note_path: Path, on_save):
        super().__init__(parent)
        self.task_id = task.id
        self.original_title = task.title
        self.on_save = on_save
        self.title(f"노트 · {task.title}")
        self.geometry("760x640")
        self.minsize(540, 420)
        self.configure(bg=BG)
        self.transient(parent)

        shell = tk.Frame(self, bg=BG, padx=22, pady=20)
        shell.pack(fill="both", expand=True)

        heading = tk.Frame(shell, bg=BG)
        heading.pack(fill="x", pady=(0, 12))
        tk.Label(heading, text="Markdown 노트", bg=BG, fg=INK, font=(UI_FONT, 16, "bold")).pack(side="left")
        self.save_status = tk.Label(heading, text="", bg=BG, fg=MUTED, font=(UI_FONT, 8))
        self.save_status.pack(side="right", pady=(7, 0))

        schedule = format_time(task.start) if task.start is not None else "시간 미지정"
        metadata = f"{task.status}  ·  {task.priority}  ·  {task.planned_date or '날짜 미지정'}  ·  {schedule}  ·  {format_duration(task.duration)}"
        tk.Label(shell, text=metadata, bg=BG, fg=MUTED, anchor="w", font=(UI_FONT, 9)).pack(fill="x")
        self.path_label = tk.Label(shell, text=str(note_path), bg=BG, fg="#707070", anchor="w", font=("Consolas", 8))
        self.path_label.pack(fill="x", pady=(3, 12))

        editor_frame = tk.Frame(shell, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        editor_frame.pack(fill="both", expand=True)
        editor_frame.grid_columnconfigure(0, weight=1)
        editor_frame.grid_rowconfigure(0, weight=1)
        self.editor = tk.Text(
            editor_frame,
            wrap="word",
            undo=True,
            relief="flat",
            bg=PANEL,
            fg=INK,
            insertbackground=INK,
            selectbackground="#505050",
            selectforeground=WHITE,
            padx=18,
            pady=16,
            font=(UI_FONT, 11),
        )
        self.editor.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(editor_frame, orient="vertical", command=self.editor.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.editor.configure(yscrollcommand=scrollbar.set)
        content = f"# {task.title}\n"
        if task.notes.strip():
            content += f"\n{task.notes.strip()}\n"
        self.editor.insert("1.0", content)
        self.editor.edit_modified(False)
        self.editor.bind("<<Modified>>", self._mark_modified)
        self.editor.bind("<Control-s>", self._save_shortcut)
        self.editor.bind("<Command-s>", self._save_shortcut)

        buttons = tk.Frame(shell, bg=BG)
        buttons.pack(fill="x", pady=(14, 0))
        tk.Button(buttons, text="닫기", command=self.destroy, relief="flat", bg=SOFT, fg=INK, padx=14, pady=7).pack(side="right")
        tk.Button(buttons, text="저장", command=self.save, relief="flat", bg=BLOCK, fg=WHITE, activebackground=INK, activeforeground=WHITE, padx=18, pady=7).pack(side="right", padx=(0, 8))
        self.after(80, self.editor.focus_set)

    def _mark_modified(self, _event=None):
        if self.editor.edit_modified():
            self.save_status.configure(text="수정됨")
            self.editor.edit_modified(False)

    def _save_shortcut(self, _event=None) -> str:
        self.save()
        return "break"

    def save(self) -> None:
        content = self.editor.get("1.0", "end-1c").replace("\r\n", "\n")
        lines = content.splitlines()
        title = self.original_title
        if lines and lines[0].startswith("# ") and lines[0][2:].strip():
            title = lines[0][2:].strip()
            lines = lines[1:]
            if lines and not lines[0].strip():
                lines = lines[1:]
        notes = "\n".join(lines).strip()
        if self.on_save(self.task_id, title, notes):
            self.original_title = title
            self.title(f"노트 · {title}")
            path = notes_dir() / task_note_filename({"id": self.task_id, "title": title})
            self.path_label.configure(text=str(path))
            self.save_status.configure(text="저장됨")


class SyncDialog(tk.Toplevel):
    """Collect SSH/SFTP settings without persisting the user's password."""
    def __init__(self, parent: tk.Misc, config: SyncConfig, current_password: str):
        super().__init__(parent)
        self.result: tuple[SyncConfig, str] | None = None
        self.title("SSH 동기화")
        self.configure(bg=PANEL)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.enabled = tk.BooleanVar(value=config.enabled)
        self.host = tk.StringVar(value=config.host)
        self.port = tk.StringVar(value=str(config.port))
        self.username = tk.StringVar(value=config.username)
        self.remote_folder = tk.StringVar(value=config.remote_folder)
        self.key_path = tk.StringVar(value=config.key_path)
        self.password = tk.StringVar(value=current_password)
        self.interval = tk.StringVar(value=str(config.interval_seconds))

        body = tk.Frame(self, bg=PANEL, padx=24, pady=22)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(1, weight=1)

        tk.Checkbutton(
            body,
            text="SSH 서버 동기화 사용",
            variable=self.enabled,
            bg=PANEL,
            fg=INK,
            activebackground=PANEL,
            selectcolor=SOFT,
            font=(UI_FONT, 10, "bold"),
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 18))

        self._entry_row(body, 1, "호스트", self.host, width=30)
        self._entry_row(body, 2, "포트", self.port, width=10)
        self._entry_row(body, 3, "사용자", self.username, width=30)
        self._entry_row(body, 4, "서버 폴더", self.remote_folder, width=38)

        tk.Label(body, text="SSH 키", bg=PANEL, fg=MUTED, font=(UI_FONT, 9)).grid(row=5, column=0, sticky="w", pady=6)
        key_entry = tk.Entry(body, textvariable=self.key_path, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, font=(UI_FONT, 9), width=38)
        key_entry.grid(row=5, column=1, sticky="ew", padx=(14, 8), ipady=6)
        tk.Button(body, text="찾기", command=self._browse_key, relief="flat", bg=SOFT, fg=INK, padx=10, pady=5).grid(row=5, column=2)

        self._entry_row(body, 6, "암호", self.password, width=30, show="●")
        self._entry_row(body, 7, "동기화 간격(초)", self.interval, width=10)

        note = "암호는 디스크에 저장하지 않습니다. 자동 동기화에는 SSH 키 사용을 권장합니다.\n처음 접속한 서버 키는 DayBlock 전용 known_hosts에 기록됩니다."
        tk.Label(body, text=note, justify="left", bg=PANEL, fg=MUTED, font=(UI_FONT, 8)).grid(row=8, column=0, columnspan=3, sticky="w", pady=(14, 18))

        buttons = tk.Frame(body, bg=PANEL)
        buttons.grid(row=9, column=0, columnspan=3, sticky="e")
        tk.Button(buttons, text="취소", command=self.destroy, relief="flat", bg=SOFT, fg=INK, padx=16, pady=7).pack(side="left", padx=(0, 8))
        tk.Button(buttons, text="저장 후 동기화", command=self._save, relief="flat", bg=BLOCK, fg=WHITE, activebackground=INK, activeforeground=WHITE, padx=18, pady=7).pack(side="left")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(10, self._center)

    @staticmethod
    def _entry_row(parent, row: int, label: str, variable: tk.StringVar, width: int, show: str = ""):
        tk.Label(parent, text=label, bg=PANEL, fg=MUTED, font=(UI_FONT, 9)).grid(row=row, column=0, sticky="w", pady=6)
        entry = tk.Entry(parent, textvariable=variable, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, font=(UI_FONT, 9), width=width, show=show)
        entry.grid(row=row, column=1, columnspan=2, sticky="ew", padx=(14, 0), ipady=6)

    def _browse_key(self):
        selected = filedialog.askopenfilename(title="SSH 개인 키 선택", parent=self)
        if selected:
            self.key_path.set(selected)

    def _center(self):
        self.update_idletasks()
        parent = self.master.winfo_toplevel()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _save(self):
        try:
            config = SyncConfig(
                enabled=self.enabled.get(),
                host=self.host.get().strip(),
                port=max(1, min(65535, int(self.port.get()))),
                username=self.username.get().strip(),
                remote_folder=self.remote_folder.get().strip() or ".dayblock-sync",
                key_path=self.key_path.get().strip(),
                interval_seconds=max(10, min(3600, int(self.interval.get()))),
            )
        except ValueError:
            messagebox.showerror("입력 확인", "포트와 동기화 간격은 숫자로 입력해 주세요.", parent=self)
            return
        if config.enabled and (not config.host or not config.username):
            messagebox.showerror("입력 확인", "동기화를 사용하려면 호스트와 사용자가 필요합니다.", parent=self)
            return
        self.result = (config, self.password.get())
        self.destroy()


class DayBlockApp(tk.Tk):
    """Main controller: owns application state, Tk views, persistence, and sync."""
    def __init__(self):
        self.dpi_mode = enable_high_dpi()
        super().__init__()
        self.title(APP_NAME)
        self._window_icon: tk.PhotoImage | None = None
        try:
            self._window_icon = tk.PhotoImage(file=resource_path("assets/dayblock-icon-256.png"))
            self.iconphoto(True, self._window_icon)
        except (OSError, tk.TclError):
            pass
        self.geometry("1520x820")
        self.minsize(1180, 640)
        self.configure(bg=BG)

        self.tasks: list[Task] = []
        self.objectives: list[Objective] = []
        self.workflows: list[Workflow] = []
        self.action_log: list[dict] = []
        self.selected_date = date.today().isoformat()
        self.device_id = str(uuid.uuid4())
        self.drag_task_id: str | None = None
        self.drag_origin = ""
        self.drag_ghost: tk.Toplevel | None = None
        self.drag_ghost_label: tk.Label | None = None
        self.drag_offset_y = 0
        self.resize_task_id: str | None = None
        self.selected_task_id: str | None = None
        self.sync_config = load_sync_config(sync_config_path())
        self.sync_password = ""
        self.sync_queue: queue.Queue = queue.Queue()
        self.sync_in_progress = False
        self.sync_debounce_id: str | None = None
        self.sync_timer_id: str | None = None
        self.sync_followup_requested = False
        self.workflow_manager_window: WorkflowManager | None = None
        self.workflow_editor_windows: dict[str, WorkflowEditor] = {}

        self._load()
        self._write_markdown_notes()
        self._write_workflow_files()
        self._configure_styles()
        self._build_ui()
        self._render_all()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(250, self._poll_sync_queue)
        if self.sync_config.enabled:
            self.after(1200, self.sync_now)

    def _configure_styles(self):
        """Apply the shared monochrome theme to platform-native ttk widgets."""
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Vertical.TScrollbar",
            background=SOFT,
            troughcolor=PANEL,
            bordercolor=PANEL,
            arrowcolor=MUTED,
            lightcolor=SOFT,
            darkcolor=SOFT,
        )
        style.configure(
            "Horizontal.TScrollbar",
            background=SOFT,
            troughcolor=PANEL,
            bordercolor=PANEL,
            arrowcolor=MUTED,
            lightcolor=SOFT,
            darkcolor=SOFT,
        )
        style.configure(
            "TCombobox",
            fieldbackground=SOFT,
            background=SOFT,
            foreground=INK,
            bordercolor=LINE,
            arrowcolor=MUTED,
            selectbackground="#505050",
            selectforeground=WHITE,
            padding=6,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", SOFT)],
            foreground=[("readonly", INK)],
            selectbackground=[("readonly", SOFT)],
            selectforeground=[("readonly", INK)],
        )
        self.option_add("*TCombobox*Listbox.background", SOFT)
        self.option_add("*TCombobox*Listbox.foreground", INK)
        self.option_add("*TCombobox*Listbox.selectBackground", "#505050")
        self.option_add("*TCombobox*Listbox.selectForeground", WHITE)

    def _build_ui(self):
        """Build the three panes: task list, timeline, and ontology graph."""
        shell = tk.Frame(self, bg=BG, padx=22, pady=20)
        shell.pack(fill="both", expand=True)

        top_bar = tk.Frame(shell, bg=BG)
        top_bar.pack(fill="x", pady=(0, 10))
        tk.Button(top_bar, text="SSH", command=self.open_sync_settings, relief="flat", bg=SOFT, fg=INK, padx=12, pady=5).pack(side="right")
        tk.Button(top_bar, text="MD 내보내기", command=self.export_markdown, relief="flat", bg=SOFT, fg=INK, padx=12, pady=5).pack(side="right", padx=(0, 8))
        tk.Button(top_bar, text="Workflow", command=self.open_workflow_manager, relief="flat", bg=SOFT, fg=INK, padx=12, pady=5).pack(side="right", padx=(0, 8))
        self.sync_status = tk.Label(top_bar, text="", bg=BG, fg=MUTED, font=(UI_FONT, 8))
        self.sync_status.pack(side="right", padx=(0, 10))

        self.section_panes = tk.PanedWindow(
            shell,
            orient="horizontal",
            bg=LINE,
            bd=0,
            sashwidth=4,
            sashpad=0,
            sashrelief="flat",
            sashcursor="sb_h_double_arrow",
            opaqueresize=True,
        )
        self.section_panes.pack(fill="both", expand=True)

        task_section = tk.Frame(self.section_panes, bg=BG)
        timeline_section = tk.Frame(self.section_panes, bg=BG)
        graph_section = tk.Frame(self.section_panes, bg=BG)
        self.section_panes.add(task_section, minsize=300, width=360)
        self.section_panes.add(timeline_section, minsize=400, width=720)
        self.section_panes.add(graph_section, minsize=280, width=380)

        header_left = tk.Frame(task_section, bg=BG)
        header_left.pack(fill="x", pady=(0, 14))
        tk.Label(header_left, text="과업", bg=BG, fg=INK, font=(UI_FONT, 17, "bold")).pack(side="left")
        self.count_label = tk.Label(header_left, text="", bg=BG, fg=MUTED, font=(UI_FONT, 9))
        self.count_label.pack(side="left", padx=(10, 0), pady=(7, 0))
        self.task_help_button = tk.Button(header_left, text="?", relief="flat", bd=0, bg=SOFT, fg=MUTED, activebackground=LINE, activeforeground=INK, width=2, font=(UI_FONT, 9, "bold"))
        self.task_help_button.pack(side="right")
        self.task_help = HoverHelp(
            self.task_help_button,
            "드래그: 시간표에 5분 단위로 배치\n"
            "시간 블록 하단 Drag: 수행 시간 조절\n"
            "더블클릭: 과업 편집 · 우클릭: 메뉴\n"
            "노트로 보기: Markdown 읽기/수정\n"
            "Workflow: 과업 연결형 Diagram\n"
            "Shift+우클릭: 시간표에서 제거",
        )

        header_right = tk.Frame(timeline_section, bg=BG)
        header_right.pack(fill="x", pady=(0, 14))
        tk.Button(header_right, text="‹", command=lambda: self.shift_date(-1), relief="flat", bg=SOFT, fg=INK, padx=9, pady=4, font=("Arial", 13)).pack(side="left")
        self.date_label = tk.Label(header_right, text="", bg=BG, fg=INK, font=(UI_FONT, 14, "bold"))
        self.date_label.pack(side="left", padx=10)
        tk.Button(header_right, text="›", command=lambda: self.shift_date(1), relief="flat", bg=SOFT, fg=INK, padx=9, pady=4, font=("Arial", 13)).pack(side="left")
        tk.Button(header_right, text="오늘", command=self.go_today, relief="flat", bg=SOFT, fg=INK, padx=10, pady=5).pack(side="left", padx=(8, 0))
        self.current_button = tk.Button(header_right, text="C", command=self.return_to_current_time, relief="flat", bg=SOFT, fg=INK, padx=12, pady=5, font=(UI_FONT, 10, "bold"))
        self.current_button.pack(side="right")

        header_graph = tk.Frame(graph_section, bg=BG)
        header_graph.pack(fill="x", pady=(0, 14))
        tk.Label(header_graph, text="Ontology Graph", bg=BG, fg=INK, font=(UI_FONT, 15, "bold")).pack(side="left")
        self.graph_summary = tk.Label(header_graph, text="", bg=BG, fg=MUTED, font=(UI_FONT, 8))
        self.graph_summary.pack(side="right", pady=(7, 0))

        left = tk.Frame(task_section, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        left.pack(fill="both", expand=True)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=1)

        add_bar = tk.Frame(left, bg=PANEL, padx=14, pady=14)
        add_bar.grid(row=0, column=0, sticky="ew")
        add_bar.grid_columnconfigure(0, weight=1)
        self.task_entry = tk.Entry(add_bar, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, font=(UI_FONT, 10))
        self.task_entry.grid(row=0, column=0, sticky="ew", ipady=8)
        self.task_entry.bind("<Return>", self.add_task)
        tk.Button(add_bar, text="추가", command=self.add_task, relief="flat", bg=BLOCK, fg=WHITE, activebackground=INK, activeforeground=WHITE, padx=14, pady=7).grid(row=0, column=1, padx=(8, 0))

        list_wrap = tk.Frame(left, bg=PANEL)
        list_wrap.grid(row=1, column=0, sticky="nsew")
        list_wrap.grid_columnconfigure(0, weight=1)
        list_wrap.grid_rowconfigure(0, weight=1)
        self.task_canvas = tk.Canvas(list_wrap, bg=PANEL, highlightthickness=0)
        self.task_canvas.grid(row=0, column=0, sticky="nsew")
        task_scroll = ttk.Scrollbar(list_wrap, orient="vertical", command=self.task_canvas.yview)
        task_scroll.grid(row=0, column=1, sticky="ns")
        self.task_canvas.configure(yscrollcommand=task_scroll.set)
        self.task_list = tk.Frame(self.task_canvas, bg=PANEL)
        self.task_window = self.task_canvas.create_window((0, 0), window=self.task_list, anchor="nw")
        self.task_list.bind("<Configure>", lambda _e: self.task_canvas.configure(scrollregion=self.task_canvas.bbox("all")))
        self.task_canvas.bind("<Configure>", lambda e: self.task_canvas.itemconfigure(self.task_window, width=e.width))
        self.task_canvas.bind_all("<MouseWheel>", self._mousewheel)

        timeline_wrap = tk.Frame(timeline_section, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        timeline_wrap.pack(fill="both", expand=True)
        timeline_wrap.grid_columnconfigure(0, weight=1)
        timeline_wrap.grid_rowconfigure(0, weight=1)
        self.timeline = tk.Canvas(timeline_wrap, bg=PANEL, highlightthickness=0, scrollregion=(0, 0, 1000, HOUR_HEIGHT * 24))
        self.timeline.grid(row=0, column=0, sticky="nsew")
        time_scroll = ttk.Scrollbar(timeline_wrap, orient="vertical", command=self.timeline.yview)
        time_scroll.grid(row=0, column=1, sticky="ns")
        timeline_x_scroll = ttk.Scrollbar(timeline_wrap, orient="horizontal", command=self.timeline.xview)
        timeline_x_scroll.grid(row=1, column=0, sticky="ew")
        self.timeline.configure(yscrollcommand=time_scroll.set, xscrollcommand=timeline_x_scroll.set)
        self.timeline.bind("<Configure>", lambda _e: self.render_timeline())
        self.timeline.bind("<Button-1>", self._timeline_blank_click)
        self.timeline.bind("<B1-Motion>", self._timeline_pointer_motion)
        self.timeline.bind("<ButtonRelease-1>", self._timeline_pointer_release)
        self.timeline.bind("<MouseWheel>", self._timeline_mousewheel)
        self.timeline.bind("<Shift-MouseWheel>", self._timeline_horizontal_mousewheel)

        self.graph_view = OntologyGraph(graph_section, on_select_task=self.select_task, on_edit_task=self.edit_task)
        self.graph_view.pack(fill="both", expand=True)

    def _mousewheel(self, event):
        x, y = self.winfo_pointerxy()
        widget = self.winfo_containing(x, y)
        if widget and (widget == self.task_canvas or str(widget).startswith(str(self.task_list))):
            self.task_canvas.yview_scroll(self._wheel_steps(event), "units")

    def _timeline_mousewheel(self, event):
        self.timeline.yview_scroll(self._wheel_steps(event) * 3, "units")
        return "break"

    def _timeline_horizontal_mousewheel(self, event):
        self.timeline.xview_scroll(self._wheel_steps(event) * 3, "units")
        return "break"

    @staticmethod
    def _wheel_steps(event) -> int:
        delta = int(getattr(event, "delta", 0))
        if not delta:
            return 0
        if sys.platform == "darwin":
            return -delta
        steps = int(-delta / 120)
        return steps or (-1 if delta > 0 else 1)

    def _load(self):
        """Load and normalize the local v4 payload; malformed data fails safely."""
        path = data_path()
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.device_id = str(raw.get("device_id") or self.device_id)
            self.tasks = [Task.from_dict(item) for item in raw.get("tasks", [])]
            for task in self.tasks:
                if task.start is not None and task.planned_date is None:
                    task.planned_date = self.selected_date
            self.objectives = [Objective.from_dict(item) for item in raw.get("objectives", [])]
            self.workflows = [Workflow.from_dict(item) for item in raw.get("workflows", [])]
            self.action_log = [dict(item) for item in raw.get("action_log", []) if isinstance(item, dict)]
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            self.tasks = []
            self.objectives = []
            self.workflows = []
            self.action_log = []

    def _save(self):
        """Persist the ontology index and its human-readable Markdown mirror."""
        payload = self._payload()
        path = data_path()
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)
        self._write_markdown_notes()
        self._write_workflow_files()

    def _write_markdown_notes(self) -> list[Path]:
        return write_markdown_collection(self.tasks, self.objectives, notes_dir())

    def _write_workflow_files(self) -> list[Path]:
        return write_workflow_collection(self.workflows, workflows_dir())

    def export_markdown(self) -> None:
        selected = filedialog.askdirectory(title="Markdown 과업을 내보낼 폴더 선택", parent=self)
        if not selected:
            return
        try:
            written = write_markdown_collection(self.tasks, self.objectives, Path(selected))
        except OSError as exc:
            messagebox.showerror("Markdown 내보내기", f"파일을 저장하지 못했습니다.\n\n{exc}", parent=self)
            return
        task_count = max(0, len(written) - 1)
        messagebox.showinfo("Markdown 내보내기", f"{task_count}개 과업을 내보냈습니다.\n\n{selected}", parent=self)

    def _payload(self) -> dict:
        return {
            "version": 5,
            "device_id": self.device_id,
            "tasks": [asdict(task) for task in self.tasks],
            "objectives": [asdict(objective) for objective in self.objectives],
            "workflows": [asdict(workflow) for workflow in self.workflows],
            "action_log": self.action_log[-1000:],
        }

    def _apply_payload(self, payload: dict):
        current = self._payload()
        merged = merge_payloads(current, payload)
        self.tasks = [Task.from_dict(item) for item in merged.get("tasks", [])]
        self.objectives = [Objective.from_dict(item) for item in merged.get("objectives", [])]
        self.workflows = [Workflow.from_dict(item) for item in merged.get("workflows", [])]
        self.action_log = [dict(item) for item in merged.get("action_log", [])]
        self._save()
        self._render_all()

    def _record_action(self, action_type: str, task: Task, details: dict | None = None):
        """Append an auditable action event and advance the Task revision time."""
        timestamp = now_ms()
        self.action_log.append(
            {
                "id": str(uuid.uuid4()),
                "action_type": action_type,
                "object_id": task.id,
                "object_type": "Task",
                "updated_at": timestamp,
                "device_id": self.device_id,
                "details": details or {},
            }
        )
        self.action_log = self.action_log[-1000:]

    def _mark_changed(self, task: Task, action_type: str = "EditTask", details: dict | None = None):
        task.updated_at = now_ms()
        task.done = task.status == "DONE"
        self._record_action(action_type, task, details)
        self._save()
        self._render_all()
        self._queue_sync()

    def _on_close(self):
        self._save()
        self.destroy()

    def _task(self, task_id: str | None) -> Task | None:
        return next((task for task in self.tasks if task.id == task_id), None)

    def add_task(self, _event=None):
        title = self.task_entry.get().strip()
        if not title:
            return
        task = Task(id=str(uuid.uuid4()), title=title, planned_date=self.selected_date)
        self.tasks.append(task)
        self._record_action("CreateTask", task, {"planned_date": self.selected_date})
        self.task_entry.delete(0, "end")
        self._save()
        self._render_all()
        self._queue_sync()

    def toggle_done(self, task_id: str):
        task = self._task(task_id)
        if task:
            if task.status == "DONE":
                task.status = "TODO"
                self._mark_changed(task, "ReopenTask")
                return
            blockers = blocking_task_ids(task, self.tasks)
            if blockers:
                names = ", ".join(self._task(item).title for item in blockers if self._task(item))
                messagebox.showinfo("Action이 허용되지 않음", f"미완료 선행 과업이 있어 완료할 수 없습니다.\n\n{names}", parent=self)
                return
            task.status = "DONE"
            self._mark_changed(task, "CompleteTask")

    def delete_task(self, task_id: str):
        task = self._task(task_id)
        if task and messagebox.askyesno("과업 삭제", f"‘{task.title}’ 과업을 삭제할까요?", parent=self):
            task.deleted = True
            task.start = None
            self._mark_changed(task, "DeleteTask")

    def edit_task(self, task_id: str):
        task = self._task(task_id)
        if not task:
            return
        dialog = TaskDialog(self, task, self.tasks, self.objectives)
        self.wait_window(dialog)
        if dialog.result:
            result = dialog.result
            previous_status = task.status
            if dependency_cycle(task.id, result["depends_on"], self.tasks):
                messagebox.showerror("Link 생성 실패", "depends_on 관계가 순환 의존성을 만듭니다.", parent=self)
                return
            if result["status"] == "DONE":
                temporary_dependencies = task.depends_on
                task.depends_on = result["depends_on"]
                blockers = blocking_task_ids(task, self.tasks)
                task.depends_on = temporary_dependencies
                if blockers:
                    messagebox.showerror("Action이 허용되지 않음", "미완료 선행 과업이 있어 완료 상태로 변경할 수 없습니다.", parent=self)
                    return
            objective_title = result["objective_title"]
            objective = next((item for item in self.objectives if not item.deleted and item.title.casefold() == objective_title.casefold()), None) if objective_title else None
            if objective_title and objective is None:
                objective = Objective(id=str(uuid.uuid4()), title=objective_title)
                self.objectives.append(objective)
            task.title = result["title"]
            task.url = result["url"]
            task.duration = result["duration"]
            task.status = result["status"]
            task.priority = result["priority"]
            task.color = result["color"]
            task.notes = result["notes"]
            task.depends_on = result["depends_on"]
            task.objective_id = objective.id if objective else ""
            if task.start is not None:
                task.start = min(task.start, DAY_MINUTES - task.duration)
            action_type = "EditTask"
            details = {"links": {"depends_on": task.depends_on, "contributes_to": task.objective_id}}
            if task.status == "DONE" and previous_status != "DONE":
                action_type = "CompleteTask"
            elif task.status == "DOING" and previous_status != "DOING":
                action_type = "StartTask"
            elif task.status == "BLOCKED" and previous_status != "BLOCKED":
                action_type = "BlockTask"
            if result["defer"]:
                base_date = date.fromisoformat(task.planned_date or self.selected_date)
                task.planned_date = (base_date + timedelta(days=1)).isoformat()
                task.start = None
                action_type = "DeferTask"
                details["planned_date"] = task.planned_date
            self._mark_changed(task, action_type, details)

    def open_task_note(self, task_id: str) -> None:
        task = self._task(task_id)
        if not task or task.deleted:
            return
        TaskNoteWindow(self, task, notes_dir() / task_note_filename(task), self.save_task_note)

    def save_task_note(self, task_id: str, title: str, notes: str) -> bool:
        task = self._task(task_id)
        title = title.strip()
        if not task or task.deleted:
            return False
        if not title:
            messagebox.showerror("노트 저장", "첫 줄의 Markdown 제목을 비워둘 수 없습니다.", parent=self)
            return False
        if task.title == title and task.notes == notes:
            return True
        task.title = title
        task.notes = notes
        self._mark_changed(task, "EditTaskNote", {"format": "markdown"})
        return True

    def _workflow(self, workflow_id: str | None) -> Workflow | None:
        return next((workflow for workflow in self.workflows if workflow.id == workflow_id and not workflow.deleted), None)

    def _record_workflow_action(self, action_type: str, workflow: Workflow) -> None:
        self.action_log.append(
            {
                "id": str(uuid.uuid4()),
                "action_type": action_type,
                "object_id": workflow.id,
                "object_type": "Workflow",
                "updated_at": workflow.updated_at,
                "device_id": self.device_id,
                "details": {"task_id": workflow.task_id},
            }
        )
        self.action_log = self.action_log[-1000:]

    def active_workflows(self) -> list[Workflow]:
        return [workflow for workflow in self.workflows if not workflow.deleted]

    def open_workflow_manager(self) -> None:
        if self._focus_existing_window(self.workflow_manager_window):
            return
        task_titles = {task.id: task.title for task in self.tasks if not task.deleted}
        manager = WorkflowManager(
            self,
            self.active_workflows,
            task_titles,
            self.create_independent_workflow,
            self.open_workflow_editor,
            self.delete_workflow,
        )
        self.workflow_manager_window = manager
        manager.bind(
            "<Destroy>",
            lambda event, window=manager: self._forget_workflow_manager(event, window),
            add="+",
        )

    @staticmethod
    def _focus_existing_window(window: tk.Toplevel | None) -> bool:
        """Raise an existing child window instead of stacking an identical copy."""
        if window is None:
            return False
        try:
            if not window.winfo_exists():
                return False
            window.deiconify()
            window.lift()
            window.focus_force()
            return True
        except tk.TclError:
            return False

    def _forget_workflow_manager(self, event, window: WorkflowManager) -> None:
        if event.widget is window and self.workflow_manager_window is window:
            self.workflow_manager_window = None

    def _forget_workflow_editor(self, event, workflow_id: str, window: WorkflowEditor) -> None:
        if event.widget is window and self.workflow_editor_windows.get(workflow_id) is window:
            self.workflow_editor_windows.pop(workflow_id, None)

    def create_independent_workflow(self) -> str | None:
        title = simpledialog.askstring("새 Workflow", "Workflow 제목", initialvalue="새 Workflow", parent=self)
        if not title or not title.strip():
            return None
        workflow = Workflow(id=str(uuid.uuid4()), title=title.strip())
        self.workflows.append(workflow)
        self._record_workflow_action("CreateWorkflow", workflow)
        self._save()
        self._queue_sync()
        self.open_workflow_editor(workflow.id)
        return workflow.id

    def open_task_workflow(self, task_id: str) -> None:
        task = self._task(task_id)
        if not task or task.deleted:
            return
        workflow = self._workflow(task.workflow_id)
        if workflow is None:
            workflow = Workflow(id=str(uuid.uuid4()), title=f"{task.title} Workflow", task_id=task.id)
            self.workflows.append(workflow)
            task.workflow_id = workflow.id
            self._record_workflow_action("CreateWorkflow", workflow)
            self._mark_changed(task, "LinkWorkflow", {"workflow_id": workflow.id})
        self.open_workflow_editor(workflow.id)

    def open_workflow_editor(self, workflow_id: str) -> None:
        existing = self.workflow_editor_windows.get(workflow_id)
        if self._focus_existing_window(existing):
            return
        self.workflow_editor_windows.pop(workflow_id, None)
        workflow = self._workflow(workflow_id)
        if workflow:
            editor = WorkflowEditor(self, workflow, self.save_workflow)
            self.workflow_editor_windows[workflow_id] = editor
            editor.bind(
                "<Destroy>",
                lambda event, wid=workflow_id, window=editor: self._forget_workflow_editor(event, wid, window),
                add="+",
            )

    def save_workflow(self, updated: Workflow) -> bool:
        workflow = self._workflow(updated.id)
        if not workflow:
            return False
        workflow.title = updated.title
        workflow.task_id = updated.task_id
        workflow.nodes = updated.nodes
        workflow.edges = updated.edges
        workflow.updated_at = workflow_now_ms()
        self._record_workflow_action("EditWorkflow", workflow)
        self._save()
        self._render_all()
        self._queue_sync()
        return True

    def delete_workflow(self, workflow_id: str) -> bool:
        workflow = self._workflow(workflow_id)
        if not workflow or not messagebox.askyesno("Workflow 삭제", f"‘{workflow.title}’ Workflow를 삭제할까요?", parent=self):
            return False
        workflow.deleted = True
        workflow.updated_at = workflow_now_ms()
        for task in self.tasks:
            if task.workflow_id == workflow.id:
                task.workflow_id = ""
                task.updated_at = now_ms()
        self._record_workflow_action("DeleteWorkflow", workflow)
        self._save()
        self._render_all()
        self._queue_sync()
        return True

    def show_task_context_menu(self, event, task_id: str) -> str:
        task = self._task(task_id)
        if not task or task.deleted:
            return "break"
        menu = tk.Menu(self, tearoff=False, bg=SOFT, fg=INK, activebackground="#505050", activeforeground=WHITE, bd=0)
        menu.add_command(label="노트로 보기", command=lambda: self.open_task_note(task_id))
        menu.add_command(label="Workflow 열기" if self._workflow(task.workflow_id) else "Workflow 추가", command=lambda: self.open_task_workflow(task_id))
        menu.add_command(label="과업 편집", command=lambda: self.edit_task(task_id))
        if task.start is not None:
            menu.add_separator()
            menu.add_command(label="시간표에서 제거", command=lambda: self.unschedule(task_id))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def open_link(self, task_id: str):
        task = self._task(task_id)
        if not task or not task.url:
            return
        url = task.url if "://" in task.url else f"https://{task.url}"
        webbrowser.open(url)

    def apply_inline_duration(self, task_id: str, variable: tk.StringVar):
        task = self._task(task_id)
        if not task:
            return
        try:
            duration = parse_duration_input(variable.get())
        except ValueError as exc:
            messagebox.showerror("수행 시간 입력", str(exc), parent=self)
            variable.set(format_duration_input(task.duration))
            return
        if duration == task.duration:
            variable.set(format_duration_input(task.duration))
            return
        task.duration = duration
        if task.start is not None:
            task.start = min(task.start, DAY_MINUTES - task.duration)
        self._mark_changed(task, "ChangeDuration", {"duration": duration})

    def unschedule(self, task_id: str):
        task = self._task(task_id)
        if task:
            task.start = None
            self._mark_changed(task, "UnscheduleTask")

    def shift_date(self, days: int):
        self.selected_date = (date.fromisoformat(self.selected_date) + timedelta(days=days)).isoformat()
        self.selected_task_id = None
        self._render_all()

    def go_today(self):
        self.selected_date = date.today().isoformat()
        self.selected_task_id = None
        self._render_all()
        self.scroll_to_now()

    def select_task(self, task_id: str):
        self.selected_task_id = task_id
        self._render_all()

    def open_sync_settings(self):
        dialog = SyncDialog(self, self.sync_config, self.sync_password)
        self.wait_window(dialog)
        if not dialog.result:
            return
        self.sync_config, self.sync_password = dialog.result
        save_sync_config(sync_config_path(), self.sync_config)
        if self.sync_config.enabled:
            self.sync_now()
        else:
            self.sync_followup_requested = False
            self.sync_status.configure(text="동기화 꺼짐", fg=MUTED)

    def _queue_sync(self):
        if not self.sync_config.enabled:
            return
        if self.sync_debounce_id:
            self.after_cancel(self.sync_debounce_id)
            self.sync_debounce_id = None
        if self.sync_in_progress:
            self.sync_followup_requested = True
            return
        self.sync_debounce_id = self.after(1200, self.sync_now)

    def sync_now(self):
        if self.sync_debounce_id:
            try:
                self.after_cancel(self.sync_debounce_id)
            except tk.TclError:
                pass
        self.sync_debounce_id = None
        if not self.sync_config.enabled:
            return
        if self.sync_in_progress:
            self.sync_followup_requested = True
            return
        if not self.sync_config.host or not self.sync_config.username:
            self.sync_status.configure(text="SSH 설정 필요", fg="#b0b0b0")
            return
        self.sync_followup_requested = False
        self.sync_in_progress = True
        self.sync_status.configure(text="동기화 중…", fg=MUTED)
        payload = json.loads(json.dumps(self._payload(), ensure_ascii=False))
        config = SyncConfig.from_dict(asdict(self.sync_config))
        worker = threading.Thread(
            target=self._sync_worker,
            args=(payload, config, self.sync_password),
            daemon=True,
        )
        worker.start()

    def _sync_worker(self, payload: dict, config: SyncConfig, password: str):
        try:
            merged = sync_payload(payload, config, password, app_dir() / "known_hosts")
            self.sync_queue.put(("success", merged))
        except Exception as exc:
            self.sync_queue.put(("error", str(exc)))

    def _poll_sync_queue(self):
        try:
            while True:
                kind, value = self.sync_queue.get_nowait()
                self.sync_in_progress = False
                if kind == "success":
                    self._apply_payload(value)
                    self.sync_status.configure(text="동기화됨", fg="#d0d0d0")
                else:
                    short = value if len(value) <= 34 else value[:31] + "…"
                    self.sync_status.configure(text=f"오류: {short}", fg="#b0b0b0")
                if self.sync_followup_requested and self.sync_config.enabled:
                    self.after_idle(self.sync_now)
                else:
                    self._schedule_periodic_sync()
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(250, self._poll_sync_queue)

    def _schedule_periodic_sync(self):
        if self.sync_timer_id:
            self.after_cancel(self.sync_timer_id)
        if self.sync_config.enabled:
            self.sync_timer_id = self.after(self.sync_config.interval_seconds * 1000, self.sync_now)

    def _render_all(self):
        """Refresh every projection after the underlying object state changes."""
        selected = date.fromisoformat(self.selected_date)
        weekdays = ("월", "화", "수", "목", "금", "토", "일")
        self.date_label.configure(text=f"{selected:%Y.%m.%d} ({weekdays[selected.weekday()]})")
        is_today = self.selected_date == date.today().isoformat()
        self.current_button.configure(state="disabled" if is_today else "normal", fg="#555555" if is_today else INK)
        self.render_tasks()
        self.render_timeline()
        metrics = calculate_daily_metrics(self.tasks, self.selected_date)
        self.graph_summary.configure(text=f"{metrics.object_count} tasks · {metrics.planned_minutes // 60}h {metrics.planned_minutes % 60:02d}m")
        self.graph_view.set_data(self.tasks, self.objectives, self.selected_date, self.selected_task_id)

    def render_tasks(self):
        """Render the left-pane Task cards for the selected DayPlan."""
        for child in self.task_list.winfo_children():
            child.destroy()
        active_tasks = [task for task in self.tasks if not task.deleted and task.planned_date in (None, self.selected_date)]
        open_count = sum(task.status != "DONE" for task in active_tasks)
        metrics = calculate_daily_metrics(self.tasks, self.selected_date)
        self.count_label.configure(text=f"{open_count}개 남음 · 실행가능 {metrics.actionable_count} · 차단 {metrics.blocked_count}")

        if not active_tasks:
            empty = tk.Frame(self.task_list, bg=PANEL, padx=18, pady=34)
            empty.pack(fill="x")
            tk.Label(empty, text="첫 과업을 추가해보세요", bg=PANEL, fg=MUTED, font=(UI_FONT, 10)).pack(anchor="center")
            return

        ordered = sorted(active_tasks, key=lambda t: (t.status == "DONE", t.priority, t.start is None, t.start if t.start is not None else DAY_MINUTES, t.title.lower()))
        objective_titles = {objective.id: objective.title for objective in self.objectives if not objective.deleted}
        for task in ordered:
            row_bg = "#3b3b3b" if task.id == self.selected_task_id else PANEL
            row = tk.Frame(self.task_list, bg=row_bg, padx=12, pady=3)
            row.pack(fill="x")
            state = effective_state(task, self.tasks)
            card_bg = "#303030" if state == "BLOCKED" else SOFT
            card = tk.Frame(row, bg=card_bg, padx=10, pady=9, cursor="hand2", highlightbackground=task.color, highlightthickness=1)
            card.pack(fill="x")
            card.grid_columnconfigure(1, weight=1)

            mark = "✓" if task.status == "DONE" else "!" if state == "BLOCKED" else "◐" if state == "DOING" else "○"
            check = tk.Button(card, text=mark, command=lambda tid=task.id: self.toggle_done(tid), relief="flat", bd=0, bg=card_bg, fg=MUTED if task.status == "DONE" else INK, activebackground=card_bg, font=("Segoe UI Symbol", 12), width=2)
            check.grid(row=0, column=0, rowspan=3, sticky="w")
            title = tk.Label(card, text=task.title, bg=card_bg, fg=MUTED if task.status == "DONE" else INK, anchor="w", font=(UI_FONT, 10, "overstrike" if task.status == "DONE" else "normal"))
            title.grid(row=0, column=1, sticky="ew")
            meta_parts = [task.priority, TASK_STATE_LABELS[state], format_duration(task.duration)]
            if task.start is not None:
                meta_parts.insert(0, format_time(task.start))
            if task.url:
                meta_parts.append("링크")
            if task.objective_id in objective_titles:
                meta_parts.append(f"→ {objective_titles[task.objective_id]}")
            if task.depends_on:
                meta_parts.append(f"선행 {len(task.depends_on)}")
            if self._workflow(task.workflow_id):
                meta_parts.append("Workflow")
            meta = tk.Label(card, text="  ·  ".join(meta_parts), bg=card_bg, fg=MUTED, anchor="w", font=(UI_FONT, 8))
            meta.grid(row=1, column=1, sticky="ew", pady=(2, 0))

            duration_bar = tk.Frame(card, bg=card_bg)
            duration_bar.grid(row=2, column=1, columnspan=4, sticky="w", pady=(7, 0))
            tk.Label(duration_bar, text="수행 시간", bg=card_bg, fg=MUTED, font=(UI_FONT, 8)).pack(side="left")
            duration_value = tk.StringVar(value=format_duration_input(task.duration))
            duration_entry = tk.Entry(duration_bar, textvariable=duration_value, width=7, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, justify="center", font=("Consolas", 9))
            duration_entry.pack(side="left", padx=(7, 4), ipady=3)
            duration_entry.bind("<Return>", lambda _e, tid=task.id, value=duration_value: (self.apply_inline_duration(tid, value), "break")[1])
            tk.Button(duration_bar, text="적용", command=lambda tid=task.id, value=duration_value: self.apply_inline_duration(tid, value), relief="flat", bd=0, bg=BLOCK, fg=WHITE, activebackground=INK, activeforeground=WHITE, padx=7, pady=2, font=(UI_FONT, 8)).pack(side="left")

            if task.url:
                link = tk.Button(card, text="↗", command=lambda tid=task.id: self.open_link(tid), relief="flat", bd=0, bg=card_bg, fg=MUTED, activebackground=card_bg, font=("Segoe UI Symbol", 11), width=2)
                link.grid(row=0, column=2, rowspan=2)
            delete = tk.Button(card, text="×", command=lambda tid=task.id: self.delete_task(tid), relief="flat", bd=0, bg=card_bg, fg=MUTED, activebackground=card_bg, font=("Arial", 13), width=2)
            delete.grid(row=0, column=3, rowspan=2)

            for widget in (card, title, meta):
                widget.bind("<ButtonPress-1>", lambda e, tid=task.id: self.start_drag(e, tid, "list"))
                widget.bind("<B1-Motion>", self.drag_motion)
                widget.bind("<ButtonRelease-1>", self.end_drag)
                widget.bind("<Double-Button-1>", lambda _e, tid=task.id: self.edit_task(tid))
                widget.bind("<Button-3>", lambda e, tid=task.id: self.show_task_context_menu(e, tid))
                widget.bind("<Button-2>", lambda e, tid=task.id: self.show_task_context_menu(e, tid))
                widget.bind("<Control-Button-1>", lambda e, tid=task.id: self.show_task_context_menu(e, tid))
                widget.bind("<Shift-Button-3>", lambda _e, tid=task.id: self.unschedule(tid))
                widget.bind("<Shift-Button-2>", lambda _e, tid=task.id: self.unschedule(tid))
                widget.bind("<Control-Shift-Button-1>", lambda _e, tid=task.id: self.unschedule(tid))

    def render_timeline(self):
        """Render 24 hours and place overlapping intervals in horizontal lanes."""
        if not hasattr(self, "timeline"):
            return
        y_view = self.timeline.yview()
        x_view = self.timeline.xview()
        self.timeline.delete("all")
        viewport_width = max(self.timeline.winfo_width(), 500)
        label_width = 66
        total_height = HOUR_HEIGHT * 24

        scheduled = sorted(
            (task for task in self.tasks if not task.deleted and task.planned_date == self.selected_date and task.start is not None),
            key=lambda task: (task.start or 0, task.title.lower()),
        )
        lane_by_task, lane_count = assign_timeline_lanes(scheduled)
        content_width = max(viewport_width, label_width + 24 + lane_count * TIMELINE_LANE_WIDTH)
        lane_width = (content_width - label_width - 24) / lane_count
        self.timeline.configure(scrollregion=(0, 0, content_width, total_height))

        for hour in range(25):
            y = hour * HOUR_HEIGHT
            self.timeline.create_line(label_width, y, content_width, y, fill=LINE, width=1)
            if hour < 24:
                self.timeline.create_text(16, y + 10, text=f"{hour:02d}:00", anchor="nw", fill=MUTED, font=("Consolas", 9))
                for quarter in range(1, 4):
                    qy = y + quarter * HOUR_HEIGHT / 4
                    self.timeline.create_line(label_width, qy, content_width, qy, fill=SOFT, width=1)
        self.timeline.create_line(label_width, 0, label_width, total_height, fill=LINE)

        conflict_ids = conflict_task_ids(self.tasks, self.selected_date)
        for task in scheduled:
            self._draw_block(task, label_width, lane_by_task[task.id], lane_width, task.id in conflict_ids)

        if self.selected_date == date.today().isoformat():
            now = datetime.now()
            now_minutes = now.hour * 60 + now.minute
            now_y = now_minutes / 60 * HOUR_HEIGHT
            self.timeline.create_oval(label_width - 4, now_y - 4, label_width + 4, now_y + 4, fill=INK, outline="", tags=("now",))
            self.timeline.create_line(label_width, now_y, content_width, now_y, fill=INK, width=1, tags=("now",))
        if y_view != (0.0, 1.0):
            self.timeline.yview_moveto(y_view[0])
        if x_view != (0.0, 1.0):
            self.timeline.xview_moveto(x_view[0])

    def _draw_block(self, task: Task, label_width: int, lane: int, lane_width: float, conflict: bool = False):
        assert task.start is not None
        y1 = task.start / 60 * HOUR_HEIGHT + 2
        y2 = max(y1 + 14, (task.start + task.duration) / 60 * HOUR_HEIGHT - 2)
        x1 = label_width + 12 + lane * lane_width
        x2 = x1 + lane_width - 10
        state = effective_state(task, self.tasks)
        color = task.color if task.color in TASK_COLORS else DEFAULT_TASK_COLOR
        tag = f"task:{task.id}"
        self.timeline.create_rectangle(x1, y1, x2, y2, fill=color, outline="#d0d0d0" if conflict else "", width=1 if conflict else 0, tags=(tag, "block"))
        text_color = contrast_text_color(color)
        muted_text = "#d0d0d0" if text_color == "#f7f7f7" else "#333333"
        self.timeline.create_text(x1 + 12, y1 + 9, text=f"{task.priority}  {task.title}", anchor="nw", fill=text_color, font=(UI_FONT, 10, "bold"), width=max(70, x2 - x1 - 96), tags=(tag, "block"))
        self.timeline.create_text(x2 - 10, y1 + 10, text=f"{format_time(task.start)}–{format_time(task.start + task.duration)}", anchor="ne", fill=muted_text, font=("Consolas", 8), tags=(tag, "block"))
        if y2 - y1 >= 52 and task.url:
            self.timeline.create_text(x1 + 12, y1 + 32, text=task.url, anchor="nw", fill=muted_text, font=(UI_FONT, 8), width=max(70, x2 - x1 - 28), tags=(tag, "block"))
        resize_tag = f"resize:{task.id}"
        self.timeline.create_rectangle(
            x1,
            y2 - RESIZE_HANDLE_HIT_HEIGHT + 3,
            x2,
            y2 + 3,
            fill=color,
            outline="",
            tags=(resize_tag, "resize-handle"),
        )
        self.timeline.create_line(x1 + 8, y2 - 2, x2 - 8, y2 - 2, fill=muted_text, width=1, tags=(resize_tag, "resize-handle"))
        self.timeline.tag_bind(tag, "<ButtonPress-1>", lambda e, tid=task.id: self.start_drag(e, tid, "timeline"))
        self.timeline.tag_bind(tag, "<Double-Button-1>", lambda _e, tid=task.id: self.edit_task(tid))
        self.timeline.tag_bind(tag, "<Button-3>", lambda e, tid=task.id: self.show_task_context_menu(e, tid))
        self.timeline.tag_bind(tag, "<Button-2>", lambda e, tid=task.id: self.show_task_context_menu(e, tid))
        self.timeline.tag_bind(tag, "<Control-Button-1>", lambda e, tid=task.id: self.show_task_context_menu(e, tid))
        self.timeline.tag_bind(tag, "<Shift-Button-3>", lambda _e, tid=task.id: self.unschedule(tid))
        self.timeline.tag_bind(tag, "<Shift-Button-2>", lambda _e, tid=task.id: self.unschedule(tid))
        self.timeline.tag_bind(tag, "<Control-Shift-Button-1>", lambda _e, tid=task.id: self.unschedule(tid))
        self.timeline.tag_bind(resize_tag, "<ButtonPress-1>", lambda e, tid=task.id: self.start_resize(e, tid))
        self.timeline.tag_bind(resize_tag, "<Enter>", lambda _e: self.timeline.configure(cursor="sb_v_double_arrow"))
        self.timeline.tag_bind(resize_tag, "<Leave>", lambda _e: self.timeline.configure(cursor=""))

    def _timeline_blank_click(self, _event):
        if self.drag_task_id or self.resize_task_id:
            return "break"
        self.selected_task_id = None
        if hasattr(self, "graph_view"):
            self.graph_view.set_data(self.tasks, self.objectives, self.selected_date, None)

    def _timeline_pointer_motion(self, event) -> str:
        """Keep a move or resize gesture captured after leaving its original item."""
        if self.resize_task_id:
            return self.resize_motion(event)
        if self.drag_task_id:
            self.drag_motion(event)
        return "break"

    def _timeline_pointer_release(self, event) -> str:
        if self.resize_task_id:
            return self.end_resize(event)
        if self.drag_task_id:
            self.end_drag(event)
        return "break"

    def start_drag(self, event, task_id: str, origin: str):
        """Begin list/timeline drag while preserving the pointer-to-block offset."""
        task = self._task(task_id)
        if not task:
            return
        self.selected_task_id = task_id
        if hasattr(self, "graph_view"):
            self.graph_view.set_data(self.tasks, self.objectives, self.selected_date, task_id)
        self.drag_task_id = task_id
        self.resize_task_id = None
        self.drag_origin = origin
        if origin == "timeline" and task.start is not None:
            pointer_canvas_y = self.timeline.canvasy(event.y)
            block_y = task.start / 60 * HOUR_HEIGHT
            self.drag_offset_y = int(pointer_canvas_y - block_y)
        else:
            self.drag_offset_y = 0
        self._show_ghost(task.title, event.x_root, event.y_root)
        return "break"

    def _show_ghost(self, text: str, x: int, y: int):
        if self.drag_ghost:
            self.drag_ghost.destroy()
        ghost = tk.Toplevel(self)
        ghost.overrideredirect(True)
        try:
            ghost.attributes("-alpha", 0.9)
            ghost.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.drag_ghost_label = tk.Label(ghost, text=text, bg=BLOCK, fg=WHITE, padx=14, pady=8, font=(UI_FONT, 9))
        self.drag_ghost_label.pack()
        ghost.geometry(f"+{x + 12}+{y + 12}")
        self.drag_ghost = ghost

    def drag_motion(self, event):
        if self.drag_ghost:
            self.drag_ghost.geometry(f"+{int(event.x_root + 12)}+{int(event.y_root + 12)}")
        task = self._task(self.drag_task_id)
        if not task:
            return
        top = self.timeline.winfo_rooty()
        bottom = top + self.timeline.winfo_height()
        if top <= event.y_root <= bottom:
            local_y = event.y_root - top
            canvas_y = self.timeline.canvasy(local_y)
            start = snap_minutes((canvas_y - self.drag_offset_y) / HOUR_HEIGHT * 60)
            start = clamp(start, 0, DAY_MINUTES - task.duration)
            if self.drag_ghost_label:
                self.drag_ghost_label.configure(text=f"{format_time(start)}  ·  {task.title}")
            guide_y = start / 60 * HOUR_HEIGHT
            self.timeline.delete("drag-guide")
            self.timeline.create_line(
                self.timeline.canvasx(0),
                guide_y,
                self.timeline.canvasx(self.timeline.winfo_width()),
                guide_y,
                fill=WHITE,
                width=1,
                dash=(5, 4),
                tags=("drag-guide",),
            )
        else:
            self.timeline.delete("drag-guide")
            if self.drag_ghost_label:
                self.drag_ghost_label.configure(text=task.title)

    def end_drag(self, event):
        """Commit a dropped Task to the selected DayPlan and snapped start time."""
        task = self._task(self.drag_task_id)
        if self.drag_ghost:
            self.drag_ghost.destroy()
            self.drag_ghost = None
        self.drag_ghost_label = None
        self.timeline.delete("drag-guide")
        if not task:
            self.drag_task_id = None
            return

        left = self.timeline.winfo_rootx()
        top = self.timeline.winfo_rooty()
        right = left + self.timeline.winfo_width()
        bottom = top + self.timeline.winfo_height()
        if left <= event.x_root <= right and top <= event.y_root <= bottom:
            local_y = event.y_root - top
            canvas_y = self.timeline.canvasy(local_y)
            start = snap_minutes((canvas_y - self.drag_offset_y) / HOUR_HEIGHT * 60)
            task.start = clamp(start, 0, DAY_MINUTES - task.duration)
            task.planned_date = self.selected_date
            self._mark_changed(task, "ScheduleTask", {"planned_date": self.selected_date, "start": task.start, "duration": task.duration})
        self.drag_task_id = None
        self.drag_origin = ""

    def start_resize(self, event, task_id: str) -> str:
        """Begin resizing a scheduled Task from its bottom edge."""
        task = self._task(task_id)
        if not task or task.start is None:
            return "break"
        self.resize_task_id = task_id
        self.drag_task_id = None
        self.selected_task_id = task_id
        self._show_ghost(f"{format_duration(task.duration)}  ·  {task.title}", event.x_root, event.y_root)
        return "break"

    def _resize_duration_at(self, event, task: Task) -> int:
        assert task.start is not None
        local_y = event.y_root - self.timeline.winfo_rooty()
        canvas_y = self.timeline.canvasy(local_y)
        return resize_duration(task.start, canvas_y / HOUR_HEIGHT * 60)

    def resize_motion(self, event) -> str:
        task = self._task(self.resize_task_id)
        if not task or task.start is None:
            return "break"
        duration = self._resize_duration_at(event, task)
        end = task.start + duration
        if self.drag_ghost:
            self.drag_ghost.geometry(f"+{int(event.x_root + 12)}+{int(event.y_root + 12)}")
        if self.drag_ghost_label:
            self.drag_ghost_label.configure(text=f"{format_time(task.start)}–{format_time(end)}  ·  {format_duration(duration)}")
        guide_y = end / 60 * HOUR_HEIGHT
        self.timeline.delete("resize-guide")
        self.timeline.create_line(
            self.timeline.canvasx(0),
            guide_y,
            self.timeline.canvasx(self.timeline.winfo_width()),
            guide_y,
            fill=WHITE,
            width=1,
            dash=(4, 4),
            tags=("resize-guide",),
        )
        return "break"

    def end_resize(self, event) -> str:
        task = self._task(self.resize_task_id)
        self.timeline.delete("resize-guide")
        if self.drag_ghost:
            self.drag_ghost.destroy()
            self.drag_ghost = None
        self.drag_ghost_label = None
        self.resize_task_id = None
        self.timeline.configure(cursor="")
        if not task or task.start is None:
            return "break"
        duration = self._resize_duration_at(event, task)
        if duration != task.duration:
            task.duration = duration
            self._mark_changed(task, "ResizeTask", {"duration": duration})
        return "break"

    def scroll_to_now(self):
        now = datetime.now()
        minutes = max(0, now.hour * 60 + now.minute - 90)
        fraction = (minutes / 60 * HOUR_HEIGHT) / (24 * HOUR_HEIGHT)
        self.timeline.yview_moveto(fraction)

    def return_to_current_time(self) -> None:
        """Switch from another DayPlan to today and reveal the current time."""
        today = date.today().isoformat()
        if self.selected_date == today:
            return
        self.selected_date = today
        self.selected_task_id = None
        self._render_all()
        self.after_idle(self.scroll_to_now)


if __name__ == "__main__":
    app = DayBlockApp()
    app.after(100, app.scroll_to_now)
    app.mainloop()
