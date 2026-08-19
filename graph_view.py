"""Ontology graph construction, centrality analysis, layout, and Tk rendering."""

from __future__ import annotations

import math
import random
import tkinter as tk
from tkinter import ttk
from typing import Callable, Iterable

import networkx as nx

from ui_helpers import HoverHelp


BG = "#181818"
INK = "#f1f1f1"
MUTED = "#9a9a9a"
LINE = "#363636"
ACCENT = "#d4d4d4"
LOW_COLOR = (48, 48, 48)
HIGH_COLOR = (112, 112, 112)
TYPE_COLORS = {"DayPlan": "#707070", "Objective": "#555555", "Task": "#383838"}
METRIC_LABELS = {
    "연결 중심성": "degree",
    "매개 중심성": "betweenness",
    "근접 중심성": "closeness",
    "고유벡터": "eigenvector",
}


def build_ontology_graph(tasks: Iterable, objectives: Iterable, selected_date: str) -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()
    day_id = f"day:{selected_date}"
    graph.add_node(day_id, kind="DayPlan", label=selected_date, status="ACTIVE")

    active_tasks = [task for task in tasks if not task.deleted]
    index = {task.id: task for task in active_tasks}
    day_tasks = [task for task in active_tasks if task.planned_date == selected_date]
    included_ids = {task.id for task in day_tasks}
    for task in day_tasks:
        included_ids.update(task_id for task_id in task.depends_on if task_id in index)

    objective_index = {objective.id: objective for objective in objectives if not objective.deleted}
    for task_id in included_ids:
        task = index[task_id]
        node_id = f"task:{task.id}"
        graph.add_node(
            node_id,
            kind="Task",
            label=task.title,
            status=task.status,
            priority=task.priority,
            external=task.planned_date != selected_date,
            color=getattr(task, "color", TYPE_COLORS["Task"]),
        )
        if task.planned_date == selected_date:
            graph.add_edge(node_id, day_id, relation="scheduled_on")
        if task.objective_id and task.objective_id in objective_index:
            objective = objective_index[task.objective_id]
            objective_node = f"objective:{objective.id}"
            graph.add_node(objective_node, kind="Objective", label=objective.title, status="ACTIVE")
            graph.add_edge(node_id, objective_node, relation="contributes_to")

    for task_id in included_ids:
        task = index[task_id]
        for dependency_id in task.depends_on:
            if dependency_id in included_ids:
                graph.add_edge(f"task:{task.id}", f"task:{dependency_id}", relation="depends_on")
    return graph


def calculate_centralities(graph: nx.MultiDiGraph) -> dict[str, dict[str, float]]:
    simple = nx.Graph()
    simple.add_nodes_from(graph.nodes)
    simple.add_edges_from((source, target) for source, target in graph.edges())
    nodes = list(simple.nodes)
    empty = {node: 0.0 for node in nodes}
    if len(nodes) <= 1:
        return {name: dict(empty) for name in ("degree", "betweenness", "closeness", "eigenvector")}
    try:
        eigenvector = nx.eigenvector_centrality(simple, max_iter=500, tol=1e-7)
    except (nx.PowerIterationFailedConvergence, nx.NetworkXException):
        eigenvector = dict(empty)
    return {
        "degree": nx.degree_centrality(simple),
        "betweenness": nx.betweenness_centrality(simple, normalized=True),
        "closeness": nx.closeness_centrality(simple),
        "eigenvector": eigenvector,
    }


