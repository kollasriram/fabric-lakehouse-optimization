# Fabric Lakehouse Optimization Evidence Report

## Latest validated run

- Validation job: `d4499ba2-912a-4018-9d9f-89da95a1a519`
- Evidence export job: `f968dcfd-70d2-459e-a959-e69f5238555c`
- Evidence run: `5786a4aa-f`
- Result rows: **123** across **35** test groups
- Status: **51 PASS, 42 SUPPORTED, 30 NOT_SUPPORTED**
- Correctness mismatches: **0**
- Spark Advisor: **0 errors**
- Runtime: Microsoft Fabric Runtime 2.0
- Synthetic source: 400,000 rows in isolated `benchmark_lh.zz_opt_bench_*` tables
- Repetition: an earlier 121-row run exposed an NEE leakage flaw; the validation was fixed and rerun cleanly

The expanded suite now covers the techniques listed in [Fabric_Spark_Optimization_Coverage_Matrix.md](./Fabric_Spark_Optimization_Coverage_Matrix.md).

`PASS` means correctness and the test mechanism succeeded. It does **not** prove performance benefit. `NOT_SUPPORTED` means this runtime/workspace or external environment cannot prove that item.

## Decisions from the latest run

| Technique | Latest evidence | Decision |
|---|---|---|
| Optimize Write | Control: 96 files / 21.73s. Optimize Write: 12 files / 18.80s. | **Conditional benefit** for repeated many-partition/small writes. |
| Auto Compaction | 1 file / 48.88s versus 96 files / 21.73s control. | **Do not enable automatically.** The file-count benefit had a major write-latency cost. |
| Both write controls | 4 files / 26.77s. | Keep optional; slower than Optimize Write alone. |
| Incremental `OPTIMIZE` | 40 files remained; read median 1.2258s before, 1.1150s after; maintenance 1.4955s. | Conditional 9.0% read improvement; file count alone is insufficient. |
| Liquid Clustering | Clustered 1.1506s vs unclustered 1.1586s. | No material benefit in this small workload; require real predicate/clustering-quality evidence. |
| Deletion Vectors | 4.4059s with DV vs 4.5746s without. | 3.7% mutation improvement; conditional, with read and cleanup validation. |
| Explicit data-skipping stats | 1.2024s before vs 1.2747s after. | Adverse in this run; do not assume explicit stats improve every query. |
| V-Order | Read 1.1101s off vs 1.0926s on; write 2.4989s vs 1.9636s; storage 8.539 MB vs 7.462 MB. | Workload-dependent. Direct Lake still requires a real consumer test. |
| NEE | 0.4327s off vs 0.6188s on. | 43.0% slower for this small workload. Keep off by default and validate supported operators/fallback. |
| CBO / `ANALYZE TABLE` | 0.7042s CBO off vs 0.6540s on. | 7.1% benefit in this join test; keep workload validation. |
| AQE | 0.2477s off vs 0.2534s on. | No clear median gain here; preserve as platform default and validate skew-specific behavior. |
| AQE skew join | 0.1730s off vs 0.1511s on. | 12.7% benefit on deliberate 80% hot-key skew. |
| Cache/persist reuse | 0.6568s uncached vs 0.3982s cached. | 39.4% benefit for repeated in-job use; unpersist afterward. |
| Intelligent cache | 0.2285s cache off vs 0.2506s on. | No benefit in this small in-session test. Repeat-read behavior and cache fit remain workload-specific. |
| Broadcast join | 1.1312s threshold `-1` vs 1.1139s threshold `10m`; plan verification confirmed broadcast. | 1.5% difference here. Use plan/memory evidence, not a blanket threshold. |
| Adaptive vs explicit file target | Adaptive write 2.1721s; explicit 128 MB write 1.9522s; both evaluated to one 4.04 MB file. | Both supported. Static overrides need measured rationale; adaptive is safer as tables grow. |
| CBO stats injection with DV | 0.1169s off vs 0.1150s on; aggregate plan did not expose a stale-size effect. | Correctness supported, but the specific regression needs a larger join/mutation workload. Disable injection when real DV plan risk is observed. |
| VACUUM DRY RUN / LITE | 4.5285s / 4.2973s; one file before and after; correctness preserved. | Syntax and safety supported; reclamation still requires eligible aged files and owner approval. |
| Hive partitioning | Unpartitioned: 1 file / 2.60s write. Partitioned: 720 files / 21.74s write. | Strong evidence against indiscriminate partitioning; preserve only for proven concurrency or predicate needs. |
| Extended statistics | 2.6905s off vs 3.1010s on writes. | 15.3% write overhead here; require measured join benefit. |
| Bounded MERGE | 5.5807s bounded vs 5.9577s unbounded. | 6.3% benefit and equivalent correctness. |
| Structured streaming | Default provider succeeded; 4,376 rows. RocksDB provider failed. | Default supported; RocksDB unsupported in this runtime/configuration. |

