"""Print numerical checks and selected Phase 5 comparisons from validated CSVs."""
import argparse
import csv
import json
import statistics as stat
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("benchmarks/results/final")


def read(folder, name):
    with (ROOT / folder / (name + ".csv")).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def short(name):
    return {"CircularArrayQueue": "Circular", "IncrementalCircularArrayQueue": "Incremental",
            "ShiftingArrayQueue": "Shifting", "LinkedListQueue": "Linked"}[name]


def num(row, field):
    return float(row[field])


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    ROOT = args.run_dir
    cases = read("summary", "case_queue_summary")
    events = read("summary", "pooled_event_latency")
    peaks = read("matrix", "highest_latency")
    lookup = {(r["workload"], r["algorithm"], short(r["queue"])): r for r in cases}
    groups = defaultdict(list)
    for r in cases:
        groups[(r["workload"], r["algorithm"])].append(r)
    for field in ("mixed_mean_ns_per_op", "enqueue_batch_mean_ns_per_op",
                  "dequeue_batch_mean_ns_per_op", "bfs_mean_ns"):
        winners = {k: short(min(rows, key=lambda r: num(r, field))["queue"])
                   for k, rows in groups.items()}
        print("WINNERS", field, dict(Counter(winners.values())))
        print("BY CASE", winners)
    for w in ("path-256", "path-4096", "star-256", "star-1024", "star-4096",
              "binary-tree-4096", "grid-64x64", "snap", "brainlinks"):
        for a in ("single", "multi"):
            for q in ("Shifting", "Linked", "Circular", "Incremental"):
                r = lookup[w, a, q]
                print("CASE", w, a, q,
                      *(round(num(r, f), 3) for f in (
                          "mixed_mean_ns_per_op", "mixed_trial_sd_ns_per_op",
                          "enqueue_batch_mean_ns_per_op", "dequeue_batch_mean_ns_per_op")),
                      round(num(r, "bfs_mean_ns") / 1e6, 4),
                      *(r[f] for f in ("structural_peak_bytes", "structural_drained_bytes",
                                       "traced_peak_mean_bytes", "peak_queue", "resize_events",
                                       "total_shifted_elements", "max_copied_elements")))
    for r in events:
        if r["algorithm"] == "single" and r["workload"] in ("star-4096", "snap", "brainlinks") and short(r["queue"]) in ("Circular", "Incremental"):
            print("EVENT", r["workload"], short(r["queue"]), r["operation"], r["event"], r["samples"],
                  *(round(num(r, f)/1000, 3) for f in ("mean_ns","median_ns","p95_ns","p99_ns","max_ns")))
    growth = {(r["workload"],r["algorithm"],short(r["queue"])):r for r in events
              if r["event"]=="growth" and r["operation"]=="enqueue"}
    maxes = defaultdict(list)
    for r in peaks:
        maxes[r["workload"], r["algorithm"], short(r["queue"])].append(r)
    growth_keys = [k for k in groups if (*k,"Circular") in growth and (*k,"Incremental") in growth]
    for field in ("mean_ns", "median_ns", "max_ns"):
        ratios = [num(growth[(*k,"Incremental")],field) / num(growth[(*k,"Circular")],field)
                  for k in growth_keys]
        print("GROWTH",field,len(ratios),sum(r<1 for r in ratios),min(ratios),stat.median(ratios),max(ratios))
    ratios = [(max(num(r,"duration_ns") for r in maxes[(*k,"Incremental")]),
               max(num(r,"duration_ns") for r in maxes[(*k,"Circular")])) for k in groups]
    print("OVERALL MAX compare lower/equal/higher",
          sum(a<b for a,b in ratios),sum(a==b for a,b in ratios),sum(a>b for a,b in ratios))
    for field in ("mixed_mean_ns_per_op","bfs_mean_ns","structural_peak_bytes","structural_drained_bytes","traced_peak_mean_bytes"):
        ratios = [num(lookup[(*k,"Incremental")],field)/num(lookup[(*k,"Circular")],field) for k in groups]
        print("RATIO",field,min(ratios),stat.median(ratios),max(ratios))
    for k in (("star-4096","single"),("snap","single"),("brainlinks","single")):
        for q in ("Circular","Incremental"):
            r=max(maxes[(*k,q)],key=lambda row:num(row,"duration_ns"))
            print("MAX",k,q,[(col,r[col]) for col in ("trial","operation_index","operation","event",
                                                       "duration_ns","copied_elements","occupancy_before")])
    worst=max(peaks,key=lambda r:num(r,"duration_ns"))
    print("GLOBAL MAX",worst)
    cors=read("summary","dequeue_correlations")
    for w in ("path-4096","star-4096","snap","brainlinks"):
        rows=[r for r in cors if r["workload"]==w and r["algorithm"]=="single"]
        print("CORRELATION",w,[r["occupancy_latency_r"] for r in rows])
    for r in read("summary","controlled_occupancy_memory"):
        if r["event"]=="occupancy" and r["live_elements"] in {"65","256"}:
            print("CONTROLLED",short(r["queue"]),r["live_elements"],r["reserved_array_slots"],
                  r["structural_memory_bytes"],r["structural_bytes_per_live_element"])
    print("FRONTIERS",Counter("same" if rows[0]["peak_queue"]==
          lookup[k[0],"multi",short(rows[0]["queue"])]["peak_queue"] else "different"
          for k,rows in groups.items() if k[1]=="single"))
    for directory in ("matrix","summary","preflight","source-snapshot"):
        paths=[p for p in (ROOT/directory).rglob("*") if p.is_file()]
        print("OUTPUT",directory,len(paths),sum(p.stat().st_size for p in paths))
        if directory in ("matrix","summary"):
            for p in sorted(paths):
                print("FILE",p.name,p.stat().st_size)
    print("ENV",json.loads((ROOT/"matrix"/"metadata.json").read_text(encoding="utf-8"))["timer"])


if __name__ == "__main__":
    main()
