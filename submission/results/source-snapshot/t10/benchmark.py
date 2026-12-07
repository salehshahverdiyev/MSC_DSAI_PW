"""Reproducible timing and memory experiments for the T10 queues."""
import argparse
import csv
import gc
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import tracemalloc
from collections import defaultdict, deque
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import get_clock_info, perf_counter_ns

from .bfs import bfs, multi_source_bfs
from .frontier import SCHEMAS as FRONTIER_SCHEMAS
from .frontier import frontier_summary, join_latency, trace_work, write_analysis
from .graph import load_brainlinks, load_email_eu_core
from .queues import BASELINE_QUEUES, IncrementalCircularArrayQueue, LinkedListQueue
from .workloads import EMAIL_EU_CORE_PATH, directed_sources, synthetic_workloads


ALGORITHMS = {"single": bfs, "multi": multi_source_bfs}
QUEUES = {cls.__name__: cls for cls in BASELINE_QUEUES}
DEFAULT_MODES = ("batch", "bfs", "latency", "memory", "traced")
MODES = (*DEFAULT_MODES, "frontier")
DATASETS = {
    "snap": (EMAIL_EU_CORE_PATH, load_email_eu_core),
    "brainlinks": (Path("brainlinks.dat"), lambda path: load_brainlinks(path, 10**9)),
}
LEVELS = (0, 4, 5, 8, 9, 16, 17, 64, 65, 256)


def select_workloads(names, synthetic):
    for name in names:
        if name in synthetic:
            yield name, synthetic[name], None
            continue
        path, loader = DATASETS[name]
        try:
            graph, metadata = loader(path)
        except (OSError, ValueError) as error:
            yield name, None, str(error)
            continue
        single, multi = directed_sources(graph)
        yield name, (graph, single, multi, metadata), None


def capture_trace(algorithm, graph, start):
    operations = []

    class RecordingQueue:
        def __init__(self):
            self.items = deque()

        def enqueue(self, value):
            operations.append(("enqueue", value))
            self.items.append(value)

        def dequeue(self):
            value = self.items.popleft()
            operations.append(("dequeue", value))
            return value

        def is_empty(self):
            return not self.items

    expected = algorithm(graph, start, RecordingQueue)
    return tuple(operations), expected


def check_trace(queue_class, trace):
    queue = queue_class()
    for operation, value in trace:
        if operation == "enqueue":
            queue.enqueue(value)
        elif queue.dequeue() != value:
            raise ValueError(f"{queue_class.__name__} produced a different FIFO result")
    if not queue.is_empty():
        raise ValueError(f"{queue_class.__name__} did not drain")


def replay(queue, trace):
    enqueue, dequeue = queue.enqueue, queue.dequeue
    for operation, value in trace:
        if operation == "enqueue":
            enqueue(value)
        else:
            dequeue()


def enqueue_batch(queue, values):
    enqueue = queue.enqueue
    for value in values:
        enqueue(value)


def dequeue_batch(queue, values):
    dequeue = queue.dequeue
    for _ in values:
        dequeue()


@contextmanager
def gc_disabled():
    enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if enabled:
            gc.enable()


def time_call(function, *args):
    start = perf_counter_ns()
    function(*args)
    return perf_counter_ns() - start


def percentile(ordered, fraction):
    """Linear interpolation at (n-1)*fraction in a sorted nonempty sample."""
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def summarize(values):
    ordered = sorted(values)
    return {
        "samples": len(ordered),
        "mean_ns": statistics.fmean(ordered),
        "stdev_ns": statistics.stdev(ordered) if len(ordered) > 1 else None,
        "median_ns": percentile(ordered, .5),
        "p95_ns": percentile(ordered, .95),
        "p99_ns": percentile(ordered, .99),
        "max_ns": ordered[-1],
    }


def structural_memory(queue):
    """Shallow container bytes, excluding payloads and referenced scalar values."""
    size = sys.getsizeof(queue) + sys.getsizeof(vars(queue))
    slots = None
    if isinstance(queue, LinkedListQueue):
        node = queue.head
        while node is not None:
            size += sys.getsizeof(node) + sys.getsizeof(vars(node))
            node = node.next
    else:
        size += sys.getsizeof(queue.data)
        slots = len(queue.data)
        if isinstance(queue, IncrementalCircularArrayQueue) and queue._old_data is not None:
            size += sys.getsizeof(queue._old_data)
            slots += len(queue._old_data)
    history = sys.getsizeof(queue.capacity_history)
    size += history
    return {
        "live_elements": queue.size,
        "reserved_array_slots": slots,
        "structural_memory_bytes": size,
        "history_list_bytes": history,
        "structural_bytes_per_live_element": size / queue.size if queue.size else None,
    }


