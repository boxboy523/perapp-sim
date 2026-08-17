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
launch-access trace, runs Global segment-CLOCK, cold-first and app-first PerApp,
Acclaim, cold-first and app-first App-level 2Q, Hierarchical reclaim, and an offline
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
PerApp-Old-First uses the exact same frequency/recency score, but exhausts the
selected app from cold to hot before moving to the next app. Thus only reclaim
nesting differs. 2Q-Old-First likewise shares all 2Q transition parameters and the
same queue/app ordering; only the memory-class/app nesting is reversed.

Oracle-App uses future launches only as an offline
lower-bound policy; online policies never receive them. Both Oracle-App and
Oracle-Page are supported; Oracle-Page operates at the configured aggregate
page-group granularity rather than allocating individual page objects.

Latency values use the configured unit. The defaults are synthetic `normalized`
units and must not be interpreted as measured milliseconds.

### Windowed refault metric

The simulator also measures whether a page reclaimed at step `t` is loaded again
within a configured event window:

```text
windowed_refault(page, W) = 1 when 0 < refault_step - eviction_step <= W

windowed_refault_rate(W)
= matched refault pages whose eviction has a complete W-step observation period
  / reclaimed pages with a complete W-step observation period
```

Configure the windows in `configs/default.toml`:

```toml
[metrics]
refault_windows_events = [1, 5, 10, 20, 50, 100]
```

Because the memory model tracks aggregate groups rather than individual pages,
refaults consume `(app, memory class)` eviction cohorts oldest-first. Pages that
were nonresident before the simulation are consumed but never counted as simulator
reclaim refaults. Evictions too close to the trace end to observe the full window
are excluded from both the numerator and denominator. Summary JSON/CSV records the
matched pages, eligible pages, and rate for each window.

## Reclaim policies

Every policy receives the same pre-generated access event and default reclaim target. For a
launch, the engine first computes:

```text
required = file_refault + anon_refault + new_anon
expected_free = free_before - required

if expected_free < low_watermark:
    target = high_watermark - expected_free
else:
    target = 0
```

If protected pages in the launched app make the high-watermark target impossible,
the shared engine caps the target at the number of actually reclaimable pages. If
even the minimum reclaim needed to keep free memory non-negative exceeds that cap,
the current working set itself cannot fit and the run fails explicitly.

The expanded 125,000-page sensitivity experiment fixes `hot_access_rate = 0.5`,
so its extreme-capacity cases stress reclaim without making a single protected
launch working set intrinsically larger than physical memory.

All policies except Acclaim use that target unchanged. Acclaim's LWP target
controller may adjust it from completed historical demand windows. Policies still
only return ordered victims; the shared engine applies them, calculates costs,
performs refault/allocation, and validates page conservation.

### Global CLOCK (`lru`)

All resident page segments share one circular clock. Access sets a segment's
reference bit `R = 1`. Reclaim advances the hand and applies second chance:

```text
R = 1  → clear R and skip
R = 0  → reclaim segment
```

Frequently accessed hot segments are therefore likely to survive, but the policy
does not directly inspect the configured hot/cold label. This is a fixed-size
segment approximation of page LRU.

### Acclaim approximation (`acclaim`)

Acclaim combines foreground-aware eviction (FAE) with an event-window adaptation
of its lightweight prediction-based reclaim scheme (LWP). FAE uses the same segment
CLOCK as `lru`, but background applications must be exhausted before the current
foreground application's unaccessed fallback pages. This is also a global invariant
of this simulator, so the controlled `lru` and Acclaim victim orders are identical;
the LWP target is the intended difference.

LWP observes allocation demand only after a step completes:

```text
demand(t) = file_refault(t) + anon_refault(t) + new_anon(t)
predicted = mean(last N completed demands)
trend     = sum(last N) / sum(previous N)

trend >= T1  → target = P1 × predicted
otherwise    → target = P2 × predicted
```

The default `N=10`, `P1=4`, `P2=2`, and `T1=2` follow the paper's moderator
parameters where applicable. The first `2N` events use the ordinary watermark
target. Adaptive targets are bounded by capacity safety, reclaimable pages, and
`max_reclaim_pages`. LSApp lacks millisecond page-allocation samples, so this is an
event-level aggregate approximation, not a reproduction of Acclaim's 10 ms kernel
sampling window.

### PerApp cold-first (`perapp`)

The online app priority combines normalized launch frequency and recency:

```text
frequency(a) = launches(a) / max_candidate_launches
recency(a)   = 1 / max(1, current_step - last_launch_step(a))

priority(a) = frequency_weight × frequency(a)
            + recency_weight   × recency(a)
```

Lower scores are reclaimed first. The default weights are `0.5` and `0.5`. Victim
iteration is memory-class first, then app priority:

```text
anon_cold across apps
→ file_cold across apps
→ anon_hot across apps
→ file_hot across apps
```

Thus a higher-priority app's cold memory can be reclaimed before a lower-priority
app's hot memory.

### PerApp app-first (`perapp-old-first`)

This policy uses exactly the same priority equation, weights, trace, and reclaim
class order as `perapp`. Only the loop nesting changes:

```text
for app in ascending priority:
    anon_cold → file_cold → anon_hot → file_hot
```

It can reclaim hot memory from the selected app before considering cold memory in
the next app. The retained command name is `perapp-old-first`, but it is an
app-priority-first policy rather than a pure-recency policy.

### App-level 2Q cold-first (`2q`)

Apps begin in the inactive queue. An app is promoted after enough reuses inside the
promotion window and demoted after remaining unused for the configured threshold:

```text
reuses_in_window(a, W) >= promotion_required_reuses  → active
current_step - last_launch_step(a) >= D              → inactive
```

