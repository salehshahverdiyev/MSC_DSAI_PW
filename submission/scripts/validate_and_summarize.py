"""Validate the final matrix and export compact summaries from its raw files."""
import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path

ROOT = Path("benchmarks/results/final")
TRIALS = set(range(1, 6))
KEYS = ("workload", "algorithm", "queue")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def key(row, columns=KEYS):
    return tuple(row[column] for column in columns)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name):
    with (MATRIX / f"{name}.csv").open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == bench.SCHEMAS[name].split(), f"schema: {name}")
        rows = list(reader)
    require(all(None not in row and all(value is not None for value in row.values())
                for row in rows), f"malformed {name}")
    return rows


def grouped(rows, columns):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row, columns)].append(row)
    return groups


def emit(name, rows):
    rows = list(rows)
    require(bool(rows), f"no output for {name}")
    with (SUMMARY / f"{name}.csv").open("x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def same_value(expected, saved):
    if expected is None:
        return saved == ""
    if isinstance(expected, bool):
        return str(expected) == saved
    if isinstance(expected, (float, int)):
        try:
            return math.isclose(expected, float(saved), rel_tol=1e-10, abs_tol=1e-8)
        except ValueError:
            return False
    return str(expected) == saved


def compare(expected, saved, context):
    require(set(expected) == set(saved), f"fields: {context}")
    for col, value in expected.items():
        require(same_value(value, saved[col]), f"{context} {col}: {value!r} != {saved[col]!r}")


def reference(graph, seeds):
    d = [-1] * len(graph)
    pending = deque(seeds)
    trace = [("enqueue", v) for v in seeds]
    for v in seeds:
        d[v] = 0
    while pending:
        v = pending.popleft()
        trace.append(("dequeue", v))
        for w in graph[v]:
            if d[w] < 0:
                d[w] = d[v] + 1
                trace.append(("enqueue", w))
                pending.append(w)
    return trace, d


FLAGS = {"resize_occurred", "migration_before", "migration_after", "migration_started",
         "migration_finished"}


def typed_work(row):
    result = {}
    for name in WORK.split():
        value = row[name]
        if name in INTS:
            result[name] = int(value) if value else None
        elif name in FLAGS:
            require(value in ("True", "False"), f"invalid flag {name}")
            result[name] = value == "True"
        else:
            result[name] = value
    return result


def verify_work(rows, operations, distances, queue):
    seen_capacity = 4 if queue != "LinkedListQueue" else None
    seen_slots = seen_capacity
    migrating = False
    require(len(rows) == len(operations), "work row count")
    for i, (row, op) in enumerate(zip(rows, operations)):
        require((row["operation_index"], row["operation"], row["value"], row["occupancy_before"])
                == (i, op["operation"], int(op["value"]), int(op["occupancy_before"])), "work trace alignment")
        require(row["depth"] == distances[row["value"]] >= 0, "BFS depth")
        before, after = row["occupancy_before"], row["occupancy_after"]
        enqueue = row["operation"] == "enqueue"
        require(after == before + (1 if enqueue else -1) and min(before, after) >= 0, "occupancy")
        require(row["capacity_before"] == seen_capacity and row["reserved_slots_before"] == seen_slots
                and row["migration_before"] == migrating, "continuous capacity/migration state")
        if seen_capacity is not None:
            growth = enqueue and before == seen_capacity
            require(row["resize_occurred"] == growth, "resize boundary")
            seen_capacity *= 2 if growth else 1
            require(row["capacity_after"] == seen_capacity >= after, "active capacity")
        else:
            growth = False
            require(not row["resize_occurred"] and row["capacity_after"] is None, "linked capacity")
        shifted = before - 1 if queue == "ShiftingArrayQueue" and not enqueue else 0
        require(row["shifted_elements"] == shifted, "shift delta")
        copied = row["copied_elements"]
        next_migration = row["migration_after"]
        require(row["migration_started"] == (not migrating and next_migration)
                and row["migration_finished"] == (migrating and not next_migration), "migration flags")
        if queue == "IncrementalCircularArrayQueue":
            require(copied in ((0, 1) if enqueue else (0,)), "incremental copy bound")
            require(not copied or (growth or migrating), "incremental copy while not migrating")
            require(row["migration_started"] == growth, "growth starts migration")
        else:
            require(not next_migration, "unexpected migration")
            require(copied == (before if growth else 0), "ordinary growth copy count")
        migrating = next_migration
        seen_slots = seen_capacity + seen_capacity // 2 if migrating else seen_capacity
        require(row["reserved_slots_after"] == seen_slots, "reserved array slots")
    require(not migrating and rows[-1]["occupancy_after"] == 0, "final state")


class Collector:
    def __init__(self):
        self.rows = []

    def writerow(self, row):
        self.rows.append(row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=Path("benchmarks/results/final"))
    parser.add_argument("--output-dir", type=Path, required=True,
                        help="fresh directory for regenerated summaries")
    args = parser.parse_args()
    global ROOT, MATRIX, SUMMARY, bench, WORK, INTS, frontier_summary, write_analysis
    ROOT = args.run_dir.resolve()
    MATRIX, SUMMARY = ROOT / "matrix", args.output_dir.resolve()
    if SUMMARY.exists():
        parser.error("--output-dir must be fresh")
    sys.path.insert(0, str(ROOT / "source-snapshot"))
    from t10 import benchmark as bench
    from t10.frontier import WORK, frontier_summary, write_analysis
    INTS = set(WORK.split()) - FLAGS - {"operation", "event"}
    config = json.loads((MATRIX / "metadata.json").read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / "source-manifest.json").read_text(encoding="utf-8"))
    require((ROOT / "matrix.exit.txt").read_text(encoding="utf-8-sig").strip() == "0", "nonzero benchmark exit")
    require(not config["skipped"] and not read("skipped"), "skipped workloads")
    params = config["parameters"]
    require(params["repetitions"] == 5 and params["warmups"] == 2
            and set(params["modes"]) == set(bench.MODES)
            and set(params["algorithms"]) == set(bench.ALGORITHMS)
            and set(params["queues"]) == set(bench.QUEUES), "experimental settings")
    require(config["git_commit"] == manifest["head"], "git HEAD")
    for filename, digest in manifest["files"].items():
        require(sha(ROOT / "source-snapshot" / filename) == digest, filename)
    for filename, digest in config["source_sha256"].items():
        require(digest == manifest["files"][Path(filename).as_posix()], f"source hash {filename}")
    require(set(config["datasets"]) == set(bench.DATASETS), "dataset coverage")
    for dataset in config["datasets"].values():
        name = dataset["path"]
        require(sha(Path(name)) == dataset["sha256"] == manifest["datasets"][name], name)

    synthetic = {name.lower().replace(" ", "-"): (g, single, multi, None)
                 for name, g, single, multi in bench.synthetic_workloads()}
    names = set(synthetic) | set(bench.DATASETS)
    cases = {key(row, KEYS[:2]): row for row in config["cases"]}
    expected_cases = {(name, a) for name in names for a in bench.ALGORITHMS}
    expected_keys = {(*case, queue) for case in expected_cases for queue in bench.QUEUES}
    require(len(config["cases"]) == 28 and set(cases) == expected_cases, "case matrix")
    operations = grouped(read("operations"), KEYS[:2])
    observations = grouped(read("operation_work"), KEYS)
    latencies = grouped(read("operation_latency"), (*KEYS, "trial"))
    joined = grouped(read("latency_work"), (*KEYS, "trial"))
    require(set(operations) == expected_cases and set(observations) == expected_keys, "raw matrix")
    expected_trials = {(*k, str(t)) for k in expected_keys for t in TRIALS}
    require(set(latencies) == set(joined) == expected_trials, "latency trial matrix")
    for name, case, error in bench.select_workloads(sorted(names), synthetic):
        require(error is None, str(error))
        graph, single, multi, dataset = case
        if dataset is not None:
            saved = config["datasets"][name]
            require(all(saved[field] == dataset[field] for field in ("rows", "edges", "vertices")),
                    f"dataset metadata: {name}")
        for alg, seeds in (("single", (single,)), ("multi", multi)):
            source = single if alg == "single" else list(multi)
            meta = cases[name, alg]
            trace, distances = reference(graph, seeds)
            digest = hashlib.sha256(json.dumps(trace).encode()).hexdigest()
            ops = operations[name, alg]
            require(trace == [(r["operation"], int(r["value"])) for r in ops], "independent deque trace")
            occupancy = peak = 0
            for i, r in enumerate(ops):
                require(i == int(r["operation_index"]) and occupancy == int(r["occupancy_before"]),
                        "shared trace index/occupancy")
                occupancy += 1 if r["operation"] == "enqueue" else -1
                peak = max(peak, occupancy)
            require(meta["sources"] == source and meta["trace_sha256"] == digest
                    and meta["operations"] == len(trace) and meta["visited"] == len(trace) // 2
                    and meta["peak_queue"] == peak and meta["vertices"] == len(graph)
                    and meta["adjacency_entries"] == sum(map(len, graph)), "case metadata")
            for queue in bench.QUEUES:
                case_key = (name, alg, queue)
                raw = observations[case_key]
                typed = [typed_work(r) for r in raw]
                verify_work(typed, ops, distances, queue)
                replay, stats = bench.ALGORITHMS[alg](graph, single if alg == "single" else multi,
                                                       bench.QUEUES[queue], with_stats=True)
                require(replay == distances and stats["visited"] == [v for op, v in trace if op == "dequeue"]
                        and stats["peak"] == peak, "independent BFS agreement")
                for trial in sorted(TRIALS):
                    trial_key = (*case_key, str(trial))
                    indexed = {int(r["operation_index"]): r for r in latencies[trial_key]}
                    require(len(indexed) == len(latencies[trial_key]) == len(raw) == len(joined[trial_key]),
                            "trial operation coverage")
                    for index, (work, row) in enumerate(zip(raw, joined[trial_key])):
                        require(key(row, (*KEYS, "trial")) == trial_key
                                and all(row[k] == v for k, v in work.items()), "joined work content")
                        sample = indexed[index]
                        require(row["operation_index"] == sample["operation_index"]
                                and row["operation"] == sample["operation"]
                                and int(row["duration_ns"]) == int(sample["duration_ns"]) >= 0,
                                "joined latency content")
    print("Independent BFS, workload hashes, work and latency alignment verified.", flush=True)

    timing = grouped(read("timing_trials"), (*KEYS, "experiment"))
    timing_summaries = grouped(read("timing_summary"), (*KEYS, "experiment"))
    experiments = {"mixed", "enqueue_batch", "dequeue_batch", "bfs"}
    expected_timing = {(*case, experiment) for case in expected_keys for experiment in experiments}
    require(set(timing) == set(timing_summaries) == expected_timing, "timing matrix")
    traced = grouped(read("traced_memory"), KEYS)
    traced_summaries = grouped(read("traced_summary"), KEYS)
    require(set(traced) == set(traced_summaries) == expected_keys, "traced memory matrix")
    snapshots = grouped(read("structural_memory"), KEYS)
    control_keys = {("controlled", "", q) for q in bench.QUEUES}
    require(set(snapshots) == expected_keys | control_keys, "structural memory matrix")
    for case_key, rows in snapshots.items():
        state = observations.get(case_key)
        for row in rows:
            live, size, history = (int(row[k]) for k in
                                   ("live_elements", "structural_memory_bytes", "history_list_bytes"))
            slots = row["reserved_array_slots"]
            require(0 <= live and 0 < history < size and row["trial"] == "1", "structural row")
            require((slots == "") if case_key[-1] == "LinkedListQueue" else int(slots) >= live,
                    "reserved slots")
            require(same_value(size / live if live else None, row["structural_bytes_per_live_element"]),
                    "bytes per element")
            if state is not None:
                index = int(row["operation_index"])
                if index >= 0:
                    work = state[index]
                    require(row["live_elements"] == work["occupancy_after"]
                            and slots == work["reserved_slots_after"], "memory/work alignment")
                    if row["event"] in ("growth", "migration_end"):
                        flag = "resize_occurred" if row["event"] == "growth" else "migration_finished"
                        require(work[flag] == "True", "memory boundary")
                else:
                    require(live == 0 and row["event"] in ("initial", "peak"), "initial memory")
        for event in ("initial", "peak", "drained"):
            require(sum(r["event"] == event for r in rows) == 1, "memory landmarks")
        require(next(r for r in rows if r["event"] == "drained")["live_elements"] == "0", "drained occupancy")
        if state is not None:
            for event, flag in (("growth", "resize_occurred"), ("migration_end", "migration_finished")):
                require({int(r["operation_index"]) for r in rows if r["event"] == event}
                        == {int(r["operation_index"]) for r in state if r[flag] == "True"},
                        "all memory boundaries recorded")

    SUMMARY.mkdir()
    latency_summary = grouped(read("latency_summary"), (*KEYS, "trial"))
    categories = ("frontier_summary", "event_latency", "occupancy_latency", "growth_comparison",
                  "dequeue_correlations", "highest_latency")
    saved_analysis = {name: grouped(read(name), (*KEYS, "trial")) for name in categories}
    required_keys = {name: set() for name in categories}
    pooled, pooled_events, compact, structural = [], [], [], []
    for case_key in sorted(expected_keys):
        base = dict(zip(KEYS, case_key))
        workload, alg, queue = case_key
        work = observations[case_key]
        meta = cases[workload, alg]
        row = dict(base, vertices=meta["vertices"], adjacency_entries=meta["adjacency_entries"],
                   visited=meta["visited"], trials=5)
        for experiment in sorted(experiments):
            entry_key = (*case_key, experiment)
            trials = timing[entry_key]
            saved = timing_summaries[entry_key]
            require({int(r["trial"]) for r in trials} == TRIALS and len(trials) == 5 and len(saved) == 1,
                    "timing trials")
            count = meta["operations"] if experiment in ("bfs", "mixed") else meta["visited"]
            values = []
            for r in trials:
                duration = int(r["duration_ns"])
                require(duration >= 0 and int(r["operation_count"]) == count, "batch duration/count")
                per = None if experiment == "bfs" else duration / count
                require(same_value(per, r["ns_per_operation"]), "per-operation timing")
                values.append(duration if per is None else per)
            stats = bench.summarize(values)
            compare(dict(base, experiment=experiment, operation_count=count, **stats), saved[0], entry_key)
            unit = "ns" if experiment == "bfs" else "ns_per_op"
            row[f"{experiment}_mean_{unit}"] = stats["mean_ns"]
            row[f"{experiment}_trial_sd_{unit}"] = stats["stdev_ns"]

        allocation = traced[case_key]
        require({int(r["trial"]) for r in allocation} == TRIALS and len(allocation) == 5
                and len(traced_summaries[case_key]) == 1, "traced trials")
        referenced, peaks = [], []
        for r in allocation:
            current, peak = int(r["retained_memory_bytes"]), int(r["peak_memory_bytes"])
            require(0 <= current <= peak and int(r["operation_count"]) == meta["operations"], "traced bytes")
            referenced.append(current)
            peaks.append(peak)
        expected = dict(base, samples=5, mean_retained_memory_bytes=statistics.fmean(referenced),
                        stdev_retained_memory_bytes=statistics.stdev(referenced),
                        mean_peak_memory_bytes=statistics.fmean(peaks),
                        stdev_peak_memory_bytes=statistics.stdev(peaks), max_peak_memory_bytes=max(peaks))
        compare(expected, traced_summaries[case_key][0], case_key)
        row["traced_peak_mean_bytes"] = expected["mean_peak_memory_bytes"]
        row["traced_peak_max_bytes"] = expected["max_peak_memory_bytes"]
        peak, drained = [next(r for r in snapshots[case_key] if r["event"] == event)
                         for event in ("peak", "drained")]
        row["structural_peak_bytes"] = peak["structural_memory_bytes"]
        row["live_at_structural_peak"] = peak["live_elements"]
        row["structural_drained_bytes"] = drained["structural_memory_bytes"]
        typed = [typed_work(r) for r in work]
        row.update({k: v for k, v in frontier_summary(typed).items() if "latency" not in k})
        pooled_trials = defaultdict(list)
        for trial in sorted(TRIALS):
            trial_key = (*case_key, str(trial))
            distributions = defaultdict(list)
            rows = []
            for work_row, saved_row in zip(typed, joined[trial_key]):
                duration = int(saved_row["duration_ns"])
                operation, event = work_row["operation"], work_row["event"]
                distributions[operation].append(duration)
                pooled_trials[operation, event].append(duration)
                pooled_trials[operation, "all"].append(duration)
                rows.append(dict(work_row, duration_ns=duration))
            saved_latency = latency_summary[trial_key]
            require({r["operation"] for r in saved_latency} == {"enqueue", "dequeue"}
                    and len(saved_latency) == 2, "per-operation latency summaries")
            for r in saved_latency:
                operation = r["operation"]
                compare(dict(base, trial=trial, operation=operation,
                             **bench.summarize(distributions[operation])), r, trial_key)
            collectors = {name: Collector() for name in categories}
            write_analysis(collectors, dict(base, trial=trial), rows, bench.summarize)
            for name, collector in collectors.items():
                actual = saved_analysis[name].get(trial_key, [])
                require(len(actual) == len(collector.rows), f"aggregate count {name} {trial_key}")
                if actual:
                    required_keys[name].add(trial_key)
                for generated, saved in zip(collector.rows, actual):
                    compare(generated, saved, (name, trial_key))
        for (operation, event), samples in sorted(pooled_trials.items()):
            result = dict(base, operation=operation, **bench.summarize(samples))
            if event == "all":
                pooled.append(result)
            else:
                pooled_events.append(dict(result, event=event))
        compact.append(row)

        # The benchmark saves peaks and boundaries, which do not necessarily
        # share an occupancy across representations. Replay once to snapshot
        # identical operation indexes at the first hit of each chosen level.
        queue_instance = bench.QUEUES[queue]()
        targets = {n for n in (1, 4, 5, 16, 17, 64, 65, 256, meta["peak_queue"])
                   if n <= meta["peak_queue"]}
        for work_row in typed:
            if work_row["operation"] == "enqueue":
                queue_instance.enqueue(work_row["value"])
            else:
                require(queue_instance.dequeue() == work_row["value"], "memory replay FIFO")
            live = queue_instance.size
            if live in targets:
                sample = bench.structural_memory(queue_instance)
                require(sample["reserved_array_slots"] == work_row["reserved_slots_after"],
                        "matched occupancy memory slots")
                structural.append(dict(
                    base, operation_index=work_row["operation_index"], **sample))
                targets.remove(live)
            if not targets:
                break
    require(set(latency_summary) == expected_trials, "latency summary matrix")
    for name, keys in required_keys.items():
        require(set(saved_analysis[name]) == keys, f"unexpected summary keys: {name}")

    emit("case_queue_summary", compact)
    emit("pooled_operation_latency", pooled)
    emit("pooled_event_latency", pooled_events)
    emit("controlled_occupancy_memory", (row for k in sorted(control_keys) for row in snapshots[k]))
    matched = grouped(structural, ("workload", "algorithm", "live_elements"))
    require(all({row["queue"] for row in rows} == set(bench.QUEUES)
                and len({row["operation_index"] for row in rows}) == 1 for rows in matched.values()),
            "matched occupancy across queues")
    emit("matched_bfs_occupancy_memory", structural)
    for name in categories:
        if name in ("dequeue_correlations", "growth_comparison"):
            emit(name, (row for k in sorted(saved_analysis[name]) for row in saved_analysis[name][k]))
    validation = {
        "status": "passed", "cases": len(expected_cases), "combinations": len(expected_keys),
        "queue_case_trials": len(expected_trials), "timing_trials": sum(map(len, timing.values())),
        "latency_rows": sum(map(len, latencies.values())), "operation_work_rows": sum(map(len, observations.values())),
        "traced_trials": sum(map(len, traced.values())), "structural_rows": sum(map(len, snapshots.values())),
        "matched_occupancy_rows": len(structural),
        "checks": ["source and dataset hashes", "independent deque reference and exact traversal",
                   "complete CSV schemas, keys and trial counts", "raw timing and latency ranges",
                   "counter deltas and structural boundary agreement",
                   "recomputed timing, traced memory, latency and frontier summaries"],
    }
    (SUMMARY / "validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    print(json.dumps(validation, indent=2))


if __name__ == "__main__":
    main()
