# AGENTS.md

## 문서의 역할

이 파일은 `/home/junyeong/develop/perapp-sim`에서 작업하는 에이전트가 따라야
하는 현재 기준 명세다. 초기 구현 계획이 아니라 이미 구현된 동작, 유지해야 할
불변조건, 검증 방법, 남은 한계를 설명한다.

코드와 이 문서가 다르면 추측으로 둘 중 하나를 맞추지 않는다. 관련 코드와
테스트를 먼저 확인하고, 의도된 변경이면 코드·테스트·README·이 문서를 함께
갱신한다.

## 프로젝트 목표와 범위

LSApp의 사용자별 앱 실행 trace와 synthetic app memory profile을 결합해 제한된
물리 메모리를 재생하고, reclaim/refault 비용을 정책별로 비교한다.

- Python은 설정, workload 생성, simulation engine, 정책, 비용, event log,
  batch/multi-user 통계를 담당한다.
- TypeScript는 Python 결과를 읽고 재생하거나 집계 결과를 표시한다. 웹에 정책
  선택 로직을 다시 구현하지 않는다.
- Nix flake가 Python 3.12, Node.js 및 개발 도구를 제공한다.
- 목적은 실제 Linux/Android 커널 전체의 정확한 재현이 아니라 동일한 입력과
  비용 모델에서 정책 차이를 통제된 방식으로 비교하는 것이다.
- LSApp에는 메모리 계측값이 없다. 앱별 page 수와 hot/cold 비율은 synthetic
  model input이며 실측값으로 표현하지 않는다.
- 기본 latency 단위는 `normalized`다. 실제 밀리초로 표현하지 않는다.

다음 항목은 의도적으로 모델링하지 않는다: kernel concurrency, dirty writeback,
page sharing, GC, background service, 실제 storage throughput과 압축 throughput.

## 현재 구현 상태

다음 기능은 구현되어 있으며 변경 시 회귀 테스트가 필요하다.

- immutable Pydantic TOML config, `extends`, validation, config hash, stable run ID
- deterministic synthetic trace와 LSApp 전처리/사용자별 workload
- app별 file/anon 및 hot/cold resident/nonresident page-group 상태
- synthetic session duration과 bounded anon growth
- 공통 simulation loop와 공통 cost model
- 8개 기본 비교 정책
- JSONL event log, JSON Schema validation, metrics JSON/CSV, plot
- parameter sweep와 manifest
- LSApp 전체 사용자 summary-only 실행 및 CPU multi-process 병렬화
- 사용자 균등 통계와 launch 수 가중 통계
- eviction cohort 기반 windowed refault 통계
- vanilla TypeScript event replay/playground
- multi-user 통계 페이지
- 3-factor sensitivity 통계 페이지

현재 기본 정책 이름은 다음과 같다.

```text
lru
acclaim
perapp
perapp-old-first
2q
2q-old-first
hierarchical
oracle-page
```

`oracle-app`도 구현되어 있지만 canonical default comparison에는
`oracle-page`가 들어간다.

## 저장소 구조

```text
.
├── configs/
│   ├── default.toml              # 모든 현재 설정의 canonical defaults
│   ├── lsapp.toml                # LSApp + illustrative app patterns
│   ├── playground.toml
│   └── experiments/              # comparison/sweep 설정
├── simulator/
│   ├── config/                   # Pydantic model과 loader
│   ├── workload/                 # synthetic 및 LSApp
│   ├── model/                    # state와 cost model
│   ├── policies/                 # 공통 interface 및 정책
│   ├── logging/                  # JSONL
│   ├── metrics/                  # 집계와 plot
│   ├── engine.py                 # 유일한 simulation loop
│   ├── runner.py                 # 단일 workload orchestration
│   ├── multi_user.py             # 사용자별 병렬 실행과 승자 통계
│   ├── batch.py                  # parameter sweep
│   ├── cli/
│   └── tests/
├── schemas/
│   ├── event.schema.json
│   └── resolved-config.schema.json
├── scripts/
│   ├── run-lsapp.sh
│   ├── build-playground.py
│   └── generate-config-schema.py
├── web/
│   ├── index.html                # event replay
│   ├── multi-user.html           # aggregate statistics
│   ├── sensitivity.html          # controlled sweep statistics
│   ├── src/
│   └── public/examples/
└── outputs/                       # generated results; source로 간주하지 않음
```

