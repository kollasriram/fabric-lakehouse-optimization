# Fabric Lakehouse Workload-Aware Optimization Extension

## Scope

This extension adds grouped recommendations without replacing the existing table-level framework.

Existing behavior remains unchanged:

- Lakehouse/table/shortcut discovery
- Per-table physical profiling and findings
- `OPTIMIZE`, `VACUUM`, and exact-table approval controls
- Current implementation plan and per-table validation fields
- `audit_only` default and shortcut protections

New behavior:

- Collects query and execution evidence from optional telemetry sources.
- Groups observations by engine and the set of referenced tables.
- Produces recommendations for a recurring table group, not only one table.
- Keeps telemetry unavailability nonfatal.

## Artifacts

### `Fabric_Lakehouse_Workload_Evidence_Collector.ipynb`

Runs in a Lakehouse-attached Fabric notebook and writes:

| Table | Purpose |
|---|---|
| `fabric_workload_evidence` (`dbo.*` through the SQL endpoint) | Normalized SQL endpoint, Spark, and Direct Lake observations |
| `fabric_workload_groups` (`dbo.*` through the SQL endpoint) | Aggregated recurring engine/table groups |
| `fabric_workload_group_recommendations` (`dbo.*` through the SQL endpoint) | Additive group-level action backlog |
| `fabric_workload_collection_status` (`dbo.*` through the SQL endpoint) | Per-source collection status and failure details |

Result tables are written unqualified by default so the collector works with
legacy Lakehouses that do not support `schema.table` Spark writes. Set
`use_schema_qualified_result_tables = True` only for a schema-enabled Lakehouse.

## Collection sources

### SQL analytics endpoints

Per discovered Lakehouse:

- Connects to the SQL analytics endpoint.
- Reads `queryinsights.exec_requests_history`.
- Captures query hash, duration, CPU, scan metrics, status, and query text in memory.
- Maps parsed references to catalog-discovered table FQNs.

Raw query text is redacted from persisted output by default.

### Spark monitoring

Uses Fabric Spark Monitoring APIs:

- Lists workspace Spark applications.
- Reads SQL execution descriptions and available metrics.
- Extracts referenced tables, filter/join columns, bytes read, shuffle, and spill evidence.

Event-log retention and permissions can limit older history. Use the Spark Diagnostic Emitter for long-term storage.

### Direct Lake / semantic models

Optional. Requires workspace monitoring with a KQL endpoint and database:

- Reads `SemanticModelLogs`.
- Extracts DAX/operation context, duration, CPU, model identity, and visible table references.
- Maps model table names to Lakehouse tables where an unambiguous match exists.

Unmapped model-table references remain evidence gaps, not guessed mappings.

### Capacity events

Fabric Real-Time Hub capacity overview events provide:

- 30-second provisioned-capacity summaries
- capacity pause/resume state changes

They do **not** provide query text, table references, files/bytes read, or per-query CPU/latency. Use them only to correlate capacity pressure with the workload window after collection; do not use them as the source of table recommendations.

## Grouping method

Observations are grouped by:

1. engine (`SQL_ENDPOINT`, `SPARK`, `DIRECT_LAKE`)
2. normalized set of referenced table FQNs

Each group records:

- execution count and distinct query shapes
- P50/P95/total duration
- total CPU, bytes read, shuffle, and spill
- recurring filter columns
- recurring join columns
- latest execution time

This allows recommendations for:

- one table used by recurring expensive filters
- multiple tables repeatedly joined together
- Spark groups dominated by shuffle/skew/spill
- SQL groups with repeated scans
- Direct Lake model/table groups requiring Delta Analyzer validation

## Recommendation rules

## Proof requirement

The word **recommendation** is reserved for an action validated against a
representative workload. Until validation passes, output is labeled
`VALIDATION_CANDIDATE_ONLY` with `proof_state = NOT_PROVEN`.

