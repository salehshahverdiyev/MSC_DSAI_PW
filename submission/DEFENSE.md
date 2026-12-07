# T10 defense guide

A short live demonstration can use the synthetic demo, a 13-item resize trace,
and one SNAP comparison. Show the saved figures for the full experiments.
Line numbers below refer to the proposed submission source.

| Requirement and meaning | Design and rationale | Exact code, tests, and evidence | Possible follow-up |
|---|---|---|---|
| 1. Common FIFO contract and empty dequeue | Give each queue the same three operations so BFS can swap implementations. Raise a consistent error when no item exists. | `t10/queues.py:12` `QueueInterface.enqueue/dequeue/is_empty`; concrete dequeues at 46, 81, 113, 168. `t10/tests/test_basic.py:8` `test_empty`, :15 `test_fifo_and_refill`; `test_evidence.py:50` `test_differential_fifo`. | **Can you enqueue None?** Yes. The queue uses its live size to decide emptiness. |
| 2. Doubling, shrinking, wrap-around | Use modulo indexing and double when full. Retain capacity after draining to keep the growth policy simple and measure retained storage. | `t10/queues.py:57` `CircularArrayQueue`, :65 `enqueue`, :81 `dequeue`; `t10/tests/test_basic.py:38` `test_wrapped_resize`. [Slots and growth](results/figures/07_star_frontier.svg) | **Why copy in logical order?** The first live item may be in the middle of the backing list. Growth writes the logical sequence starting at slot zero. |
| 3. Incremental resizing and the operation bound | Use a migration cursor and two rings. Send new arrivals directly to the new ring and resolve an old item on each enqueue. A dequeue at the cursor consumes the old item directly. | `t10/queues.py:123` `IncrementalCircularArrayQueue`, :136 `_begin_resize`, :147 `_advance_cursor`, :152 `_migrate_one`, :159 `enqueue`, :168 `dequeue`; `t10/tests/test_evidence.py:75,87,99` overflow, growth, and wrapped migration. [Aligned timeline](results/figures/07_star_frontier.svg) | **Why does migration finish?** Doubling gives C additional slots and requires at least C enqueues including the trigger. Each resolves one old item. **Strict O(1) runtime?** The bound covers slot work. Allocating or releasing a Python list still scales with capacity. |
| 4. Time and memory per item | Time a repeated batch for an average, then measure individual operations separately to see tails. Count shallow structural bytes at explicit occupancy and trace allocation peaks in a separate pass. | `t10/benchmark.py:117` `time_call`, :144 `structural_memory`, :170 `memory_samples`, :196 `traced_memory`, :210 `measure_latency`; `t10/tests/test_benchmark.py:44,55,79` statistics/memory/CSV. [Timing](results/figures/01_mixed_synthetic.svg) · [Memory](results/figures/12_matched_occupancy_memory.svg) | **Why can traced peak and structural peak differ?** A snapshot misses temporary allocations inside a call. Tracing has its own scope and can see those allocations. |
| 5. BFS variants and workloads | Compare exploration from one origin with simultaneous waves from four origins. Use matched synthetic tiers, the observed SNAP email network, and supplementary Brainlinks simulation. | `t10/bfs.py:1` `bfs`, :32 `multi_source_bfs`; `t10/workloads.py:10` `synthetic_workloads`, :22 `directed_sources`; `t10/graph.py:9,20,31,43` generators, :107 Brainlinks, :121 SNAP. `t10/tests/test_workloads.py:68,86` matrix and SNAP. [Source comparison](results/figures/13_source_comparison.svg) | **Why use high outdegree seeds?** They generate reproducible discovery bursts. The resulting reachability and timing are specific to those seeds. |
| 6. Connect spikes to occupancy and work | Align by operation index, queue, graph, and algorithm, preserving trial ID. Capture counter deltas and queue state outside stopwatch intervals. | `t10/frontier.py:55` `trace_work`, :97 `join_latency`, :112 `pearson`, :140 `write_analysis`; `t10/tests/test_frontier.py:15,53,96` boundaries, alignment, and CSV events. [Growth](results/figures/09_growth_events.svg) · [Shifting](results/figures/10_shifting_occupancy.svg) | **Did copying cause every outlier?** No. All five higher incremental maxima were ordinary operations without copies. Runtime causes were not isolated. |
| 7. Verify identical behavior | Compare FIFO to deque and compare BFS distances and exact dequeue order to independent references. Use the same source and neighbor order. | `t10/tests/test_evidence.py:17,35` independent references, :50 FIFO, :144 BFS; `t10/tests/test_workloads.py:14` `reference_bfs`; `t10/benchmark.py:51` `capture_trace`, :74 `check_trace`. [112 validated combinations](results/summary/validation.json) | **Do matching distances imply equal timings?** No. Identical FIFO behavior still permits different execution and memory costs. |

## Live demonstration

From the repository root, with SNAP downloaded as described in [README](README.md):

```powershell
python -B -m unittest discover -s t10/tests -v
python -B -m t10.demo
python -B -m t10.benchmark --workloads snap --modes frontier --warmups 0 --repetitions 1 --output-dir benchmarks/results/live-snap
Get-Content benchmarks/results/live-snap/frontier_summary.csv -TotalCount 9
```

Point out that SNAP is the full observed network and this demo reports
work counters. The separate Brainlinks CLI can illustrate a small supplementary
sample if its local data is available:

```powershell
python -B -m t10.real_demo --edges 40 --no-svg
```

Show ordinary resizing and incremental migration side by side. Expect an
ordinary growth copy of four at item 4 and eight at item 8, and a maximum
incremental copy count of one. While the incremental old ring is live, its
length is printed separately.

```powershell
@'
from t10.queues import CircularArrayQueue, IncrementalCircularArrayQueue

for cls in (CircularArrayQueue, IncrementalCircularArrayQueue):
    queue = cls()
    print(cls.__name__)
    for item in range(13):
        copies = queue.copied_elements
        queue.enqueue(item)
        old = getattr(queue, "_old_data", None)
        print(item, "capacity", queue.capacity, "copies",
              queue.copied_elements - copies, "old slots", len(old) if old else 0)
    print("FIFO", [queue.dequeue() for _ in range(13)])
'@ | python -B -
```

Run a short all-mode smoke benchmark and inspect a few joined operations.
Use a fresh directory each time.

```powershell
python -B -m t10.benchmark --quick --workloads star-256 --modes all --output-dir benchmarks/results/live-trace
Get-Content benchmarks/results/live-trace/latency_work.csv -TotalCount 8
```

If the full validated raw run is available, regenerate figures without
rerunning it. The exported figures are already included in the compact package.

```powershell
python -B -m t10.plot_results --input-dir benchmarks/results/final --output-dir benchmarks/results/defense-figures
```
