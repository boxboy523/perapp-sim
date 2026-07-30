# AGENTS.md

## 프로젝트 목표

모바일 환경의 앱 단위 메모리 reclaim 정책을 비교하는 시뮬레이터를 구현한다.

LSApp의 사용자별 앱 실행 trace를 재생하면서 앱별 synthetic memory profile과 제한된 물리 메모리를 모델링한다. 메모리 압력이 발생하면 서로 다른 reclaim 정책을 적용하고, reclaim 및 refault로 발생하는 예상 지연시간을 계산한다.

비교 정책은 다음과 같다.

1. Global page LRU
2. 기존 PerApp priority policy
3. App-level 2Q
4. Hierarchical reclaim
5. 미래 접근을 모두 아는 offline optimal oracle

시뮬레이션 코어와 시각화 UI를 분리한다.

- Python: trace 전처리, workload 생성, 시뮬레이션, 정책 구현, batch experiment, metric 계산, 결과 저장
- TypeScript: Python이 생성한 event log 재생과 인터랙티브 시각화
- Nix flake: 개발·실행·검사에 필요한 의존성 관리

이 프로젝트의 목적은 실제 커널 전체를 정확히 재현하는 것이 아니다. 동일한 workload와 memory model에서 정책별 victim selection, reclaim overhead, refault overhead가 end-to-end 지연시간에 어떤 차이를 만드는지 탐색한다.

---

## 기술 스택

### Python

- Python 3.12 이상
- numpy
- pandas
- pydantic
- typer
- pytest
- matplotlib
- ruff
- mypy
- 필요할 경우 orjson

### TypeScript

- Vite
- TypeScript strict mode
- vanilla TypeScript 우선
- SVG 기반 시각화
- Vitest
- 복잡도가 실제로 필요해지기 전에는 React를 추가하지 않는다

### 프로젝트 관리

- Nix flake
- pyproject.toml
- package.json
- 모든 개발 도구는 `nix develop` 이후 실행 가능해야 한다
- 시스템 전역에 설치된 Python, Node.js, npm package를 가정하지 않는다

---

## 기본 프로젝트 구조

```text
.
├── AGENTS.md
├── README.md
├── flake.nix
├── flake.lock
├── pyproject.toml
├── package.json
├── configs/
│   ├── default.toml
│   ├── quick.toml
│   ├── stress.toml
│   └── experiments/
│       ├── policy-comparison.toml
│       ├── memory-pressure.toml
│       └── cold-access.toml
├── data/
│   ├── raw/
│   └── processed/
├── simulator/
│   ├── config/
│   │   ├── models.py
│   │   ├── loader.py
│   │   └── validation.py
│   ├── model/
│   ├── policies/
│   ├── workload/
│   ├── metrics/
│   ├── logging/
│   ├── cli/
│   └── tests/
├── web/
│   ├── src/
│   │   ├── components/
│   │   ├── model/
│   │   ├── renderer/
│   │   └── main.ts
│   ├── index.html
│   └── vite.config.ts
├── schemas/
│   ├── event.schema.json
│   └── resolved-config.schema.json
├── scripts/
└── outputs/
```

폴더 구조는 필요에 따라 조정할 수 있으나 simulation model, policy, cost model, workload, logging, visualization의 책임을 섞지 않는다.

---

## 실험 설정 관리

모든 실험 환경 변수와 정책 파라미터는 TOML 설정 파일에서 관리한다.

`configs/default.toml`은 모든 설정 항목과 기본값을 명시하는 canonical configuration이다. 실험 결과에 영향을 주는 숫자를 Python 또는 TypeScript 코드에 하드코딩하지 않는다.

설정 파일은 시뮬레이션 시작 시 한 번만 읽고 immutable configuration 객체로 변환한다. 각 모듈이 설정 파일을 직접 다시 읽으면 안 된다.

```python
config = load_config(path)

engine = SimulationEngine(
    system_config=config.system,
    access_config=config.access,
    cost_model=CostModel.from_config(config.cost),
)
```

### 설정 예시