Validation must compare an isolated clone or approved table before and after
one change using identical data, runtime, capacity, cache policy, query set,
and result-consumption method. Correctness must remain identical, and the
affected cohort must show repeatable aggregate/P50/P95 improvement without an
unacceptable regression. Files scanned, bytes read, maintenance time, write
amplification, and rollback must be recorded.

| Group signal | Recommendation family |
|---|---|
| Repeated slow selective `WHERE` predicate on one table | Validate Liquid Clustering candidate and predicate pushdown |
| Repeated high-scan SQL table | Validate compaction, file skipping, target sizing, and projections |
| Multi-table join group | Validate bounded joins, join order, broadcast, and statistics; joins alone do not justify clustering |
| Spark group with high shuffle | Investigate skew, AQE, repartitioning, salting, broadcast, and pre-aggregation |
| Direct Lake group | Use Delta Analyzer, model/query metrics, V-Order, row-group, framing, and update-pattern evidence |

### Liquid Clustering versus Z-Order

- On Fabric Runtime 2.0, Liquid Clustering is the preferred data-layout
  candidate because clustering keys are persistent and `OPTIMIZE` is
  incremental.
- Liquid Clustering and Z-Order are incompatible on the same table.
- Select one to four eligible columns from repeated selective `WHERE` filters.
  Do not infer clustering columns only because they occur frequently in joins.
- For Runtime 2.0 clustered tables, compare `clusteringQuality()` before and
  after `OPTIMIZE`; lower overlap/coverage/depth and higher skipping
  effectiveness support file-skipping potential, but are not query-performance
  proof.
- Use Z-Order only for an older-runtime or established Z-Order workflow.
- Runtime 1.3 Liquid Clustering has full-Z-Cube rewrite behavior below 100 GB
  and therefore requires explicit write-amplification review.

For TPC-DS `store_sales`, the current evidence identifies recurring date/item
joins but not sufficiently strong selective predicate evidence. Liquid
Clustering on `(ss_sold_date_sk, ss_item_sk)` therefore remains unproven until
the clone can demonstrate files-scanned and measured query improvements.

File-size target experiments did not remove the failure:

- 1.0 GiB target: clustered smoke completed 1/3 queries.
- 1.47 GiB target: clustered smoke completed 1/3 queries.
- unclustered baseline: completed 3/3 queries.
- increasing `spark.driver.maxResultSize` from 4 to 8 to 16 GiB only shifted
  the driver-metadata ceiling; clustered Q3/Q7 still exceeded it.

These variants remain `UNSUPPORTED / NO_VALID_RESULT`. The framework's
scale-up gate blocks an expensive F64 run whenever representative F16 smoke
queries fail.

The first clone A/B attempt did not demonstrate that improvement. With NEE
disabled, the unclustered clone completed 55/55 timings, while the
Liquid-clustered clone completed 7/55 on both 4 GiB and 8 GiB
`spark.driver.maxResultSize` attempts. The clustered treatment was therefore
classified `UNSUPPORTED` / `NO_VALID_RESULT`; it was not promoted to a
recommendation. This evidence is retained to prevent a generic Spark Advisor
Z-Order/clustering suggestion from being treated as performance proof.

## Proven Q49 diagnostic recommendation

The validated Q49 result is a **statistics and execution-plan recommendation**,
not a layout recommendation:

1. Refresh CBO statistics before diagnosing joins after clones, large writes,
   or maintenance.
2. Compare AQE broadcast on/off for the representative query.
3. Keep NEE and table layout as separate variables.
4. Validate the same unordered result/checksum in every variant.

Measured Q49 evidence after statistics refresh:

| NEE | Broadcast | Duration |
|---|---|---:|
| Off | On | 57.05 s |
| Off | Off | 153.33 s |
| On | On | 224.85 s |
| On | Off | 60.52 s |

Before statistics refresh, the NEE-off variants took 209–225 s. Therefore the
proven optimization is `ANALYZE TABLE` plus runtime-specific join-plan
validation. The framework must not emit a blanket broadcast rule or a
clustering rule from this evidence.

