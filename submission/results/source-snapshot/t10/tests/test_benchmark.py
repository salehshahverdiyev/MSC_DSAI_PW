import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from t10 import benchmark as bench
from t10.bfs import bfs, multi_source_bfs
from t10.queues import BASELINE_QUEUES, CircularArrayQueue, IncrementalCircularArrayQueue
from t10.queues import LinkedListQueue
from t10.workloads import synthetic_workloads


class BenchmarkTests(unittest.TestCase):
    def test_workload_selection_and_missing_data(self):
        workloads = {name.lower().replace(" ", "-"): (graph, single, multi, None)
                     for name, graph, single, multi in synthetic_workloads()}
        args = bench.parse_args(["--workloads", "all"], workloads)
        self.assertEqual(len(workloads), 12)
        self.assertEqual(set(args.workloads), set(workloads) | {"snap", "brainlinks"})
        self.assertEqual(bench.parse_args(["--quick"], workloads).workloads, ["path-256"])
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.gz"
            with patch.dict(bench.DATASETS, {"snap": (missing, bench.load_email_eu_core)}):
                selected = list(bench.select_workloads(["path-256", "snap"], workloads))
        self.assertEqual(len(selected[0][1][0]), 256)
        self.assertIsNone(selected[1][1])
        self.assertIn("missing.gz", selected[1][2])

    def test_trace_is_shared_and_has_exact_values(self):
        graph = [[1, 2], [3], [3], [], []]
        trace, distances = bench.capture_trace(bfs, graph, 0)
        self.assertEqual(trace, (("enqueue", 0), ("dequeue", 0), ("enqueue", 1),
                                 ("enqueue", 2), ("dequeue", 1), ("enqueue", 3),
                                 ("dequeue", 2), ("dequeue", 3)))
        self.assertEqual(distances, [0, 1, 1, 2, -1])
        multi, _ = bench.capture_trace(multi_source_bfs, graph, (2, 0))
        for cls in BASELINE_QUEUES:
            bench.check_trace(cls, trace)
            bench.check_trace(cls, multi)
            self.assertEqual(bfs(graph, 0, cls), distances)

    def test_percentiles_and_variability(self):
        result = bench.summarize([40, 10, 30, 20])
        self.assertEqual(result["samples"], 4)
        self.assertEqual(result["mean_ns"], 25)
        self.assertEqual(result["median_ns"], 25)
        self.assertAlmostEqual(result["p95_ns"], 38.5)
        self.assertAlmostEqual(result["p99_ns"], 39.7)
        self.assertAlmostEqual(result["stdev_ns"], (500 / 3) ** .5)
        self.assertEqual(result["max_ns"], 40)
        self.assertIsNone(bench.summarize([1])["stdev_ns"])

    def test_memory_growth_and_drain(self):
        for cls in BASELINE_QUEUES:
            start = bench.structural_memory(cls())
            self.assertIsNone(start["structural_bytes_per_live_element"])
            trace = tuple(("enqueue", x) for x in range(5)) + tuple(("dequeue", x) for x in range(5))
            rows = {event: sample for event, _, sample in bench.memory_samples(cls, trace)}
            self.assertEqual(rows["drained"]["live_elements"], 0)
            self.assertIsNone(rows["drained"]["structural_bytes_per_live_element"])
            self.assertGreaterEqual(rows["peak"]["structural_memory_bytes"],
                               rows["drained"]["structural_memory_bytes"])
            if cls is LinkedListQueue:
                self.assertGreater(rows["peak"]["structural_memory_bytes"],
                                   rows["drained"]["structural_memory_bytes"])
                self.assertIsNone(rows["drained"]["reserved_array_slots"])
            else:
                self.assertEqual(rows["drained"]["reserved_array_slots"], 8)
                self.assertGreaterEqual(rows["drained"]["structural_memory_bytes"],
                                        start["structural_memory_bytes"])
            if cls is IncrementalCircularArrayQueue:
                self.assertEqual(rows["growth"]["reserved_array_slots"], 12)
                self.assertEqual(rows["migration_end"]["reserved_array_slots"], 8)
            elif cls is CircularArrayQueue:
                self.assertEqual(rows["growth"]["reserved_array_slots"], 8)

    def test_cli_csv_counts_metadata_and_skips(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            missing = output / "missing.gz"
            with patch.dict(bench.DATASETS, {"snap": (missing, bench.load_email_eu_core)}):
                self.assertEqual(bench.main(["--quick", "--workloads", "path-256,snap",
                                             "--repetitions", "2", "--warmups", "1",
                                             "--output-dir", directory]), 0)

            def rows(name):
                with (output / f"{name}.csv").open(newline="", encoding="utf-8") as stream:
                    reader = csv.DictReader(stream)
                    self.assertEqual(reader.fieldnames, bench.SCHEMAS[name].split())
                    return list(reader)

            trials = rows("timing_trials")
            self.assertEqual(len(trials), 4 * 2 * 2 * 4)
            for row in trials:
                expected = 512 if row["experiment"] in ("mixed", "bfs") else 256
                self.assertEqual(int(row["operation_count"]), expected)
                if row["experiment"] != "bfs":
                    self.assertAlmostEqual(float(row["ns_per_operation"]),
                                           int(row["duration_ns"]) / expected)
            summaries = rows("timing_summary")
            for row in summaries:
                matched = [float(trial["ns_per_operation"] or trial["duration_ns"])
                           for trial in trials
                           if all(row[key] == trial[key] for key in
                                  ("workload", "algorithm", "queue", "experiment"))]
                self.assertEqual(int(row["samples"]), 2)
                self.assertAlmostEqual(float(row["mean_ns"]), sum(matched) / 2)
            self.assertEqual(len(rows("operation_latency")), 4 * 2 * 2 * 512)
            self.assertEqual(len(rows("operations")), 2 * 512)
            self.assertEqual(len(rows("latency_summary")), 4 * 2 * 2 * 2)
            self.assertEqual(len(rows("traced_summary")), 4 * 2)
            self.assertEqual(rows("skipped")[0]["workload"], "snap")
            info = json.loads((output / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(info["parameters"]["repetitions"], 2)
            self.assertIn("git_dirty", info)
            self.assertGreater(info["timer_resolution_seconds"], 0)
            self.assertEqual(len(info["cases"]), 2)
            self.assertEqual(len(info["cases"][0]["trace_sha256"]), 64)
