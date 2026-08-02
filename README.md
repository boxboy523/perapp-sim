# Per-app reclaim simulator

This repository compares application-level memory reclaim policies by replaying
mobile application launch traces. It includes the Python simulator, synthetic and
LSApp workloads, policy implementations, batch metrics, and a TypeScript event-log
visualizer.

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

The simulator generates deterministic synthetic app profiles and one shared
launch-access trace, runs Global segment-CLOCK, cold-first and old-app-first PerApp,
cold-first and old-app-first App-level 2Q, Hierarchical reclaim, and an offline
Oracle-Page policy on independent memory states,
and writes JSONL event logs:

```sh
simulator run --config configs/default.toml
```

Results are written below `outputs/<run-id>/`, including the source and resolved
configuration, metadata, and one file per policy under `events/`. Memory is modeled
as aggregate hot/cold file/anonymous page counts. Global LRU is a CLOCK/second-chance
approximation over fixed-size segments; it does not allocate one object per page.
PerApp and 2Q exhaust cold memory classes across candidate apps before considering
hot memory. Cold accesses conservatively refault evicted pages first.
PerApp-Old-First instead exhausts the least recently launched app from cold to hot
before moving to the next app, making the app-first/cold-first tradeoff explicit.
2Q-Old-First applies the same app-first ordering after inactive/active queue ordering.

Oracle-App uses future launches only as an offline
lower-bound policy; online policies never receive them. Both Oracle-App and
Oracle-Page are supported; Oracle-Page operates at the configured aggregate
page-group granularity rather than allocating individual page objects.

Latency values use the configured unit. The defaults are synthetic `normalized`
units and must not be interpreted as measured milliseconds.

## LSApp input

Clone the official LSApp repository and normalize its bundled `lsapp.tsv.gz` archive
into one launch trace per user:

```sh
./scripts/run-lsapp.sh
```

Select a user and the maximum number of `Opened` events without editing the config:

```sh
./scripts/run-lsapp.sh --user 10 --events 1000
```

The script enters `nix develop`, checks out the pinned LSApp commit, verifies the
dataset checksum, preprocesses it, and runs `configs/lsapp.toml`. The equivalent
manual commands are:

```sh
nix develop
git clone https://github.com/aliannejadi/LSApp.git data/raw/LSApp
git -C data/raw/LSApp checkout --detach c001713b5c9f56069d48ecb3128da53f0fdd9534
echo "12a1d2f673df5ef6c016e4523eef66214c6bd43781ab69d2dfb58b0a8fc800b3  data/raw/LSApp/lsapp.tsv.gz" | sha256sum --check
simulator preprocess \
  --input data/raw/LSApp/lsapp.tsv.gz \
  --output data/processed/lsapp
simulator run --config configs/lsapp.toml
```

The upstream file is a tar+gzip archive containing a TSV with `user_id`,
`session_id`, `timestamp`, `app_name`, and `event_type`. By default only `Opened`
records become launch events; `Closed`, `Broken`, and `User Interaction` records are
not launches. Configure this explicitly with `workload.lsapp_event_types`, or repeat
`--event-type` during preprocessing. For example:

```sh
simulator preprocess \
  --input data/raw/LSApp/lsapp.tsv.gz \
  --output data/processed/lsapp-interactions \
  --event-type Opened \
  --event-type "User Interaction"
```

`configs/lsapp.toml` selects user `0` and the first 500 launches. Change `user_id`
and `max_events` to select another independent user workload. Every run writes
`workload-statistics.json` with its time span, app frequencies, and unique-app count.
The parser can also read the original archive directly, although preprocessing is
faster for repeated experiments. Unscoped CSV files are never combined implicitly.

### Per-app memory patterns

LSApp contains app usage events but no measured memory footprints. Assign explicit,
synthetic memory behavior to an app with named patterns in the experiment TOML:

```toml
[app_profile]
unmatched_app_strategy = "synthetic" # or "error"

[app_profile.patterns.browser]
file_pages = 90000
initial_anon_pages = 24000
max_anon_pages = 120000
anon_growth_pages_per_second = 24.0
file_hot_ratio = 0.35
anon_hot_ratio = 0.40

[app_profile.app_patterns]
"Google Chrome" = "browser"
"Firefox" = "browser"
```

Pattern assignments match the LSApp `app_name` exactly. Explicit profiles are not
modified by frequency/size correlation settings. With `synthetic`, unassigned apps
retain deterministic seed-based profiles; with `error`, the run stops before the
simulation if any encountered app has no assignment. `configs/lsapp.toml` includes
illustrative patterns for the eight apps in its user-0 sample. They are model inputs,
not memory measurements supplied by LSApp.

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

The site automatically loads a bundled trace generated by the real Python simulator:
three apps with about 100 pages each and all five policies. Use the buttons, timeline,
or the playground command line:

```text
next [n]
prev [n]
goto <step>
policy <lru|perapp|perapp-old-first|2q|2q-old-first|hierarchical|oracle-page>
play [speed]
pause
reset
help
```

The 100-cell app grids show resident memory by class, evicted pages in gray, and
currently accessed CLOCK segments with a white outline. The policy sequence panel
shows launch, access, reclaim victims in selection order, refault, and commit.

You can instead load multiple files from one run's `events/` directory using
**Event logs**, then load that run's `resolved-config.json`. The UI only replays
logged results and does not duplicate Python policy logic. Regenerate the bundled
example after policy changes with:

```sh
python scripts/build-playground.py
```
