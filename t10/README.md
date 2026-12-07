# T10 - Implementing a Queue

## Research question

In BFS on graphs with different structures, including a real graph, how do
queue representations compare in average time, worst-case single-operation
time, and memory? Can incremental resizing remove the cost spikes caused by
frontier growth?

## Implementations

All queues implement the same interface:

```python
queue = QueueClass()
queue.enqueue(value)
value = queue.dequeue()
queue.is_empty()
```

Calling `dequeue()` on an empty queue raises `IndexError("queue is empty")`.
Every implementation also exposes the same counters: `size`, `max_size`,
`capacity`, `shifted_elements`, `copied_elements`, `resize_events`, and
`capacity_history`.

The four required queues are:

1. **ShiftingArrayQueue** - a dynamic array whose dequeue shifts every
   remaining element left. Dequeue is `O(n)` and can create large cost spikes.
2. **LinkedListQueue** - a linked list with head and tail pointers. Both
   operations are `O(1)`, but each element requires a node allocation.
3. **CircularArrayQueue** - a ring buffer that doubles immediately when full.
   Normal operations are `O(1)` amortized; resizing copies all live elements
   in one operation.
4. **IncrementalCircularArrayQueue** - a ring buffer that doubles its backing
   storage and migrates at most one existing element per enqueue. New arrivals
   go directly into the doubled ring. Dequeue reads from either ring and removes
   old elements directly when they reach the front.

The implementations are in [queues.py](./queues.py), and BFS uses the common
`BASELINE_QUEUES` collection in [queues.py](./queues.py).

## Incremental queue invariants

Live sequence numbers form the interval `[head, head + size)`. At growth
from capacity `C` to `2C`, the cursor starts at `head` and the old end is
fixed at `head + C`. During migration, exactly the live sequences in
`[cursor, old_end)` are in the old ring. Every other live sequence is in
the new ring. Each ring maps a sequence number to a slot modulo its own
length. Live sequences span at most the active capacity, so sequences in
the new ring have distinct slots even when they wrap.

Enqueue copies the cursor item into the new ring, clears its old slot, and
advances the cursor. It then stores the new value at the logical tail in
the new ring. Dequeue reads the logical head. If head equals the cursor,
dequeue clears the old slot and advances the cursor without copying the
item. Otherwise it clears the new slot. Both operations preserve sequence
order, and no removed item can be migrated later. When the cursor reaches
the old end, the queue releases the old ring. Occupancy and sequence bounds
determine which slots are live, so `None` is a valid item.

A growth starts with `C` old items. Filling the doubled ring requires at
least `C` enqueues after growth starts, counting the triggering enqueue.
Every such enqueue resolves one old slot while migration is active.
Dequeues can resolve additional slots and lower occupancy. Therefore the
old ring is released by the time the new ring fills, before the next growth.

## BFS workloads

The demo compares all four queues on:

- a path, which keeps the frontier small;
- a star, which creates a wide frontier;
- a binary tree, which grows and then shrinks by levels;
- a grid, which has a moderate frontier;
- a bounded sample of the supplementary simulated `brainlinks.dat` graph.

Run the algorithmic work comparison from the repository root:

```powershell
python -m t10.real_demo `
  --dataset brainlinks.dat --edges 40