def memory_samples(queue_class, trace, controlled=False):
    """Sample every post-operation state, retaining boundaries and the peak."""
    queue = queue_class()
    initial = structural_memory(queue)
    peak, peak_index = initial, -1
    rows = [("initial", -1, initial)]
    for index, (operation, value) in enumerate(trace):
        old_resizes = queue.resize_events
        migrating = getattr(queue, "_old_data", None) is not None
        if operation == "enqueue":
            queue.enqueue(value)
        else:
            queue.dequeue()
        sample = structural_memory(queue)
        if sample["structural_memory_bytes"] > peak["structural_memory_bytes"]:
            peak, peak_index = sample, index
        if queue.resize_events != old_resizes:
            rows.append(("growth", index, sample))
        if migrating and getattr(queue, "_old_data", None) is None:
            rows.append(("migration_end", index, sample))
        if controlled and operation == "enqueue" and queue.size in LEVELS:
            rows.append(("occupancy", index, sample))
    rows.extend([("peak", peak_index, peak), ("drained", len(trace) - 1, structural_memory(queue))])
    return rows


def traced_memory(queue_class, trace):
    """Trace replay allocations including queue construction and transient lists."""
    if tracemalloc.is_tracing():
        raise RuntimeError("traced replay requires tracemalloc to be inactive")
    tracemalloc.start(1)
    try:
        queue = queue_class()
        replay(queue, trace)
        retained, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return retained, peak


def measure_latency(queue, trace, observed=None):
    enqueue, dequeue = queue.enqueue, queue.dequeue
    collected = {"enqueue": [], "dequeue": []}
    for index, (operation, value) in enumerate(trace):
        if observed is not None:
            before = queue.size
        if operation == "enqueue":
            start = perf_counter_ns()
            enqueue(value)
            duration = perf_counter_ns() - start
        else:
            start = perf_counter_ns()
            value = dequeue()
            duration = perf_counter_ns() - start
        # Recording is outside the individual stopwatch interval.
        collected[operation].append((index, duration))
        if observed is not None:
            observed.append((index, operation, value, before, queue.size, duration))
    return collected


BASE = "workload algorithm queue trial"
SCHEMAS = {
    "timing_trials": BASE + " experiment operation_count duration_ns ns_per_operation",
    "timing_summary": "workload algorithm queue experiment operation_count " +
                      "samples mean_ns stdev_ns median_ns p95_ns p99_ns max_ns",
    "operation_latency": BASE + " operation_index operation duration_ns",
    "latency_summary": BASE + " operation samples mean_ns stdev_ns median_ns p95_ns p99_ns max_ns",
    "operations": "workload algorithm operation_index operation value occupancy_before",
    "structural_memory": BASE + " event operation_index live_elements reserved_array_slots "
                         "structural_memory_bytes history_list_bytes structural_bytes_per_live_element",
    "traced_memory": BASE + " operation_count retained_memory_bytes peak_memory_bytes",
    "traced_summary": "workload algorithm queue samples mean_retained_memory_bytes "
                      "stdev_retained_memory_bytes mean_peak_memory_bytes "
                      "stdev_peak_memory_bytes max_peak_memory_bytes",
    "skipped": "workload reason",
    **FRONTIER_SCHEMAS,
}


def write_trace(writer, workload, algorithm, trace):
    occupancy = 0
    for index, (operation, value) in enumerate(trace):
        writer.writerow(dict(workload=workload, algorithm=algorithm, operation_index=index,
                             operation=operation, value=value, occupancy_before=occupancy))
        occupancy += 1 if operation == "enqueue" else -1