```toml
[experiment]
name = "default-policy-comparison"
seed = 42
output_dir = "outputs"
policies = ["lru", "perapp", "2q", "hierarchical", "oracle-page"]

[workload]
source = "lsapp"
input_path = "data/processed/lsapp"
user_id = "user-001"
max_events = 5000

session_duration_model = "lognormal"
session_duration_min_seconds = 2.0
session_duration_max_seconds = 600.0
session_duration_mean_seconds = 45.0
session_duration_sigma = 0.8

[system]
page_size_bytes = 4096
capacity_pages = 1_000_000
low_watermark_ratio = 0.10
high_watermark_ratio = 0.20

[app_profile]
generation_mode = "synthetic"
profile_scenario = "size_skewed"

min_file_pages = 10_000
max_file_pages = 80_000

min_initial_anon_pages = 5_000
max_initial_anon_pages = 40_000

min_max_anon_pages = 20_000
max_max_anon_pages = 120_000

min_anon_growth_pages_per_second = 1.0
max_anon_growth_pages_per_second = 30.0

min_file_hot_ratio = 0.10
max_file_hot_ratio = 0.40

min_anon_hot_ratio = 0.10
max_anon_hot_ratio = 0.40

frequency_size_correlation = 0.0
frequency_hotness_correlation = 0.0

[access]
hot_access_rate = 1.0
cold_access_rate = 0.10
pre_generate_access_trace = true

[memory_behavior]
file_size_fixed = true
anon_growth_enabled = true
new_anon_initial_class = "cold"
transient_pages_enabled = false
free_transient_pages_on_switch = true

[cost]
unit = "normalized"

page_scan_cost = 0.20
app_selection_cost = 5.0

anon_reclaim_cost_per_page = 1.00
file_reclaim_cost_per_page = 0.15

anon_refault_cost_per_page = 1.20
file_refault_cost_per_page = 3.00

whole_app_batch_fixed_cost = 20.0
whole_app_batch_cost_per_page = 0.40

[policy.lru]
group_granularity_pages = 256
reference_aging_interval_events = 1

[policy.perapp]
priority_strategy = "frequency_recency"
frequency_weight = 0.5
recency_weight = 0.5
reclaim_order = [
  "anon_cold",
  "file_cold",
  "anon_hot",
  "file_hot",
]

[policy.2q]
promotion_required_reuses = 1
promotion_window_events = 20
demotion_after_events = 100
inactive_reclaim_mode = "partial"
reclaim_order = [
  "anon_cold",
  "file_cold",
  "anon_hot",
  "file_hot",
]

[policy.hierarchical]
inactive_reclaim_mode = "whole_app"
active_reclaim_order = [
  "anon_cold",
  "file_cold",
  "anon_hot",
  "file_hot",
]
allow_over_reclaim = true

[policy.oracle]
variant = "page"
decision_cost = 0.0

[logging]
event_log_format = "jsonl"
include_app_snapshots = true
include_page_group_details = true
snapshot_interval_events = 1

[visualization]
default_policy = "hierarchical"
playback_events_per_second = 2.0
max_visible_apps = 30
show_evicted_memory = true
show_cost_breakdown = true
```

### 설정 모델

Python에서는 Pydantic을 사용해 TOML을 로드하고 검증한다.

```python
class ExperimentConfig(BaseModel):
    experiment: ExperimentSection
    workload: WorkloadSection
    system: SystemSection
    app_profile: AppProfileSection
    access: AccessSection
    memory_behavior: MemoryBehaviorSection
    cost: CostSection
    policy: PolicySections
    logging: LoggingSection
    visualization: VisualizationSection
```

### 필수 validation

설정 로드 시 최소한 다음을 검증한다.

- 모든 page 수가 0 이상인지
- `0 <= low_watermark_ratio < high_watermark_ratio < 1`
- 모든 ratio와 probability가 0 이상 1 이하인지
- initial anon이 max anon 이하인지
- 최소값이 최대값 이하인지
- 등록되지 않은 정책 이름이 없는지
- whole-app reclaim과 over-reclaim 설정이 모순되지 않는지
- oracle variant가 허용된 값인지
- session duration 최소값이 최대값 이하인지
- output 경로가 입력 데이터 경로 내부가 아닌지

잘못된 설정을 조용히 보정하거나 fallback하지 않는다. 시작 전에 명확한 오류를 출력하고 종료한다.

### 파라미터와 파생값

같은 의미를 가진 pages와 ratio를 동시에 설정 가능하게 만들지 않는다.

예:

```toml
[system]
capacity_pages = 1_000_000
low_watermark_ratio = 0.10
high_watermark_ratio = 0.20
```

파생값은 코드가 계산한다.

