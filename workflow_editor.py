"""Draw.io-inspired Tk workflow editor and workflow browser."""

from __future__ import annotations

import copy
import sys
import uuid
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Callable

from ui_helpers import HoverHelp
from workflow_model import Workflow, render_drawio


BG = "#101010"
PANEL = "#181818"
SOFT = "#262626"
LINE = "#363636"
INK = "#f1f1f1"
MUTED = "#9a9a9a"
WHITE = "#ffffff"
NODE_FILL = "#2e2e2e"
SELECTED = "#d0d0d0"
GRID = "#242424"
UI_FONT = "Apple SD Gothic Neo" if sys.platform == "darwin" else "Malgun Gothic"


def node_size(node_type: str) -> tuple[int, int]:
    if node_type == "decision":
        return 130, 80
    if node_type == "terminator":
        return 120, 54
    return 150, 60


class WorkflowEditor(tk.Toplevel):
    """Edit nodes and directed links without requiring an external diagram tool."""

    def __init__(self, parent, workflow: Workflow, on_save: Callable[[Workflow], bool]):
        super().__init__(parent)
        self.workflow = copy.deepcopy(workflow)
        self.on_save = on_save
        self.title(f"Workflow · {workflow.title}")
        self.geometry("1080x760")
        self.minsize(760, 520)
        self.configure(bg=BG)
        self.transient(parent)

        self.selected_kind = ""
        self.selected_id = ""
        self.drag_node_id = ""
        self.drag_offset = (0, 0)
        self.connect_mode = False
        self.connect_source = ""
        self.dirty = False

        self._build_ui()
        self._render()
        self.protocol("WM_DELETE_WINDOW", self._close)

    def _build_ui(self) -> None:
        shell = tk.Frame(self, bg=BG, padx=16, pady=14)
        shell.pack(fill="both", expand=True)

        title_bar = tk.Frame(shell, bg=BG)
        title_bar.pack(fill="x", pady=(0, 10))
        tk.Label(title_bar, text="Workflow", bg=BG, fg=INK, font=(UI_FONT, 15, "bold")).pack(side="left")
        self.title_value = tk.StringVar(value=self.workflow.title)
        title_entry = tk.Entry(title_bar, textvariable=self.title_value, relief="flat", bg=SOFT, fg=INK, insertbackground=INK, font=(UI_FONT, 10))
        title_entry.pack(side="left", fill="x", expand=True, padx=(12, 10), ipady=6)
        title_entry.bind("<KeyRelease>", lambda _event: self._mark_dirty())
        help_button = tk.Button(title_bar, text="?", relief="flat", bd=0, bg=SOFT, fg=MUTED, width=2, font=(UI_FONT, 9, "bold"))
        help_button.pack(side="right")
        tk.Button(
            title_bar,
            text="닫기",
            command=self._close,
            relief="flat",
            bd=0,
            bg=SOFT,
            fg=INK,
            padx=10,
            pady=5,
            font=(UI_FONT, 8),
        ).pack(side="right", padx=(0, 6))
        self.help = HoverHelp(
            help_button,
            "빈 공간 더블클릭: Process 추가\n노드 Drag: 위치 이동\n노드 더블클릭: 이름 수정\n연결: 출발 노드 → 도착 노드\nDelete: 선택 노드/연결 삭제",
        )

        toolbar = tk.Frame(shell, bg=BG)
        toolbar.pack(fill="x", pady=(0, 8))
        self._tool_button(toolbar, "+ Process", lambda: self._add_node("process"))
        self._tool_button(toolbar, "+ Decision", lambda: self._add_node("decision"))
        self._tool_button(toolbar, "+ Start / End", lambda: self._add_node("terminator"))
        self.connect_button = self._tool_button(toolbar, "연결", self._toggle_connect)
        self._tool_button(toolbar, "선택 삭제", self._delete_selected)
        self._tool_button(toolbar, "draw.io 내보내기", self._export_drawio, side="right")
        self._tool_button(toolbar, "저장", self.save, side="right", primary=True)
        self.status = tk.Label(toolbar, text="", bg=BG, fg=MUTED, font=(UI_FONT, 8))
        self.status.pack(side="right", padx=10)

        canvas_frame = tk.Frame(shell, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        canvas_frame.pack(fill="both", expand=True)
        canvas_frame.grid_columnconfigure(0, weight=1)
        canvas_frame.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(canvas_frame, bg=PANEL, highlightthickness=0, scrollregion=(0, 0, 2400, 1600))
        self.canvas.grid(row=0, column=0, sticky="nsew")
        v_scroll = ttk.Scrollbar(canvas_frame, orient="vertical", command=self.canvas.yview)
        h_scroll = ttk.Scrollbar(canvas_frame, orient="horizontal", command=self.canvas.xview)
        v_scroll.grid(row=0, column=1, sticky="ns")
        h_scroll.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)
        self.canvas.bind("<ButtonPress-1>", self._pointer_press)
        self.canvas.bind("<B1-Motion>", self._pointer_motion)
        self.canvas.bind("<ButtonRelease-1>", self._pointer_release)
        self.canvas.bind("<Double-Button-1>", self._pointer_double_click)
        self.canvas.bind("<Button-3>", self._pointer_context_menu)
        self.canvas.bind("<Button-2>", self._pointer_context_menu)
        self.canvas.bind("<Control-Button-1>", self._pointer_context_menu)
        self.canvas.bind("<Delete>", lambda _event: self._delete_selected())
        self.canvas.bind("<BackSpace>", lambda _event: self._delete_selected())
        self.bind("<Control-s>", self._save_shortcut)
        self.bind("<Command-s>", self._save_shortcut)
        self.bind("<Escape>", self._close_shortcut)
        self.bind("<Control-w>", self._close_shortcut)
        self.bind("<Command-w>", self._close_shortcut)

    def _tool_button(self, parent, text: str, command, *, side: str = "left", primary: bool = False) -> tk.Button:
        button = tk.Button(
            parent,
            text=text,
            command=command,
            relief="flat",
            bd=0,
            bg="#4a4a4a" if primary else SOFT,
            fg=WHITE if primary else INK,
            activebackground="#555555",
            activeforeground=WHITE,
            padx=10,
            pady=5,
            font=(UI_FONT, 8),
        )
        button.pack(side=side, padx=(0, 6) if side == "left" else (6, 0))
        return button

    def _mark_dirty(self) -> None:
        self.dirty = True
        self.status.configure(text="수정됨")

    def _node(self, node_id: str) -> dict | None:
        return next((node for node in self.workflow.nodes if node["id"] == node_id), None)

    def _render(self) -> None:
        self.canvas.delete("all")
        for x in range(0, 2401, 40):
            self.canvas.create_line(x, 0, x, 1600, fill=GRID, width=1, tags=("grid",))
        for y in range(0, 1601, 40):
            self.canvas.create_line(0, y, 2400, y, fill=GRID, width=1, tags=("grid",))

        for edge in self.workflow.edges:
            source, target = self._node(edge["source"]), self._node(edge["target"])
            if not source or not target:
                continue
            sw, sh = node_size(source["type"])
            tw, th = node_size(target["type"])
            x1, y1 = source["x"] + sw / 2, source["y"] + sh / 2
            x2, y2 = target["x"] + tw / 2, target["y"] + th / 2
            color = SELECTED if self.selected_kind == "edge" and self.selected_id == edge["id"] else MUTED
            tag = f"edge:{edge['id']}"
            self.canvas.create_line(x1, y1, x2, y2, fill=color, width=1, arrow="last", arrowshape=(7, 8, 3), tags=("edge", tag))
            if edge.get("label"):
                self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 8, text=edge["label"], fill=MUTED, font=(UI_FONT, 8), tags=("edge", tag))

        for node in self.workflow.nodes:
            self._draw_node(node)

    def _draw_node(self, node: dict) -> None:
        x, y = node["x"], node["y"]
        width, height = node_size(node["type"])
        selected = self.selected_kind == "node" and self.selected_id == node["id"]
        outline = SELECTED if selected else "#505050"
        tag = f"node:{node['id']}"
        tags = ("node", tag)
        if node["type"] == "decision":
            points = (x + width / 2, y, x + width, y + height / 2, x + width / 2, y + height, x, y + height / 2)
            self.canvas.create_polygon(points, fill=NODE_FILL, outline=outline, width=1, tags=tags)
        elif node["type"] == "terminator":
            self.canvas.create_oval(x, y, x + width, y + height, fill=NODE_FILL, outline=outline, width=1, tags=tags)
        else:
            self.canvas.create_rectangle(x, y, x + width, y + height, fill=NODE_FILL, outline=outline, width=1, tags=tags)
        self.canvas.create_text(x + width / 2, y + height / 2, text=node["label"], fill=INK, width=width - 20, justify="center", font=(UI_FONT, 9), tags=tags)

    def _id_at(self, event, prefix: str) -> str:
        """Return the topmost semantic item at the pointer, ignoring grid lines."""
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        overlapping = self.canvas.find_overlapping(x - 4, y - 4, x + 4, y + 4)
        for item in reversed(overlapping):
            identifier = next((tag[len(prefix) :] for tag in self.canvas.gettags(item) if tag.startswith(prefix)), "")
            if identifier:
                return identifier
        return ""

    def _add_node(self, node_type: str, x: int | None = None, y: int | None = None) -> None:
        count = len(self.workflow.nodes) + 1
        node = {
            "id": str(uuid.uuid4()),
            "label": "판단" if node_type == "decision" else "시작 / 종료" if node_type == "terminator" else f"단계 {count}",
            "type": node_type,
            "x": int(x if x is not None else 80 + (count - 1) * 24),
            "y": int(y if y is not None else 80 + (count - 1) * 24),
        }
        self.workflow.nodes.append(node)
        self.selected_kind, self.selected_id = "node", node["id"]
        self._mark_dirty()
        self._render()

    def _pointer_press(self, event) -> str:
        self.canvas.focus_set()
        node_id = self._id_at(event, "node:")
        node = self._node(node_id)
        if node and self.connect_mode:
            self._connect_node(node_id)
            return "break"
        if node:
            self.selected_kind, self.selected_id = "node", node_id
            self.drag_node_id = node_id
            self.drag_offset = (self.canvas.canvasx(event.x) - node["x"], self.canvas.canvasy(event.y) - node["y"])
            self._render()
            return "break"

        edge_id = self._id_at(event, "edge:")
        if edge_id:
            self.selected_kind, self.selected_id = "edge", edge_id
            self.drag_node_id = ""
            self._render()
            return "break"

        self.drag_node_id = ""
        self.selected_kind = self.selected_id = ""
        if self.connect_mode:
            self.connect_source = ""
            self.status.configure(text="출발 노드를 선택하세요")
        self._render()
        return "break"

    def _pointer_motion(self, event) -> str:
        node = self._node(self.drag_node_id)
        if not node:
            return "break"
        node["x"] = max(10, int(self.canvas.canvasx(event.x) - self.drag_offset[0]))
        node["y"] = max(10, int(self.canvas.canvasy(event.y) - self.drag_offset[1]))
        self._mark_dirty()
        self._render()
        return "break"

    def _pointer_release(self, _event) -> str:
        self.drag_node_id = ""
        return "break"

    def _pointer_double_click(self, event) -> str:
        node_id = self._id_at(event, "node:")
        node = self._node(node_id)
        if not node:
            self._add_node("process", self.canvas.canvasx(event.x) - 75, self.canvas.canvasy(event.y) - 30)
            return "break"
        label = simpledialog.askstring("노드 이름", "노드 텍스트", initialvalue=node["label"], parent=self)
        if label and label.strip():
            node["label"] = label.strip()
            self._mark_dirty()
            self._render()
        return "break"

    def _pointer_context_menu(self, event) -> str:
        node_id = self._id_at(event, "node:")
        edge_id = self._id_at(event, "edge:") if not node_id else ""
        if not node_id and not edge_id:
            return "break"
        if edge_id:
            self.selected_kind, self.selected_id = "edge", edge_id
            menu = tk.Menu(self, tearoff=False, bg=SOFT, fg=INK, activebackground="#505050", activeforeground=WHITE, bd=0)
            menu.add_command(label="연결 삭제", command=self._delete_selected)
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return "break"
        self.selected_kind, self.selected_id = "node", node_id
        menu = tk.Menu(self, tearoff=False, bg=SOFT, fg=INK, activebackground="#505050", activeforeground=WHITE, bd=0)
        menu.add_command(label="이름 수정", command=lambda: self._rename_node(node_id))
        menu.add_command(label="삭제", command=self._delete_selected)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def _rename_node(self, node_id: str) -> None:
        node = self._node(node_id)
        if not node:
            return
        label = simpledialog.askstring("노드 이름", "노드 텍스트", initialvalue=node["label"], parent=self)
        if label and label.strip():
            node["label"] = label.strip()
            self._mark_dirty()
            self._render()

    def _toggle_connect(self) -> None:
        self.connect_mode = not self.connect_mode
        self.connect_source = ""
        self.connect_button.configure(bg="#4a4a4a" if self.connect_mode else SOFT)
        self.status.configure(text="출발 노드를 선택하세요" if self.connect_mode else "")

    def _connect_node(self, node_id: str) -> None:
        if not self.connect_source:
            self.connect_source = node_id
            self.selected_kind, self.selected_id = "node", node_id
            self.status.configure(text="도착 노드를 선택하세요")
            self._render()
            return
        if node_id != self.connect_source and not any(
            edge["source"] == self.connect_source and edge["target"] == node_id for edge in self.workflow.edges
        ):
            self.workflow.edges.append({"id": str(uuid.uuid4()), "source": self.connect_source, "target": node_id, "label": ""})
            self._mark_dirty()
        self.connect_source = ""
        self.status.configure(text="출발 노드를 선택하세요")
        self._render()

    def _delete_selected(self) -> None:
        if self.selected_kind == "node" and self.selected_id:
            self.workflow.nodes = [node for node in self.workflow.nodes if node["id"] != self.selected_id]
            self.workflow.edges = [edge for edge in self.workflow.edges if self.selected_id not in (edge["source"], edge["target"])]
        elif self.selected_kind == "edge" and self.selected_id:
            self.workflow.edges = [edge for edge in self.workflow.edges if edge["id"] != self.selected_id]
        else:
            return
        self.selected_kind = self.selected_id = ""
        self._mark_dirty()
        self._render()

    def _current_workflow(self) -> Workflow | None:
        title = self.title_value.get().strip()
        if not title:
            messagebox.showerror("Workflow", "Workflow 제목을 입력해 주세요.", parent=self)
            return None
        self.workflow.title = title
        return self.workflow

    def save(self) -> bool:
        workflow = self._current_workflow()
        if not workflow:
            return False
        if self.on_save(copy.deepcopy(workflow)):
            self.dirty = False
            self.title(f"Workflow · {workflow.title}")
            self.status.configure(text="저장됨")
            return True
        return False

    def _save_shortcut(self, _event=None) -> str:
        self.save()
        return "break"

    def _close_shortcut(self, _event=None) -> str:
        self._close()
        return "break"

    def _export_drawio(self) -> None:
        workflow = self._current_workflow()
        if not workflow:
            return
        selected = filedialog.asksaveasfilename(
            title="draw.io Workflow 내보내기",
            parent=self,
            defaultextension=".drawio",
            filetypes=(("draw.io", "*.drawio"), ("XML", "*.xml")),
            initialfile=f"{workflow.title}.drawio",
        )
        if not selected:
            return
        try:
            Path(selected).write_text(render_drawio(workflow), encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Workflow 내보내기", str(exc), parent=self)
            return
        self.status.configure(text="draw.io 저장됨")

    def _close(self) -> None:
        if self.dirty and not messagebox.askyesno("Workflow", "저장하지 않은 변경을 닫을까요?", parent=self):
            return
        self.destroy()


class WorkflowManager(tk.Toplevel):
    """Browse task-linked and independent workflows from one compact window."""

    def __init__(self, parent, get_workflows, task_titles: dict[str, str], on_create, on_open, on_delete):
        super().__init__(parent)
        self.get_workflows = get_workflows
        self.task_titles = task_titles
        self.on_create = on_create
        self.on_open = on_open
        self.on_delete = on_delete
        self.workflow_ids: list[str] = []
        self.title("Workflow")
        self.geometry("620x460")
        self.minsize(480, 360)
        self.configure(bg=BG)
        self.transient(parent)

        shell = tk.Frame(self, bg=BG, padx=18, pady=16)
        shell.pack(fill="both", expand=True)
        header = tk.Frame(shell, bg=BG)
        header.pack(fill="x", pady=(0, 12))
        tk.Label(header, text="Workflow", bg=BG, fg=INK, font=(UI_FONT, 16, "bold")).pack(side="left")
        tk.Button(header, text="닫기", command=self.destroy, relief="flat", bd=0, bg=SOFT, fg=INK, padx=12, pady=6).pack(side="right")
        tk.Button(header, text="새 독립 Workflow", command=self._create, relief="flat", bd=0, bg="#4a4a4a", fg=WHITE, padx=12, pady=6).pack(side="right")

        frame = tk.Frame(shell, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        frame.pack(fill="both", expand=True)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        self.listbox = tk.Listbox(frame, relief="flat", bd=0, bg=PANEL, fg=INK, selectbackground="#3f3f3f", selectforeground=WHITE, activestyle="none", font=(UI_FONT, 10))
        self.listbox.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.listbox.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.listbox.configure(yscrollcommand=scrollbar.set)
        self.listbox.bind("<Double-Button-1>", lambda _event: self._open())

        buttons = tk.Frame(shell, bg=BG)
        buttons.pack(fill="x", pady=(12, 0))
        tk.Button(buttons, text="삭제", command=self._delete, relief="flat", bd=0, bg=SOFT, fg=INK, padx=12, pady=6).pack(side="left")
        tk.Button(buttons, text="열기", command=self._open, relief="flat", bd=0, bg="#4a4a4a", fg=WHITE, padx=16, pady=6).pack(side="right")
        self.bind("<Escape>", lambda _event: (self.destroy(), "break")[1])
        self.bind("<Control-w>", lambda _event: (self.destroy(), "break")[1])
        self.bind("<Command-w>", lambda _event: (self.destroy(), "break")[1])
        self.refresh()

    def refresh(self) -> None:
        self.listbox.delete(0, "end")
        workflows = sorted(self.get_workflows(), key=lambda workflow: workflow.title.casefold())
        self.workflow_ids = [workflow.id for workflow in workflows]
        for workflow in workflows:
            linked = self.task_titles.get(workflow.task_id, "독립 Workflow")
            self.listbox.insert("end", f"{workflow.title}   ·   {linked}")

    def _selected_id(self) -> str:
        selection = self.listbox.curselection()
        return self.workflow_ids[selection[0]] if selection else ""

    def _create(self) -> None:
        self.on_create()
        self.after(100, self.refresh)

    def _open(self) -> None:
        workflow_id = self._selected_id()
        if workflow_id:
            self.on_open(workflow_id)

    def _delete(self) -> None:
        workflow_id = self._selected_id()
        if workflow_id and self.on_delete(workflow_id):
            self.refresh()
