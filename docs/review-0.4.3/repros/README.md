# Repro scripts for the 0.4.3 review

One script per finding in [../../review-0.4.3.md](../../review-0.4.3.md). Each prints what happened next to what should have.

- `python-core/`: run with the repository's Python (`python docs/review-0.4.3/repros/python-core/b01_rule_shape.py`). `ts_*.ts` are the same cases through the TypeScript source (`node <file>`, Node 22.18+).
- `typescript-port/`: `.py` and `.ts` pairs showing Python's output beside TypeScript's. `F06_node20_sim.mjs` strips the reviver's source text to imitate Node 20 (`node --import ./F06_node20_sim.mjs F06_node20_float_ints.ts`). `F14_dual_package.mjs` needs the packed package installed beside it.
- `experiment/field_vs_prose.py`: run from the repository root with the AgentDojo runs downloaded (`benchmarks/clean_eval.py`). `conformance_built_package.mjs` runs all 255 shared cases through `js/dist`; it takes a `read(path)` function, so it runs in Node, a browser page, or `jsc`.

The hang scripts take seconds to minutes and some allocate hundreds of megabytes.