```text
low_watermark_pages  = capacity_pages × low_watermark_ratio
high_watermark_pages = capacity_pages × high_watermark_ratio
```

---

## 재현성

모든 난수 생성은 명시적인 seed를 사용한다.

동일한 trace, 설정, seed를 사용하면 동일한 synthetic app profile, access trace, event log, metric이 생성되어야 한다.

각 실행 결과 디렉터리에 다음을 저장한다.

```text
outputs/<run-id>/
├── config.toml
├── resolved-config.json
├── metadata.json
├── events/
├── metrics/
└── plots/
```

- 입력 TOML을 `config.toml`로 복사한다
- 기본값과 override가 반영된 최종 설정을 `resolved-config.json`으로 저장한다
- `metadata.json`에 seed, 실행 시각, git commit, Python 버전, hostname을 기록한다
- run ID와 config hash를 결과 파일에 포함한다

정책별로 서로 다른 난수 access trace를 만들지 않는다. workload와 access event를 먼저 생성한 뒤 모든 정책이 공유한다.

---

## 입력 workload

LSApp의 사용자별 앱 실행 trace를 사용한다.

최소 입력 형식은 다음과 같다.

```text
timestamp, app_id
```

한 사용자의 기록을 하나의 독립 workload로 취급한다. 여러 사용자의 기록을 하나의 timeline으로 합치지 않는다.

LSApp에서 직접 사용하는 정보:

- 앱 실행 순서
- timestamp
- 앱별 실행 빈도
- 재호출 간격
- 반복 호출과 burst
- 사용 패턴의 phase 변화

LSApp에 없는 메모리 정보는 synthetic model로 생성한다.

개발 초기에는 synthetic trace를 지원해 LSApp parser가 없어도 simulation engine과 policy를 테스트할 수 있게 한다.

---

## 시스템 메모리 모델

메모리 단위는 page다.

```python
class SystemConfig(BaseModel):
    capacity_pages: int
    low_watermark_ratio: float
    high_watermark_ratio: float
    page_size_bytes: int = 4096
```

상태는 최소한 다음 값을 가진다.

```python
class SystemState:
    capacity_pages: int
    free_pages: int
```

앱 실행에 필요한 비상주 페이지와 신규 allocation을 계산한다. 이를 적재할 경우 free memory가 low watermark 아래로 내려갈 것으로 예상되면 먼저 reclaim을 수행한다.

```text
필요한 페이지 수 계산
→ 예상 free memory가 low watermark 미만인지 확인
→ high watermark 수준까지 확보하도록 reclaim
→ refault 및 신규 allocation 수행
```

모든 정책은 동일한 시점에 동일한 reclaim target을 받는다.

```text
target_pages =
high_watermark_pages
- expected_free_pages_after_launch
```

실행 중 실제 free memory가 음수가 되는 상태를 정상 흐름으로 허용하지 않는다.

---

## 앱 메모리 모델

앱별 메모리를 file-backed와 anonymous로 나눈다.

```python
class AppProfile:
    app_id: str

    file_pages: int

    initial_anon_pages: int
    max_anon_pages: int
    anon_growth_pages_per_second: float

    file_hot_ratio: float
    anon_hot_ratio: float
```

상태는 최소한 다음 page group 수량을 추적한다.

```python
class AppMemoryState:
    resident_file_hot: int
    resident_file_cold: int
    evicted_file_hot: int
    evicted_file_cold: int

    resident_anon_hot: int
    resident_anon_cold: int
    evicted_anon_hot: int
    evicted_anon_cold: int
```

첫 구현에서는 개별 page 객체를 수십만 개 만들지 않는다. page group별 개수와 필요한 metadata로 관리한다.

### File page

- 전체 크기는 고정
- 반복 실행으로 총 file footprint가 증가하지 않음
- hot/cold 비율은 첫 버전에서 고정

### Anonymous page

- 최초 실행 시 initial anon 크기를 가짐
- foreground session duration에 따라 점진적으로 증가
- max anon 크기를 넘지 않음
- 신규 anon page는 기본적으로 cold로 분류
- 무한 증가하지 않음

```text
anon_growth =
min(
    anon_growth_pages_per_second × session_duration,
    max_anon_pages - current_anon_pages
)
```

LSApp에 session duration이 없으면 설정 파일에 정의된 synthetic distribution으로 생성한다.

---

## Page access 모델

