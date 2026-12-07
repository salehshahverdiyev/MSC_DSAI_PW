# T10 — Implementing a Queue
## FIFO representation, frontier occupancy, and breadth-first search

### Abstract

We compared four FIFO queues on single-source and multi-source breadth-first search (BFS) using 12 synthetic graphs, the observed SNAP email-Eu-core network, and a supplementary simulated neural network. All 112 queue, graph, and algorithm combinations passed validation against an independent reference. Circular doubling and linked lists led most comparisons of average time on the test host. The shifting array was competitive with narrow frontiers, but moving items after each dequeue made it expensive on wide ones. Incremental migration capped live copies at one per enqueue and zero per dequeue. It lowered mean growth-event latency in all 25 cases with growth, while five cases had a higher overall observed maximum. This difference separates an algorithmic copy bound from runtime behavior in Python. [Validation](results/summary/validation.json) · [Case results](results/summary/case_queue_summary.csv) · [Event results](results/summary/pooled_event_latency.csv) · [Exceptions](results/figures/incremental_maximum_exceptions.csv)

### 1. Research question and motivation

**How does the choice of FIFO queue change work, time, memory, and latency in BFS as the graph and starting vertices change?** Our objectives were to implement a shared FIFO contract, establish operation bounds under an explicit model, test equivalence, and compare measurements using the same graphs and operation sequences. A traversal's vertex count alone gives little information about when items arrive or how many wait. That difference matters when dequeue work grows with occupancy or an enqueue triggers a resize.

### 2. Queue design and theoretical complexity

All implementations accept `enqueue(value)`, `dequeue()`, and `is_empty()`. A nonempty dequeue returns the oldest item. Empty dequeue raises `IndexError("queue is empty")`. Occupancy is tracked separately from payload values, so `None` can be an item.

| Representation | Design | Enqueue | Dequeue |
|---|---|---|---|
| Shifting array | List begins at capacity four and doubles when full. Dequeue shifts the remaining items left. | Amortized O(1), Θ(n) on doubling | Θ(n) at occupancy n |
| Linked list | One node per item, with head and tail references. | O(1) pointer work, plus node allocation | O(1) pointer work |
| Circular doubling | Head and tail wrap modulo capacity. Growth copies live items in FIFO order to a doubled list. Neither circular queue shrinks. | Amortized O(1), Θ(n) on doubling | O(1) slot work |
| Incremental circular | New arrivals enter a doubled ring. The old ring is gradually consumed or copied. | At most one live copy and O(1) slot work per call | Zero copies and O(1) slot work per call |

The array costs use a fixed-width indexing model. Geometric growth makes total list initialization and release work amortized O(1) per enqueue. Python can initialize Θ(C) slots at growth or scan Θ(C) slots when releasing an old list of capacity C. List and node allocation, interpreter counter updates, and integer representation also affect elapsed time. The live-copy bound is **not a strict worst-case O(1) Python runtime guarantee**. [Implementations](../t10/queues.py) · [Design notes](../t10/README.md)

