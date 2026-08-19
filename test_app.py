import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from app import DAY_MINUTES, DEFAULT_TASK_COLOR, DayBlockApp, Objective, Task, assign_timeline_lanes, format_duration, format_duration_input, format_time, parse_duration_input, resize_duration, snap_minutes
from graph_view import OntologyGraph, build_ontology_graph, calculate_centralities, force_directed_layout
from markdown_notes import parse_front_matter, render_task_markdown, task_note_filename, write_markdown_collection
from ontology import blocking_task_ids, calculate_daily_metrics, conflict_task_ids, dependency_cycle
from sync_backend import SyncConfig, merge_payloads
from workflow_model import Workflow, render_drawio, write_workflow_collection


class SchedulingHelpersTest(unittest.TestCase):
    def test_sync_request_during_transfer_is_retained(self):
        app = SimpleNamespace(
            sync_config=SyncConfig(enabled=True),
            sync_debounce_id=None,
            sync_in_progress=True,
            sync_followup_requested=False,
        )

        DayBlockApp._queue_sync(app)

        self.assertTrue(app.sync_followup_requested)

    def test_existing_workflow_window_is_raised_instead_of_duplicated(self):
        class FakeWindow:
            def __init__(self):
                self.calls = []

            def winfo_exists(self):
                return True

            def deiconify(self):
                self.calls.append("deiconify")

            def lift(self):
                self.calls.append("lift")

            def focus_force(self):
                self.calls.append("focus")

        window = FakeWindow()
        self.assertTrue(DayBlockApp._focus_existing_window(window))
        self.assertEqual(window.calls, ["deiconify", "lift", "focus"])
        self.assertFalse(DayBlockApp._focus_existing_window(None))

    def test_snap_minutes_uses_five_minute_steps(self):
        self.assertEqual(snap_minutes(2), 0)
        self.assertEqual(snap_minutes(3), 5)
        self.assertEqual(snap_minutes(67), 65)
        self.assertEqual(snap_minutes(68), 70)

    def test_snap_is_clamped_to_day(self):
        self.assertEqual(snap_minutes(-100), 0)
        self.assertEqual(snap_minutes(2000), DAY_MINUTES)

    def test_bottom_resize_uses_five_minute_steps(self):
        self.assertEqual(resize_duration(540, 603), 65)
        self.assertEqual(resize_duration(540, 541), 5)
        self.assertEqual(resize_duration(1435, 1600), 5)

    def test_time_format(self):
        self.assertEqual(format_time(0), "00:00")
        self.assertEqual(format_time(75), "01:15")
        self.assertEqual(format_time(DAY_MINUTES), "24:00")

    def test_task_load_normalizes_values(self):
        task = Task.from_dict({"title": "테스트", "duration": 62, "start": 1401})
        self.assertEqual(task.duration, 62)
        self.assertEqual(task.start, 1378)
        self.assertEqual(task.color, DEFAULT_TASK_COLOR)
        self.assertEqual(Task.from_dict({"color": "#not-a-color"}).color, DEFAULT_TASK_COLOR)

    def test_duration_format(self):
        self.assertEqual(format_duration(25), "25분")
        self.assertEqual(format_duration(60), "1시간")
        self.assertEqual(format_duration(85), "1시간 25분")
        self.assertEqual(format_duration_input(85), "01:25")

    def test_duration_input_parsing(self):
        self.assertEqual(parse_duration_input("01:25"), 85)
        self.assertEqual(parse_duration_input("90"), 90)
        self.assertEqual(parse_duration_input("2h5m"), 125)
        with self.assertRaises(ValueError):
            parse_duration_input("1:75")
        with self.assertRaises(ValueError):
            parse_duration_input("00:04")

    def test_newer_remote_task_wins(self):
        local = {"device_id": "local", "tasks": [{"id": "1", "title": "이전", "updated_at": 10}]}
        remote = {"device_id": "remote", "tasks": [{"id": "1", "title": "최신", "updated_at": 20}]}
        merged = merge_payloads(local, remote)
        self.assertEqual(merged["tasks"][0]["title"], "최신")
        self.assertEqual(merged["device_id"], "local")

    def test_deleted_tombstone_is_merged(self):
        local = {"tasks": [{"id": "1", "title": "과업", "updated_at": 10, "deleted": False}]}
        remote = {"tasks": [{"id": "1", "title": "과업", "updated_at": 30, "deleted": True}]}
        merged = merge_payloads(local, remote)
        self.assertTrue(merged["tasks"][0]["deleted"])

    def test_newer_workflow_is_merged(self):
        local = {"workflows": [{"id": "w1", "title": "이전", "updated_at": 10}]}
        remote = {"workflows": [{"id": "w1", "title": "최신", "updated_at": 20}]}
        merged = merge_payloads(local, remote)
        self.assertEqual(merged["version"], 5)
        self.assertEqual(merged["workflows"][0]["title"], "최신")

    def test_sync_config_clamps_values(self):
        config = SyncConfig.from_dict({"port": 99999, "interval_seconds": 1})
        self.assertEqual(config.port, 65535)
        self.assertEqual(config.interval_seconds, 10)

    def test_dependency_rules_and_cycle_detection(self):
        first = Task(id="a", title="선행", status="TODO")
        second = Task(id="b", title="후행", depends_on=["a"])
        self.assertEqual(blocking_task_ids(second, [first, second]), ["a"])
        self.assertTrue(dependency_cycle("a", ["b"], [first, second]))

    def test_daily_metrics_and_conflicts(self):
        tasks = [
            Task(id="a", title="A", planned_date="2026-08-18", start=60, duration=60),
            Task(id="b", title="B", planned_date="2026-08-18", start=90, duration=60),
        ]
        self.assertEqual(conflict_task_ids(tasks, "2026-08-18"), {"a", "b"})
        metrics = calculate_daily_metrics(tasks, "2026-08-18")
        self.assertEqual(metrics.planned_minutes, 120)
        self.assertEqual(metrics.conflict_count, 2)

    def test_overlapping_tasks_receive_horizontal_lanes(self):
        tasks = [
            Task(id="a", title="A", start=540, duration=60),
            Task(id="b", title="B", start=540, duration=30),
            Task(id="c", title="C", start=555, duration=60),
            Task(id="d", title="D", start=615, duration=30),
        ]
        lanes, count = assign_timeline_lanes(tasks)
        self.assertEqual(count, 3)
        self.assertEqual({lanes[task_id] for task_id in ("a", "b", "c")}, {0, 1, 2})
        self.assertIn(lanes["d"], {0, 1, 2})

    def test_ontology_graph_contains_semantic_links(self):
        objective = Objective(id="o", title="출시")
        first = Task(id="a", title="설계", planned_date="2026-08-18", objective_id="o")
        second = Task(id="b", title="구현", planned_date="2026-08-18", objective_id="o", depends_on=["a"])
        graph = build_ontology_graph([first, second], [objective], "2026-08-18")
        relations = {data["relation"] for _, _, data in graph.edges(data=True)}
        self.assertEqual(relations, {"scheduled_on", "contributes_to", "depends_on"})
        self.assertEqual(graph.nodes["task:a"]["color"], DEFAULT_TASK_COLOR)

    def test_graph_analysis_and_force_layout(self):
        tasks = [
            Task(id="a", title="A", planned_date="2026-08-18"),
            Task(id="b", title="B", planned_date="2026-08-18", depends_on=["a"]),
        ]
        graph = build_ontology_graph(tasks, [], "2026-08-18")
        metrics = calculate_centralities(graph)
        self.assertEqual(set(metrics), {"degree", "betweenness", "closeness", "eigenvector"})
        positions = force_directed_layout(graph, iterations=15)
        self.assertEqual(set(positions), set(graph.nodes))
        self.assertTrue(all(0 <= coordinate <= 1 for position in positions.values() for coordinate in position))

    def test_graph_labels_are_bounded_and_contrasting(self):
        label = OntologyGraph._node_label("아주 긴 과업 제목이 노드 밖으로 넘치지 않아야 함")
        self.assertLessEqual(len(label.replace("\n", "")), 13)
        self.assertLessEqual(len(label.splitlines()), 2)
        self.assertEqual(OntologyGraph._contrast_text("#eeeeee"), "#111111")
        self.assertEqual(OntologyGraph._contrast_text("#222222"), "#f7f7f7")

    def test_task_markdown_contains_metadata_and_notes(self):
        task = Task(id="task-1", title="자료 / 검토", notes="- 첫 번째\n- 두 번째", start=75, duration=45, workflow_id="workflow-1")
        markdown = render_task_markdown(task, "출시")
        metadata = parse_front_matter(markdown)
        self.assertEqual(metadata["id"], "task-1")
        self.assertEqual(metadata["objective"], "출시")
        self.assertEqual(metadata["workflow_id"], "workflow-1")
        self.assertIn("# 자료 / 검토", markdown)
        self.assertIn("- 첫 번째", markdown)
        self.assertNotIn("/", task_note_filename(task).split("--", 1)[0])

    def test_markdown_collection_removes_stale_generated_file(self):
        with TemporaryDirectory() as temporary:
            destination = Path(temporary)
            old = Task(id="task-1", title="이전 제목")
            write_markdown_collection([old], [], destination)
            old_path = destination / task_note_filename(old)
            self.assertTrue(old_path.exists())
            renamed = Task(id="task-1", title="새 제목")
            written = write_markdown_collection([renamed], [], destination)
            self.assertFalse(old_path.exists())
            self.assertTrue((destination / task_note_filename(renamed)).exists())
            self.assertEqual(len(written), 2)

    def test_workflow_writes_json_and_drawio(self):
        workflow = Workflow.from_dict(
            {
                "id": "workflow-1",
                "title": "분석 흐름",
                "nodes": [
                    {"id": "n1", "label": "입력", "type": "terminator", "x": 20, "y": 30},
                    {"id": "n2", "label": "검토", "type": "decision", "x": 240, "y": 30},
                ],
                "edges": [{"id": "e1", "source": "n1", "target": "n2", "label": "다음"}],
            }
        )
        drawio = render_drawio(workflow)
        self.assertIn("mxGraphModel", drawio)
        self.assertIn('source="n1"', drawio)
        with TemporaryDirectory() as temporary:
            written = write_workflow_collection([workflow], Path(temporary))
            self.assertEqual(len(written), 2)
            self.assertTrue(any(path.suffix == ".drawio" for path in written))
            self.assertTrue(any(path.name.endswith(".workflow.json") for path in written))


if __name__ == "__main__":
    unittest.main()