책임을 다른 계층에 섞지 않는다. 정책은 victim만 선택하며 Acclaim의 별도 target
controller만 과거 demand로 공통 default target을 조절한다. state mutation, page
보존 검증, 비용 계산, event logging은 공통 engine이 담당한다.

## 개발 환경과 필수 검사

호스트에 설치된 Python, Node, Vite 또는 npm package를 가정하지 않는다.

```sh
nix develop
npm ci
```

`package-lock.json`이 없는 개발 상황에서만 `npm install`을 사용한다. 새 clone에서
`vite: command not found`가 나오면 npm dependency가 설치되지 않은 것이다.

Python 변경 후:

```sh
ruff format --check simulator scripts
ruff check simulator scripts
mypy simulator
pytest
```

TypeScript/웹 변경 후:

```sh
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
```

수정한 영역과 관련된 검사가 실패한 상태에서 다음 기능으로 넘어가지 않는다.
formatter로 수정하려면 check 전에 `ruff format simulator scripts` 또는
`npm run format`을 실행할 수 있다.

## 설정 규칙

`configs/default.toml`은 현재 지원되는 모든 설정 항목과 기본값을 가진다.

- 설정은 시작 시 `load_config()`로 한 번 읽고 immutable model로 전달한다.
- 각 모듈이 TOML을 다시 읽지 않는다.
- 실험 결과에 영향을 주는 숫자를 Python/TypeScript에 숨겨 넣지 않는다.
- 잘못된 값을 자동 보정하거나 fallback하지 않는다.
- Pydantic model을 바꾸면 default config, config tests,
  `schemas/resolved-config.schema.json`을 함께 확인한다.
- schema 재생성 명령은 `python scripts/generate-config-schema.py`다.
- CLI `--set` override는 현재 구현되어 있지 않다. 구현된 것처럼 문서화하지 않는다.

최소 validation 불변조건:

- page/count/cost는 음수가 아니다.
- `0 <= low_watermark_ratio < high_watermark_ratio < 1`이다.
- ratio/probability는 `[0, 1]` 범위다.
- min은 max보다 크지 않으며 initial anon은 max anon 이하이다.
- 등록되지 않은 정책을 허용하지 않는다.
- whole-app과 over-reclaim 설정의 모순을 거부한다.
- output 경로가 input data 경로 내부이면 거부한다.
- 알 수 없는 config field를 거부한다.

파생 watermark는 config에 중복 저장하지 않는다.

```text
low_watermark_pages  = capacity_pages × low_watermark_ratio
high_watermark_pages = capacity_pages × high_watermark_ratio
```

## 재현성

- 모든 난수는 `experiment.seed`에서 파생한다.
- 같은 config, trace, seed는 같은 profile, access event, metrics와 event log를
  생성해야 한다.
- 정책별 access trace를 따로 생성하지 않는다. workload/profile/access event를 한
  번 생성한 뒤 각 정책이 독립 state에서 공유한다.
- 사용자별 병렬 실행에서도 input 순서와 aggregation 순서는 안정적이어야 한다.
  `ProcessPoolExecutor.map`의 입력 순서를 유지한다.
- 전역 random state, 현재 시각, 비결정적 set/dict iteration에 결과를 의존시키지
  않는다.
- output metadata의 생성 시각과 hostname은 결과 재현성 비교 대상이 아니다.

단일 run output은 다음 구조를 유지한다.

```text
outputs/<run-id>/
├── config.toml
├── resolved-config.json
├── metadata.json
├── workload-statistics.json
├── events/
├── metrics/
└── plots/
```

## Workload와 app profile

### LSApp

LSApp에서 직접 사용하는 정보는 app launch 순서, timestamp, frequency, revisit
interval, burst와 phase 변화뿐이다. 사용자 하나를 독립 workload로 취급하며 여러
사용자의 event를 하나의 timeline으로 합치지 않는다.

고정된 upstream 자료:

```text
repository: https://github.com/aliannejadi/LSApp.git
commit: c001713b5c9f56069d48ecb3128da53f0fdd9534
archive: data/raw/LSApp/lsapp.tsv.gz
sha256: 12a1d2f673df5ef6c016e4523eef66214c6bd43781ab69d2dfb58b0a8fc800b3
```

기본적으로 `Opened` event만 launch로 사용한다. raw archive는 사용자별
`timestamp,app_id` CSV로 전처리한다.

### Synthetic memory profile

LSApp에 file/anon footprint가 없으므로 config에서 생성한다.

- file total은 고정이다.
- anon은 initial size에서 session duration에 따라 max size까지 증가한다.
- 새 anon은 cold로 시작한다.
- hot/cold 비율은 현재 profile 생성 시 고정한다.
- 기본 실험에서 launch frequency와 size/hotness에 암묵적 상관관계를 만들지 않는다.
- `app_profile.patterns`와 `app_profile.app_patterns`로 정확한 LSApp app name에
  named synthetic pattern을 배정할 수 있다.
- `unmatched_app_strategy = "synthetic"`이면 나머지를 seed 기반으로 생성하고,
  `"error"`이면 미지정 앱 발견 시 중단한다.
- `configs/lsapp.toml`의 개별 앱 수치는 illustrative 가정이며 측정값이 아니다.
- `controlled_profile_enabled`는 sensitivity experiment 전용이다. 활성화하면
  `file_pages + max_anon_pages` 평균을 `target_mean_total_pages`에 정확히 맞추고,
  `size_dispersion_sigma`로 lognormal 분산만 변경하며, file/anon total을 바꾸지
  않고 두 hot ratio를 `override_hot_ratio`로 설정한다.
- controlled profile에서는 frequency-size/hotness correlation을 0으로 유지한다.
  동시에 설정해 변인을 섞으면 validation error다.

페이지 하나마다 Python 객체를 만들지 않는다. 기본 상태는 다음 aggregate count를
추적한다.

```text
resident/evicted × file_hot/file_cold/anon_hot/anon_cold
```

CLOCK과 Oracle-Page에 identity 근사가 필요할 때만 설정된 고정 크기 segment를
사용한다.

## Launch와 메모리 압력 순서

모든 정책은 공통 `SimulationEngine.step()`을 사용한다.

```text
1. 이미 생성된 launch/access event 수신
2. 접근할 evicted file/anon과 new anon 계산
3. required = file_refault + anon_refault + new_anon
4. expected_free = free_before - required
5. expected_free < low watermark이면 공통 reclaim target 계산
6. 정책이 victim decision 반환
7. engine이 reclaim 적용 및 비용 계산
8. refault와 new anon allocation 적용
9. recency/frequency/queue metadata 갱신
10. page 보존과 capacity 검증 후 metric/event 기록
```

```text
target = high_watermark_pages - expected_free
```

현재 앱의 accessed resident page를 보호한 뒤 `target`이 실제 reclaimable page보다
크면 공통 engine이 target을 reclaimable page 수로 제한한다. 단, allocation 후 free가
음수가 되지 않기 위한 최소 reclaim target이 이 상한보다 크면 현재 working set
자체가 capacity를 넘는 것이므로 명시적 `MemoryError`로 중단한다.

정상 흐름에서 free page가 음수가 되면 안 된다. refault와 신규 allocation을 반드시
구분한다.

### 현재 실행 앱 fallback

기존 victim 앱만으로 target을 채울 수 없을 때는 현재 실행 앱도 reclaim 후보가
될 수 있다. 단, 이번 step에서 접근되는 resident page 수는 보호한다.

```text
기존 정책의 다른 앱 victim 순서
→ target이 부족할 때만
→ 현재 앱의 이번 step 미접근 page
```

이 fallback은 기존 후보만으로 target을 충족하는 실행의 victim 순서를 바꾸면 안
된다. Hierarchical/2Q의 whole-app phase는 현재 앱을 통째로 reclaim하지 않으며,
selective tail에서만 fallback을 사용한다. 관련 회귀 테스트를 유지한다.

## 정책 계약과 현재 의미

모든 정책은 `ReclaimPolicy` interface를 구현한다.