**Incremental invariant.** Live items have logical positions in `[head, head + size)`. During growth, unresolved positions in `[cursor, old_end)` live in the old ring. Every other live item is in the new ring. Each ring maps positions modulo its own capacity. An enqueue moves the item at the cursor when migration is active, clears its old slot, and writes the arrival at the tail. A dequeue at the cursor removes the old item directly and advances the cursor. Removed items are never copied later. When the cursor reaches the old end, the queue drops the old ring. A growth from C to 2C starts with C old items and requires at least C enqueues to fill the new ring, counting the trigger. Each enqueue resolves one old slot while migration is active, and dequeues can resolve additional slots. The old ring therefore finishes before the next growth. [Implementation, `IncrementalCircularArrayQueue`](../t10/queues.py#L123)

### 3. Algorithms and workloads

Single-source BFS finds shortest hop distances from one start. Multi-source BFS initializes every distinct source at distance zero in first-occurrence order and finds the shortest distance from any source. It rejects invalid or empty source collections. Both preserve adjacency order and use `-1` for unreachable vertices. We used paths, stars, binary trees, and square grids at 256, 1,024, and 4,096 vertices. The shapes provide narrow, burst, level-driven, and gradual frontiers respectively. Synthetic single-source starts at zero. Multi-source uses four spread path vertices, a star hub and three leaves, a tree root with two near-root vertices and one leaf, or the grid corners. An undirected edge contributes two adjacency entries. [Source policy](../t10/workloads.py) · [BFS](../t10/bfs.py)

SNAP email-Eu-core contains **1,005 vertices and 25,571 directed edges** from observed internal email communication. Supplementary Brainlinks contains **10,000 vertices and 957,853 directed edges** after deduplicating ordered pairs in the simulated network. Both retain direction and self-loops. Directed sources are the highest-outdegree vertex or the four highest ranked vertices, ties broken by original ID. SNAP starts are 160 or (160, 82, 121, 107). Brainlinks starts are 152 or (152, 1660, 171, 1704). These choices favor hubs. [Dataset metadata and IDs](results/matrix/metadata.json) · [Dataset access and checksums](README.md)

### 4. Experimental method and correctness

The final run used two warm-ups and five measured trials for every applicable experiment, with identical queue traces, fresh queues and rotated queue order. It used CPython 3.15.2 on Windows 11 and `perf_counter_ns()` with 100 ns nominal resolution. Cyclic garbage collection was disabled during timed sections and traced replay. The mixed queue replay uses actual BFS operations. Enqueue-only fill and prefilled dequeue-only drain are homogeneous microbenchmarks with their own occupancy histories. Whole BFS is timed separately, including graph scanning. Individual latency is recorded on another replay, with clock calls around one operation. A separate untimed replay records work and occupancy, validates alignment by operation index, and joins these records to latency. No timer overhead is subtracted. [Run configuration](results/matrix/metadata.json) · [Protocol](../t10/README.md)

The tests exercise FIFO, empty/refill, wrapped doubling, pending-overflow regression, randomized queue sequences, and exact BFS distances and order. The final run independently compared distances, exact traversal, occupancy, and work across **112 combinations** and validated **560 measured queue-case trials**. This establishes agreement for the tested cases. It does not replace the incremental invariant or generalize performance to other environments. [Tests](../t10/tests/) · [Audit](results/summary/validation.json)

### 5. Average costs and frontier effects

Circular doubling had the lowest mean mixed replay time in **19 of 28** graph and algorithm cases, linked list in **7**, and shifting and incremental in **one each**. Whole BFS means favored circular doubling in **21** and linked list in **7**. These are counts of the lowest measured mean for each case. On Star 4096 single-source, the mixed means were **49,573.0, 200.5, 221.6, and 286.7 ns/op** in shifting, linked, circular, incremental order. On Path 4096 single-source the corresponding means were **160.9, 173.9, 170.2, and 166.2 ns/op**. The homogeneous fill favored shifting in 24 cases, which reflects a batch without shifting dequeues. [Compute minima from mixed, BFS, and enqueue means](results/summary/case_queue_summary.csv) · [Mixed replay](results/figures/01_mixed_synthetic.svg) · [Homogeneous batches](results/figures/02_homogeneous_batches.svg) · [Whole BFS](results/figures/03_whole_bfs_synthetic.svg) · [Directed timing](results/figures/05_directed_timing.svg)

At preceding occupancy q, a shifting dequeue moves exactly q−1 items. A star from its hub creates a burst of n−1 leaves, so shift work sums to (n−1)(n−2)/2. The 256, 1,024, and 4,096 vertex single-source stars recorded **32,385, 522,753, and 8,382,465** shifts. Star 4096 Pearson occupancy/latency coefficients ranged **0.976–0.998** across five trials. The single-source path occupancy is constant and its correlation is undefined. The total BFS time includes adjacency scanning and all queue operations. This explains why equal edge counts do not imply equal measured cost. [Work totals](results/summary/case_queue_summary.csv) · [Correlations](results/summary/dequeue_correlations.csv) · [Shifting figure](results/figures/10_shifting_occupancy.svg)

Both algorithms visited the same number of vertices in each case with these seeds, but peak occupancy changed on **11 of 14** graphs. For example, the 64×64 grid went from **64 to 128**, SNAP from **685 to 698** with **965** visits in both runs, and Brainlinks from **8,364 to 8,354** with **10,000** visits in both runs. Occupancy can contain items from multiple BFS depths. The source comparison figure also gives mixed, whole-BFS, and maximum latency ratios per queue. [Compare single/multi visit and peak fields](results/summary/case_queue_summary.csv) · [BFS comparison](results/figures/13_source_comparison.svg)

### 6. Individual latency and growth

The maximum live copies observed per operation were **8,192** for each ordinary array, **one** for incremental, and **zero** for linked list. Incremental's mean growth latency was lower in all **25** cases with growth. Its median casewise ratio to ordinary mean growth latency was **0.253**. On Star 4096 single-source, pooled medians were **6.55 µs** for ordinary and **1.10 µs** for incremental, with 50 observations each. The corresponding maxima were **159.9** and **11.5 µs**. Incremental migration-copy enqueues in that case had median **0.4 µs** and maximum **11.8 µs** over 20,360 observations. The five migration-end dequeues had median **1.8 µs** and maximum **5.7 µs**. Exact-occupancy panels compare the two growth paths. Timelines show all observations in trial 1 and align copied items, occupancy, growth, and migration end. [Pooled events](results/summary/pooled_event_latency.csv) · [Pooled operations](results/summary/pooled_operation_latency.csv) · [Growth at matched occupancy](results/figures/09_growth_events.svg) · [Star trace](results/figures/07_star_frontier.svg) · [Brainlinks trace](results/figures/08_brainlinks_frontier.svg)

Incremental's overall observed maximum was lower in **23 of 28** cases and higher in **five**. The latter are Grid 16×16 multi (**1.7/8.2 µs**, doubling/incremental), Grid 16×16 single (**1.8/2.2**), Grid 64×64 single (**9.0/36.9**), Path 1024 multi (**2.9/26.2**), and Path 256 single (**0.8/1.1**). All five incremental maxima occurred during ordinary operations with zero copies and no resize or migration. They are retained. Timing cannot identify their precise cause. A finite maximum is an observation rather than a theoretical upper bound. [Trials, indexes, and event flags](results/figures/incremental_maximum_exceptions.csv) · [Individual latency](results/figures/04_individual_latency_synthetic.svg) · [Directed latency](results/figures/06_directed_latency.svg)

### 7. Memory and trade-offs

Shallow structural bytes count the queue, its attribute dictionary, backing lists including unused slots, linked nodes, and capacity history, without shared payload objects. At 65 live elements in the controlled fill, bytes per element were **21.29 shifting, 139.82 linked, 21.42 circular, and 30.52 incremental**. Incremental reserved **192** slots, circular **128**. After draining, the arrays retain storage and linked nodes are released. On Star 4096 single-source, peak/drained structural bytes were **33,192/33,192**, **557,168/248**, **33,200/33,200**, and **49,664/33,224** in the same order. Bytes per live element are undefined when empty. [Controlled occupancy](results/summary/controlled_occupancy_memory.csv) · [Matched BFS occupancy](results/summary/matched_bfs_occupancy_memory.csv) · [Memory figure](results/figures/11_memory_overview.svg) · [Bytes per item](results/figures/12_matched_occupancy_memory.svg)

Across paired cases, median incremental/doubling ratios were **1.157** for mean mixed time, **1.441** for peak structural bytes, and **1.010** for mean traced peak. Structural snapshots include both incremental rings across calls and can miss the temporary old/new overlap inside ordinary doubling. Separate `tracemalloc` runs capture peak traced Python allocations, including that overlap and some replay and counter allocations. Neither measurement estimates process RSS. [Paired ratios from case summary](results/summary/case_queue_summary.csv)

### 8. Answers to the seven requirements

1. **Shared contract.** FIFO semantics, common methods, and a specified empty exception let BFS interchange queue classes.
2. **Doubling.** The ordinary ring doubles without shrinking. The wrapped-growth test exercises a nonzero head and FIFO drain.
3. **Incremental.** Two rings, logical indices, and a cursor yield a proven per-call slot-work bound under the stated model. Python list management remains capacity-dependent.
4. **Measurement.** Timed batches reduce the role of clock calls in averages. Individual latency has its own pass. Structural bytes per item use explicit occupancies and include unused capacity.
5. **Workloads.** Two BFS variants, matched synthetic tiers, one observed network, and one supplementary model exercise different arrival patterns.
6. **Spikes.** Shared operation indexes align occupancy, work, and measured latency. Correlation and event comparisons support patterns, while individual outlier causes remain unresolved.
7. **Equivalence.** Independent FIFO and BFS references verify exact distances, dequeue order, and occupancies across tested cases.

See the [defense guide](DEFENSE.md) for exact source and test anchors.

### 9. Limitations and conclusion

The results characterize one host, interpreter, and deterministic policy. Timer resolution, loop and counter overhead, memory allocation, and OS scheduling affect short durations. Five repeated trials provide descriptive statistics, particularly for rare events. Hub-biased directed starts and one observed network limit generalization. The supplementary graph is a simulation.

Circular doubling and linked queues provided useful average-time baselines. Shifting incurred substantial extra work as the frontier widened. Incremental growth traded additional bookkeeping and simultaneous ring storage for bounded live-copy work and lower measured growth-event means. Several ordinary operations still produced higher observed maxima. Queue choice depends on whether average time, predictable movement work, or storage behavior matters most.

### References and reproduction

- H. Yin, A. R. Benson, J. Leskovec, and D. F. Gleich. *Local Higher-order Graph Clustering*. KDD, 2017.
- J. Leskovec, J. Kleinberg, and C. Faloutsos. *Graph Evolution: Densification and Shrinking Diameters*. ACM TKDD 1(1), 2007. [SNAP dataset and citations](https://snap.stanford.edu/data/email-Eu-core.html)
- D. L. Shepelyansky and O. V. Zhirov. *Towards Google matrix of brain*. Physics Letters A 374, 3206, 2010. [Paper](https://arxiv.org/abs/1002.4583) · [Quantware QNR15 source](https://www.quantware.ups-tlse.fr/QWLIB/)

See the [submission README](README.md) for exact dataset setup, test commands, frozen input hashes, raw-data regeneration, and figure reproduction. The [compact evidence inventory](results/inventory.csv) identifies the included artifacts. Raw benchmark observations remain outside the package.
