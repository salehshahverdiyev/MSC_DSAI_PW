import gzip
import random
import tempfile
import unittest
from collections import deque
from pathlib import Path

from t10.bfs import bfs, multi_source_bfs
from t10.graph import load_email_eu_core
from t10.queues import BASELINE_QUEUES
from t10.workloads import EMAIL_EU_CORE_PATH, directed_sources, synthetic_workloads


def reference_bfs(graph, sources):
    starts = tuple(dict.fromkeys(sources))
    distances = dict.fromkeys(starts, 0)
    queue = deque(starts)
    order = []
    while queue:
        vertex = queue.popleft()
        order.append(vertex)
        for neighbor in graph[vertex]:
            if neighbor not in distances:
                distances[neighbor] = distances[vertex] + 1
                queue.append(neighbor)
    return [distances.get(vertex, -1) for vertex in range(len(graph))], order


class WorkloadTests(unittest.TestCase):
    def assert_matches_reference(self, graph, sources, single=False):
        expected, order = reference_bfs(graph, sources)
        for cls in BASELINE_QUEUES:
            with self.subTest(queue=cls.__name__):
                if single:
                    distances, stats = bfs(graph, sources[0], cls, with_stats=True)
                else:
                    distances, stats = multi_source_bfs(graph, sources, cls, with_stats=True)
                self.assertEqual(distances, expected)
                self.assertEqual(stats["visited"], order)
                self.assertEqual(stats["enqueues"], len(order))
                self.assertEqual(stats["dequeues"], len(order))

    def test_multi_source_hand_calculated(self):
        graph = [[2], [2, 3], [4], [4], [], []]
        for cls in BASELINE_QUEUES:
            distances, stats = multi_source_bfs(graph, iter([1, 0, 1]), cls, True)
            self.assertEqual(distances, [0, 0, 1, 1, 2, -1])
            self.assertEqual(stats["visited"], [1, 0, 2, 3, 4])
            self.assertEqual(stats["peak"], 3)
            self.assertEqual(multi_source_bfs(graph, [0, 1], cls), distances)

    def test_multi_source_invalid_or_empty(self):
        for cls in BASELINE_QUEUES:
            for sources in ([], [-1], [0, 2], [True], [0.0], ["0"]):
                with self.subTest(queue=cls.__name__, sources=sources):
                    with self.assertRaises(ValueError):
                        multi_source_bfs([[], []], sources, cls)
            with self.assertRaises(ValueError):
                multi_source_bfs([], [0], cls)

    def test_multi_source_random_directed_graphs(self):
        rng = random.Random(20261207)
        for _ in range(25):
            graph = [[j for j in range(20) if rng.random() < .14] for _ in range(20)]
            sources = [rng.randrange(20) for _ in range(6)]
            self.assert_matches_reference(graph, sources)

    def test_synthetic_matrix(self):
        for name, graph, single, sources in synthetic_workloads():
            with self.subTest(workload=name):
                self.assert_matches_reference(graph, (single,), single=True)
                self.assert_matches_reference(graph, sources)

    def test_email_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.txt.gz"
            with gzip.open(path, "wt", encoding="ascii") as stream:
                stream.write("# test\n40 10\n40 30\n40 10\n10 10\n")
            graph, meta = load_email_eu_core(path)
        self.assertEqual(graph, [[0], [], [0, 1]])
        self.assertEqual(meta, {"vertices": 3, "edges": 3, "rows": 4,
                                "duplicates": 1, "labels": [10, 30, 40]})
        self.assertEqual(directed_sources(graph), (2, (2, 0, 1)))

    @unittest.skipUnless(EMAIL_EU_CORE_PATH.is_file(), "official SNAP edge file absent")
    def test_complete_email_graph(self):
        graph, meta = load_email_eu_core(EMAIL_EU_CORE_PATH)
        self.assertEqual((meta["vertices"], meta["edges"]), (1005, 25571))
        single, sources = directed_sources(graph)
        self.assert_matches_reference(graph, (single,), single=True)
        self.assert_matches_reference(graph, sources)