```python
def on_launch(state, event) -> None: ...
def adjust_target(default, minimum, maximum) -> TargetAdjustment: ...
def observe_allocation(demand_pages) -> None: ...
def reclaim(state, target_pages, context) -> ReclaimDecision: ...
```

정책은 `SimulationState`를 직접 변경하지 않고 `Victim` 목록을 반환한다. 기본
target controller는 공통 watermark target을 그대로 반환한다. Acclaim만 완료된
과거 allocation demand를 관찰해 target을 조절한다. Oracle 외 online 정책은 미래
event에 접근하지 않는다.

### `lru`: global segment CLOCK

진짜 per-page Linux LRU가 아니라 모든 앱의 고정 크기 segment를 공유하는
second-chance CLOCK 근사다.

```text
referenced = 1 → bit를 지우고 skip
referenced = 0 → reclaim
```

정책은 hot/cold label을 직접 우선순위로 사용하지 않는다. 다른 앱만으로 충분하면
기존 CLOCK 순서를 유지하고, 부족할 때만 현재 앱의 미접근 segment를 fallback으로
허용한다. `scanned_pages`와 `reclaimed_pages`를 구분한다.

### `acclaim`: FAE + event-window LWP 근사

FAE는 `lru`와 같은 segment-CLOCK을 사용하고 background 앱을 foreground인 현재
앱보다 먼저 회수한다. 이는 이 simulator의 모든 정책에 적용되는 현재 앱 fallback
불변조건과 같으므로, LRU와 Acclaim의 통제된 victim 순서는 동일하고 LWP target
조절만 차이가 난다.

LWP demand는 완료된 step의 `file refault + anon refault + new anon`이다. 마지막 N개
합과 그 이전 N개 합을 비교하며 현재 step demand는 target 계산 뒤에만 history에
추가한다.

```text
predicted = mean(last N completed demand)
trend = sum(last N) / sum(previous N)
trend >= T1 → target = P1 × predicted
otherwise   → target = P2 × predicted
```

기본 `N=10`, `P1=4`, `P2=2`, `T1=2`이며 첫 `2N` step은 공통 default target을
사용한다. target은 capacity 유지에 필요한 최소량, reclaimable pages,
`max_reclaim_pages`로 제한한다. LSApp에는 10ms allocation sample이 없으므로 논문의
시간 기반 lock-free window가 아니라 event 단위 aggregate approximation이다.

### `perapp`: cold-first PerApp

현재까지의 frequency와 recency만으로 app priority를 계산한다.

```text
frequency(a) = launches(a) / max_candidate_launches
recency(a)   = 1 / max(1, step - last_launch_step(a))

priority(a) = frequency_weight × frequency(a)
            + recency_weight   × recency(a)
```

낮은 priority부터 선택한다. 기본 weight는 0.5/0.5다. loop nesting은 memory class
우선이다.

```text
anon_cold across apps
→ file_cold across apps
→ anon_hot across apps
→ file_hot across apps
```

### `perapp-old-first`: app-first PerApp

이름은 호환성을 위해 유지하지만 pure recency 정책이 아니다. `perapp`과 정확히
같은 frequency/recency score, weight, class order를 사용하고 loop nesting만 바꾼다.

```text
for app in ascending priority:
    anon_cold → file_cold → anon_hot → file_hot
```

두 정책 비교에서 priority 계산까지 달라지게 만들지 않는다.

### `2q`: cold-first app-level 2Q

- 첫 등장은 inactive다.
- promotion window 안에서 설정 횟수만큼 reuse되면 active가 된다.
- demotion threshold만큼 호출되지 않으면 inactive로 내려간다.
- 같은 class 안에서 inactive, active 순이며 각 queue는 oldest-first다.
- 기본 partial mode에서는 memory-class-first로 reclaim한다.

### `2q-old-first`: app-first 2Q

`2q`와 queue transition, promotion/demotion 설정, app ordering이 동일하다. 선택한
앱의 cold-to-hot class를 먼저 소진하는 loop nesting만 다르다. 별도 old-first
config section을 만들지 않는다.

### `hierarchical`

2Q의 active/inactive 분류를 공유한다.

