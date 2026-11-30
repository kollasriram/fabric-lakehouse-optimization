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

| Group signal | Recommendation family |
|---|---|
| Repeated slow filter on one table | Validate clustering/statistics and predicate pushdown |
| Repeated high-scan SQL table | Validate compaction, file skipping, target sizing, and projections |
| Multi-table join group | Validate bounded joins, join order, broadcast, clustering/statistics per member, and a serving-table/MLV option |
| Spark group with high shuffle | Investigate skew, AQE, repartitioning, salting, broadcast, and pre-aggregation |
| Direct Lake group | Use Delta Analyzer, model/query metrics, V-Order, row-group, framing, and update-pattern evidence |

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