```

The command prints an aligned table of visited count, peak queue occupancy,
shifts, copies, and resizes for each queue. These are algorithmic work counters,
not timing benchmarks. The four synthetic shapes use ordinary 0-based labels
and are independent of Brainlinks. The actual directed Brainlinks sample keeps
its original vertex IDs in SVG labels. For a larger Brainlinks sample, run:

```powershell
python -m t10.real_demo --dataset brainlinks.dat --edges 1000 --no-svg
```

The local file has 957,853 unique directed edges on 10,000 vertices; the default
uses just 40 unique edges. Samples are file prefixes, not random samples.
`measure_bfs` remains an illustrative whole-BFS timing/traced-memory helper;
statistical and single-operation measurements remain unfinished.

## Complexity and interpretation

For a graph with `V` vertices and `E` adjacency-list edges, BFS traversal takes
`O(V + E)` time assuming constant-time queue operations; shifting adds work.
Auxiliary space is `O(V)`, excluding the graph itself.
Adjacency-list storage is `O(V + E)`.

Queue operation bounds are:

| Queue | Enqueue | Dequeue | Growth behavior | Element storage |
|---|---:|---:|---|---:|
| Shifting array | `O(1)` amortized | `O(n)` | doubling copy | array capacity |
| Linked list | `O(1)` | `O(1)` | no resize | one node per element |
| Circular doubling | `O(1)` amortized | `O(1)` | one full copy | capacity plus unused slots |
| Incremental circular | `O(1)` slot work, `O(1)` amortized including list growth | `O(1)` slot work | at most one old item copied per enqueue | old and new rings during migration |

`shifted_elements` and `copied_elements` expose the source of queue work
spikes. `capacity_history` and `resize_events` show when growth occurs.
For the incremental queue, `copied_elements` counts only old items moved to
the new ring. Dequeue copies zero. Each doubling records one resize.
`capacity` and `capacity_history` describe the active ring length. During
migration, total reserved slots also include the old ring, so a growth from
`C` to `2C` temporarily holds `3C` slots.

The constant worst-case bound is for queue slot work and fixed-width
index arithmetic, excluding storage management and instrumentation. Python
initializes `2C` slots on the growth enqueue and CPython can scan `C` slots
when an enqueue or dequeue releases the old list. Capacity-history appends
are amortized constant time and may resize their list. Python integer
arithmetic also depends on operand size if logical sequence numbers become
large. Under the usual fixed-width model, total backing-list initialization
and release work is amortized over the enqueue sequence by geometric growth.
A single operation can still do capacity-dependent work.
`tracemalloc` in [real_demo.py](./real_demo.py) measures peak traced Python
memory for the whole BFS run; it is not a direct per-element allocator
measurement.

## Correctness evidence

The tests check:

- identical FIFO behavior against `collections.deque`;
- empty-queue errors;
- wrapped circular buffers;
- incremental migration while enqueueing and dequeueing;
- identical BFS distances for every queue;
- resize/copy/shift counters;
- graph loader and visualization behavior.

Run them with:

```powershell
python -m unittest discover -s t10\tests -v
```


## Phase 2 workload matrix

Single-source BFS measures outward exploration from one origin and computes
shortest unweighted distances. Multi-source BFS computes distance to the
nearest origin in the sense of paths **from** the origins. Enqueuing all
sources before traversal creates multiple simultaneous wavefronts and lets us
compare how that changes queue occupancy. The new function accepts a nonempty
iterable of integer vertex IDs. It raises ValueError for empty input or bad
IDs, ignores duplicate IDs after their first occurrence, and returns -1 for
unreachable vertices. Source order and adjacency order determine dequeue order.

`synthetic_workloads()` in [workloads.py](./workloads.py) yields
`(name, graph, single_source, multi_sources)`. Reuse the returned graph and
source order across queues. The small demos keep their original workloads.

| Structure | Vertex counts | Unique undirected edges | Adjacency entries | Single / multi sources | Purpose |
|---|---|---|---|---|---|
| Path | 256, 1024, 4096 | 255, 1023, 4095 | 510, 2046, 8190 | 0 / 0, n//3, 2n//3, n-1 | Narrow wavefront from an endpoint, plus separated origins along the line. |
| Star | 256, 1024, 4096 | 255, 1023, 4095 | 510, 2046, 8190 | 0 / 0, 1, 2, 3 | The hub produces a sudden wide queue. |
| Binary tree | 256, 1024, 4096 | 255, 1023, 4095 | 510, 2046, 8190 | 0 / 0, 1, 2, n-1 | Levels grow in breadth, with seeds near the root and at a leaf. |
| Square grid | 256, 1024, 4096 | 480, 1984, 8064 | 960, 3968, 16128 | 0 / four corners in row-major order | The 16x16, 32x32, and 64x64 grids produce gradual wavefront growth and merging. |

Each size tier quadruples the vertex count and is shared across structures.
This makes occupancy patterns comparable at matched sizes and exercises
multiple array growth thresholds. Each undirected edge is stored twice.
For a directed graph, one retained ordered pair contributes one adjacency
entry, including a self-loop.

The primary real-world workload is [Stanford SNAP email-Eu-core](https://snap.stanford.edu/data/email-Eu-core.html),
a directed sender-to-recipient network from anonymized internal emails at a
European research institution. `load_email_eu_core()` reads the full archive
or plain text. It ignores blank and comment lines, deduplicates ordered
pairs, retains loops and direction, and preserves the first-occurrence
neighbor order. Sorted original IDs map to dense indices. The official
download has consecutive IDs and no duplicate rows. See [RUN.txt](../RUN.txt)
for its checksum, citations, and exact acquisition commands.

For SNAP and supplementary Brainlinks, `directed_sources()` selects the
highest outdegree vertex and the first four vertices by descending outdegree,
breaking ties by ascending original ID through the compact mapping. This
exercises high-discovery sources and biases the workloads toward hubs.
Directed reachability depends on those sources. The Brainlinks prefix demos
continue to start from compact ID 0 and are separate from this policy.
C. elegans remains optional.

Run `python -m unittest discover -s t10/tests -v` to verify both algorithms.
The suite compares distances and exact dequeue order against a deque
reference on the synthetic matrix and, when downloaded, the full SNAP graph.
Peak queue occupancy can span consecutive BFS layers. These workloads and
counters do not establish timing or memory rankings. Repeated performance
measurements and per-operation instrumentation remain for the next phase.


## Phase 3 benchmark protocol

`python -m t10.benchmark --list` lists the 12 synthetic workload slugs,
`snap`, `brainlinks`, and the four queue class names. The SNAP and Brainlinks
cases use complete directed edge lists and the Phase 2 source policy.
`--workloads`, `--queues`, `--algorithms`, and `--modes` accept comma-separated
values or `all`. Algorithms are `single,multi`. Modes are
`batch,bfs,latency,memory,traced`. The normal defaults use all workloads,
four queues, both algorithms, all modes, five trials and one warm-up.
`--quick` defaults to Path 256, one trial and zero warm-ups. Explicit flags
override these defaults. Use separate output directories for separate runs.

### Timing

- Before measurement, a deque-backed recorder captures the ordered enqueue
  and dequeue sequence from each BFS case. Each queue is checked against the
  trace and against reference distances before measurement. Graph loading and
  generation, checks, CSV writes, and memory tracing stay outside stopwatch
  intervals.
- Mixed replay measures the complete trace as one batch. The enqueue batch
  starts empty and inserts the same payloads consecutively, including growth
  when it occurs. The dequeue batch drains a queue prefilled with those values
  outside the stopwatch. The two homogeneous batches represent different
  occupancy histories from BFS. They estimate the costs of their defined
  batches, while mixed replay estimates the average over BFS queue operations.
- Whole BFS is timed separately with statistics return disabled. It includes
  queue construction, graph scanning, distance calculation and the existing
  BFS bookkeeping. Batch timing excludes queue construction. The queue work
  counters remain enabled in their implementations.
- Trials use fresh instances. For every case the first queue rotates by one
  position per run, including warm-ups. Timing and traced replay disable cyclic
  garbage collection temporarily. Reference counting, list release, allocation
  and interpreter effects still apply. Warm-ups are discarded. Structural
  memory snapshots run once per case/queue because the logical sequence is fixed.
- `perf_counter_ns()` supplies elapsed wall-clock nanoseconds. The metadata
  reports the underlying clock and nominal resolution, which do not guarantee
  nanosecond measurement accuracy. Batch results include loop, dispatch, and
  queue instrumentation costs. Latency mode adds a clock reading on each side
  of each queue call and maintains a measurement record between calls. These
  effects and OS scheduling can distort short samples and tails. No timer
  overhead is subtracted.
- Batch summaries use one duration/operation-count value per trial, or total
  nanoseconds for whole BFS. Latency summaries group by trial and operation
  type. They report count, arithmetic mean, sample standard deviation,
  median, p95, p99, and maximum. Percentiles linearly interpolate at
  `(n-1)*p` in the sorted sample. Standard deviation is blank for a single
  sample. A measured maximum is specific to these trials.

### Memory

Structural bytes are the sum of shallow `sys.getsizeof` measurements of
the queue object and its attribute dictionary, backing lists (all allocated
space), and linked nodes and their dictionaries. Both active and old rings
count during incremental migration. The history list's shallow bytes appear
both in total structural memory and a separate column. The accounting
excludes payloads, referenced integers and shared type objects. Total reserved
slots sum ring lengths and are blank for linked queues. Bytes per live
element are blank at size zero. Structural accounting is specific to the
Python implementation and does not estimate process RSS.

The runner samples after every queue operation and writes the initial, peak,
post-growth, migration-end and drained states. A separate fill-and-drain case
also records the controlled occupancies 4, 5, 8, 9, 16, 17, 64, 65 and 256,
with the initial row representing occupancy zero. Between-call structural
measurements cannot see the transient overlap of lists allocated and released
within an ordinary doubling call. The separate tracemalloc replay starts
after graph, trace and payload creation and before queue construction.
It can catch traced Python allocations during that overlap and during
incremental growth. It also includes allocations from counters, replay and
interpreter activity. Capacity slots, structural bytes, and traced peak
bytes answer different questions. Retained measurements keep the drained
queue alive.

### Output and reproducibility

- `timing_trials.csv` has one timed interval per case, queue, trial and
  experiment, with operation count, duration in ns, and batch ns/operation.
  `timing_summary.csv` aggregates by case, queue and experiment.
- `operations.csv` records the shared operation index, kind, payload and
  preceding occupancy. `operation_latency.csv` adds queue, trial and duration
  in ns. Join on workload, algorithm and operation index.
  `latency_summary.csv` aggregates each operation type within each trial.
- `structural_memory.csv` records occupancy, slots, bytes and event.
  `traced_memory.csv` retains trial peaks and drained allocations in bytes.
  `traced_summary.csv` aggregates those trials.
- `metadata.json` records the environment, selected parameters, Git HEAD and
  dirty status, module and dataset SHA-256 hashes, source selections and
  trace hashes. `skipped.csv` records missing or unreadable dataset cases.
  CSV files for deselected modes contain headers only.

Keep raw output, the particular source revision or dirty diff, and dataset
checksums together. Repeat with a quiet machine and a fixed Python build.
Use occupancy counter snapshots and timing summaries as preliminary
measurements before running the full study.


## Phase 4 frontier analysis

Select `--modes frontier,latency` for joined results. Frontier mode is opt-in
and the Phase 3 default modes still work. The runner replays the captured BFS
sequence twice on fresh queues and checks FIFO outputs, exact occupancy, and
equality of all per-operation work fields. It reads capacities, reserved
list lengths, migration state, and counter deltas in these untimed replays.
Depth is the vertex's shortest hop distance from the chosen source set.
Occupancy is the number of items in the queue and can span more than one depth.

Latency replay uses a fresh queue and the same operation sequence. It records
occupancy outside each stopwatch interval and captures the actual dequeue
value. The join verifies record count, contiguous index, operation, vertex,
and occupancy on both sides for every row. Work and latency share the case
and queue in the same invocation, and the joined rows retain the latency
trial. The runner does not import older CSVs. Keep metadata, which records
source and dataset hashes and the shared trace hash, with the results.

Events are exclusive for aggregation. A growth enqueue is labeled `growth`
even when it also starts migration and copies one item. The operation that
releases the old ring is `migration_end`, even when it copies one item.
Other operations that copy an old item during migration are `migration_copy`.
An operation that leaves migration active without copying is `migration_active`.
The remaining operations are `ordinary`. Independent flags and counter
deltas retain overlaps. Reserved slots include both rings while migration
is active and are blank for the linked queue.

| Output | Contents |
|---|---|
| `operation_work.csv` | One row per workload, algorithm, queue and index. Includes vertex, depth, before/after queue state, work deltas, migration flags and event. |
| `latency_work.csv` | Work fields plus trial and duration in ns. |
| `frontier_summary.csv` | Counts, peak occupancy, resize count, shift/copy totals and maxima, and observed mean and maximum by operation type or all operations. In work-only mode it emits an all-operation row with no trial or latency. |
| `event_latency.csv` | Sample counts, copy counts, mean, sample SD, median, p95, p99 and maximum per trial, operation type and event. Categories without observations have no row. |
| `growth_comparison.csv` | Growth enqueue latency and ordinary enqueue latency at the same preceding occupancy within a case, queue and trial. A missing ordinary row means no exact match. |
| `occupancy_latency.csv` | Linked-list enqueue/dequeue and shifting-array dequeue distributions in occupancy bins 0, 1, 2–3, 4–7, and so on, separated by event. |
| `dequeue_correlations.csv` | Shifting dequeue Pearson correlations across occupancy, shifts and latency within each trial. Constant inputs and fewer than two samples leave correlation blank. |
| `highest_latency.csv` | Five longest operations per case, queue and trial, breaking ties by operation index. |

The work trace records deterministic slot movements. Python list allocation,
initialization and release are outside the copy counter. A growth or migration
boundary can coincide with a latency spike, and the labels alone cannot
establish the cause. Small event groups support descriptive statistics only.
Timer resolution, clock-call overhead, state reads between calls, scheduling,
and allocator state can affect measurements. Observed maxima describe the
recorded trials and do not establish a theoretical bound.

Phase 3 structural memory counts shallow container storage, both live backing
rings, unused slots, and linked nodes. Shared payloads and scalar referents
are excluded. Controlled occupancies and growth/migration rows retain the live
element denominator, with a blank ratio when empty. Structural snapshots see
completed queue calls. Transient overlap during ordinary doubling can appear
in the separate traced Python allocation peak. That experiment requires
tracemalloc to be inactive on entry to avoid including unrelated live traces.