Reclaim checks memory classes globally. Within each class, inactive apps precede
active apps, and older apps precede newer apps:

```text
memory class → inactive/active queue → oldest app
```

### App-level 2Q app-first (`2q-old-first`)

This shares all transition parameters and queue state with `2q`. Only victim-loop
nesting changes:

```text
inactive apps oldest-first
→ active apps oldest-first
→ selected app's cold-to-hot classes
```

This isolates the effect of app-first versus global cold-first reclaim.

### Hierarchical reclaim (`hierarchical`)

Hierarchical reclaim uses the same 2Q active/inactive classification:

```text
inactive app whole-memory batches
→ active apps' cold classes
→ active apps' hot classes
```

For an inactive app with resident footprint `M` and remaining target `T`, the whole
app is reclaimed even when `M > T`:

```text
over_reclaim = max(0, actual_reclaimed - target)
```

This trades potentially cheaper batch reclaim for over-reclaim and later refaults.

### Offline oracles (`oracle-app`, `oracle-page`)

The oracles know the future shared access trace. Oracle-App reclaims the app whose
next launch is farthest away, while Oracle-Page applies the same rule to page groups:

```text
oracle-app victim  = argmax_a next_launch_step(a)
oracle-page victim = argmax_g next_access_step(g)

next use = ∞  when the app or group is never accessed again
```

They are offline lower bounds for comparison, not implementable online policies.
The default comparison enables `oracle-page`.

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

Run every available user independently and aggregate online-policy winners:

```sh
./scripts/run-lsapp.sh --all-users --events 500 --workers 4
```

`--workers` sets the number of CPU worker processes. Each user workload is an
independent task, so this mode uses multiple CPU cores while preserving stable
input and aggregation order. Use `--workers 1` for sequential execution.

This summary-only mode does not write hundreds of per-step JSONL logs or plots. It
writes the following compact outputs under `outputs/lsapp-all-users-500/`:

```text
winner-summary.json    overall win/tie ratios and mean per-launch regret
per-user-winners.csv   winner, latency, and Oracle regret for each user
manifest.json          per-user config hash and every policy's total latency
```

Oracle policies are excluded from winner selection and used only as the regret
baseline. Ties are recorded explicitly rather than broken arbitrarily. Generate a
full event log for an interesting user afterward with `--user`.

The summary keeps both user-weighted and launch-weighted evaluations:

```text
mean_penalty_per_launch       = mean_u(latency_u / launches_u)
launch_weighted_penalty       = sum_u(latency_u) / sum_u(launches_u)
launch_weighted_oracle_regret = sum_u(latency_u - oracle_latency_u)
                                  / sum_u(launches_u)
```

The first gives every user equal weight. The launch-weighted values give every
replayed step equal weight, so longer user traces contribute proportionally more.
Open `http://localhost:5173/multi-user.html` while the Vite server is running to
view the bundled 291-user result, or load another `winner-summary.json` there.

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

### PerApp-Old-First sensitivity experiment

The controlled three-factor experiment keeps `perapp-old-first` as the policy under
study, uses segment-CLOCK `lru` as the practical baseline, and retains
`oracle-page` only as an offline lower bound:

```sh
simulator batch \
  --config configs/experiments/perapp-old-first-sensitivity.toml \
  --workers 4
simulator summarize outputs/perapp-old-first-sensitivity
```

It expands `3 capacity × 3 size dispersion × 3 hot ratio × 3 seeds = 81` runs.
Each resolved run is independent; `--workers` executes them in separate processes
on multiple CPU cores while preserving manifest order. The default is one worker.
Controlled profiles preserve the exact mean of `file_pages + max_anon_pages` while
changing only the lognormal size dispersion. The hot-ratio override changes both
file and anon hot ratios without changing total pages:

```toml
[app_profile]
controlled_profile_enabled = true
target_mean_total_pages = 100_000
size_dispersion_sigma = 0.5
override_hot_ratio = 0.3
```

The combined summary includes `seed` and `sweep__...` columns for capacity,
dispersion, and hot ratio, so each metric can be grouped directly without manually
joining the manifest. This experiment currently replays the LSApp user selected by
`configs/lsapp.toml`; it is not an all-user sweep.

For a longer run with denser factor coverage and more stable seed averages, use the
expanded configuration. The original 81-run configuration remains checked in for
reproducibility:

```sh
simulator batch \
  --config configs/experiments/perapp-old-first-sensitivity-expanded.toml \
  --workers 8
simulator summarize outputs/perapp-old-first-sensitivity-expanded
```

This expands `5 capacity × 5 size dispersion × 5 hot ratio × 10 seeds = 1,250`
runs, using seeds 42 through 51. Its factor levels stay inside the original ranges,
except for an intentionally extreme 125,000-page capacity lower bound. Capacity is
sampled evenly from 125,000 through 500,000 pages. Run it in a persistent terminal
because completion may take substantially longer than the 81-run experiment.

With the Vite server running, open `http://localhost:5173/sensitivity.html` and load
`outputs/perapp-old-first-sensitivity/summary.json`. Select one swept variable for
the X axis and fixed values for the other two. The page plots the seed mean for each
policy and shows the exact values and sample counts; it only aggregates the Python
summary and does not run policies in TypeScript.

## Event visualizer

Start the web app and open the URL printed by Vite:

```sh
npm run dev -- --host 0.0.0.0
```

The site automatically loads a bundled trace generated by the real Python simulator:
three apps with about 100 pages each and all eight default policies. Use the buttons, timeline,
or the playground command line:

```text
next [n]
prev [n]
goto <step>
policy <lru|acclaim|perapp|perapp-old-first|2q|2q-old-first|hierarchical|oracle-page>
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