기본 모델은 두 그룹이다.

### Hot page

- 앱 실행마다 100% 접근
- evicted 상태이면 전부 refault

### Cold page

- 앱 실행마다 일부만 접근
- 기본값은 10%
- sensitivity experiment에서 5%, 10%, 20%, 40% 등을 비교

```text
hot_access_rate  = 1.0
cold_access_rate = 0.10
```

실제 접근 event는 정책 실행 전에 한 번 생성한다.

```python
class LaunchAccessEvent:
    app_id: str

    file_hot_accessed: int
    file_cold_accessed: int
    anon_hot_accessed: int
    anon_cold_accessed: int

    new_anon_pages: int
    session_duration_seconds: float
```

첫 구현에서는 page identity보다 page count를 우선한다. Oracle-Page 또는 LRU age 모델에서 identity가 필요하면 고정 크기 page group이나 segment 단위 metadata를 추가한다.

---

## 앱 실행 이벤트

한 번의 launch는 다음 순서를 따른다.

```text
1. 다음 app launch event 읽기
2. session duration 결정
3. 해당 실행에서 접근할 hot/cold page 수 결정
4. 신규 anonymous allocation 계산
5. 필요한 비상주 page 수 계산
6. 예상 free memory가 low watermark 미만이면 reclaim
7. 접근된 evicted page를 refault하여 resident로 복귀
8. 신규 anon page를 resident cold에 추가
9. 앱 recency, frequency, queue 상태 갱신
10. event log와 metric 기록
```

신규 allocation과 refault를 구분한다.

- 신규 allocation: 이전에 존재하지 않았던 page
- refault: 과거에 존재했으나 reclaim된 뒤 다시 접근된 page

refault된 page는 다시 resident가 되며 free memory를 소비한다.

---

## 정책 공통 인터페이스

모든 정책은 공통 interface를 구현한다.

```python
class ReclaimPolicy(Protocol):
    name: str

    def on_launch(
        self,
        state: SimulationState,
        event: LaunchAccessEvent,
    ) -> None:
        ...

    def reclaim(
        self,
        state: SimulationState,
        target_pages: int,
        context: ReclaimContext,
    ) -> ReclaimDecision:
        ...
```

정책은 전역 state를 직접 임의로 변경하지 않는다.

정책은 victim 선택 결과를 `ReclaimDecision`으로 반환하고, 공통 simulation engine이 다음을 담당한다.

- 상태 변경
- page 수 보존 검증
- reclaim latency 계산
- over-reclaim 계산
- event logging
- metric 집계

정책별로 simulation loop를 복사하지 않는다.

---

## 비교 정책

### 1. Global LRU

- 모든 앱의 page 또는 page group을 하나의 global age 순서로 관리
- 가장 오래 접근되지 않은 대상부터 reclaim
- scanned page 수와 reclaimed page 수를 구분
- page group 근사를 사용하면 문서와 코드에 명시

### 2. PerApp

- 현재 앱 priority에 따라 낮은 priority 앱부터 선택
- 앱 내부에서 cold page를 먼저 reclaim
- 필요한 만큼 partial reclaim 허용
- 미래 trace를 참조하지 않음

기본 reclaim 순서는 설정 파일에서 지정한다.

```text
anon cold
→ file cold
→ anon hot
→ file hot
```

priority 계산은 독립된 strategy로 분리한다.

예:

- frequency
- recency
- frequency + recency
- tier

### 3. App-level 2Q

앱 단위 active/inactive queue를 사용한다.

- 처음 등장한 앱은 inactive
- 정해진 window 안에서 재호출되면 active로 승격
- 오래 재호출되지 않은 active 앱은 inactive로 강등 가능
- inactive 앱부터 reclaim
- 앱 내부에서는 cold부터 partial reclaim

다음 값은 config에서 변경 가능해야 한다.

- 승격에 필요한 재호출 횟수
- promotion window
- demotion threshold
- inactive reclaim mode

### 4. Hierarchical

기본 reclaim 순서는 다음과 같다.

```text
inactive 앱 전체
→ active 앱 cold
→ active 앱 hot
```

- inactive 앱에서는 hot/cold 분류를 사용하지 않음
- 선택한 inactive 앱의 resident memory를 whole-app reclaim
- reclaim target보다 많이 회수될 수 있음
- 초과분은 `over_reclaim_pages`로 기록
- active 앱에서는 필요한 만큼 selective reclaim
- whole-app batch 비용 모델을 적용 가능해야 함

