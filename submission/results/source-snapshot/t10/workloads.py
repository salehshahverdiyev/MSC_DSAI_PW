"""Deterministic workloads shared by BFS correctness checks and future experiments."""
from pathlib import Path

from .graph import grid_graph, path_graph, star_graph, tree_graph


EMAIL_EU_CORE_PATH = Path("data/raw/email-Eu-core.txt.gz")


def synthetic_workloads():
    """Yield (name, graph, single_source, multi_sources) without changing the demos."""
    for n in (256, 1024, 4096):
        yield f"Path {n}", path_graph(n), 0, (0, n // 3, 2 * n // 3, n - 1)
        yield f"Star {n}", star_graph(n), 0, (0, 1, 2, 3)
        yield f"Binary tree {n}", tree_graph(n), 0, (0, 1, 2, n - 1)
    for side in (16, 32, 64):
        n = side * side
        corners = (0, side - 1, n - side, n - 1)
        yield f"Grid {side}x{side}", grid_graph(side, side), 0, corners


def directed_sources(graph):
    """Use the highest outdegree vertex and the four highest in ranked order.

    Break ties by ascending compact ID (equivalently ascending original ID
    for the edge-list loaders). Outdegree counts retained adjacency entries.
    """
    if not graph:
        raise ValueError("source selection requires a nonempty graph")
    ranked = sorted(range(len(graph)), key=lambda vertex: (-len(graph[vertex]), vertex))
    return ranked[0], tuple(ranked[:4])