def force_directed_layout(graph: nx.MultiDiGraph, iterations: int = 90, seed: int = 42) -> dict[str, tuple[float, float]]:
    """Small-graph Fruchterman–Reingold layout without NumPy dependencies."""
    nodes = sorted(graph.nodes)
    count = len(nodes)
    if not nodes:
        return {}
    if count == 1:
        return {nodes[0]: (0.5, 0.5)}
    rng = random.Random(seed)
    positions: dict[str, list[float]] = {}
    for index, node in enumerate(nodes):
        angle = 2 * math.pi * index / count
        jitter = rng.uniform(-0.025, 0.025)
        positions[node] = [0.5 + (0.32 + jitter) * math.cos(angle), 0.5 + (0.32 + jitter) * math.sin(angle)]

    area = 1.0
    ideal = math.sqrt(area / count)
    temperature = 0.12
    edges = {(source, target) for source, target in graph.to_undirected().edges() if source != target}
    for iteration in range(iterations):
        displacement = {node: [0.0, 0.0] for node in nodes}
        for left_index, left in enumerate(nodes):
            for right in nodes[left_index + 1 :]:
                dx = positions[left][0] - positions[right][0]
                dy = positions[left][1] - positions[right][1]
                distance = max(0.01, math.hypot(dx, dy))
                force = ideal * ideal / distance
                fx, fy = dx / distance * force, dy / distance * force
                displacement[left][0] += fx
                displacement[left][1] += fy
                displacement[right][0] -= fx
                displacement[right][1] -= fy
        for source, target in edges:
            dx = positions[source][0] - positions[target][0]
            dy = positions[source][1] - positions[target][1]
            distance = max(0.01, math.hypot(dx, dy))
            force = distance * distance / ideal
            fx, fy = dx / distance * force, dy / distance * force
            displacement[source][0] -= fx
            displacement[source][1] -= fy
            displacement[target][0] += fx
            displacement[target][1] += fy

        for node in nodes:
            kind = graph.nodes[node].get("kind")
            target_y = 0.18 if kind == "DayPlan" else 0.38 if kind == "Objective" else 0.67
            displacement[node][0] += (0.5 - positions[node][0]) * 0.035
            displacement[node][1] += (target_y - positions[node][1]) * 0.06
            dx, dy = displacement[node]
            length = max(0.001, math.hypot(dx, dy))
            step = min(length, temperature)
            positions[node][0] = min(0.94, max(0.06, positions[node][0] + dx / length * step))
            positions[node][1] = min(0.92, max(0.08, positions[node][1] + dy / length * step))
        temperature = 0.12 * (1 - (iteration + 1) / iterations)
    return {node: (position[0], position[1]) for node, position in positions.items()}