## Platform controls now represented

The assessment now displays a separate workspace/session review for:

- resource profiles
- intelligent cache
- NEE
- efficient scaledown / Remote Shuffle Manager
- pool and node sizing
- autoscale and dynamic allocation
- high concurrency
- Autotune compatibility
- Spark UI, Advisor, Resources, Capacity Metrics, and diagnostics

These are not table-level DDL findings and must not be auto-applied.

## Workload-aware TPC-DS validation

The additive collector and group backlog were validated separately from the
123-row table-level suite:

- Query corpus: 85 retained TPC-DS query IDs, excluding Q57.
- Timing run: `09f4d1dc-0e43-4e93-8efe-7bcc78db6554`.
- Completed timings: **85/85** with full result consumption.
- Aggregate measured time: **2,561.39 seconds**.
- Geometric mean: **23.57 seconds**.
- Highest-impact recurring tables: `date_dim` (77 queries), `store_sales`
  (55), `item` (45), and `store` (32).
- Live collector completed and persisted 2,959 observations in the latest
  production collection, including 78 SQL endpoint observations and Spark
  monitoring observations across the workspace.

The run failed its post-timing row-count phase only for Q18 because Fabric NEE
raised `INVALID_STATE: !isDistinct()` in a grouping-set operator. All 85 timed
query summaries had already completed. This is recorded as an engine
compatibility/correctness limitation, not as successful end-to-end
validation of Q18 on that NEE configuration.

### Layout experiment result

The framework rejected generic compaction because the major fact tables already
had healthy file geometry:

| Table | Files | Average file size |
|---|---:|---:|
| `store_sales` | 358 | 1.37 GiB |
| `catalog_sales` | 296 | 1.21 GiB |
| `web_sales` | 151 | 1.15 GiB |
| `store_returns` | 43 | 0.96 GiB |

One controlled workload-derived hypothesis was attempted:
`OPTIMIZE store_sales ZORDER BY (ss_sold_date_sk, ss_item_sk)`.

Result: **not applied**. OneLake write authorization was rejected. Delta
history remained at version 0, with 358 files and 526,220,583,892 bytes after
the attempt. No performance claim is made. The prerequisite for future
layout mutations is demonstrated write permission in a non-production clone
plus an exact-table approval and rollback plan.

This confirms the framework's intended behavior: recommendations are workload
ranked, but file geometry, permissions, runtime support, and correctness gates
can convert an apparently useful optimization into `VALIDATION_REQUIRED` or
`NOT_APPLIED`.

### Liquid Clustering proof result

Two controlled NEE-off runs used shallow clones and the same 55-query
`store_sales` cohort:

| Variant | Timings completed | Result |
|---|---:|---|
| Unclustered clone | 55/55 | Valid baseline |
| Liquid-clustered clone | 7/55 | Invalid treatment cohort |

The clustered clone used
`CLUSTER BY (ss_sold_date_sk, ss_item_sk)`. `OPTIMIZE` completed, changing the
clone from 358 files to 488 files and committing versions 1–2. The treatment
then failed 48 workload queries. The run failed with the initial 4 GiB
`spark.driver.maxResultSize` limit and again after raising it to 8 GiB with
otherwise identical NEE-off settings.

Decision: **UNSUPPORTED / NO VALID RESULT**. Liquid Clustering is not proven
for this workload and the framework must not publish a benefit claim from this
candidate. A future test must first use an execution method that avoids
oversized task-result metadata and must complete all 55 timings with
correctness checks.

Spark Advisor's Z-Order suggestion is a signal for validation, not proof:
repeatable representative-workload execution remains required.

### Q49 statistics, CBO, broadcast, and NEE result

Q49 was rerun on isolated shallow clones with four controlled NEE-off cases.
All cases returned 100 rows with the same unordered result:

| Statistics state | Broadcast | NEE | Duration |
|---|---|---|---:|
| Current | On | Off | 225.45 s |
| Current | Off | Off | 209.26 s |
| After `ANALYZE TABLE` | On | Off | 57.05 s |
| After `ANALYZE TABLE` | Off | Off | 153.33 s |
| After `ANALYZE TABLE` | On | On | 224.85 s |
| After `ANALYZE TABLE` | Off | On | 60.52 s |

Findings:

- Refreshing CBO table statistics is the strongest proven optimization:
  Q49 improved by approximately **74.7%** in the fastest NEE-off configuration.
