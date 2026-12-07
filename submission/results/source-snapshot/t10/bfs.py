def bfs(graph, start, queue_class, with_stats=False):
    if start < 0 or start >= len(graph):
        raise ValueError("start vertex is outside the graph")
    distances = [-1] * len(graph)
    distances[start] = 0
    queue = queue_class()
    queue.enqueue(start)

    visited = []
    enqueues = 1
    dequeues = 0
    while not queue.is_empty():
        vertex = queue.dequeue()
        visited.append(vertex)
        dequeues += 1
        for neighbor in graph[vertex]:
            if distances[neighbor] == -1:
                distances[neighbor] = distances[vertex] + 1
                queue.enqueue(neighbor)
                enqueues += 1

    if with_stats:
        return distances, {"visited": visited, "enqueues": enqueues,
                           "dequeues": dequeues, "peak": queue.max_size,
                           "shifted": queue.shifted_elements,
                           "copied": queue.copied_elements,
                           "resizes": queue.resize_events,
                           "capacity_history": queue.capacity_history}
    return distances


def multi_source_bfs(graph, sources, queue_class, with_stats=False):
    """Return nearest-source hop distances and optionally the usual BFS stats.

    Sources must be a nonempty iterable of integer vertex IDs. Duplicates
    are ignored after their first occurrence. Unreachable distances are -1.
    """
    distances = [-1] * len(graph)
    starts = []
    for source in sources:
        if type(source) is not int or not 0 <= source < len(graph):
            raise ValueError("source vertex must be an integer inside the graph")
        if distances[source] == -1:
            distances[source] = 0
            starts.append(source)
    if not starts:
        raise ValueError("at least one source vertex is required")

    queue = queue_class()
    for source in starts:
        queue.enqueue(source)

    visited = []
    enqueues = len(starts)
    dequeues = 0
    while not queue.is_empty():
        vertex = queue.dequeue()
        visited.append(vertex)
        dequeues += 1
        for neighbor in graph[vertex]:
            if distances[neighbor] == -1:
                distances[neighbor] = distances[vertex] + 1
                queue.enqueue(neighbor)
                enqueues += 1

    if with_stats:
        return distances, {"visited": visited, "enqueues": enqueues,
                           "dequeues": dequeues, "peak": queue.max_size,
                           "shifted": queue.shifted_elements,
                           "copied": queue.copied_elements,
                           "resizes": queue.resize_events,
                           "capacity_history": queue.capacity_history}
    return distances
