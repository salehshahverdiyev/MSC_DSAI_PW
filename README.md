# MSC DSAI Practical Work

This project investigates queue implementations used by breadth-first search
(BFS), with a focus on average work, resizing cost, memory, and worst-case
operation behavior on graphs with different structures.

The current T10 implementation compares four FIFO queues:

1. `ShiftingArrayQueue`
2. `LinkedListQueue`
3. `CircularArrayQueue`
4. `IncrementalCircularArrayQueue`

See the detailed T10 explanation in [`t10/README.md`](./t10/README.md).

## Requirements

- Python 3.10 or newer
- Standard library for the queues, tests, and benchmark
- Matplotlib 3.11.2 for the final plotting command

The repository includes a local virtual environment in some development
setups. If available, use:

```powershell
.\.venv\Scripts\python.exe
```

Otherwise use `python`.

## Run the demonstrations

Run the small correctness and work-counter demo:

```powershell
python -m t10.demo
```

Run the work-counter comparison across four synthetic shapes and a supplementary
Brainlinks directed edge sample:

```powershell
python -m t10.real_demo --dataset brainlinks.dat --edges 40
python -m t10.real_demo --dataset brainlinks.dat --edges 1000 --no-svg
```

For each graph, an aligned table lists all four queues, correctness, visited
count, peak queue occupancy, shifted/copied elements, and resize events.
These are algorithmic work counters, not timing benchmarks. The small default
also writes SVGs; use `--output-dir bfs_visualizations` to choose the directory
or `--no-svg` to skip files for larger samples. Synthetic shapes are independent
40-vertex graphs, not real networks with substituted labels.

## Run tests

```powershell
python -m unittest discover -s t10\tests -v
```

The tests verify FIFO behavior, empty-queue errors, circular wrap-around,
incremental migration, BFS distances, graph loading, metrics, and SVG output.

## Complexity

For an adjacency-list graph with `V` vertices and `E` edges:

- Graph storage: `O(V + E)`
- BFS traversal time: `O(V + E)` assuming constant-time queue operations;
  the shifting queue adds its shifting work
- BFS auxiliary space: `O(V)`

Queue operation characteristics:

| Queue | Enqueue | Dequeue | Main cost |
|---|---:|---:|---|
| Shifting array | `O(1)` amortized | `O(n)` | shifts remaining elements |
| Linked list | `O(1)` | `O(1)` | node allocation |
| Circular doubling | `O(1)` amortized | `O(1)` | full copy during growth |
| Incremental circular | at most one old item copy | zero old item copies | backing-list initialization and release |

The retained `measure_bfs` helper provides illustrative whole-run time and
traced memory. The CLI displays work counters. Incremental migration bounds
live item copying per operation. Python backing-list initialization, release,
and instrumentation still affect worst-case execution time.

## Data

`brainlinks.dat` is a local two-column directed edge list. The real-data demo
loads a bounded number of unique edges and compacts their vertex IDs for
visualization. The checked-in local file contains 1,960,108 rows, 957,853
unique directed edges, and 10,000 vertices. The default uses 40 unique edges;
`--edges 1000` selects a larger genuine prefix sample, not a random sample.
The local file matches the Quantware QNR15 archive byte for byte and represents
a simulated neural network. Redistribution permission is unverified. The
primary real-world workload is Stanford SNAP email-Eu-core. See [RUN.txt](./RUN.txt)
for acquisition and [t10/README.md](./t10/README.md) for the workload matrix.

The optional C. elegans dataset instructions and expected metadata are in
[`RUN.txt`](./RUN.txt).

## Project structure

```text
MSC_DSAI_PW/
├── t10/
│   ├── bfs.py          BFS implementation
│   ├── demo.py         correctness and work-counter demo
│   ├── graph.py        graph generators and data loaders
│   ├── workloads.py   reproducible graph and source selections
│   ├── queues.py       four queue implementations
│   ├── real_demo.py    work comparison and SVG generation
│   ├── README.md       detailed T10 report
│   └── tests/          deterministic test suite
├── brainlinks.dat      supplementary simulated network
├── RUN.txt             dataset and execution notes
└── README.md           project overview
```


## Benchmarking

Run from the repository root. Use a fresh results directory for each run.

```powershell
python -m t10.benchmark --list
python -m t10.benchmark --quick --output-dir benchmarks/results/smoke
python -m t10.benchmark --workloads star-256,snap --repetitions 4 --warmups 1 --output-dir benchmarks/results/preliminary
```

The benchmark replays a shared BFS queue trace and measures whole BFS separately.
It also offers individual latency and queue memory experiments. CSVs retain raw
trials and summaries, and metadata records the environment and input checksums.
See [t10/README.md](./t10/README.md) for the measurement definitions and [RUN.txt](./RUN.txt)
for dataset setup. Treat small runs as preliminary checks.


## Frontier and latency analysis

Run `t10.benchmark` with `--modes frontier,latency` to collect deterministic
queue work and pair it with individual latencies from the same run. Workload,
algorithm, queue, and operation index identify matching operations. Use
`--modes frontier` for work counts alone. See [t10/README.md](./t10/README.md)
for event definitions and output tables.


## Research findings

The [Phase 6 findings](t10/FINDINGS.md) explain the validated results and link
to the figure inventory. Plotting instructions are in [RUN.txt](RUN.txt).


## Final submission

Start with the [submission guide](submission/README.md), [report](submission/REPORT.md),
[defense guide](submission/DEFENSE.md), and [presentation outline](submission/PRESENTATION_OUTLINE.md).