def run_case(writers, args, name, graph, algorithm_name, start):
    algorithm = ALGORITHMS[algorithm_name]
    trace, expected = capture_trace(algorithm, graph, start)
    values = tuple(value for operation, value in trace if operation == "enqueue")
    occupancy = peak_queue = 0
    for operation, _ in trace:
        occupancy += 1 if operation == "enqueue" else -1
        peak_queue = max(peak_queue, occupancy)
    write_trace(writers["operations"], name, algorithm_name, trace)
    timings = defaultdict(list)
    traced = defaultdict(list)
    work = {}
    for queue_class in args.queues:
        check_trace(queue_class, trace)
        if algorithm(graph, start, queue_class) != expected:
            raise ValueError(f"{queue_class.__name__} returned different BFS distances")
        if "frontier" in args.modes:
            queue = queue_class.__name__
            rows = trace_work(queue_class, trace, expected)
            if rows != trace_work(queue_class, trace, expected):
                raise ValueError(f"{queue} work trace differs across fresh instances")
            work[queue_class] = rows
            base = dict(workload=name, algorithm=algorithm_name, queue=queue)
            writers["operation_work"].writerows(dict(base, **row) for row in rows)
            if "latency" not in args.modes:
                writers["frontier_summary"].writerow(dict(
                    base, trial=None, operation="all", **frontier_summary(rows)))

    for run in range(args.warmups + args.repetitions):
        trial = run - args.warmups + 1
        offset = run % len(args.queues)
        for cls in args.queues[offset:] + args.queues[:offset]:
            base = dict(workload=name, algorithm=algorithm_name, queue=cls.__name__, trial=trial)
            measurements = []
            with gc_disabled():
                if "batch" in args.modes:
                    queue = cls()
                    measurements.append(("mixed", len(trace), time_call(replay, queue, trace)))
                    queue = cls()
                    measurements.append(("enqueue_batch", len(values), time_call(enqueue_batch, queue, values)))
                    queue = cls()
                    enqueue_batch(queue, values)
                    measurements.append(("dequeue_batch", len(values), time_call(dequeue_batch, queue, values)))
                if "bfs" in args.modes:
                    measurements.append(("bfs", len(trace), time_call(algorithm, graph, start, cls)))
            if trial <= 0:
                with gc_disabled():
                    if "latency" in args.modes:
                        measure_latency(cls(), trace)
                    if "traced" in args.modes:
                        traced_memory(cls, trace)
                continue
            for experiment, count, duration in measurements:
                per_op = duration / count if experiment != "bfs" else None
                writers["timing_trials"].writerow(dict(
                    base, experiment=experiment, operation_count=count,
                    duration_ns=duration, ns_per_operation=per_op))
                timings[cls.__name__, experiment, count].append(duration if per_op is None else per_op)
            if "latency" in args.modes:
                observed = [] if cls in work else None
                with gc_disabled():
                    samples = measure_latency(cls(), trace, observed)
                if observed is not None:
                    joined = join_latency(work[cls], observed)
                    writers["latency_work"].writerows(dict(base, **row) for row in joined)
                    write_analysis(writers, base, joined, summarize)
                for operation, records in samples.items():
                    writers["operation_latency"].writerows(
                        dict(base, operation_index=index, operation=operation, duration_ns=duration)
                        for index, duration in records
                    )
                    durations = [duration for _, duration in records]
                    writers["latency_summary"].writerow(dict(base, operation=operation, **summarize(durations)))
            if trial == 1 and "memory" in args.modes:
                write_memory(writers["structural_memory"], base, cls, trace)
            if "traced" in args.modes:
                with gc_disabled():
                    retained, peak = traced_memory(cls, trace)
                traced[cls.__name__].append((retained, peak))
                writers["traced_memory"].writerow(dict(
                    base, operation_count=len(trace), retained_memory_bytes=retained,
                    peak_memory_bytes=peak))

    for (queue, experiment, count), samples in timings.items():
        writers["timing_summary"].writerow(dict(
            workload=name, algorithm=algorithm_name, queue=queue,
            experiment=experiment, operation_count=count, **summarize(samples)))
    for queue, records in traced.items():
        retained, peaks = zip(*records)
        writers["traced_summary"].writerow(dict(
            workload=name, algorithm=algorithm_name, queue=queue, samples=len(records),
            mean_retained_memory_bytes=statistics.fmean(retained),
            stdev_retained_memory_bytes=statistics.stdev(retained) if len(records) > 1 else None,
            mean_peak_memory_bytes=statistics.fmean(peaks),
            stdev_peak_memory_bytes=statistics.stdev(peaks) if len(records) > 1 else None,
            max_peak_memory_bytes=max(peaks)))
    return {"workload": name, "algorithm": algorithm_name, "sources": start,
            "vertices": len(graph), "adjacency_entries": sum(map(len, graph)),
            "operations": len(trace), "visited": len(values), "peak_queue": peak_queue,
            "trace_sha256": hashlib.sha256(json.dumps(trace).encode()).hexdigest()}


def write_memory(writer, base, cls, trace, controlled=False):
    for event, index, sample in memory_samples(cls, trace, controlled):
        writer.writerow(dict(base, event=event, operation_index=index, **sample))


