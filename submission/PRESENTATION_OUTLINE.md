# T10 presentation outline

Use the slide sequence as a guide. The bundled SVGs work for zooming and
the PNGs are alternatives for slide software.

| Slide | Essential content | Existing figure or diagram | Speaker notes | Main point |
|---|---|---|---|---|
| 1. Same BFS, different queues | Research question, FIFO contract, four implementations. | Sketch a path beside a star with their waiting vertices highlighted. | “Both graphs can visit every vertex, but the star queues most leaves at once.” | Frontier occupancy can matter more than graph size alone. |
| 2. What each queue does | Shift array items, advance a head pointer, wrap a ring, or migrate old items. Show empty behavior and the grow-only policy. | Four small FIFO sketches using the same items. | Trace one dequeue in each sketch. Emphasize order is preserved. | Same behavior, different internal work. |
| 3. Incremental growth | Old suffix, cursor, new ring, direct arrival, direct dequeue and release. | Two-ring sketch followed by the copies and slots panels of [Star trace](results/figures/07_star_frontier.svg). | “C old slots and at least C enqueues before the new ring fills.” Separate the copy bound from list allocation. | One live copy at most per enqueue is a design property. |
| 4. How we compared | Both BFS variants, matched synthetic tiers, observed SNAP, supplementary Brainlinks, two warm-ups and five trials, independent reference. | [Source effects](results/figures/13_source_comparison.svg), top two panels. | Explain same input ordering and that mixed replays, individual latency, and memory use distinct passes. | Workload and measurement scope were controlled. |
| 5. Average performance | Circular and linked case counts, competitive shifting on paths, costly shifting on wide stars. | [Mixed replay](results/figures/01_mixed_synthetic.svg) or [shifting occupancy](results/figures/10_shifting_occupancy.svg). | Explain q−1 shifts per dequeue and the star's quadratic count. Read the log scale aloud. | Average rankings depend on occupancy and experiment. |
| 6. Growth and latency tails | Higher ordinary copy peaks, lower incremental growth means, five overall maximum exceptions. | [Growth at matched occupancy](results/figures/09_growth_events.svg). | Contrast the 50 growth observations per queue on Star 4096, then mention the five ordinary-operation exceptions. | Lower copy work helps growth events, while observed maxima remain variable. |
| 7. Memory trade-off | Linked nodes, retained array capacity, simultaneous rings, traced versus structural scope. | [Memory overview](results/figures/11_memory_overview.svg) or [matched bytes/item](results/figures/12_matched_occupancy_memory.svg). | Use 65 live elements as a concrete comparison. Explain why the two peaks can differ. | Storage, retention, and transient allocations answer different questions. |
| 8. Conclusion and limits | Confirm FIFO equivalence, summarize average/time/storage trade-offs, state what was proven and what was measured. | Small evidence table from the [report](REPORT.md). | Mention one host, deterministic sources, observed maxima, and the supplementary simulation. | Queue choice depends on the objective. |

If time permits, use the short resize or SNAP demonstration in the
[defense guide](DEFENSE.md). Keep full timing tables for questions.
