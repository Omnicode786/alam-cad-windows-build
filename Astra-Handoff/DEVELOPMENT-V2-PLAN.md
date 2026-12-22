# ALAM CAD second development pass

Baseline: published source branch `alam-cad-source` at `3781c5bb060210e4a5c29cfeff3042c5550836ab`; delivered native Windows candidate built from checkpoint `e32e91311edddf724db754602f2acd6a40c5ce9d`. The existing executable is not overwritten by this pass.

## Independent workstreams

- Native read-only MCP engineering tools: typed selectors, bounded filtering and pagination, native BOM/position data, exact revision/source provenance and known limitations.
- Native editing: a narrowly scoped revision-bound editor transaction, fail-closed behavior, stale/replay tests, and real undo/rollback gate. No generic write shell or unsupervised edits.
- 3D/release defects: exact raster dimensions, missing component-model reporting, and the omitted native test reference fixture.
- Product regression: actual packaged native CLI against isolated fixtures, independently check manufacturing and schematic exports/errors.
- Complex benchmark: a reproducible substantially larger benign engineering fixture/derivative, measured complexity, saved-state checks, manufacturing outputs and explicit design/model limitations.

## Integration gates

1. Keep existing Windows release and source baseline intact; do not edit active run or dispatch duplicate paid jobs.
2. Each track owns disjoint source paths and records exact tests, actual failures and remaining gaps.
3. Use a separately staged Git index and preserve the existing worktree/index. Integrate only reviewed files, retain Linux portability and upstream licenses; never publish private paths, raw editor tokens, user projects, or scratch artifacts.
4. Publish the source changes to the existing authorized repository after verification. A new source commit is not proof of an updated native binary.
5. A clean DRC/ERC result alone is not hardware correctness. The complex design is an engineering benchmark, not a fabrication-ready product.