- Broadcast behavior is runtime-dependent:
  - NEE off: analyzed statistics plus small `date_dim` broadcast was fastest.
  - NEE on: broadcast off was fastest; broadcast on was 224.85 s.
- The NEE-on runs returned the same unordered 100-row checksum, so their
  result difference was execution strategy, not correctness.
- A broad “enable/disable broadcast” rule is not supported. The validated
  recommendation is to refresh statistics, inspect the executed plan, and use
  a tested broadcast policy per runtime.
- Z-Order/Liquid Clustering remain unproven and are not responsible for this
  measured improvement.

### File-target and result-consumption follow-up

Two additional clustered variants were tested without NEE:

| Clustered target | Files | Average file size | Q3/Q7/Q44 smoke |
|---|---:|---:|---|
| 1.0 GiB | 488 | 1.09 GiB | 1/3 completed |
| 1.47 GiB | 332 | 1.49 GiB | 1/3 completed |

The unclustered 1.47 GiB-style baseline completed all 3/3 smoke queries using
the same distributed all-row checksum harness.

The clustered variants failed because the Spark task result metadata exceeded
the driver limit. Increasing `spark.driver.maxResultSize` from 4 GiB to 8 GiB
and then 16 GiB only moved the failure threshold; Q3 and Q7 still exceeded it.
The 1.47 GiB clustered Q44 also exceeded the 240-second test limit.

Decision remains **UNSUPPORTED / NO VALID RESULT**. The experiments did not
provide a fair full-workload comparison and did not pass the F64 scale-up gate.
No F64 run was started.

### Repeatability and statistics-scope validation

Five-run Q49 thresholds produced these medians with the same unordered
100-row checksum:

| NEE | Threshold | Median |
|---|---:|---:|
| Off | -1 | 181.34 s |
| Off | 1 MiB | 44.08 s |
| Off | 10 MiB | **41.90 s** |
| Off | 100 MiB | 47.10 s |
| On | -1 | 54.65 s |
| On | 1 MiB | 33.86 s |
| On | 10 MiB | **33.07 s** |
| On | 100 MiB | 34.55 s |

All-column versus selective-column statistics produced:

| Scope | CBO join reorder | Median |
|---|---|---:|
| All columns | Off | 43.73 s |
| All columns | On | 40.77 s |
| Selective columns | Off | 42.10 s |
| Selective columns | On | 40.23 s |

Maintenance cost across `store_sales`, `web_sales`, `catalog_sales`, and
`date_dim` was 1,649.58 s for all-column `ANALYZE` and 262.36 s for confirmed
selective columns—approximately **84.1% lower**.

Decision: analyze validated filter/join columns, enable CBO join reordering for
the representative plan, and validate a bounded broadcast threshold per query
family. Do not claim a global 10 MiB setting.

### Cross-cohort completion

The six-query representative suite completed Q9, Q16, Q44, Q49, and Q80.
Q40 completed in an isolated retry with a 600-second bound after exceeding the
suite's original 240-second timeout.

### Completed Fabric validation scope

- 85-query unchanged baseline
- Q49 statistics/broadcast/NEE matrix
- five-run Q49 threshold repeatability
- all-column versus selective-column statistics
- CBO join reorder on/off
- multi-cohort execution
- statistics maintenance cost
- collector SQL/Spark/Direct Lake normalization
- file geometry and target-size experiments

Remaining items are customer-context dependent: production Direct Lake
consumer metrics, actual billing, private networking, shortcut ownership,
retention/compliance approval, and an exact post-change production workload.

## External validation required

- Direct Lake semantic model, Delta Analyzer, row groups, framing, and transcoding
- NEE/RSM with an authorized autoscaling pool and compatible networking
- shortcut owner/consumer and single-writer topology
- cross-cloud billing/egress
- capacity SKU, queueing, throttling, burst, and autoscale billing
- live pools, custom environments, cold startup, libraries, and SJD packaging
- runtime upgrade, Delta interoperability, private networking, and Log Analytics emitter
- long-lived streaming checkpoints and production-scale DV/CBO testing

## Final justification policy

1. A finding is a **candidate**, never automatic authorization.
2. Use a real selective query and a real full-table query, not only `SELECT *`.
3. Run one excluded warm-up and at least five measured repetitions.
4. Keep data, compute, runtime, and cache protocol equal between variants.
5. Record correctness, median/min/max duration, files/bytes, write/maintenance cost, and CU where available.
6. Inspect Spark plans and monitoring evidence for native fallback, spill, skew, broadcast, throttling, and queueing.
7. Keep audit-only as the default; require exact-table approval and rollback for mutations.