Five-run repeatability refined the runtime-specific policy:

| NEE | Broadcast threshold | Median |
|---|---:|---:|
| Off | -1 | 181.34 s |
| Off | 1 MiB | 44.08 s |
| Off | 10 MiB | 41.90 s |
| Off | 100 MiB | 47.10 s |
| On | -1 | 54.65 s |
| On | 1 MiB | 33.86 s |
| On | 10 MiB | 33.07 s |
| On | 100 MiB | 34.55 s |

All variants returned the same unordered 100-row checksum. For Q49, a bounded
10 MiB threshold was the repeatable best setting in both execution modes. The
framework should not promote that threshold globally: retain it as a
query-family recommendation and revalidate for other join shapes.

## Multi-team column selection

A table can have incompatible access patterns across teams. The framework must
not choose a physical layout from a workspace-wide frequency count alone.

### 1. Segment workloads

Partition observations into independently reportable groups by:

- team or business domain, when the telemetry can identify it safely
- application, report, notebook, or pipeline
- engine and execution surface
- interactive versus batch workload
- SLA, business criticality, and owner
- time window, seasonality, and recent-vs-historical usage

Do not persist sensitive user identity by default. Use a pseudonymous or
application-level segment when raw identity is unnecessary.

### 2. Score columns with workload impact

For every candidate column, retain:

- distinct query shapes using it
- execution count
- P50, P95, and aggregate affected duration
- affected files, bytes, rows, CPU, shuffle, and spill when available
- observed selectivity or files-skipped proxy
- predicate type: `WHERE`, join, projection, or group
- cardinality and supported Delta data type
- null/statistics coverage
- SLA/criticality weight
- recency and recurrence

Never let raw execution count dominate: many cheap queries must not outweigh a
small number of critical, expensive scans. The implementation should expose the
weighting inputs and avoid a hidden composite score.

### 3. Distinguish predicate eligibility

Clustering/layout candidates come primarily from repeated selective `WHERE`
predicates that can drive file skipping. Join, `GROUP BY`, and projection usage
can inform candidate serving designs and statistics, but do not independently
justify clustering. A join key is eligible only when selectivity propagates to
the table scan through a representative query plan.

Choose one to four eligible columns per layout test. More dimensions dilute
per-column skipping potential and increase maintenance cost.

### 4. Preserve competing team requirements

When teams favor different columns, create explicit alternatives rather than a
single hidden compromise:

- candidate A: Team A weighted keys
- candidate B: Team B weighted keys
- candidate C: combined Pareto keys
- candidate D: no layout change
- candidate E: separate serving tables, views, or materialized representations

Report the winning and losing teams for every variant. A workspace aggregate
alone is not sufficient.

### 5. Use a Pareto and no-regression decision

Promote a layout only when all of the following are true:

1. results are correct for every affected workload group;
2. aggregate and P50/P95 improve repeatably for the priority cohort;
3. critical-team regression is within the explicitly approved threshold;
4. files scanned or bytes read improve for selective queries;
5. clustering-quality metrics improve where Liquid Clustering is used;
6. `OPTIMIZE` duration, write amplification, storage, and refresh cost are
   acceptable;
7. the same result is observed across repeated runs; and
8. rollback has been tested.

If no single layout satisfies the teams, do not optimize a shared table by
voting. Preserve the current layout and validate split serving representations
or workload-specific query/session changes instead.

### 6. Required output

Every column-layout candidate must include:

- source workload segments and representative queries
- candidate columns and why each is predicate-eligible
- columns excluded because they were join/projection-only
- per-team baseline and treatment results
- weighted workspace impact
- regressions and affected owners
- alternative layouts tested
- files/bytes, clustering quality, maintenance cost, and rollback
- final state: `PROVEN_RECOMMENDATION`, `NO_BENEFIT`, `ADVERSE`,
  `UNSUPPORTED`, or `SPLIT_SERVING_REQUIRED`

