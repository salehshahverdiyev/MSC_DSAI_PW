"""Generate Phase 6 figures from the validated Phase 5 results."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path


QUEUES = {
    "ShiftingArrayQueue": ("Shifting array", "#A23C00"),
    "LinkedListQueue": ("Linked list", "#20745E"),
    "CircularArrayQueue": ("Circular doubling", "#2562A6"),
    "IncrementalCircularArrayQueue": ("Incremental circular", "#8B3D92"),
}
CIRCULAR = tuple(QUEUES)[2:]
ALGORITHMS = ("single", "multi")
SYNTHETIC = {
    "Path": ("path-256", "path-1024", "path-4096"),
    "Star": ("star-256", "star-1024", "star-4096"),
    "Binary tree": ("binary-tree-256", "binary-tree-1024", "binary-tree-4096"),
    "Grid": ("grid-16x16", "grid-32x32", "grid-64x64"),
}
REAL = {"snap": "SNAP email-Eu-core", "brainlinks": "Brainlinks (supplementary simulation)"}
TIMELINES = ("star-4096", "brainlinks")
SHIFT_CASES = ("path-4096", "star-4096", "snap", "brainlinks")
SYMBOLS = {"median_ns": "o", "p99_ns": "s", "max_ns": "D"}


def csv_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        yield from csv.DictReader(stream)


def index_rows(rows, fields):
    result = {}
    for row in rows:
        key = tuple(row[field] for field in fields)
        if key in result:
            raise ValueError(f"Duplicate key: {key}")
        result[key] = row
    return result


def latency_selection(path):
    """Stream one pass; retain only the requested columns and cases."""
    timelines, shifts = defaultdict(list), defaultdict(list)
    for row in csv_rows(path):
        workload, queue = row["workload"], row["queue"]
        if row["algorithm"] != "single":
            continue
        if workload in TIMELINES and queue in CIRCULAR and row["trial"] == "1":
            columns = ("operation_index", "occupancy_after", "duration_ns", "copied_elements",
                       "reserved_slots_after", "capacity_after")
            timelines[workload, queue].append(
                (*map(lambda col: int(row[col]), columns),
                 row["resize_occurred"] == "True", row["migration_finished"] == "True")
            )
        if workload in SHIFT_CASES and queue == "ShiftingArrayQueue" and row["operation"] == "dequeue":
            shifts[workload].append(tuple(int(row[col]) for col in
                                          ("occupancy_before", "shifted_elements", "duration_ns")))
    for (workload, queue), rows in timelines.items():
        rows.sort()
        if [row[0] for row in rows] != list(range(len(rows))):
            raise ValueError(f"Incomplete timeline: {workload}/{queue}")
    return timelines, shifts


def maximum_exceptions(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["workload"], row["algorithm"], row["queue"]].append(row)
    for workload, algorithm in sorted({key[:2] for key in groups}):
        ordinary, incremental = [max(groups[workload, algorithm, q],
                                     key=lambda row: int(row["duration_ns"])) for q in CIRCULAR]
        if int(incremental["duration_ns"]) <= int(ordinary["duration_ns"]):
            continue
        for row in (ordinary, incremental):
            yield row


def load_results(root):
    validation = json.loads((root / "summary/validation.json").read_text(encoding="utf-8"))
    metadata = json.loads((root / "matrix/metadata.json").read_text(encoding="utf-8"))
    manifest = json.loads((root / "source-manifest.json").read_text(encoding="utf-8"))
    cases = {w for tier in SYNTHETIC.values() for w in tier} | set(REAL)
    keys = {(w, a, q) for w in cases for a in ALGORITHMS for q in QUEUES}
    if validation["status"] != "passed" or validation["combinations"] != len(keys):
        raise ValueError("The input must be a validated complete matrix")
    if (metadata["git_commit"] != manifest["head"] or
            any(value != manifest["files"][Path(path).as_posix()]
                for path, value in metadata["source_sha256"].items()) or
            any(row["sha256"] != manifest["datasets"][row["path"]]
                for row in metadata["datasets"].values()) or
            metadata["parameters"]["repetitions"] != 5):
        raise ValueError("Run metadata and manifest disagree")
    summary = index_rows(csv_rows(root / "summary/case_queue_summary.csv"),
                         ("workload", "algorithm", "queue"))
    latency = index_rows(csv_rows(root / "summary/pooled_operation_latency.csv"),
                         ("workload", "algorithm", "queue", "operation"))
    if (set(summary) != keys or any(int(r["trials"]) != 5 for r in summary.values()) or
            set(latency) != {(*k, op) for k in keys for op in ("enqueue", "dequeue")} or
            any(int(row["samples"]) != int(summary[key[:3]]["visited"]) * 5
                for key, row in latency.items())):
        raise ValueError("Incomplete timing or pooled latency summaries")
    return metadata, summary, latency


def export_csv(path, rows):
    rows = list(rows)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def decorate(ax, ylabel, log=False):
    ax.set_ylabel(ylabel + (" (log)" if log else ""))
    if log:
        ax.set_yscale("log")
    ax.grid(axis="y", color="#d9e2ec", linewidth=.65)
    ax.set_axisbelow(True)


def synthetic_metric(plt, summary, title, measures, ylabel, factor):
    # One row per algorithm and metric, one column per graph structure.
    fig, axes = plt.subplots(2 * len(measures), 4, figsize=(14, 2.5 * 2 * len(measures) + 1),
                             layout="constrained", squeeze=False)
    for i, (metric, mean_suffix, sd_suffix) in enumerate(measures):
        for j, algorithm in enumerate(ALGORITHMS):
            for k, (shape, workloads) in enumerate(SYNTHETIC.items()):
                ax = axes[2 * i + j, k]
                for queue, (label, color) in QUEUES.items():
                    rows = [summary[w, algorithm, queue] for w in workloads]
                    ax.errorbar(range(3), [float(r[metric + mean_suffix]) * factor for r in rows],
                                yerr=[float(r[metric + sd_suffix]) * factor for r in rows],
                                color=color, marker="o", capsize=2.5, label=label)
                ax.set_title(f"{shape} · {algorithm}-source")
                ax.set_xticks(range(3), ("256", "1,024", "4,096"))
                decorate(ax, f"{metric.split('_')[0].title()} {ylabel}", log=True)
    fig.supxlabel("Vertices per graph")
    fig.suptitle(title + " · mean ± sample SD over 5 trials")
    axes[0, -1].legend(fontsize=8)
    return fig


def latency_panel(plt, latency, groups, title):
    fig, axes = plt.subplots(2, len(groups), figsize=(max(10, 4 * len(groups)), 7.2), squeeze=False,
                             layout="constrained")
    for col, (heading, cases) in enumerate(groups.items()):
        for row, operation in enumerate(("enqueue", "dequeue")):
            ax = axes[row, col]
            for index, (workload, algorithm) in enumerate(cases):
                for qi, (queue, (_, color)) in enumerate(QUEUES.items()):
                    stats = latency[workload, algorithm, queue, operation]
                    x = index + (qi - 1.5) * .18
                    low, high = (float(stats[k]) / 1e3 for k in ("median_ns", "max_ns"))
                    ax.vlines(x, low, high, color=color, alpha=.45, linewidth=1.2)
                    for statistic, symbol in SYMBOLS.items():
                        ax.scatter(x, float(stats[statistic]) / 1e3, marker=symbol,
                                   color=color, s=22, zorder=3)
            ax.set_title(f"{heading}\n{operation.title()}", fontsize=10)
            labels = [
                f"{(256, 1024, 4096)[i // 2]:,} {a[0].upper()}" if len(cases) > 2 else a.title()
                for i, (w, a) in enumerate(cases)
            ]
            ax.set_xticks(range(len(cases)), labels)
            decorate(ax, "Individual latency (µs)", log=True)
    from matplotlib.lines import Line2D
    legend = [Line2D([0], [0], color=c, lw=3, label=n) for n, c in QUEUES.values()]
    legend += [Line2D([0], [0], color="#263746", marker=m, lw=0,
                     label={"median_ns": "Median", "p99_ns": "p99", "max_ns": "Observed max"}[k])
               for k, m in SYMBOLS.items()]
    fig.legend(handles=legend, loc="outside lower center", ncol=4, fontsize=9)
    fig.suptitle(title + " · 5 pooled trials per operation type")
    if any(len(cases) > 2 for cases in groups.values()):
        fig.supxlabel("Vertices per graph and source mode")
    return fig


def real_timing(plt, summary):
    fig, axes = plt.subplots(2, 4, figsize=(14, 7), layout="constrained")
    for i, (workload, title) in enumerate(REAL.items()):
        for j, (name, label) in enumerate((("mixed", "Mixed (ns/op)"),
                                           ("enqueue_batch", "Enqueue-only (ns/op)"),
                                           ("dequeue_batch", "Dequeue-only (ns/op)"),
                                           ("bfs", "Whole BFS (ms)"))):
            ax = axes[i, j]
            factor, unit = (1e-6, "ns") if name == "bfs" else (1, "ns_per_op")
            for qi, (queue, (qname, color)) in enumerate(QUEUES.items()):
                rows = [summary[workload, a, queue] for a in ALGORITHMS]
                ax.errorbar([qi-.12, qi+.12],
                            [float(r[f"{name}_mean_{unit}"]) * factor for r in rows],
                            yerr=[float(r[f"{name}_trial_sd_{unit}"]) * factor for r in rows],
                            capsize=3, color=color, lw=1.2)
                for offset, r, marker in zip((-.12, .12), rows, ("o", "^")):
                    ax.scatter(qi+offset, float(r[f"{name}_mean_{unit}"]) * factor,
                               marker=marker, color=color, s=30)
            ax.set_title(f"{'SNAP' if workload == 'snap' else 'Brainlinks'} · {label.split(' (')[0]}")
            ax.set_xticks(range(4), ("Shift", "Link", "Double", "Incr."))
            decorate(ax, label, log=True)
    fig.suptitle("Complete directed workloads · mean ± sample SD (5 trials)\n"
                 "Circle = single-source   Triangle = multi-source   Fill/drain are homogeneous batches")
    return fig


def timeline_figure(plt, workload, rows):
    ordinary, incremental = [rows[workload, queue] for queue in CIRCULAR]
    if [(r[0], r[1]) for r in ordinary] != [(r[0], r[1]) for r in incremental]:
        raise ValueError("Circular timeline occupancies differ")
    fig, axes = plt.subplots(5, 1, sharex=True, figsize=(13, 10), layout="constrained",
                             height_ratios=(1, 1.25, 1.25, 1, 1))
    index, occupancy = zip(*[(r[0], r[1]) for r in ordinary])
    axes[0].plot(index, occupancy, color="#243B53", lw=1.1)
    decorate(axes[0], "Queue occupancy")
    latency_limit = max(r[2] for records in (ordinary, incremental) for r in records) / 1000
    for ax, queue, records in zip(axes[1:3], CIRCULAR, (ordinary, incremental)):
        label, color = QUEUES[queue]
        ax.plot(index, [r[2]/1000 for r in records], ".", color=color, ms=1.55,
                alpha=.65, rasterized=True)
        for pos, symbol, face, event in ((6, "^", "#12263A", "Growth"),
                                         (7, "v", "#5E2765", "Migration end")):
            marked = [r for r in records if r[pos]]
            if marked:
                ax.scatter([r[0] for r in marked], [r[2]/1000 for r in marked],
                           marker=symbol, facecolors="none", edgecolors=face, s=38, label=event)
        ax.set_yscale("symlog", linthresh=.1)
        ax.set_ylim(0, latency_limit * 1.2)
        decorate(ax, "Latency (µs, symlog)")
        ax.set_title(label, loc="left")
        ax.legend(loc="upper right", fontsize=8)
        axes[3].plot(index, [r[3] for r in records], color=color, label=label, lw=.9)
        axes[4].step(index, [r[4] for r in records], color=color, label=label, lw=1, where="post")
    axes[3].set_yscale("symlog", linthresh=1)
    decorate(axes[3], "Copies (symlog)")
    decorate(axes[4], "Reserved slots")
    axes[3].legend(fontsize=8)
    axes[4].legend(fontsize=8)
    axes[4].set_xlabel("Queue operation index")
    fig.suptitle(f"{REAL.get(workload, 'Star 4096')} · single-source BFS · trial 1\n"
                 "Shared trace, all measured points; symlog keeps zero visible")
    return fig


def growth_figure(plt, rows):
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), layout="constrained")
    for i, workload in enumerate(TIMELINES):
        selected = [r for r in rows if r["workload"] == workload and r["algorithm"] == "single"
                    and r["event"] == "growth" and r["queue"] in CIRCULAR]
        positions = sorted({int(r["occupancy_before"]) for r in selected})
        for qi, queue in enumerate(CIRCULAR):
            label, color = QUEUES[queue]
            groups = [[float(r["mean_ns"])/1000 for r in selected
                       if r["queue"] == queue and int(r["occupancy_before"]) == n] for n in positions]
            if any(len(g) != 5 for g in groups):
                raise ValueError(f"Growth occupancy is not matched across five trials: {workload}")
            axes[i, 0].boxplot([v for group in groups for v in group], positions=[qi],
                               patch_artist=True, widths=.48, boxprops={"facecolor": color, "alpha": .55},
                               medianprops={"color": "black"}, showfliers=True)
            axes[i, 1].scatter([j+(qi-.5)*.18 for j, group in enumerate(groups) for _ in group],
                               [v for group in groups for v in group], s=18, color=color, alpha=.65,
                               label=label)
            axes[i, 1].plot(range(len(groups)),
                            [sorted(group)[2] for group in groups], color=color, lw=1)
        axes[i, 0].set_xticks([0, 1], ("Doubling", "Incremental"))
        axes[i, 1].set_xticks(range(len(positions)), [f"{n:,}" for n in positions], rotation=35)
        axes[i, 1].set_xlabel("Exact queue occupancy before growth")
        label = REAL.get(workload, "Star 4096")
        axes[i, 0].set_title(f"{label}\nPooled growth")
        axes[i, 1].set_title(f"{label}\nMatched growth occupancy")
        for ax in axes[i]:
            decorate(ax, "Growth enqueue latency (µs)", log=True)
    axes[0, 1].legend(fontsize=8)
    fig.suptitle("Growth enqueues · single-source BFS · 5 trials\n"
                 "Boxes: median and IQR; points retain far observations; lines: median at each occupancy")
    return fig


def shifting_figure(plt, shifts, correlations):
    fig, axes = plt.subplots(2, 2, figsize=(12, 8.8), layout="constrained")
    for ax, workload in zip(axes.flat, SHIFT_CASES):
        xs, moves, ns = zip(*shifts[workload])
        if any(m != x - 1 for x, m in zip(xs, moves)):
            raise ValueError(f"Unexpected shift count: {workload}")
        color = QUEUES["ShiftingArrayQueue"][1]
        ax.scatter(xs, [n/1000 for n in ns], s=4, alpha=.14, color=color,
                   linewidths=0, rasterized=True)
        hi = max(range(len(ns)), key=ns.__getitem__)
        ax.scatter(xs[hi], ns[hi]/1000, s=42, edgecolors="#12263A", facecolors="none")
        ax.set_yscale("symlog", linthresh=.1)
        decorate(ax, "Dequeue latency (µs, symlog)")
        right = ax.twinx()
        right.plot([min(xs), max(xs)], [min(moves), max(moves)],
                   color="#283C54", alpha=.64, marker=".", linestyle="--")
        right.set_ylabel("Elements shifted")
        right.set_ylim(0, max(1, max(moves) * 1.04))
        result = [r["occupancy_latency_r"] for r in correlations
                  if r["workload"] == workload and r["algorithm"] == "single"]
        if len(result) != 5:
            raise ValueError("Missing correlation trial")
        pearson = ", ".join(f"{float(val):.3f}" if val else "undef." for val in result)
        ax.set_title(f"{REAL.get(workload, workload)} · {len(ns):,} observations\n"
                     f"Pearson r, trials 1–5: {pearson}", fontsize=10)
        ax.set_xlabel("Queue occupancy before dequeue")
    fig.suptitle("Shifting array · single-source BFS\n"
                 "Dashed line: shifts = occupancy − 1; outlined point: observed maximum")
    return fig


def memory_overview(plt, summary):
    cases = ("path-4096", "star-4096", "binary-tree-4096", "grid-64x64", *REAL)
    measures = (("structural_peak_bytes", "Peak structural"),
                ("structural_drained_bytes", "Drained structural"),
                ("traced_peak_mean_bytes", "Mean traced peak (5 trials)"))
    fig, axes = plt.subplots(2, 3, figsize=(14, 7.8), layout="constrained")
    for i, algorithm in enumerate(ALGORITHMS):
        for j, (measure, label) in enumerate(measures):
            ax = axes[i, j]
            for qi, (queue, (qname, color)) in enumerate(QUEUES.items()):
                ax.bar([n+(qi-1.5)*.18 for n in range(len(cases))],
                       [float(summary[w, algorithm, queue][measure])/1024 for w in cases],
                       width=.17, color=color, label=qname)
            ax.set_title(f"{label} · {algorithm}-source")
            ax.set_xticks(range(len(cases)), ("Path", "Star", "Tree", "Grid", "SNAP", "Brainlinks"),
                          rotation=18)
            decorate(ax, "Memory (KiB)", log=True)
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="outside lower center", ncol=4)
    fig.suptitle("Queue memory · largest synthetic tier and complete directed graphs\n"
                 "Structural snapshots and traced Python allocations have distinct scopes")
    return fig


def matched_memory(plt, rows):
    fig, axes = plt.subplots(2, 2, figsize=(12, 7.8), layout="constrained")
    for ax, workload in zip(axes.flat, ("star-4096", "grid-64x64", *REAL)):
        for queue, (name, color) in QUEUES.items():
            selected = sorted((r for r in rows if r["workload"] == workload
                               and r["algorithm"] == "single" and r["queue"] == queue),
                              key=lambda r: int(r["live_elements"]))
            ax.plot([int(r["live_elements"]) for r in selected],
                    [float(r["structural_bytes_per_live_element"]) for r in selected],
                    marker="o", ms=3.5, label=name, color=color)
        ax.set_xscale("log", base=2)
        decorate(ax, "Structural bytes per live element", log=True)
        ax.set_xlabel("Matched occupancy (log₂)")
        ax.set_title(REAL.get(workload, workload))
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="outside lower center", ncol=4)
    fig.suptitle("Structural memory at the first identical occupancy · single-source BFS")
    return fig


def bfs_comparison(plt, summary, latency):
    workloads = [w for tier in SYNTHETIC.values() for w in tier] + list(REAL)
    fig, axes = plt.subplots(5, 1, figsize=(14, 11), sharex=True, layout="constrained")
    metrics = (("visited", "Visited vertices"), ("peak_queue", "Peak occupancy"),
               ("mixed_mean_ns_per_op", "Mixed replay"),
               ("bfs_mean_ns", "Whole BFS"), ("max_ns", "Observed maximum"))
    for i, (field, label) in enumerate(metrics):
        ax = axes[i]
        for qi, (queue, (qname, color)) in enumerate(QUEUES.items()):
            if i < 2 and qi:
                continue
            values = []
            for w in workloads:
                if field == "max_ns":
                    singles, multis = [max(float(latency[w, a, queue, op][field])
                                           for op in ("enqueue", "dequeue")) for a in ALGORITHMS]
                else:
                    singles, multis = [float(summary[w, a, queue][field]) for a in ALGORITHMS]
                values.append(multis/singles)
            ax.scatter([n + (qi-1.5)*.15 if i >= 2 else n for n in range(len(workloads))],
                       values, color=color if i >= 2 else "#243B53", label=qname, s=24)
        ax.axhline(1, color="#6a7887", linewidth=1, linestyle="--")
        decorate(ax, label + " ratio", log=i >= 2)
    axes[-1].set_xticks(range(len(workloads)), workloads, rotation=35, ha="right")
    fig.legend(*axes[2].get_legend_handles_labels(), loc="outside lower center", ncol=4)
    fig.suptitle("Multi-source / single-source BFS · identical graph per ratio\n"
                 "Visited and occupancy agree across queues; timing ratios use five trials")
    return fig


def generate(root, output):
    # Import plotting only when generating figures, so data tests work on stdlib.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    _, summary, latency = load_results(root)
    timelines, shifts = latency_selection(root / "matrix/latency_work.csv")
    for workload in TIMELINES:
        for queue in CIRCULAR:
            if len(timelines[workload, queue]) != int(summary[workload, "single", queue]["operations"]):
                raise ValueError("Missing selected timeline observations")
    for workload in SHIFT_CASES:
        if len(shifts[workload]) != int(summary[workload, "single", "ShiftingArrayQueue"]["visited"]) * 5:
            raise ValueError("Missing selected shifting observations")

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.titleweight": "bold", "svg.fonttype": "none",
                         "svg.hashsalt": "t10-phase6", "savefig.dpi": 180})
    output.mkdir(parents=True, exist_ok=True)
    inventory = []
    synthetic_cases = {shape: [(w, a) for w in tier for a in ALGORITHMS]
                       for shape, tier in SYNTHETIC.items()}
    directed_cases = {label: [(w, a) for a in ALGORITHMS] for w, label in REAL.items()}
    # All sources below are relative to the validated run directory.
    jobs = [
        ("01_mixed_synthetic", "Mixed replay scaling", "summary/case_queue_summary.csv", "Average performance",
         lambda: synthetic_metric(plt, summary, "Synthetic workloads · mixed BFS queue replay",
                                  [("mixed","_mean_ns_per_op","_trial_sd_ns_per_op")], "(ns/op)", 1)),
        ("02_homogeneous_batches", "Fill and drain microbenchmarks", "summary/case_queue_summary.csv", "Method and baseline costs",
         lambda: synthetic_metric(plt, summary, "Homogeneous fill and prefilled drain",
                                  [(f"{op}_batch","_mean_ns_per_op","_trial_sd_ns_per_op")
                                   for op in ("enqueue", "dequeue")], "(ns/op)", 1)),
        ("03_whole_bfs_synthetic", "Whole-BFS elapsed time scaling", "summary/case_queue_summary.csv", "End-to-end performance",
         lambda: synthetic_metric(plt, summary, "Synthetic workloads · whole BFS",
                                  [("bfs","_mean_ns","_trial_sd_ns")], "(ms)", 1e-6)),
        ("04_individual_latency_synthetic", "Synthetic individual latency tails", "summary/pooled_operation_latency.csv", "Median, p99, and observed maximum",
         lambda: latency_panel(plt, latency, synthetic_cases, "Synthetic individual operation latency (S = single, M = multi)")),
        ("05_directed_timing", "Separate SNAP and Brainlinks timing panels", "summary/case_queue_summary.csv", "Real-world and supplementary comparison",
         lambda: real_timing(plt, summary)),
        ("06_directed_latency", "SNAP and Brainlinks latency by operation", "summary/pooled_operation_latency.csv", "Directed graph latency tails",
         lambda: latency_panel(plt, latency, directed_cases, "Complete directed workloads · individual latency")),
        ("07_star_frontier", "Star 4096 aligned timeline and array slots", "matrix/latency_work.csv", "Frontier and resizing explanation",
         lambda: timeline_figure(plt, "star-4096", timelines)),
        ("08_brainlinks_frontier", "Full Brainlinks aligned timeline and array slots", "matrix/latency_work.csv", "Supplementary trace and migration",
         lambda: timeline_figure(plt, "brainlinks", timelines)),
        ("09_growth_events", "All growth observations and occupancy matches", "matrix/growth_comparison.csv", "Resize latency comparisons",
         lambda: growth_figure(plt, list(csv_rows(root / "matrix/growth_comparison.csv")))),
        ("10_shifting_occupancy", "Shifting dequeue latency and exact shifts", "matrix/latency_work.csv; matrix/dequeue_correlations.csv", "Occupancy versus linear shifts",
         lambda: shifting_figure(plt, shifts, list(csv_rows(root / "matrix/dequeue_correlations.csv")))),
        ("11_memory_overview", "Peak, drained, and traced peak memory", "summary/case_queue_summary.csv", "Memory scope and retention",
         lambda: memory_overview(plt, summary)),
        ("12_matched_occupancy_memory", "Structural bytes per live element", "summary/matched_bfs_occupancy_memory.csv", "Memory at identical queue size",
         lambda: matched_memory(plt, list(csv_rows(root / "summary/matched_bfs_occupancy_memory.csv")))),
        ("13_source_comparison", "Multi-source versus single-source ratios", "summary/case_queue_summary.csv; summary/pooled_operation_latency.csv", "Source policy and workload effects",
         lambda: bfs_comparison(plt, summary, latency)),
    ]
    for name, purpose, sources, usage, build in jobs:
        fig = build()
        for extension in ("png", "svg"):
            filename = f"{name}.{extension}"
            metadata = {"Date": None} if extension == "svg" else {}
            fig.savefig(output / filename, metadata=metadata, facecolor="white")
            inventory.append(dict(filename=filename, purpose=purpose, data_source=sources, recommended_use=usage))
        plt.close(fig)
        print(name, flush=True)
    export_csv(output / "figure_inventory.csv", inventory)
    export_csv(output / "incremental_maximum_exceptions.csv",
               maximum_exceptions(csv_rows(root / "matrix/highest_latency.csv")))
    print(f"{len(inventory)//2} figures in {output} (Matplotlib {matplotlib.__version__})")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("benchmarks/results/final"))
    parser.add_argument("--output-dir", type=Path, default=Path("benchmarks/results/final/figures"))
    args = parser.parse_args(argv)
    generate(args.input_dir, args.output_dir)


if __name__ == "__main__":
    main()
