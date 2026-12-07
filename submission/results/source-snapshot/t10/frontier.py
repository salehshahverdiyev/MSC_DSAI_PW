"""Untimed queue work replay and summaries for the benchmark runner."""
import statistics
from collections import defaultdict


CASE = "workload algorithm queue"
WORK = (
    "operation_index operation value depth occupancy_before occupancy_after "
    "capacity_before capacity_after reserved_slots_before reserved_slots_after "
    "shifted_elements copied_elements resize_occurred migration_before migration_after "
    "migration_started migration_finished event"
)
STATS = "samples mean_ns stdev_ns median_ns p95_ns p99_ns max_ns"
SCHEMAS = {
    "operation_work": f"{CASE} {WORK}",
    "latency_work": f"{CASE} trial {WORK} duration_ns",
    "frontier_summary": (
        f"{CASE} trial operation operations peak_queue resize_events total_shifted_elements "
        "total_copied_elements max_shifted_elements max_copied_elements "
        "mean_observed_latency_ns max_observed_latency_ns"
    ),
    "event_latency": f"{CASE} trial operation event total_copied_elements max_copied_elements {STATS}",
    "occupancy_latency": (
        f"{CASE} trial operation event occupancy_min occupancy_max "
        f"mean_shifted_elements max_shifted_elements {STATS}"
    ),
    "growth_comparison": f"{CASE} trial operation occupancy_before event {STATS}",
    "dequeue_correlations": (
        f"{CASE} trial samples occupancy_shift_r occupancy_latency_r shift_latency_r"
    ),
    "highest_latency": f"{CASE} trial rank {WORK} duration_ns",
}


def queue_state(queue):
    """Only read structural state. No memory or latency measurements here."""
    old_ring = getattr(queue, "_old_data", None)
    slots = None if queue.capacity is None else len(queue.data)
    if old_ring is not None:
        slots += len(old_ring)
    return queue.size, queue.capacity, slots, old_ring is not None


def event_name(resized, finished, copied, migrating):
    # Exclusive labels for summaries, while flags preserve overlapping events.
    if resized:
        return "growth"
    if finished:
        return "migration_end"
    if migrating:
        return "migration_copy" if copied else "migration_active"
    return "ordinary"


def trace_work(queue_class, trace, distances):
    queue = queue_class()
    rows = []
    occupancy = 0
    for index, (operation, value) in enumerate(trace):
        before, capacity_before, slots_before, migrating_before = queue_state(queue)
        shift_before = queue.shifted_elements
        copy_before = queue.copied_elements
        resize_before = queue.resize_events
        if operation == "enqueue":
            queue.enqueue(value)
            change = 1
        elif operation == "dequeue":
            if queue.dequeue() != value:
                raise ValueError(f"work replay FIFO mismatch at operation {index}")
            change = -1
        else:
            raise ValueError(f"unknown queue operation at index {index}: {operation}")
        after, capacity_after, slots_after, migrating_after = queue_state(queue)
        if before != occupancy or after != occupancy + change:
            raise ValueError(f"work replay occupancy mismatch at operation {index}")
        occupancy = after
        shifted = queue.shifted_elements - shift_before
        copied = queue.copied_elements - copy_before
        resized = queue.resize_events != resize_before
        started = not migrating_before and migrating_after
        finished = migrating_before and not migrating_after
        rows.append(dict(
            operation_index=index, operation=operation, value=value, depth=distances[value],
            occupancy_before=before, occupancy_after=after,
            capacity_before=capacity_before, capacity_after=capacity_after,
            reserved_slots_before=slots_before, reserved_slots_after=slots_after,
            shifted_elements=shifted, copied_elements=copied, resize_occurred=resized,
            migration_before=migrating_before, migration_after=migrating_after,
            migration_started=started, migration_finished=finished,
            event=event_name(resized, finished, copied, migrating_before or migrating_after),
        ))
    if not queue.is_empty():
        raise ValueError("BFS work trace did not drain")
    return rows