### 5. Offline optimal oracle

미래 trace를 사용하는 성능 하한선이다.

가능하면 두 variant를 지원한다.

#### Oracle-App

- 미래 앱 실행 순서를 알고 있음
- 다음 호출이 가장 먼 앱부터 reclaim

#### Oracle-Page

- 미래의 실제 page 또는 page group 접근 순서를 알고 있음
- 다음 접근이 가장 먼 대상을 먼저 reclaim

Oracle은 실제 구현 가능한 정책으로 표현하지 않는다. 비교를 위한 offline lower bound로만 사용한다.

---

## Latency 비용 모델

raw refault page 수뿐 아니라 예상 소요시간을 계산한다.

시간 상수는 config에서 변경 가능해야 한다.

초기에는 실제 단위를 가장하지 않고 normalized time unit을 지원한다. 이후 실측 throughput을 넣으면 ms로 환산할 수 있게 설계한다.

### Reclaim latency

```text
reclaim latency =
policy selection cost
+ page scan cost
+ anon compression/swapout cost
+ file reclaim cost
```

```python
class CostModel:
    page_scan_cost: float
    app_selection_cost: float

    anon_reclaim_cost_per_page: float
    file_reclaim_cost_per_page: float

    whole_app_batch_fixed_cost: float
    whole_app_batch_cost_per_page: float

    anon_refault_cost_per_page: float
    file_refault_cost_per_page: float
```

Hierarchical whole-app reclaim은 page-by-page reclaim과 다른 batch 비용을 적용할 수 있어야 한다.

### Refault latency

```text
refault latency =
anon decompression/swapin cost
+ file I/O cost
```

### 앱 실행별 penalty

```text
launch penalty =
현재 launch의 direct reclaim latency
+ 현재 launch의 refault latency
```

latency 하나만 보존하지 않는다. 이를 구성하는 raw page metric도 함께 기록한다.

---

## 주요 metric

최소한 다음 항목을 기록한다.

```text
총 launch 수

총 scanned pages
총 reclaimed pages
총 over-reclaim pages

총 refault pages
hot/cold refault pages
file/anon refault pages

총 reclaim latency
총 refault latency
총 simulated latency

launch별 latency
평균 launch penalty
p50 launch penalty
p95 launch penalty
p99 launch penalty

정책별 cumulative latency
oracle 대비 regret
```

가능하면 다음도 기록한다.

- 앱별 refault
- active/inactive 앱별 refault
- 자주 쓰는 앱과 드문 앱의 refault
- reclaim 이후 다시 접근된 page 비율
- reclaim 이후 trace 끝까지 접근되지 않은 page 비율

---

## Event log

Python simulator는 JSONL event log를 생성한다.

각 launch마다 최소한 다음 정보를 포함한다.

```json
{
  "step": 42,
  "timestamp": 123456789,
  "policy": "hierarchical",
  "launched_app": "app-a",
  "session_duration_seconds": 21.4,
  "memory_before": {
    "free_pages": 12000,
    "used_pages": 88000
  },
  "required_pages": {
    "file_refault": 300,
    "anon_refault": 500,
    "new_anon": 700
  },
  "reclaim": {
    "triggered": true,
    "target_pages": 5000,
    "actual_pages": 6200,
    "scanned_pages": 6200,
    "victims": [],
    "latency": 10.4
  },
  "refault": {
    "file_pages": 300,
    "anon_pages": 500,
    "latency": 8.1
  },
  "memory_after": {
    "free_pages": 4700,
    "used_pages": 95300
  },
  "cumulative": {
    "reclaimed_pages": 80000,
    "refault_pages": 12000,
    "latency": 401.7
  },
  "apps": []
}
```

정확한 schema는 `schemas/event.schema.json`에 정의한다.

Python과 TypeScript가 동일한 schema를 사용한다. TypeScript type은 schema에서 생성하거나 runtime validation을 거쳐야 한다.

첫 구현에서는 단순성을 위해 매 step 전체 app snapshot을 저장할 수 있다. event log가 커지면 이후 delta event 형식을 추가한다.

---

## 웹 시각화

웹 UI는 simulator 정책을 다시 구현하지 않는다. Python이 생성한 event log를 읽고 재생한다.

필수 기능:

- JSONL event log 불러오기
- 재생
- 일시정지
- 이전 step
- 다음 step
- 재생 속도 조절
- timeline scrubber
- 정책 선택
- 동일 timestep 정책 간 비교
- 현재 launch 표시
- reclaim victim 표시
- refault 표시
- 누적 latency와 raw metric 표시
- resolved config 표시

### 시스템 메모리 뷰

- used/free memory
- low watermark
- high watermark
- 현재 reclaim target
- reclaim 발생 여부

### 앱별 memory block

각 앱을 다음 네 영역으로 표시한다.

```text
file hot | file cold | anon hot | anon cold
```

표현해야 할 상태:

- resident
- evicted
- 현재 step에서 accessed
- 현재 step에서 reclaimed
- 현재 step에서 refaulted
- active/inactive
- priority 또는 queue 위치

개별 page를 하나씩 그리지 않는다. 비율 기반 SVG block으로 표현한다.

### 이벤트 상세

- 실행된 앱
- session duration
- 필요한 page 수
- 선택된 victim
- reclaim 양
- over-reclaim
- anon/file refault
- 현재 launch latency
- 누적 latency

### 비교 그래프

- 정책별 누적 simulated latency
- 정책별 누적 refault
- launch별 latency
- p95 요약
- 필요하면 over-reclaim 비교

---

## CLI

최소 명령은 다음 형태로 제공한다.

```bash
simulator preprocess \
  --input data/raw/lsapp \
  --output data/processed

simulator run \
  --config configs/default.toml

simulator compare \
  --config configs/experiments/policy-comparison.toml

simulator batch \
  --config configs/experiments/memory-pressure.toml

simulator summarize \
  outputs/run-id
```

모든 주요 명령은 `--config`를 받는다.

CLI 개별 override는 최소화한다.

허용 가능한 형태:

```bash
simulator run \
  --config configs/default.toml \
  --set experiment.seed=100 \
  --set workload.user_id=user-004
```

override 결과도 resolved config에 저장한다.

---

## Parameter sweep

단일 실행 설정과 parameter sweep 설정을 분리한다.

예:

```toml
[experiment]
name = "memory-pressure-sweep"
seed = 42
policies = ["lru", "perapp", "2q", "hierarchical", "oracle-page"]

[sweep]
repetitions = 5

[sweep.parameters]
"system.capacity_ratio" = [0.3, 0.4, 0.5, 0.6, 0.7]
"access.cold_access_rate" = [0.05, 0.10, 0.20, 0.40]
```

sweep runner는 각 조합을 독립된 resolved config로 확장한다.

각 조합과 seed를 manifest에 기록한다.

```text
outputs/<experiment-name>/manifest.json
```

안정적인 run ID를 사용한다.

```text
<experiment-name>-<config-hash>-<seed>
```

---

## 테스트 원칙

모든 핵심 로직에 unit test를 작성한다.

필수 테스트:

- page 수 보존
- resident page 합계와 free page 계산
- capacity 규칙 위반 방지
- refault와 신규 allocation 구분
- reclaim target 계산
- low/high watermark 동작
- anon growth upper bound
- 모든 정책이 같은 access event를 사용하는지
- whole-app reclaim의 over-reclaim 계산
- 2Q 승격과 강등
- priority 계산이 미래 trace를 참조하지 않는지
- oracle이 작은 deterministic trace에서 최소 refault를 만드는지
- JSON schema validation
- Python 출력과 TypeScript type 일치
- 동일 seed에서 동일 결과가 나오는지

작은 hand-written trace를 사용한 deterministic integration test를 작성한다.

테스트에서 현재 시각, 전역 random state, 비결정적 iteration order에 의존하지 않는다.

---

## 구현 원칙

- simulation model, policy, cost model, workload generation, logging, visualization을 분리한다
- 모든 정책은 동일한 simulation engine을 사용한다
- 정책별 simulation loop를 복사하지 않는다
- 숨겨진 전역 상태를 사용하지 않는다
- config에 있어야 할 값을 코드에 하드코딩하지 않는다
- oracle 외 정책은 미래 정보에 접근하지 않는다
- 앱 호출 빈도와 app size/hot ratio는 기본 실험에서 독립적으로 생성한다
- 실험에 유리한 상관관계를 암묵적으로 만들지 않는다
- public Python 함수와 TypeScript exported 함수에 type annotation을 작성한다
- Python은 ruff와 mypy를 통과해야 한다
- TypeScript는 strict mode와 lint를 통과해야 한다
- UI보다 simulator의 정확성과 재현성을 우선한다
- 코드 변경과 함께 관련 테스트를 추가하거나 수정한다
- README에 실행 방법과 모델의 가정을 기록한다
- normalized latency와 실제 ms를 명확히 구분한다