## Safety and privacy

- Raw query text is not persisted by default.
- Query hashes and parameterized query templates support aggregation.
- User/application identifiers are sensitive internal telemetry.
- DDL/DML commands are not replayed.
- The collector never executes historical queries or mutates source tables.
- Query-group recommendations require a representative-workload A/B test and exact approval before action.
- The current per-table assessment still runs when workload tables are absent.

## Validated workload evidence

- Live collection completed across SQL Query Insights and Spark monitoring.
- Raw query text remained disabled.
- The retained 85-query TPC-DS corpus completed all timed summaries:
  2,561.39 seconds total and 23.57-second geometric mean.
- The benchmark's NEE configuration failed only an untimed Q18 row-count
  correctness check with a grouping-set `!isDistinct()` error.
- `store_sales` was profiled at 358 files and 1.37 GiB average file size;
  therefore generic small-file compaction is not justified.
- A workload-derived Z-Order experiment was blocked by OneLake write
  authorization and produced no Delta commit. The table remained at version 0.

The framework records unsupported prerequisites and adverse/neutral evidence;
it does not convert them into performance claims.

## Integration behavior

The customer assessment:

1. Builds the existing per-table findings exactly as before.
2. Attempts to load the latest `fabric_workload_group_recommendations` snapshot.
3. If unavailable, prints a nonfatal status and continues.
4. If available, displays a separate group-level backlog after the per-table backlog.
5. Does not alter the existing per-table priority, approval, or maintenance logic.

## Next implementation hardening

- Replace heuristic SQL parsing with `sqlglot` when available in the target Environment.
- Add stable semantic-model-to-Lakehouse table mapping from model metadata.
- Add long-term Diagnostic Emitter ingestion and query-shape retention.
- Correlate Query Insights `distributed_statement_id` with workspace monitoring `OperationId`.
- Add Real-Time Hub capacity summary snapshots as contextual pressure evidence.
- Add optional DAX query parser or XMLA query-plan extraction.

## TPC-DS recommendation validation workload

The retained 85-query TPC-DS 3 TB workload provides a practical representative
workload for validating group recommendations. It should be used as a separate
evidence phase, not as permission for the collector to execute or change customer
workloads automatically.

Validation protocol:

1. Snapshot table definitions, Delta properties, file counts, row-group geometry,
   and the selected capacity/session configuration.
2. Run all representative queries without warmup against the same dataset and
   dialect, recording completion, elapsed time, bytes/CPU where available,
   result row count, and a result checksum/hash.
3. Analyze the query corpus to produce table groups, recurring predicates, joins,
   and projections. Each resulting recommendation must identify its evidence,
   affected query IDs, expected benefit, and rollback action.
4. Apply at most one recommendation family at a time, with exact-table approval.
5. Repeat the same workload and compare per-query P50/P95 plus total/geometric
   mean runtime. Preserve the original notebook parameters, session startup
   state, capacity size, client/result-consumption method, and cache policy.
6. Confirm result equivalence with row counts and hashes; reject any treatment
   that changes results.
7. A recommendation is considered validated only when it improves the affected
   query cohort repeatably without material regressions elsewhere. A single run,
   a baseline from another engine, or an anecdotal total-time improvement is not
   sufficient.
8. Record adverse and neutral outcomes alongside successful ones. Roll back or
   retain the original table layout when evidence does not support the treatment.

Recommended experiment matrix:

- compaction/`OPTIMIZE` on tables identified by file geometry and frequent scans
- clustering or Z-Ordering candidates derived from recurring selective
  predicates, where supported
- statistics/column eligibility changes on repeatedly joined or filtered columns
- Spark AQE/shuffle/skew experiments for multi-table groups
- V-Order and runtime/NEE experiments only as independent factors
- no `VACUUM` performance claim: treat it as retention/storage cleanup and test
  time travel/rollback separately
