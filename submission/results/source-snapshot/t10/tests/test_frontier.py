import csv
import tempfile
import unittest
from pathlib import Path

from t10.benchmark import capture_trace, main, measure_latency, structural_memory
from t10.bfs import bfs
from t10.frontier import frontier_summary, join_latency, pearson, trace_work
from t10.graph import path_graph, star_graph
from t10.queues import (BASELINE_QUEUES, CircularArrayQueue, IncrementalCircularArrayQueue,
                        ShiftingArrayQueue)


class FrontierTests(unittest.TestCase):
    def test_resize_shifts_and_migration(self):
        trace, distances = capture_trace(bfs, star_graph(34), 0)
        for cls in BASELINE_QUEUES:
            with self.subTest(queue=cls.__name__):
                rows = trace_work(cls, trace, distances)
                self.assertEqual(rows, trace_work(cls, trace, distances))
                self.assertEqual([row["depth"] for row in rows],
                                 [distances[value] for _, value in trace])
                self.assertEqual(frontier_summary(rows)["peak_queue"], 33)
                growth = [row for row in rows if row["resize_occurred"]]
                if cls in (CircularArrayQueue, IncrementalCircularArrayQueue, ShiftingArrayQueue):
                    self.assertEqual([row["occupancy_before"] for row in growth], [4, 8, 16, 32])
                    for row in growth:
                        self.assertEqual(row["event"], "growth")
                        self.assertEqual(row["capacity_after"], 2 * row["capacity_before"])
                else:
                    self.assertFalse(growth)
                    self.assertTrue(all(row["reserved_slots_after"] is None for row in rows))
                if cls is ShiftingArrayQueue:
                    self.assertTrue(all(row["shifted_elements"] == row["occupancy_before"] - 1
                                        for row in rows if row["operation"] == "dequeue"))
                if cls is CircularArrayQueue:
                    self.assertEqual([row["copied_elements"] for row in growth], [4, 8, 16, 32])
                if cls is IncrementalCircularArrayQueue:
                    self.assertTrue(all(row["copied_elements"] in (0, 1) for row in rows))
                    self.assertTrue(all(row["copied_elements"] == 0
                                        for row in rows if row["operation"] == "dequeue"))
                    self.assertTrue(all(row["migration_started"] for row in growth))
                    self.assertEqual([row["reserved_slots_after"] for row in growth],
                                     [12, 24, 48, 96])
                    ends = [row for row in rows if row["migration_finished"]]
                    self.assertEqual(len(ends), len(growth))
                    self.assertTrue(all(row["event"] == "migration_end" for row in ends))
                    self.assertTrue(all(row["reserved_slots_after"] == row["capacity_after"]
                                        for row in ends))
                    self.assertIn("migration_copy", {row["event"] for row in rows})
                    self.assertIn("migration_active", {row["event"] for row in rows})

    def test_actual_latency_alignment_rejects_bad_records(self):
        trace, distances = capture_trace(bfs, path_graph(8), 0)
        cls = CircularArrayQueue
        work = trace_work(cls, trace, distances)
        measured = []
        measure_latency(cls(), trace, measured)
        rows = join_latency(work, measured)
        self.assertEqual(len(rows), len(trace))
        self.assertTrue(all(row["duration_ns"] >= 0 for row in rows))
        for field, wrong in enumerate((99, "dequeue", -1, -1, -1)):
            corrupted = list(measured)
            first = list(corrupted[0])
            first[field] = wrong
            corrupted[0] = tuple(first)
            with self.assertRaisesRegex(ValueError, "alignment mismatch"):
                join_latency(work, corrupted)
        with self.assertRaisesRegex(ValueError, "counts differ"):
            join_latency(work, measured[:-1])

    def test_exact_structural_memory_at_migration_boundaries(self):
        queue = IncrementalCircularArrayQueue()
        payload = bytearray(100_000)
        for _ in range(5):
            queue.enqueue(payload)
        migrating = structural_memory(queue)
        self.assertEqual(migrating["reserved_array_slots"], 12)
        self.assertLess(migrating["structural_memory_bytes"], len(payload))
        self.assertEqual(migrating["structural_bytes_per_live_element"],
                         migrating["structural_memory_bytes"] / 5)
        from sys import getsizeof

        old_bytes = getsizeof(queue._old_data)
        self.assertEqual(migrating["structural_memory_bytes"],
                         sum(map(getsizeof, (queue, vars(queue), queue.data,
                                             queue._old_data, queue.capacity_history))))
        while not queue.is_empty():
            queue.dequeue()
        drained = structural_memory(queue)
        self.assertIsNone(drained["structural_bytes_per_live_element"])
        self.assertEqual(drained["reserved_array_slots"], 8)
        self.assertEqual(migrating["structural_memory_bytes"] - drained["structural_memory_bytes"],
                         old_bytes)

    def test_frontier_csv_events_and_no_resize(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(main(["--workloads", "path-256,star-256", "--algorithms", "single",
                                   "--modes", "frontier,latency", "--repetitions", "1",
                                   "--warmups", "0", "--output-dir", directory]), 0)

            def rows(name):
                with (Path(directory) / f"{name}.csv").open(newline="", encoding="utf-8") as stream:
                    return list(csv.DictReader(stream))

            work = rows("operation_work")
            joined = rows("latency_work")
            self.assertEqual(len(work), 2 * 4 * 512)
            self.assertEqual(len(joined), len(work))
            key = lambda row: (row["workload"], row["algorithm"], row["queue"], row["operation_index"])
            by_key = {key(row): row for row in work}
            for row in joined:
                self.assertEqual(by_key[key(row)], {k: v for k, v in row.items()
                                                    if k not in ("trial", "duration_ns")})
            events = rows("event_latency")
            path = [row for row in events if row["workload"] == "path-256"]
            self.assertEqual(len(path), 8)
            self.assertTrue(all(row["event"] == "ordinary" and row["samples"] == "256"
                                for row in path))
            growth = [row for row in events if row["event"] == "growth" and
                      row["queue"] == "IncrementalCircularArrayQueue"]
            self.assertEqual(len(growth), 1)
            self.assertEqual((growth[0]["samples"], growth[0]["max_copied_elements"]), ("6", "1"))
            comparisons = rows("growth_comparison")
            self.assertTrue(comparisons)
            self.assertTrue(all(row["operation"] == "enqueue" for row in comparisons))
            correlation = next(row for row in rows("dequeue_correlations")
                               if row["workload"] == "path-256")
            self.assertEqual(correlation["occupancy_shift_r"], "")

    def test_work_only_has_no_latency_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(main(["--quick", "--algorithms", "single", "--modes", "frontier",
                                   "--output-dir", directory]), 0)
            output = Path(directory)
            with (output / "frontier_summary.csv").open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 4)
            self.assertTrue(all(row["resize_events"] == "0" and row["trial"] == "" and
                                row["mean_observed_latency_ns"] == "" for row in rows))
            self.assertEqual(len((output / "latency_work.csv").read_text().splitlines()), 1)

    def test_correlation_undefined(self):
        self.assertIsNone(pearson([1], [1]))
        self.assertIsNone(pearson([1, 1], [2, 3]))
        self.assertAlmostEqual(pearson([2, 3, 4], [1, 2, 3]), 1.0)
