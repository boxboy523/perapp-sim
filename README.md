# Per-app reclaim simulator

This repository will compare application-level memory reclaim policies by replaying
mobile application launch traces. The project is currently at the initial scaffold
stage: it contains development tooling and smoke tests, but no simulation model,
policy implementation, LSApp parser, or event visualizer yet.

## Development environment

[Nix](https://nixos.org/) with flakes enabled is the only host prerequisite. Enter
the reproducible development shell and install the JavaScript dependencies:

```sh
nix develop
npm install
```

The shell provides Python 3.12, Node.js, the `simulator` command, and all Python
development dependencies. Python imports resolve directly from the repository while
the shell is active.

## Checks

Run the Python checks from the repository root:

```sh
ruff format --check simulator scripts
ruff check simulator scripts
mypy simulator
pytest
```

Run the TypeScript checks and smoke test with:

```sh
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
```

To start the Vite development server:

```sh
npm run dev
```

The development URL is printed by Vite, normally `http://localhost:5173`.

## Layout

- `simulator/`: Python package and Python tests
- `web/`: strict-mode vanilla TypeScript/Vite application
- `flake.nix`: reproducible Python and Node.js development environment

## Configuration

`configs/default.toml` is the canonical configuration containing every currently
supported setting. Load it once to obtain an immutable, fully validated model:

```python
from simulator.config import config_hash, load_config, make_run_id

config = load_config("configs/default.toml")
print(config.system.low_watermark_pages)
print(config_hash(config))
print(make_run_id(config))
```

Invalid values, unknown fields, contradictory reclaim settings, and unsafe output
paths fail during loading. Resolved configuration JSON can be written with
`write_resolved_config`. Regenerate the shared JSON Schema after changing a model:

```sh
python scripts/generate-config-schema.py
```

## Minimal simulator

The current simulator generates deterministic synthetic app profiles and one shared
launch-access trace, runs Global group-LRU, online PerApp priority, App-level 2Q,
Hierarchical reclaim, and an offline Oracle-Page policy on independent memory states,
and writes JSONL event logs:

```sh
simulator run --config configs/default.toml
```

Results are written below `outputs/<run-id>/`, including the source and resolved
configuration, metadata, and one file per policy under `events/`. Memory is modeled
as aggregate hot/cold file/anonymous page counts. Global LRU is therefore explicitly
a page-group approximation. Cold accesses conservatively refault evicted pages first.

LSApp parsing, latency costs, metrics, and the event visualizer will be introduced
separately in later milestones. Oracle-App uses future launches only as an offline
lower-bound policy; online policies never receive them. Both Oracle-App and
Oracle-Page are supported; Oracle-Page operates at the configured aggregate
page-group granularity rather than allocating individual page objects.

Latency values use the configured unit. The defaults are synthetic `normalized`
units and must not be interpreted as measured milliseconds.

## LSApp input

Normalize raw CSV containing `user_id,timestamp,app_id` into separate user files:

```sh
simulator preprocess --input data/raw/lsapp --output data/processed/lsapp
```

Set `workload.source = "lsapp"`, `input_path`, and `user_id` in a config before
running it. Each user is loaded as an independent timeline; unscoped CSV files are
never combined implicitly.

## Batch experiments

Run a comparison, parameter sweep, and combined summary with:

```sh
simulator compare --config configs/experiments/policy-comparison.toml
simulator batch --config configs/experiments/memory-pressure.toml
simulator summarize outputs/memory-pressure-sweep
```

Sweep manifests record every resolved configuration, seed, stable run ID, and output
directory. Each run stores summary JSON/CSV and a cumulative-latency plot.

## Event visualizer

Start the web app and open the URL printed by Vite:

```sh
npm run dev -- --host 0.0.0.0
```

Load multiple files from one run's `events/` directory using **Event logs**, then
load that run's `resolved-config.json`. The UI replays logged results only; it does
not duplicate Python reclaim policy logic.