```text
inactive 앱 whole-app batch
→ active 앱 cold
→ active 앱 hot
→ 필요 시 현재 앱 미접근 page fallback
```

inactive whole-app reclaim은 target을 넘을 수 있고 이를 `over_reclaim_pages`로
기록한다. whole-app batch 비용을 적용한다.

### `oracle-app`, `oracle-page`

미래 launch/access를 아는 offline lower bound다.

```text
victim = next use가 가장 먼 app 또는 page group
next use 없음 = infinity
```

실제 구현 가능한 online 정책처럼 표현하지 않는다. Oracle-Page도 실제 개별 page가
아니라 aggregate group/segment identity 근사다.

## 비용과 metric

기본 cost는 `configs/default.toml`에만 둔다.

```text
reclaim latency
= selection cost
 + scanned pages × page scan cost
 + anon reclaimed × anon reclaim cost
 + file reclaimed × file reclaim cost
```

whole-app victim에는 별도 fixed/per-page batch cost를 적용한다.

```text
refault latency
= anon refault pages × anon refault cost
 + file refault pages × file refault cost

launch penalty = reclaim latency + refault latency
```

기본 `file_refault_cost_per_page = 3.00`은 storage I/O를 추상화한 normalized
penalty다. `anon_refault_cost_per_page = 1.20`은 swap-in/decompression 성격의
가정이다. 둘 다 실측 ms가 아니다.

최소 metric:

- launch/scanned/reclaimed/over-reclaimed/refault page 수
- hot/cold 및 file/anon refault
- reclaim/refault/total latency
- launch penalty mean/p50/p95/p99
- cumulative latency와 Oracle regret
- 설정된 tick window별 refault pages, 관찰 가능 reclaim pages와 rate

### Windowed refault

기존의 모든 refault page 수는 유지하고, 시뮬레이션 중 reclaim된 page가 일정 tick
안에 다시 적재되는지를 별도 지표로 기록한다.

```text
windowed_refault(page, W) = 1
if 0 < refault_step - eviction_step <= W

windowed_refault_rate(W)
= W tick 전체를 관찰할 수 있는 eviction 중 W 이내 refault된 pages
 / W tick 전체를 관찰할 수 있는 reclaimed pages
```

window 목록은 `[metrics].refault_windows_events`에 오름차순·중복 없이 설정한다.
기본값은 `[1, 5, 10, 20, 50, 100]`이다. trace 끝에서 W tick을 관찰할 수 없는
eviction은 numerator와 denominator에서 모두 제외한다.

현재 aggregate page model에는 개별 identity가 없으므로 `(app_id, memory_class)`별
eviction cohort를 FIFO(oldest-first)로 소비한다. 최초부터 nonresident였던 page는
step이 없는 초기 cohort로 관리하고 windowed refault에 포함하지 않는다. 이 근사를
실제 per-page identity 결과처럼 표현하지 않는다.

## Event log와 웹 UI

Python은 policy별 JSONL을 생성하며 schema는 `schemas/event.schema.json`에 둔다.
TypeScript는 runtime parser로 입력을 검증한다. schema/필드 변경 시 Python writer,
JSON Schema, TypeScript parser/types와 양쪽 테스트를 함께 갱신한다.

### Trace replay: `/`

- JSONL 여러 개와 resolved config load
- play/pause, prev/next, speed, scrubber, policy 선택
- 동일 step 정책 비교
- system used/free, low/high watermark, target
- policy sequence를 pressure → victim → evict → refault/allocation으로 표시
- app별 약 100-cell 비율 grid
- hot은 yellow/orange, cold는 blue
- nonresident는 원래 class 색을 어둡게 하고 `×` 표시
- accessed는 흰 outline, 이번 step reclaimed는 빨간 outline
- 단순 line graph로 cumulative latency 표시
- bundled playground는 Python 결과이며 웹이 정책을 계산하지 않는다.

정책/event format 변경 후 예제를 다시 만든다.

```sh
python scripts/build-playground.py
```

### Multi-user statistics: `/multi-user.html`

`winner-summary.json`을 불러와 다음을 표시한다.

