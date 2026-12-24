# Portal 2 gameplay performance

## Where the work runs

Start with `client/client_portal2.vpc` and `server/server_portal2.vpc` and follow their base project includes. The archive contains code for several games. A file's presence under `game` alone does not establish that Portal 2 builds it.

* The client maintains the spatial leaf lists used to select renderables for each view. In `client/clientleafsystem.cpp`, RenderableChanged queues a handle once. RecomputeRenderableLeaves processes a batch in reverse order. Removing a queued renderable now uses a stored slot, with four bytes of extra field storage per renderable. FastRemove moves the tail into that slot. Any entries queued during recomputation also receive updated slots after the batch is dropped.
* Both builds compile `shared/portal/paint_stream_manager.cpp` and `paint_blobs_shared.cpp`. The manager runs stream pre-updates, assembles a disposable pointer list, advances simulation, then runs post-updates. PaintBlobUpdate now compacts that list in place. The existing two partitions yield beam, air and streak ranges. Air and streak feed SIMD and collision directly. Only beam exceptions need a separate collision list. Passing an owning stream's list here would reorder it.
* In `server/portal2/paint_database.cpp`, PreClientUpdate filters paint before applying it to brushes, collecting changed bounds, updating affected entities and batching messages. The first linear scan collapses coincident splats. For at least 128 remaining impacts spanning more than eight threshold radii, the server sorts an auxiliary index along the widest axis. It checks full distances inside that window and replays removals in slot order. This preserves the original winner for overlapping chains. Dense windows can still require quadratic work.
* `gameui` contains menus and dialogs. `gc` contains game coordinator code, including lobby and party management. Neither participates in these measured loops. `externaltests` contains test infrastructure.

## Reproduce the isolated measurements

Run `python3 game/externaltests/paint_perf.py` from the repository root with Python 3 and g++ installed. The script compiles the changed loops against lightweight container and math substitutes. It compares retained IDs in order against the previous algorithm on 2,000 deterministic batches and checks queue slot repairs. Timings are the median of five runs and include copying the paint input or filling and draining the queue.

The queue workload removes every queued handle in shuffled order. Ordinary rendering often drains the queue without any individual removals. The benchmark excludes tree traversal, model drawing, GPU time, networking and physics. Small batches can be slower. The 128-entry and eight-radius cutoffs are tuning choices for synthetic data.

For end-to-end validation, rebuild both modules with a compatible Source toolchain. Compare the same recorded views and input on both builds, including overlapping paint colors, tractor beams, a room without paint, split-screen views and level transitions. Measure frame-time percentiles, server tick time and actual queue sizes alongside the paint and leaf-system profiler scopes.

## Translucent sorting and paint packets

Run `python3 game/externaltests/render_packet_perf.py` to compare the new loops with the algorithms in a43d5bd. The harness extracts the current production functions and supplies simplified render entries, math, brush pointers and containers. It checks the full draw order and the exact packet sizes and center coordinates. Set `CXXFLAGS="-O1 -fsanitize=address,undefined"` to run with sanitizers.

The client sorts translucent entries **per BSP leaf and view**. The old algorithm walked backwards after every swap. The replacement keeps its three stable passes over strides 4, 2 and 1 so equal-depth objects draw in the same order. Already ordered input skips sorting. Small runs use insertion sort. Larger finite inputs use merge sort with one reusable half-run buffer, which grows beyond its inline capacity above 129 entries. Nonfinite input stays on the comparison-based insertion path.

The server previously scanned the remainder of a brush and type group for each outgoing PaintWorld message. It now stops at the existing payload limit and sums the packet positions in the same pass. No packet layout changes are required. Empty frames skip recipient setup.

Sample median microseconds from five timed runs on the cloud CPU with g++ -O2 follow. Each workload reuses a fixed input. The sort timings include copying entries and projecting depths. Packet timings cover grouping and center calculation only.

| Workload | a43d5bd | New | Ratio |
|---|---:|---:|---:|
| 32 random entries | 0.480 | 0.266 | 1.8× |
| 512 random entries | 231.058 | 9.722 | 23.8× |
| 512 ordered entries | 1.440 | 0.889 | 1.6× |
| 2,048 mixed impacts | 3.117 | 1.758 | 1.8× |
| 2,048 same-brush, same-type impacts | 16.918 | 1.698 | 10.0× |

Large single-leaf and single-brush inputs are stress tests. Their frequency in real maps is unknown. These ratios apply to separate operations and cannot be multiplied together. In-game verification should also compare translucent surfaces at equal depths and capture PaintWorld messages at packet boundaries.
