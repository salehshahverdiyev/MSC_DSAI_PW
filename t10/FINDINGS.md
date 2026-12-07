# T10 research findings

## Research question

How do four FIFO queue implementations affect breadth-first search as graph
structure, graph size, and starting vertices change? We compare average queue
and whole-BFS time, live-element movement, observed individual latency, and
queue storage. The four queues share the same API and graph inputs.

## Implementations and complexity

| Queue | Implementation | Enqueue | Dequeue |
|---|---|---|---|
| Shifting array | List starts at four slots and doubles when full. Removal shifts remaining items forward. | O(1) amortized; Θ(n) on growth | Θ(n) at occupancy n |
| Linked list | Singly linked nodes with head and tail. Enqueue allocates a node. | O(1) pointer work | O(1) pointer work |
| Circular doubling | Logical head and tail wrap modulo capacity. Growth copies the live sequence into a doubled ring. It does not shrink. | O(1) amortized; Θ(n) on growth | O(1) slot work |
| Incremental circular | Doubles the ring and retains the old one during migration. New arrivals enter the new ring; enqueue moves at most one old live item and dequeue moves none. | O(1) slot work per call; O(1) amortized list management under geometric growth | O(1) slot work; release of the old list can scan its slots |

These are bounds for the code under the stated indexing and storage model.
The incremental ring stores live items in logical sequence order. Unresolved
old sequence numbers lie from the migration cursor to the old end; other
live items are in the new ring. Each buffer maps positions modulo its own
length. A dequeue at the old cursor consumes that item directly and advances
the cursor. A growth from capacity C has C old items and needs at least C
enqueues, counting the trigger, to fill 2C slots. Each of those enqueues
resolves an old item while migration is active. The old ring can therefore
be released before the next growth. Python list initialization and release,
counter updates and integer sizes are outside the bounded live-copy model.
In particular, this is **not a strict worst-case O(1) Python runtime claim**.

## Workloads and method

Single-source BFS measures hop distance from one start. Multi-source BFS
seeds all sources in deterministic order and measures the shortest hop
distance from any start. Path, star, binary tree and grid use matched tiers of
256, 1,024 and 4,096 vertices. Their respective queue patterns are a narrow
wavefront, a burst from the hub, growing levels, and gradually expanding
geometric boundaries. Multi-source seeds are spread along the path, use the
hub and three leaves of the star, include the root, two near-root vertices
and a leaf in the tree, and use the grid corners. Single-source starts at
zero on synthetic graphs. See [workloads.py](workloads.py) and
[the protocol](README.md) for exact policies. An undirected synthetic edge
contributes two adjacency entries.