- user 수, 총 launch 수, tie 수
- launch-weighted penalty 기준 ranking
- user-weighted와 launch-weighted win/tie ratio
- user-mean penalty와 launch-weighted penalty
- launch-weighted Oracle regret
- winner set 분포

`web/public/examples/multi-user/winner-summary.json`은 현재 bundled example이다.
집계 schema가 바뀌면 parser test와 예제를 갱신한다.

### Sensitivity statistics: `/sensitivity.html`

`simulator summarize`가 만든 combined `summary.json`을 불러와 capacity, app size
dispersion, hot ratio 중 하나를 X축으로 선택하고 나머지 둘을 고정한다. 선택된
조건에서 seed별 결과를 산술 평균해 정책별 line chart와 표로 표시한다. Python의
정책 결과를 집계할 뿐 웹에서 정책이나 workload를 다시 실행하지 않는다.

외부 접속 개발 서버:

```sh
npm run dev -- --host 0.0.0.0
```

현재 Vite config는 host `server`를 허용한다. 더 넓은 `allowedHosts: true`를 기본으로
설정하지 않는다.

## Multi-user와 가중 평가

```sh
./scripts/run-lsapp.sh --all-users --events 500 --workers 4
```

각 사용자는 독립 프로세스 작업이다. `--workers N`은 CPU worker process 수이며
GIL을 피해 여러 코어를 사용한다. `--workers 1`은 순차 실행이다. summary-only
경로는 per-step JSONL/plot을 만들지 않는다.

출력:

```text
outputs/lsapp-all-users-<events>/
├── winner-summary.json
├── per-user-winners.csv
└── manifest.json
```

Oracle은 winner 후보에서 제외하고 regret baseline으로만 쓴다. tie를 임의로 깨지
않는다.

두 가지 aggregation을 모두 유지한다.

```text
user-weighted penalty
= mean_u(total_latency_u / launches_u)

launch-weighted penalty
= sum_u(total_latency_u) / sum_u(launches_u)

launch-weighted Oracle regret
= sum_u(total_latency_u - oracle_latency_u) / sum_u(launches_u)

launch-weighted win/tie ratio
= 이 정책이 winner인 사용자들의 launches 합 / 전체 launches 합
```

현재 bundled experiment는 LSApp 291명, 사용자당 최대 500 launch, 총 119,455
launch다. 이 설정에서는 `perapp-old-first`가 user-weighted와 launch-weighted
평가 모두 1위지만, 이를 다른 memory/cost/profile 설정에 대한 일반적 결론으로
확대하지 않는다.

## CLI

구현된 주요 명령:

```sh
simulator preprocess --input INPUT --output OUTPUT
simulator run --config CONFIG
simulator compare --config CONFIG
simulator batch --config CONFIG
simulator summarize OUTPUT_DIRECTORY
simulator users --config CONFIG --events 500 --workers 4
```

편의 스크립트:

```sh
./scripts/run-lsapp.sh --user 10 --events 500
./scripts/run-lsapp.sh --all-users --events 500 --workers 4
```

스크립트는 Nix shell 진입, 고정 commit clone/검증, preprocess와 실행을 담당한다.
`--events`는 page 수가 아니라 최대 launch step 수다. 물리 page 수는
`system.capacity_pages`, 앱 page 수는 app profile 설정에서 바꾼다.

## Batch experiment

```sh
simulator compare --config configs/experiments/policy-comparison.toml
simulator batch --config configs/experiments/memory-pressure.toml
simulator summarize outputs/memory-pressure-sweep
```

각 sweep 조합과 seed는 독립 resolved config와 stable run ID를 가져야 하며 manifest에
기록한다. policy별로 workload를 다시 생성하지 않는다.

전용 3-factor sensitivity experiment:

```sh
simulator batch \
  --config configs/experiments/perapp-old-first-sensitivity.toml \
  --workers 4
simulator summarize outputs/perapp-old-first-sensitivity
```

