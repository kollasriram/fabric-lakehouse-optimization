# Microsoft Fabric Lakehouse Optimization Assessment

A safe, reusable Microsoft Fabric notebook for assessing Lakehouses and producing clear, prioritized optimization recommendations.

## What it does

- Discovers Lakehouses, Delta tables, and OneLake shortcuts in the active workspace
- Profiles file counts, file sizes, partitioning, Delta history, table properties, and maintenance patterns
- Identifies candidates such as small files, excessive partitioning, missing maintenance, stale data, shortcuts, and configuration opportunities
- Produces plain-language recommendations with:
  - intended action and expected benefit
  - prerequisites and ownership
  - approval requirements
  - validation procedure and runnable starter code
  - success criteria and rollback guidance
- Supports controlled maintenance modes with exact-table approvals
- Runs in `audit_only` mode by default: no assessed source tables are changed; assessment evidence and implementation plans are saved to the attached results Lakehouse

## Notebooks

- [`Lakehouse_Table_Health_Assessment.ipynb`](./Lakehouse_Table_Health_Assessment.ipynb) — **Ready to use:** clean, read-only-first assessment notebook for Lakehouse table health.
- [`Lakehouse_Table_Workload_Assessment.ipynb`](./Lakehouse_Table_Workload_Assessment.ipynb) — **Under development and testing:** optional experimental workload-evidence notebook.
- [Workload-aware extension design](./docs/Fabric_Lakehouse_Workload_Extension_Design.md)
- [Fabric Spark optimization coverage matrix](./docs/Fabric_Spark_Optimization_Coverage_Matrix.md)

## Safe usage

1. Import both notebooks into a Microsoft Fabric workspace.
2. Review the prerequisites and Step 1 parameters.
3. Rebind the notebooks to a Lakehouse in the destination workspace. Create or attach a dedicated writable results Lakehouse, recommended name `Lakehouse_Optimization_Results`.
   - An imported notebook may retain or display an unavailable Lakehouse binding from the source workspace; it is not usable in the destination workspace until reattached.
   - The table-health assessment can perform workspace-wide discovery in `audit_only` mode without a default Lakehouse.
   - A valid default Lakehouse is required for persisted result tables, workload-group lookup, catalog-based operations such as `ANALYZE TABLE`, and mutating maintenance workflows.
   - The notebook does not automatically create or select a replacement results Lakehouse.
4. Run `Lakehouse_Table_Workload_Assessment` first to collect workload evidence.
5. Keep `run_mode = "audit_only"` and run `Lakehouse_Table_Health_Assessment`.
   - `persist_audit_to_delta = True` saves health evidence to `lakehouse_optimization_audit_log`.
   - `persist_implementation_plan_to_delta = True` saves the actionable assessment to `lakehouse_optimization_implementation_plan`.
   - These writes go only to the attached results Lakehouse; saving an assessment does not approve or execute source-table maintenance.
6. Read the output in order:
   - **Step 6:** estate and Lakehouse priority overview
   - **Step 7:** consolidated table-level findings, recommended action, owner, approval, validation, rollback, and candidate SQL
   - **Step 8 (optional):** detailed implementation backlog for formal change control or export
7. Treat findings as candidates and validate them against the real workload.
8. Before any mutating run, add exact `lakehouse.schema.table` values to the approval list and review the generated rollback plan.

Step 8 is hidden by default with `show_optional_implementation_backlog = False`. Enable it only when detailed implementation control records are required.

The attached Lakehouse is the output destination; workspace-wide discovery is not limited to that Lakehouse.

## Workload-aware analysis

> **Status: Under development and testing.** The workload-aware assessment is not yet complete and its recommendations should be treated as experimental until further validation.

The optional **Lakehouse Table Workload Assessment** notebook adds group-level recommendations without changing the
existing per-table assessment:

- collects Lakehouse SQL Query Insights and Fabric Spark monitoring when available;
- optionally reads semantic-model workspace monitoring;
- groups evidence by engine and referenced table set;
- ranks recurring scans, filters, joins, and Spark shuffle groups;
- persists evidence and recommendations in separate `fabric_workload_*` tables;
- does not persist raw query text by default;
- fails softly when telemetry is unavailable;
- leaves the existing `audit_only`, approval, and maintenance behavior unchanged.

Run the workload assessment after attaching a default Lakehouse, then run the health
assessment. Recommendations remain candidates: validate a representative
workload on a clone, compare correctness and performance, and require exact-table
approval before any mutation.

## Run modes

| Mode | Behavior |
|---|---|
| `audit_only` | Read-only assessment and recommendations |
| `optimize_only` | Approved `OPTIMIZE` actions only |
| `vacuum_only` | Approved, retention-safe `VACUUM` actions |
| `full_maintenance` | Approved maintenance sequence |

## Evidence and limitations

The framework distinguishes measured benefit, safety validation, conditional recommendations, unsupported capabilities, and checks that require an external production consumer or owner.

Recommendations are not automatic proof for every workload. Validate production queries, writes, concurrency, capacity, data volume, shortcuts, retention requirements, and rollback procedures before changing a table.

The notebook source is published without execution outputs. Runtime-generated table names, shortcut targets, diagnostics, and assessment data can be environment-sensitive and should not be committed to this repository.

## License

See [`LICENSE`](./LICENSE).