[Stanford SNAP email-Eu-core](https://snap.stanford.edu/data/email-Eu-core.html)
is the observed communication network. The full directed graph has 1,005
vertices and 25,571 edges. The supplementary Brainlinks graph is a simulated
neural network. Its local file matches the
[Quantware QNR15 archive](https://www.quantware.ups-tlse.fr/QWLIB/) and gives
10,000 vertices and 957,853 unique directed edges after ordered-pair
deduplication. Direction and self-loops are retained. Directed starts are the
highest-outdegree vertex or four highest-outdegree vertices in ranked order,
with ties broken by ascending original ID. This favors hubs. Metadata records
the counts, hashes, and source IDs: SNAP 160 or (160, 82, 121, 107);
Brainlinks 152 or (152, 1660, 171, 1704).

Phase 5 used 14 graphs × two algorithms × four queues, two warm-ups and five
measured trials. The run used CPython 3.15.2 on Windows 11 and
QueryPerformanceCounter with 100 ns nominal resolution. Queue order rotated
and each replay used a fresh instance. BFS traces were captured outside
timing, with the same payload and queue operation order for every queue.
Cyclic GC was disabled for timing and traced allocation replay. The validator
matched exact distances, dequeue order, work and occupancy with independent
deque traversals and raw records. This is tested correctness, not a proof
by enumeration for untested inputs.

### Evidence map

Paths below are relative to [the validated run](../benchmarks/results/final/).
Use the case keys `workload, algorithm, queue` and add `trial`,
`operation_index` or `operation` where applicable. PNGs and SVGs share the
same figure IDs. The [figure inventory](../benchmarks/results/final/figures/figure_inventory.csv)
lists exact data inputs.

| Reference | Source | Calculation |
|---|---|---|
| A | `summary/case_queue_summary.csv` | Trial means and sample SD for mixed, homogeneous and whole BFS; also visits, occupancy, counters and memory |
| B | `summary/pooled_operation_latency.csv` | Pooled five-trial individual distributions by operation; observed overall max is max across the two types |
| C | `summary/pooled_event_latency.csv`, `matrix/growth_comparison.csv` | Pooled per-event distribution, or one growth observation per occupancy and trial in the illustrated cases |
| D | `matrix/latency_work.csv`, `matrix/highest_latency.csv` | Actual operation observations and their timing context |
| E | `matrix/dequeue_correlations.csv` | Pearson r by trial from observed dequeue latency and occupancy |
| F | `summary/controlled_occupancy_memory.csv`, `summary/matched_bfs_occupancy_memory.csv` | Shallow structural bytes divided by the live count at an explicit occupancy |
| G | `matrix/metadata.json`, `summary/validation.json`, `source-manifest.json` | Experimental settings, hashes, traversal coverage, and validation outcomes |

## Average performance and frontier growth

- **Mixed replay.** Lowest mean across the 28 workload/algorithm cases:
  circular doubling 19, linked list 7, shifting 1, incremental 1. Whole BFS
  lowest means were circular 21 and linked 7. These counts compare the lowest
  observed trial mean within each case without testing significance. For
  breadth-heavy single-source Star 4096, linked averaged 200.5 ns/op, circular
  221.6, incremental 286.7, and shifting 49,573.0. For narrow single-source
  Path 4096, the corresponding means were 173.9, 170.2, 166.2, and 160.9.
  (A, minimum `mixed_mean_ns_per_op` or `bfs_mean_ns`; Figs. 01 and 03.)
- **Homogeneous batches.** Shifting had the lowest enqueue-only mean in
  24 of 28 cases. That batch fills from empty without dequeues. On Star 4096
  single-source its fill mean was 160.7 ns/enqueue, while its prefilled
  drain mean was 98,748.7 ns/dequeue. These batches have different occupancy
  histories from BFS. (A, `enqueue_batch_mean_ns_per_op` and
  `dequeue_batch_mean_ns_per_op`; Fig. 02.)
- **Shifting scales with actual occupancy.** Every nonempty dequeue shifts
  exactly q−1 elements at preceding occupancy q. A star reached from its
  center visits n vertices with a leaf burst of n−1. Shifts sum to
  (n−1)(n−2)/2, giving Θ(n²) queue work despite only n−1 undirected edges.
  A path from one endpoint has peak one and zero shifts. General traversal
  includes adjacency scanning plus the sum of per-operation queue costs.
  On the single-source star tiers, shifts were 32,385, 522,753, and 8,382,465.
  At Star 4096, five Pearson occupancy/latency coefficients were
  0.976, 0.998, 0.994, 0.998, and 0.995 (rounded). Path 4096 single-source has
  constant occupancy before dequeue, so r is undefined. SNAP and Brainlinks
  also show positive r in all five single-source trials, with ranges
  0.818–0.993 and 0.909–0.993. This is a correlation of recorded latencies.
  (A, `total_shifted_elements`; E, `occupancy_latency_r`; Fig. 10.)

## Individual latency and resizing

Maximum observed copies per operation were 8,192 for each ordinary array,
one for incremental, and zero for linked list. Every incremental dequeue
copied zero old items. That bounded copying follows from the implementation;
the counts confirm it on the tested traces. On the 25 comparable cases with
growth, incremental had a lower observed mean growth latency in all 25.
The median of the casewise incremental/doubling mean growth ratios was
0.253. On Star 4096 single-source, the 50 growth observations per queue had
medians of 6.55 µs for doubling and 1.10 µs for incremental, with maxima of
159.9 and 11.5 µs respectively. Incremental migration-copy enqueues
(20,360 observations) had median 0.4 µs and maximum 11.8 µs. Its five
migration-end dequeues had median 1.8 µs and maximum 5.7 µs. On complete
Brainlinks single-source, the 60 growth enqueues per queue had medians
12.4 and 1.7 µs. These distributions include all measured trials. Figs. 07
and 08 show trial 1 only, with every point and a common operation-index axis.
Fig. 09 uses all five trials at identical preceding growth occupancies.
(A, maxima across `max_copied_elements`; C, `event=growth`,
`migration_copy`, or `migration_end`; D, `trial=1`; Figs. 04, 06–09.)

**Five exceptions to a lower overall maximum.** Incremental had a lower
overall observed maximum in 23 of 28 cases and a higher one in the following
five. Each row compares the largest duration across both operation types and
five trials. Every incremental maximum below was ordinary, with zero copies,
no growth, and no migration. The same boundary does not explain either
implementation's maximum in several of these pairs.

| Workload | BFS | Doubling max (µs) | Incremental max (µs) | Incremental context |
|---|---|---:|---:|---|
| Grid 16×16 | Multi | 1.7 | 8.2 | Trial 5, index 477, enqueue at occupancy 11 |
| Grid 16×16 | Single | 1.8 | 2.2 | Trial 2, index 0, enqueue at occupancy 0 |
| Grid 64×64 | Single | 9.0 | 36.9 | Trial 5, index 6317, enqueue at occupancy 43 |
| Path 1024 | Multi | 2.9 | 26.2 | Trial 5, index 818, dequeue at occupancy 6 |
| Path 256 | Single | 0.8 | 1.1 | Trial 2, index 0, enqueue at occupancy 0 |

Source: D, maximum `duration_ns` per queue and case over trial maxima.
The [exception CSV](../benchmarks/results/final/figures/incremental_maximum_exceptions.csv)
includes both operations and flags for every pair. No individual cause can be
identified from this evidence. The largest latency anywhere in the matrix
was 4,917.2 µs on a Brainlinks single-source shifting-array dequeue at
occupancy 8,134 (trial 4, index 11570, 8,133 shifts). It remains in the raw data.
An observed maximum is a sample statistic. It cannot establish a universal
execution-time bound.

## Memory

Structural memory includes shallow queue and container sizes, unused slots,
both incremental rings, linked nodes and capacity-history storage; shared
payload objects are excluded. For Star 4096 single-source, structural
peak/drained bytes were 33,192/33,192 shifting, 557,168/248 linked,
33,200/33,200 circular, and 49,664/33,224 incremental. At 65 live items in
the controlled fill, bytes per live element were 21.29, 139.82, 21.42, and
30.52 in the same order. Incremental had 192 reserved slots while doubling
had 128. Linked queues release nodes on drain; grow-only arrays retain
capacity. (A, structural peak and drained columns for Star 4096; F, controlled
`event=occupancy,live_elements=65`; Figs. 07, 08, 11, 12.)

Across the 28 matching cases, the median of incremental/doubling ratios was
1.441 for **peak structural bytes**, but 1.010 for **mean traced peak**.
Structural snapshots happen between calls. They retain both incremental
rings across operations, but cannot capture a brief old/new overlap inside
a doubling call. The separate tracemalloc experiment includes that overlap
when traced and also includes Python allocation activity around replay and
queue bookkeeping. The scopes differ. Neither measure is process RSS.
(A, paired ratios of `structural_peak_bytes` and
`traced_peak_mean_bytes`; Fig. 11.)

## Single-source versus multi-source BFS

The two algorithms visited the same number in every tested pair with these
seeds. Queue peaks changed in 11 of 14 graphs. Paths reached peaks 1/6,
grids went from 16/32/64 to 32/64/128, and the star peaks were unchanged.
SNAP visited 965 vertices in both cases, with peaks 685/698, while full
Brainlinks visited 10,000, with peaks 8,364/8,354. The same graph and visit
count can produce another queue workload when seeds change the discovery
order. For Grid 64×64 with shifting, the mean mixed cost was
1,172.5/2,157.6 ns/op and mean whole BFS was 9.865/18.134 ms
(single/multi); zero-copy dequeue behavior alone would not capture its
shifting cost. Fig. 13 provides per-case ratios for visits, peak occupancy,
mixed time, whole BFS and the maximum individual latency. (A, `visited`,
`peak_queue`, mixed and BFS means; B, max across operation types; Fig. 13.)

## Answers to the seven requirements

1. **Interface and empty behavior.** All four expose `enqueue(value)`,
   `dequeue()` and `is_empty()`. Empty dequeue raises
   `IndexError("queue is empty")`. FIFO/refill and `None` payloads are tested.
2. **Doubling and wrap-around.** The ordinary ring doubles when full and
   never shrinks. A deterministic test exercises growth with its head wrapped.
3. **Incremental migration.** The two-ring invariant and progress argument
   above prove a constant bound on live copies and on slot work per
   operation in the fixed-width indexing model. Python list initialization
   and disposal can cost Θ(C), so strict worst-case constant runtime is
   unproven and does not hold under a model charging each of those slots.
4. **Short timing and memory per element.** Repeated timed batches average
   timer costs over many operations. Individual latency is measured separately
   with a higher per-operation measurement burden. Structural byte ratios use
   explicit live occupancies, including during growth, and distinguish empty
   retained bytes. Traced peaks are a separate scope. (Figs. 01–06, 11, 12.)
5. **Algorithms and graphs.** Single-source and multi-source BFS exercise
   distinct starting frontiers. Matched synthetic sizes separate graph shape
   effects; SNAP adds an observed network and Brainlinks adds a large
   supplementary simulation. Results depend on the deterministic seeds.
6. **Spikes and frontier growth.** Joined operation indexes align occupancy,
   growth, migration completion, movement counts, and observed latency.
   Exact-occupancy growth comparisons and shifting correlations characterize
   repeated patterns. They cannot establish the cause of every spike.
   (Figs. 07–10.)
7. **Equivalent behavior.** Normal tests include independent deque references,
   wrapped growth, duplicates and empty behavior. Final validation compared
   exact sequences, distances and occupancies across all four queues for the
   complete matrix (G). The tested FIFO and traversal results agree.

## Limitations and conclusion

Five repeated trials characterize one host and interpreter. Measurements
include loop and counter costs, and individual measurements add clock reads.
No overhead was subtracted. Small event groups and scheduling or allocator
variation limit claims about tails, especially at the nominal 100 ns clock
resolution. The study uses directed source choices biased toward hubs and
only one observed real-world network. Supplementary Brainlinks is a model.
Structural snapshots exclude payloads and shared referents by design.

Circular doubling and linked queues supplied most of the lowest observed
averages. Shifting remained competitive on the narrow single-source path but
became much more costly on wide frontiers. Incremental resizing removed the
large single-call live-copy burden and lowered mean growth latency in each
case with a matched growth event. Its additional migration state and live
ring storage cost time and memory, and several ordinary operations produced
higher observed maxima. Those trade-offs distinguish the proven copy bound
from measured Python latency.