- 연구 정책: `perapp-old-first`
- practical baseline: `lru` segment-CLOCK 근사
- offline lower bound: `oracle-page`
- 변인: capacity, app size dispersion, hot ratio
- 기본 격자: 3 × 3 × 3 조건, seed 3개로 총 81 run
- 현재 workload: `configs/lsapp.toml`이 선택한 단일 LSApp 사용자
- `simulator batch --workers N`은 resolved run 단위 process 병렬화이며 manifest
  순서를 유지한다. 기본값 1은 순차 실행이다.

장기 expanded experiment는
`configs/experiments/perapp-old-first-sensitivity-expanded.toml`이다. capacity는
극심한 압력을 포함하도록 125,000..500,000 pages를 5단계로 나누고, 전체 5 × 5 × 5
조건과 seed 10개(42..51), 총 1,250 run을 실행한다. output은
`outputs/perapp-old-first-sensitivity-expanded`에 둔다. 125,000-page 조건에서도
한 launch의 protected working set이 capacity를 넘지 않도록 이 전용 config의
`hot_access_rate`는 0.5로 고정한다. 기존 81-run config는 재현성을 위해 유지한다.

`lru`는 이 프로젝트에서 basic Linux reclaim에 가장 가까운 비교군이지만 실제
kernel의 multi-list LRU 구현과 동일하다고 표현하지 않는다. combined summary에는
seed와 `sweep__<dotted path>` 열을 기록해 manifest 수동 join 없이 조건별 분석이
가능해야 한다.

## 테스트 불변조건

새 기능 또는 버그 수정 시 해당하는 작은 deterministic test를 추가한다.

- page 수 보존과 free/used 계산
- capacity 위반 방지
- refault와 new allocation 구분
- low/high watermark와 reclaim target
- 극한 pressure에서 protected-page reclaimable target bound
- anon growth upper bound
- 정책들이 동일 access event 사용
- 현재 앱의 accessed page 보호와 fallback-only 순서
- CLOCK second chance와 scanned/reclaimed 분리
- Acclaim FAE의 background-first/fallback 순서
- LWP warm-up, completed-history-only 예측, trend/amplification과 target bound
- PerApp 두 variant가 loop nesting 외 변수를 공유
- 2Q 두 variant가 queue state/config를 공유
- 2Q promotion/demotion
- Hierarchical whole-app over-reclaim
- online priority가 미래 trace를 참조하지 않음
- Oracle deterministic trace 동작
- JSON schema/runtime parser
- 동일 seed 결과 재현
- multi-process 결과의 안정적 순서와 weighted aggregation
- windowed refault cohort matching과 trace-end censoring

테스트는 현재 시각이나 hostname을 결과 assertion에 사용하지 않는다.

## 변경 원칙

- 작업 전에 관련 코드, config, test, README를 읽는다.
- 이번 변경의 최소 범위를 사용자에게 짧게 설명한다.
- public interface를 바꾸면 호출부와 영향 범위를 먼저 확인한다.
- simulation loop를 정책별로 복사하지 않는다.
- policy가 state를 직접 변경하게 만들지 않는다.
- config에 있어야 할 상수를 코드에 하드코딩하지 않는다.
- Oracle 외 정책에 future trace를 전달하지 않는다.
- 대규모 page object, 데이터베이스, React 등 불필요한 구조를 추가하지 않는다.
- 새 dependency는 표준 라이브러리/기존 dependency로 대체 불가능한 이유와 반영
  파일을 설명한다.
- 실패한 user/config를 조용히 건너뛰거나 통계에서 제거하지 않는다.
- dirty worktree의 사용자 변경을 보존하고 관련 파일만 수정한다.
- 변경 후 formatter, lint, typecheck, test를 실행하고 실패/미실행 항목을 보고한다.

## 남은 한계와 향후 작업

아래는 현재 구현 완료로 가장하지 않는다.

- app memory profile과 normalized cost를 실제 Android 측정값으로 calibration
- 더 다양한 capacity/cold-rate/seed에서 multi-user parameter sweep
- 실제 per-page identity 기반 Oracle/Linux LRU
- dirty file writeback, swap device 차이, background allocation
- 대용량 event log의 delta encoding
- Python schema에서 TypeScript type 자동 생성
- CLI 범용 `--set key=value` override

향후 결과를 해석할 때 workload, memory profile, capacity, access rate, cost 설정을
반드시 함께 명시한다.
