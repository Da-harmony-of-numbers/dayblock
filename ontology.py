"""Pure Daily Task Ontology rules with no GUI or persistence dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Protocol


TASK_STATES = ("TODO", "DOING", "BLOCKED", "DONE")
TASK_STATE_LABELS = {
    "TODO": "할 일",
    "DOING": "진행 중",
    "BLOCKED": "차단됨",
    "DONE": "완료",
}
PRIORITIES = ("P1", "P2", "P3")


ONTOLOGY_SCHEMA = {
    "object_types": {
        "DayPlan": ("date", "planned_minutes", "available_minutes"),
        "Task": ("title", "status", "priority", "duration", "notes", "url"),
        "Objective": ("title",),
    },
    "link_types": {
        "scheduled_on": ("Task", "DayPlan"),
        "depends_on": ("Task", "Task"),
        "contributes_to": ("Task", "Objective"),
    },
    "action_types": (
        "CreateTask",
        "EditTask",
        "ScheduleTask",
        "StartTask",
        "CompleteTask",
        "BlockTask",
        "DeferTask",
        "DeleteTask",
    ),
    "functions": (
        "IsActionable",
        "BlockingTasks",
        "DetectTimeConflicts",
        "CalculateDailyLoad",
    ),
}


class TaskLike(Protocol):
    id: str
    status: str
    deleted: bool
    depends_on: list[str]
    planned_date: str | None
    start: int | None
    duration: int


@dataclass(frozen=True)
class DailyMetrics:
    object_count: int
    actionable_count: int
    blocked_count: int
    done_count: int
    planned_minutes: int
    conflict_count: int


def task_index(tasks: Iterable[TaskLike]) -> dict[str, TaskLike]:
    return {task.id: task for task in tasks if not task.deleted}


def blocking_task_ids(task: TaskLike, tasks: Iterable[TaskLike]) -> list[str]:
    index = task_index(tasks)
    return [task_id for task_id in task.depends_on if task_id in index and index[task_id].status != "DONE"]


def is_actionable(task: TaskLike, tasks: Iterable[TaskLike]) -> bool:
    return not task.deleted and task.status in {"TODO", "DOING"} and not blocking_task_ids(task, tasks)


def effective_state(task: TaskLike, tasks: Iterable[TaskLike]) -> str:
    if task.status == "DONE":
        return "DONE"
    if task.status == "BLOCKED" or blocking_task_ids(task, tasks):
        return "BLOCKED"
    return task.status if task.status in TASK_STATES else "TODO"


def dependency_cycle(task_id: str, dependency_ids: Iterable[str], tasks: Iterable[TaskLike]) -> bool:
    graph = {task.id: list(task.depends_on) for task in tasks if not task.deleted}
    graph[task_id] = list(dict.fromkeys(dependency_ids))

    def reaches_origin(node_id: str, seen: set[str]) -> bool:
        if node_id == task_id:
            return True
        if node_id in seen:
            return False
        seen.add(node_id)
        return any(reaches_origin(next_id, seen) for next_id in graph.get(node_id, []))

    return any(reaches_origin(dependency_id, set()) for dependency_id in graph[task_id])


def conflict_task_ids(tasks: Iterable[TaskLike], date: str) -> set[str]:
    scheduled = sorted(
        (
            task
            for task in tasks
            if not task.deleted and task.planned_date == date and task.start is not None
        ),
        key=lambda task: (task.start or 0, task.id),
    )
    conflicts: set[str] = set()
    for index, left in enumerate(scheduled):
        assert left.start is not None
        left_end = left.start + left.duration
        for right in scheduled[index + 1 :]:
            assert right.start is not None
            if right.start >= left_end:
                break
            if right.start < left_end and right.start + right.duration > left.start:
                conflicts.update((left.id, right.id))
    return conflicts


def calculate_daily_metrics(tasks: Iterable[TaskLike], date: str) -> DailyMetrics:
    task_list = list(tasks)
    day_tasks = [task for task in task_list if not task.deleted and task.planned_date == date]
    conflicts = conflict_task_ids(task_list, date)
    return DailyMetrics(
        object_count=len(day_tasks),
        actionable_count=sum(is_actionable(task, task_list) for task in day_tasks),
        blocked_count=sum(effective_state(task, task_list) == "BLOCKED" for task in day_tasks),
        done_count=sum(task.status == "DONE" for task in day_tasks),
        planned_minutes=sum(task.duration for task in day_tasks if task.start is not None),
        conflict_count=len(conflicts),
    )


def available_actions(task: TaskLike, tasks: Iterable[TaskLike]) -> tuple[str, ...]:
    actions = ["EditTask", "ScheduleTask", "DeferTask", "DeleteTask"]
    if task.status == "TODO" and is_actionable(task, tasks):
        actions.append("StartTask")
    if task.status != "DONE" and not blocking_task_ids(task, tasks):
        actions.append("CompleteTask")
    if task.status not in {"BLOCKED", "DONE"}:
        actions.append("BlockTask")
    return tuple(actions)