class OntologyGraph(tk.Frame):
    """Interactive NetworkX projection with selection, drag, pan, and zoom."""
    def __init__(self, parent, on_select_task: Callable[[str], None], on_edit_task: Callable[[str], None]):
        super().__init__(parent, bg=BG, highlightbackground=LINE, highlightthickness=1)
        self.on_select_task = on_select_task
        self.on_edit_task = on_edit_task
        self.graph = nx.MultiDiGraph()
        self.centralities: dict[str, dict[str, float]] = {}
        self.positions: dict[str, tuple[float, float]] = {}
        self.graph_signature: tuple = ()
        self.selected_node: str | None = None
        self.hover_node: str | None = None
        self.drag_node: str | None = None
        self.pan_origin: tuple[int, int] | None = None
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.item_nodes: dict[int, str] = {}

        self.metric_label = tk.StringVar(value="연결 중심성")
        self.show_labels = tk.BooleanVar(value=True)
        self.show_arrows = tk.BooleanVar(value=True)
        self.use_metric_color = tk.BooleanVar(value=False)
        self.show_completed = tk.BooleanVar(value=True)

        toolbar = tk.Frame(self, bg=BG, padx=8, pady=7)
        toolbar.pack(fill="x")
        self.metric_box = ttk.Combobox(toolbar, textvariable=self.metric_label, state="readonly", values=tuple(METRIC_LABELS), width=11)
        self.metric_box.pack(side="left")
        self.metric_box.bind("<<ComboboxSelected>>", lambda _e: self.render())
        self.help_button = tk.Button(toolbar, text="?", relief="flat", bd=0, bg="#2b2b2b", fg=MUTED, activebackground="#444444", activeforeground=INK, width=2, font=("Arial", 8, "bold"))
        self.help_button.pack(side="right")
        self.help_popover = HoverHelp(
            self.help_button,
            "Hover: 인접 관계 분석\n"
            "Drag: 노드 이동\n"
            "Wheel: 확대/축소\n"
            "빈 공간 Drag: 패닝",
        )
        tk.Button(toolbar, text="재배치", command=self.reset_layout, relief="flat", bg="#2b2b2b", fg=INK, activebackground="#444444", activeforeground=INK, padx=8, pady=4).pack(side="right")

        options = tk.Frame(self, bg=BG, padx=7, pady=2)
        options.pack(fill="x")
        for text, variable in (("라벨", self.show_labels), ("화살표", self.show_arrows), ("중심성 색상", self.use_metric_color), ("완료", self.show_completed)):
            tk.Checkbutton(options, text=text, variable=variable, command=self.render, bg=BG, fg=MUTED, activebackground=BG, activeforeground=INK, selectcolor="#2b2b2b", font=("Arial", 7)).pack(side="left", padx=(0, 4))

        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self.render())
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Double-Button-1>", self._on_double_click)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<MouseWheel>", self._on_zoom)
        self.canvas.bind("<Button-4>", lambda e: self._zoom_at(e.x, e.y, 1.1))
        self.canvas.bind("<Button-5>", lambda e: self._zoom_at(e.x, e.y, 1 / 1.1))

        self.detail = tk.Label(self, text="", anchor="w", justify="left", bg="#222222", fg=MUTED, padx=9, pady=6, font=("Arial", 7))

    def set_data(self, tasks: Iterable, objectives: Iterable, selected_date: str, selected_task_id: str | None = None):
        graph = build_ontology_graph(tasks, objectives, selected_date)
        signature = (
            tuple(sorted(graph.nodes)),
            tuple(sorted((source, target, data.get("relation", "")) for source, target, data in graph.edges(data=True))),
        )
        self.graph = graph
        self.centralities = calculate_centralities(graph)
        if signature != self.graph_signature:
            self.positions = force_directed_layout(graph)
            self.graph_signature = signature
            self.zoom, self.pan_x, self.pan_y = 1.0, 0.0, 0.0
        selected_node = f"task:{selected_task_id}" if selected_task_id else None
        self.selected_node = selected_node if selected_node in graph else None
        self.render()

    def reset_layout(self):
        self.positions = force_directed_layout(self.graph)
        self.zoom, self.pan_x, self.pan_y = 1.0, 0.0, 0.0
        self.render()

    def _visible_nodes(self) -> set[str]:
        if self.show_completed.get():
            return set(self.graph.nodes)
        return {node for node, data in self.graph.nodes(data=True) if not (data.get("kind") == "Task" and data.get("status") == "DONE")}

    def _transform(self, position: tuple[float, float], width: int, height: int) -> tuple[float, float]:
        margin_x, margin_y = 35, 28
        base_x = margin_x + position[0] * max(1, width - margin_x * 2)
        base_y = margin_y + position[1] * max(1, height - margin_y * 2)
        center_x, center_y = width / 2, height / 2
        return (
            center_x + (base_x - center_x) * self.zoom + self.pan_x,
            center_y + (base_y - center_y) * self.zoom + self.pan_y,
        )

    def _inverse_transform(self, x: float, y: float, width: int, height: int) -> tuple[float, float]:
        margin_x, margin_y = 35, 28
        center_x, center_y = width / 2, height / 2
        base_x = center_x + (x - self.pan_x - center_x) / self.zoom
        base_y = center_y + (y - self.pan_y - center_y) / self.zoom
        return (
            min(0.98, max(0.02, (base_x - margin_x) / max(1, width - margin_x * 2))),
            min(0.98, max(0.02, (base_y - margin_y) / max(1, height - margin_y * 2))),
        )

    def render(self):
        self.canvas.delete("all")
        self.item_nodes.clear()
        width = max(260, self.canvas.winfo_width())
        height = max(360, self.canvas.winfo_height())
        visible = self._visible_nodes()
        if not visible:
            self.canvas.create_text(width / 2, 80, text="표시할 Ontology 객체가 없습니다", fill=MUTED, font=("Arial", 9))
            return

        focus_node = self.hover_node or self.selected_node
        highlighted: set[str] = set()
        if focus_node and focus_node in visible:
            undirected = self.graph.subgraph(visible).to_undirected()
            highlighted = set(nx.ego_graph(undirected, focus_node, radius=1).nodes)

        screen_positions = {node: self._transform(self.positions.get(node, (0.5, 0.5)), width, height) for node in visible}
        for source, target, data in self.graph.edges(data=True):
            if source not in visible or target not in visible:
                continue
            x1, y1 = screen_positions[source]
            x2, y2 = screen_positions[target]
            active = not highlighted or (source in highlighted and target in highlighted)
            color = ACCENT if highlighted and active else LINE
            arrow = "last" if self.show_arrows.get() else "none"
            self.canvas.create_line(x1, y1, x2, y2, fill=color, width=1, arrow=arrow, arrowshape=(7, 8, 3))
            if highlighted and active and self.show_labels.get():
                self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 8, text=data.get("relation", ""), fill=MUTED, font=("Arial", 7))

        metric = METRIC_LABELS[self.metric_label.get()]
        metric_values = self.centralities.get(metric, {})
        degree_values = self.centralities.get("degree", {})
        for node in sorted(visible):
            data = self.graph.nodes[node]
            x, y = screen_positions[node]
            kind = data.get("kind")
            base_radius = 32 if kind == "DayPlan" else 30
            radius = base_radius + 12 * degree_values.get(node, 0.0)
            dimmed = bool(highlighted and node not in highlighted)
            if self.use_metric_color.get():
                fill = self._metric_color(metric_values.get(node, 0.0), metric_values)
            elif kind == "Task":
                fill = data.get("color") or TYPE_COLORS["Task"]
            else:
                fill = TYPE_COLORS.get(kind, "#383838")
            if dimmed:
                fill = "#242424"
            outline = ACCENT if node in {self.selected_node, self.hover_node} else LINE
            if kind == "DayPlan":
                points = (x, y - radius, x + radius, y, x, y + radius, x - radius, y)
                item = self.canvas.create_polygon(points, fill=fill, outline=outline, width=1)
            elif kind == "Objective":
                item = self.canvas.create_rectangle(x - radius * 1.25, y - radius * 0.8, x + radius * 1.25, y + radius * 0.8, fill=fill, outline=outline, width=1)
            else:
                item = self.canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=fill, outline=outline, width=1)
            self.item_nodes[item] = node
            if self.show_labels.get():
                label = self._node_label(data.get("label", ""), external=bool(data.get("external")))
                text_item = self.canvas.create_text(
                    x,
                    y,
                    text=label,
                    fill=self._contrast_text(fill),
                    font=("Arial", 7, "bold" if kind == "DayPlan" else "normal"),
                    width=0,
                    justify="center",
                )
                self.item_nodes[text_item] = node

        if self.use_metric_color.get():
            self._draw_color_strip(width, height, metric)
        self.canvas.create_text(width - 9, height - 8, text=f"{len(visible)} objects · {self.graph.subgraph(visible).number_of_edges()} links", anchor="se", fill=MUTED, font=("Arial", 7))
        self._update_detail(focus_node)

    def _draw_color_strip(self, width: int, height: int, metric: str):
        start_x, end_x, y = 10, min(120, width - 100), height - 13
        steps = 28
        for index in range(steps):
            ratio = index / max(1, steps - 1)
            color = self._interpolate_color(ratio)
            x1 = start_x + (end_x - start_x) * index / steps
            x2 = start_x + (end_x - start_x) * (index + 1) / steps
            self.canvas.create_rectangle(x1, y - 5, x2 + 1, y, fill=color, outline="")
        self.canvas.create_text(start_x, y - 8, text=metric, anchor="sw", fill=MUTED, font=("Arial", 6))

    def _update_detail(self, node: str | None):
        if not node or node not in self.graph:
            self.detail.place_forget()
            return
        data = self.graph.nodes[node]
        scores = {name: self.centralities.get(name, {}).get(node, 0.0) for name in ("degree", "betweenness", "closeness", "eigenvector")}
        text = (
            f"{data.get('kind')} · {data.get('label')}\n"
            f"degree {scores['degree']:.3f}   betweenness {scores['betweenness']:.3f}   "
            f"closeness {scores['closeness']:.3f}   eigenvector {scores['eigenvector']:.3f}"
        )
        self.detail.configure(text=text)
        self.detail.place(relx=0, rely=1, anchor="sw", relwidth=1)
        self.detail.lift()

    def _node_at_event(self, event) -> str | None:
        overlapping = self.canvas.find_overlapping(event.x - 2, event.y - 2, event.x + 2, event.y + 2)
        return next((self.item_nodes[item] for item in reversed(overlapping) if item in self.item_nodes), None)

    def _on_press(self, event):
        node = self._node_at_event(event)
        if node:
            self.selected_node = node
            self.drag_node = node
            if node.startswith("task:"):
                self.on_select_task(node.split(":", 1)[1])
        else:
            self.pan_origin = (event.x, event.y)
        self.render()

    def _on_drag(self, event):
        if self.drag_node:
            width = max(260, self.canvas.winfo_width())
            height = max(360, self.canvas.winfo_height())
            self.positions[self.drag_node] = self._inverse_transform(event.x, event.y, width, height)
            self.render()
        elif self.pan_origin:
            dx, dy = event.x - self.pan_origin[0], event.y - self.pan_origin[1]
            self.pan_x += dx
            self.pan_y += dy
            self.pan_origin = (event.x, event.y)
            self.render()

    def _on_release(self, _event):
        self.drag_node = None
        self.pan_origin = None

    def _on_double_click(self, event):
        node = self._node_at_event(event)
        if node and node.startswith("task:"):
            self.on_edit_task(node.split(":", 1)[1])

    def _on_motion(self, event):
        if self.drag_node or self.pan_origin:
            return
        node = self._node_at_event(event)
        if node != self.hover_node:
            self.hover_node = node
            self.canvas.configure(cursor="fleur" if node else "hand2")
            self.render()

    def _on_leave(self, _event):
        if self.hover_node is not None:
            self.hover_node = None
            self.render()

    def _on_zoom(self, event):
        self._zoom_at(event.x, event.y, 1.12 if event.delta > 0 else 1 / 1.12)
        return "break"

    def _zoom_at(self, x: float, y: float, factor: float):
        old_zoom = self.zoom
        self.zoom = min(3.5, max(0.55, self.zoom * factor))
        actual_factor = self.zoom / old_zoom
        self.pan_x = x - (x - self.pan_x) * actual_factor
        self.pan_y = y - (y - self.pan_y) * actual_factor
        self.render()

    @staticmethod
    def _metric_midpoint(values: dict[str, float]) -> float:
        if not values:
            return 1.0
        low, high = min(values.values()), max(values.values())
        return low + (high - low) * 0.55

    def _metric_color(self, value: float, values: dict[str, float]) -> str:
        if not values:
            return self._interpolate_color(0.0)
        low, high = min(values.values()), max(values.values())
        ratio = 0.0 if high <= low else (value - low) / (high - low)
        return self._interpolate_color(ratio)

    @staticmethod
    def _interpolate_color(ratio: float) -> str:
        ratio = min(1.0, max(0.0, ratio))
        rgb = tuple(round(low + (high - low) * ratio) for low, high in zip(LOW_COLOR, HIGH_COLOR))
        return "#%02x%02x%02x" % rgb

    @staticmethod
    def _shorten(text: str, limit: int) -> str:
        return text if len(text) <= limit else text[: limit - 1] + "…"

    @classmethod
    def _node_label(cls, text: str, external: bool = False) -> str:
        """Return at most two short lines so labels stay inside their node."""
        prefix = "↗" if external else ""
        compact = " ".join(str(text).split())
        compact = prefix + cls._shorten(compact, 13 - len(prefix))
        if len(compact) <= 7:
            return compact
        split_at = min(7, (len(compact) + 1) // 2)
        return compact[:split_at].rstrip() + "\n" + compact[split_at:].lstrip()

    @staticmethod
    def _contrast_text(fill: str) -> str:
        """Choose black or white from the actual node fill, including flat metrics."""
        value = fill.lstrip("#")
        if len(value) != 6:
            return INK
        red, green, blue = (int(value[index : index + 2], 16) for index in (0, 2, 4))
        luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
        return "#111111" if luminance >= 145 else "#f7f7f7"