---

## 금지사항

- 처음부터 개별 수십만 page 객체를 생성하지 않는다
- 실제 데이터가 없는 수치를 실측치라고 표현하지 않는다
- latency 상수를 근거 없이 실제 밀리초로 단정하지 않는다
- Python simulator와 TypeScript UI에 정책 로직을 중복 구현하지 않는다
- 정책별로 서로 다른 random access trace를 생성하지 않는다
- oracle을 실제 구현 가능한 성능으로 표현하지 않는다
- 초기 버전에서 kernel concurrency, GC, background service, page sharing, dirty writeback을 과도하게 모델링하지 않는다
- 요구되지 않은 데이터베이스나 대규모 프레임워크를 추가하지 않는다
- 잘못된 config를 조용히 보정하지 않는다
- 테스트 실패 상태로 다음 기능 구현을 진행하지 않는다
- 한 작업에서 프로젝트 전체를 불필요하게 재구성하지 않는다

---

## 구현 단계

각 단계가 완료되고 테스트와 lint를 통과한 뒤 다음 단계로 진행한다.

### 1단계: 프로젝트 골격

- flake.nix
- pyproject.toml
- package.json
- Python package
- Vite TypeScript app
- formatter, lint, test 명령
- 최소 smoke test
- README 실행 방법

### 2단계: 설정 시스템

- default.toml
- Pydantic config model
- TOML loader
- validation
- resolved config 저장
- config hash와 run ID
- config unit test

### 3단계: 최소 simulator

- synthetic app trace
- SystemState
- AppProfile
- AppMemoryState
- fixed file/anon footprint
- hot/cold access
- refault와 reclaim event loop
- deterministic seed
- JSONL 출력

### 4단계: 기본 정책

- Global LRU
- PerApp
- Oracle-App 또는 Oracle-Page
- deterministic policy test

### 5단계: 제안 정책

- App-level 2Q
- active/inactive state transition
- Hierarchical whole-app reclaim
- over-reclaim metric

### 6단계: 확장 memory model

- anon growth
- synthetic session duration
- file/anon 비용 분리
- hot/cold sensitivity parameter
- batch reclaim 비용

### 7단계: 웹 visualizer

- event log loader
- schema validation
- step navigation
- play/pause
- speed control
- system memory bar
- app memory blocks
- event detail
- cumulative metric graph
- resolved config display

### 8단계: LSApp 연동

- LSApp parser
- 사용자별 workload
- trace filtering
- trace statistics
- 개발용 소규모 subset

### 9단계: batch experiment

- 여러 사용자
- 여러 seed
- parameter sweep
- summary CSV/JSON
- matplotlib 결과 그래프
- manifest 생성

---

## 에이전트 작업 방식

한 번에 전체 프로젝트를 구현하지 않는다.

각 작업 전에 다음을 수행한다.

1. 현재 코드와 테스트를 읽는다.
2. 이번 작업의 최소 범위를 짧게 설명한다.
3. 관련 파일만 수정한다.
4. formatter, lint, type check, test를 실행한다.
5. 변경 내용, 가정, 실패한 검사, 남은 문제를 짧게 보고한다.

설계가 불명확한 경우 임의로 큰 기능을 추가하지 않는다. 가장 단순하고 교체 가능한 구현을 선택한다.

기존 코드의 public interface를 변경할 때는 변경 이유와 영향 범위를 먼저 확인한다.

새 dependency를 추가할 때는 다음을 설명한다.

- 왜 필요한지
- 표준 라이브러리나 기존 dependency로 대체할 수 없는지
- flake.nix, pyproject.toml, package.json 중 어디에 반영했는지

---

## 첫 작업

첫 작업은 다음 범위로 제한한다.

> Nix flake, Python package, Vite TypeScript 프로젝트, formatter, lint, type check, test 명령, 최소 smoke test, README 실행 방법을 구성하라. 아직 simulation model, reclaim policy, LSApp parser, event visualizer는 구현하지 마라.