def join_latency(work, measured):
    """Join one case/queue/trial. Reject missing, duplicate or inconsistent rows."""
    if len(work) != len(measured):
        raise ValueError("work and latency record counts differ")
    joined = []
    for index, (row, sample) in enumerate(zip(work, measured)):
        operation_index, operation, value, before, after, duration = sample
        if (row["operation_index"] != index or
                (index, row["operation"], row["value"], row["occupancy_before"],
                 row["occupancy_after"]) != (operation_index, operation, value, before, after)):
            raise ValueError(f"work/latency alignment mismatch at operation {index}")
        joined.append(dict(row, duration_ns=duration))
    return joined


def pearson(xs, ys):
    if len(xs) < 2 or min(xs) == max(xs) or min(ys) == max(ys):
        return None
    return statistics.correlation(xs, ys)


def occupancy_bucket(size):
    if not size:
        return 0, 0
    lower = 1 << (size.bit_length() - 1)
    return lower, 2 * lower - 1


def frontier_summary(rows):
    durations = [row["duration_ns"] for row in rows if "duration_ns" in row]
    return {
        "operations": len(rows),
        "peak_queue": max((row["occupancy_after"] for row in rows), default=0),
        "resize_events": sum(row["resize_occurred"] for row in rows),
        "total_shifted_elements": sum(row["shifted_elements"] for row in rows),
        "total_copied_elements": sum(row["copied_elements"] for row in rows),
        "max_shifted_elements": max((row["shifted_elements"] for row in rows), default=0),
        "max_copied_elements": max((row["copied_elements"] for row in rows), default=0),
        "mean_observed_latency_ns": statistics.fmean(durations) if durations else None,
        "max_observed_latency_ns": max(durations, default=None),
    }


def write_analysis(writers, base, rows, summarize):
    events = defaultdict(list)
    buckets = defaultdict(list)
    enqueues_at_size = defaultdict(list)
    shifting_dequeues = []
    queue = base["queue"]
    for row in rows:
        operation, event = row["operation"], row["event"]
        events[operation, event].append(row)
        if queue == "LinkedListQueue" or (queue == "ShiftingArrayQueue" and operation == "dequeue"):
            buckets[operation, event, *occupancy_bucket(row["occupancy_before"])].append(row)
        if (queue in ("CircularArrayQueue", "IncrementalCircularArrayQueue") and
                operation == "enqueue" and event in ("growth", "ordinary")):
            enqueues_at_size[row["occupancy_before"], event].append(row)
        if queue == "ShiftingArrayQueue" and operation == "dequeue":
            shifting_dequeues.append(row)

    def latency(group):
        return summarize([row["duration_ns"] for row in group])

    for operation in ("enqueue", "dequeue", "all"):
        group = rows if operation == "all" else [row for row in rows if row["operation"] == operation]
        if group:
            writers["frontier_summary"].writerow(dict(
                base, operation=operation, **frontier_summary(group)))
    for (operation, event), group in sorted(events.items()):
        copies = [row["copied_elements"] for row in group]
        writers["event_latency"].writerow(dict(
            base, operation=operation, event=event, total_copied_elements=sum(copies),
            max_copied_elements=max(copies), **latency(group)))
    for (operation, event, lower, upper), group in sorted(buckets.items()):
        shifts = [row["shifted_elements"] for row in group]
        writers["occupancy_latency"].writerow(dict(
            base, operation=operation, event=event, occupancy_min=lower, occupancy_max=upper,
            mean_shifted_elements=statistics.fmean(shifts), max_shifted_elements=max(shifts),
            **latency(group)))
    for (size, event), group in sorted(enqueues_at_size.items()):
        # Report growth even if an exact-occupancy ordinary match does not exist.
        if (size, "growth") in enqueues_at_size:
            writers["growth_comparison"].writerow(dict(
                base, operation="enqueue", occupancy_before=size, event=event, **latency(group)))
    if queue == "ShiftingArrayQueue":
        sizes = [row["occupancy_before"] for row in shifting_dequeues]
        shifts = [row["shifted_elements"] for row in shifting_dequeues]
        durations = [row["duration_ns"] for row in shifting_dequeues]
        writers["dequeue_correlations"].writerow(dict(
            base, samples=len(sizes), occupancy_shift_r=pearson(sizes, shifts),
            occupancy_latency_r=pearson(sizes, durations), shift_latency_r=pearson(shifts, durations)))
    for rank, row in enumerate(sorted(rows, key=lambda row: -row["duration_ns"])[:5], 1):
        writers["highest_latency"].writerow(dict(base, rank=rank, **row))