def git_info(*args):
    try:
        return subprocess.check_output(
            ["git", "--no-optional-locks", *args], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def split_csv(value):
    return list(dict.fromkeys(part.strip() for part in value.split(",") if part.strip()))


def parse_args(argv, synthetic):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workloads", help="comma-separated workload slugs or all")
    parser.add_argument("--queues", default="all", help="comma-separated class names or all")
    parser.add_argument("--algorithms", default="single,multi")
    parser.add_argument("--modes", default=",".join(DEFAULT_MODES))
    parser.add_argument("--repetitions", type=int)
    parser.add_argument("--warmups", type=int)
    parser.add_argument("--output-dir", type=Path, default=Path("benchmarks/results/t10"))
    parser.add_argument("--quick", action="store_true", help="default to Path 256 and one trial")
    names = list(synthetic) + list(DATASETS)
    parser.add_argument("--list", action="store_true", help="list workload slugs and queue names")
    args = parser.parse_args(argv)
    if args.list:
        print("Workloads:", ", ".join(names))
        print("Queues:", ", ".join(QUEUES))
        return None
    for attr, allowed, default in (
        ("workloads", names, "path-256" if args.quick else "all"),
        ("queues", QUEUES, "all"),
        ("algorithms", ALGORITHMS, "single,multi"),
        ("modes", MODES, ",".join(MODES)),
    ):
        value = getattr(args, attr) if getattr(args, attr) is not None else default
        selected = list(allowed) if value == "all" else split_csv(value)
        if not selected or any(item not in allowed for item in selected):
            parser.error(f"invalid --{attr}: {value}; choose from {', '.join(allowed)}")
        setattr(args, attr, selected)
    args.queues = [QUEUES[name] for name in args.queues]
    if args.repetitions is None:
        args.repetitions = 1 if args.quick else 5
    if args.warmups is None:
        args.warmups = 0 if args.quick else 1
    if args.repetitions < 1 or args.warmups < 0:
        parser.error("repetitions must be positive and warmups nonnegative")
    return args


def main(argv=None):
    synthetic = {name.lower().replace(" ", "-"): (graph, single, multi, None)
                 for name, graph, single, multi in synthetic_workloads()}
    args = parse_args(argv, synthetic)
    if args is None:
        return 0
    output = args.output_dir
    status = git_info("status", "--porcelain")
    clock = get_clock_info("perf_counter")
    metadata = {
        "python_version": platform.python_version(), "implementation": platform.python_implementation(),
        "os": platform.platform(), "processor": platform.processor() or platform.machine(),
        "git_commit": git_info("rev-parse", "HEAD"), "git_dirty": bool(status) if status is not None else None,
        "git_status": status, "timer": clock.implementation, "timer_resolution_seconds": clock.resolution,
        "parameters": {**vars(args), "queues": [cls.__name__ for cls in args.queues],
                       "output_dir": str(output)},
        "datasets": {}, "cases": [], "skipped": [],
        "frontier_alignment": "same invocation and trace; fresh work replays checked for equality"
        if "frontier" in args.modes else None,
        "source_sha256": {str(path): checksum(path) for path in sorted(Path("t10").glob("*.py"))},
        "gc_policy": "cyclic GC disabled during timing and traced replay",
        "queue_order": "rotate left by zero-based run index including warmups",
    }
    output.mkdir(parents=True, exist_ok=True)
    if any((output / filename).exists()
           for filename in ["metadata.json", *[f"{name}.csv" for name in SCHEMAS]]):
        raise SystemExit(f"Use a fresh output directory: {output}")
    with ExitStack() as stack:
        writers = {}
        for name, columns in SCHEMAS.items():
            stream = stack.enter_context((output / f"{name}.csv").open("x", newline="", encoding="utf-8"))
            writers[name] = csv.DictWriter(stream, fieldnames=columns.split())
            writers[name].writeheader()
        for name, case, reason in select_workloads(args.workloads, synthetic):
            if reason is not None:
                writers["skipped"].writerow(dict(workload=name, reason=reason))
                metadata["skipped"].append({"workload": name, "reason": reason})
                print(f"Skipped {name}: {reason}")
                continue
            graph, single, multi, dataset = case
            if dataset is not None:
                path, _ = DATASETS[name]
                metadata["datasets"][name] = {
                    "path": str(path), "sha256": checksum(path), "vertices": dataset["vertices"],
                    "edges": dataset["edges"], "rows": dataset["rows"],
                    "single_original_id": dataset["labels"][single],
                    "multi_original_ids": [dataset["labels"][vertex] for vertex in multi],
                }
            for algorithm in args.algorithms:
                start = single if algorithm == "single" else multi
                result = run_case(writers, args, name, graph, algorithm, start)
                metadata["cases"].append(result)
                print(f"{name} {algorithm}: {result['visited']} visited, {result['operations']} queue operations")
        if "memory" in args.modes:
            values = range(max(LEVELS))
            trace = tuple(("enqueue", value) for value in values) + tuple(("dequeue", value) for value in values)
            for cls in args.queues:
                base = dict(workload="controlled", algorithm="", queue=cls.__name__, trial=1)
                write_memory(writers["structural_memory"], base, cls, trace, controlled=True)
    with (output / "metadata.json").open("x", encoding="utf-8") as stream:
        json.dump(metadata, stream, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
