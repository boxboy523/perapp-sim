"""Immutable Pydantic models for simulator configuration."""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

NonNegativeInt = Annotated[int, Field(ge=0)]
PositiveInt = Annotated[int, Field(gt=0)]
NonNegativeFloat = Annotated[float, Field(ge=0)]
PositiveFloat = Annotated[float, Field(gt=0)]
Ratio = Annotated[float, Field(ge=0, le=1)]
PolicyName = Literal[
    "lru",
    "acclaim",
    "perapp",
    "perapp-old-first",
    "2q",
    "2q-old-first",
    "hierarchical",
    "oracle-app",
    "oracle-page",
]
MemoryClass = Literal["anon_cold", "file_cold", "anon_hot", "file_hot"]


class ConfigModel(BaseModel):
    """Base for strict configuration sections."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class ExperimentSection(ConfigModel):
    name: str = Field(min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    seed: int
    output_dir: Path
    policies: tuple[PolicyName, ...] = Field(min_length=1)


class WorkloadSection(ConfigModel):
    source: Literal["lsapp", "synthetic"]
    input_path: Path
    user_id: str = Field(min_length=1)
    max_events: PositiveInt
    lsapp_event_types: tuple[Annotated[str, Field(min_length=1)], ...] = Field(
        min_length=1
    )
    synthetic_app_count: PositiveInt
    synthetic_interarrival_seconds: PositiveFloat
    session_duration_model: Literal["lognormal"]
    session_duration_min_seconds: NonNegativeFloat
    session_duration_max_seconds: NonNegativeFloat
    session_duration_mean_seconds: PositiveFloat
    session_duration_sigma: PositiveFloat


class SystemSection(ConfigModel):
    page_size_bytes: PositiveInt = 4096
    capacity_pages: PositiveInt
    low_watermark_ratio: Ratio
    high_watermark_ratio: Ratio

    @property
    def low_watermark_pages(self) -> int:
        return int(self.capacity_pages * self.low_watermark_ratio)

    @property
    def high_watermark_pages(self) -> int:
        return int(self.capacity_pages * self.high_watermark_ratio)


class AppMemoryPattern(ConfigModel):
    file_pages: NonNegativeInt
    initial_anon_pages: NonNegativeInt
    max_anon_pages: NonNegativeInt
    anon_growth_pages_per_second: NonNegativeFloat
    file_hot_ratio: Ratio
    anon_hot_ratio: Ratio

    @model_validator(mode="after")
    def validate_anon_bounds(self) -> "AppMemoryPattern":
        if self.initial_anon_pages > self.max_anon_pages:
            raise ValueError("initial anon pages must not exceed max anon pages")
        return self


class AppProfileSection(ConfigModel):
    generation_mode: Literal["synthetic"]
    profile_scenario: str = Field(min_length=1)
    min_file_pages: NonNegativeInt
    max_file_pages: NonNegativeInt
    min_initial_anon_pages: NonNegativeInt
    max_initial_anon_pages: NonNegativeInt
    min_max_anon_pages: NonNegativeInt
    max_max_anon_pages: NonNegativeInt
    min_anon_growth_pages_per_second: NonNegativeFloat
    max_anon_growth_pages_per_second: NonNegativeFloat
    min_file_hot_ratio: Ratio
    max_file_hot_ratio: Ratio
    min_anon_hot_ratio: Ratio
    max_anon_hot_ratio: Ratio
    frequency_size_correlation: Annotated[float, Field(ge=-1, le=1)]
    frequency_hotness_correlation: Annotated[float, Field(ge=-1, le=1)]
    unmatched_app_strategy: Literal["synthetic", "error"]
    controlled_profile_enabled: bool
    target_mean_total_pages: PositiveInt
    size_dispersion_sigma: NonNegativeFloat
    override_hot_ratio: Ratio
    patterns: dict[str, AppMemoryPattern]
    app_patterns: dict[str, str]


class AccessSection(ConfigModel):
    hot_access_rate: Ratio
    cold_access_rate: Ratio
    pre_generate_access_trace: bool


class MemoryBehaviorSection(ConfigModel):
    file_size_fixed: bool
    anon_growth_enabled: bool
    new_anon_initial_class: Literal["cold", "hot"]
    transient_pages_enabled: bool
    free_transient_pages_on_switch: bool


class CostSection(ConfigModel):
    unit: Literal["normalized", "ms"]
    page_scan_cost: NonNegativeFloat
    app_selection_cost: NonNegativeFloat
    anon_reclaim_cost_per_page: NonNegativeFloat
    file_reclaim_cost_per_page: NonNegativeFloat
    anon_refault_cost_per_page: NonNegativeFloat
    file_refault_cost_per_page: NonNegativeFloat
    whole_app_batch_fixed_cost: NonNegativeFloat
    whole_app_batch_cost_per_page: NonNegativeFloat


class LruPolicySection(ConfigModel):
    group_granularity_pages: PositiveInt
    reference_aging_interval_events: PositiveInt


class AcclaimPolicySection(ConfigModel):
    history_window_events: PositiveInt
    intensive_amplification: PositiveFloat
    sparse_amplification: PositiveFloat
    trend_threshold: PositiveFloat
    max_reclaim_pages: PositiveInt


class PerAppPolicySection(ConfigModel):
    priority_strategy: Literal["frequency", "recency", "frequency_recency", "tier"]
    frequency_weight: Ratio
    recency_weight: Ratio
    reclaim_order: tuple[MemoryClass, ...] = Field(min_length=1)


class TwoQPolicySection(ConfigModel):
    promotion_required_reuses: PositiveInt
    promotion_window_events: PositiveInt
    demotion_after_events: PositiveInt
    inactive_reclaim_mode: Literal["partial", "whole_app"]
    reclaim_order: tuple[MemoryClass, ...] = Field(min_length=1)


class HierarchicalPolicySection(ConfigModel):
    inactive_reclaim_mode: Literal["partial", "whole_app"]
    active_reclaim_order: tuple[MemoryClass, ...] = Field(min_length=1)
    allow_over_reclaim: bool


class OraclePolicySection(ConfigModel):
    variant: Literal["app", "page"]
    decision_cost: NonNegativeFloat


class PolicySections(ConfigModel):
    lru: LruPolicySection
    acclaim: AcclaimPolicySection
    perapp: PerAppPolicySection
    two_q: TwoQPolicySection = Field(alias="2q", serialization_alias="2q")
    hierarchical: HierarchicalPolicySection
    oracle: OraclePolicySection


class LoggingSection(ConfigModel):
    event_log_format: Literal["jsonl"]
    include_app_snapshots: bool
    include_page_group_details: bool
    snapshot_interval_events: PositiveInt


class MetricsSection(ConfigModel):
    refault_windows_events: tuple[PositiveInt, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_refault_windows(self) -> "MetricsSection":
        if (
            tuple(sorted(set(self.refault_windows_events)))
            != self.refault_windows_events
        ):
            raise ValueError("refault windows must be unique and strictly increasing")
        return self


class VisualizationSection(ConfigModel):
    default_policy: PolicyName
    playback_events_per_second: PositiveFloat
    max_visible_apps: PositiveInt
    show_evicted_memory: bool
    show_cost_breakdown: bool


SweepValue = bool | int | float | str


class SweepSection(ConfigModel):
    repetitions: PositiveInt
    parameters: dict[str, tuple[SweepValue, ...]]


class ExperimentConfig(ConfigModel):
    experiment: ExperimentSection
    workload: WorkloadSection
    system: SystemSection
    app_profile: AppProfileSection
    access: AccessSection
    memory_behavior: MemoryBehaviorSection
    cost: CostSection
    policy: PolicySections
    logging: LoggingSection
    metrics: MetricsSection
    visualization: VisualizationSection
    sweep: SweepSection | None = None

    @model_validator(mode="after")
    def validate_cross_section_constraints(self) -> "ExperimentConfig":
        if not (
            0 <= self.system.low_watermark_ratio < self.system.high_watermark_ratio < 1
        ):
            raise ValueError(
                "watermarks must satisfy "
                "0 <= low_watermark_ratio < high_watermark_ratio < 1"
            )

        profile = self.app_profile
        ordered_ranges = (
            ("file_pages", profile.min_file_pages, profile.max_file_pages),
            (
                "initial_anon_pages",
                profile.min_initial_anon_pages,
                profile.max_initial_anon_pages,
            ),
            ("max_anon_pages", profile.min_max_anon_pages, profile.max_max_anon_pages),
            (
                "anon_growth_pages_per_second",
                profile.min_anon_growth_pages_per_second,
                profile.max_anon_growth_pages_per_second,
            ),
            ("file_hot_ratio", profile.min_file_hot_ratio, profile.max_file_hot_ratio),
            ("anon_hot_ratio", profile.min_anon_hot_ratio, profile.max_anon_hot_ratio),
        )
        for name, minimum, maximum in ordered_ranges:
            if minimum > maximum:
                raise ValueError(f"minimum {name} must not exceed maximum {name}")

        if (
            profile.min_initial_anon_pages > profile.min_max_anon_pages
            or profile.max_initial_anon_pages > profile.max_max_anon_pages
        ):
            raise ValueError(
                "initial anon page bounds must not exceed corresponding max anon bounds"
            )

        missing_patterns = {
            pattern_name
            for pattern_name in profile.app_patterns.values()
            if pattern_name not in profile.patterns
        }
        if missing_patterns:
            raise ValueError(
                "app profile assignments reference unknown patterns: "
                + ", ".join(sorted(missing_patterns))
            )

        if profile.controlled_profile_enabled and (
            profile.frequency_size_correlation != 0
            or profile.frequency_hotness_correlation != 0
        ):
            raise ValueError(
                "controlled profiles require zero frequency size/hotness correlation"
            )

        workload = self.workload
        if (
            workload.session_duration_min_seconds
            > workload.session_duration_max_seconds
        ):
            raise ValueError(
                "minimum session duration must not exceed maximum session duration"
            )

        hierarchical = self.policy.hierarchical
        is_whole_app = hierarchical.inactive_reclaim_mode == "whole_app"
        if hierarchical.allow_over_reclaim != is_whole_app:
            raise ValueError(
                "allow_over_reclaim must be true exactly when hierarchical "
                "inactive_reclaim_mode is whole_app"
            )

        output_path = self.experiment.output_dir.resolve()
        input_path = self.workload.input_path.resolve()
        if output_path == input_path or output_path.is_relative_to(input_path):
            raise ValueError("output directory must not be inside the input data path")

        if self.visualization.default_policy not in self.experiment.policies:
            raise ValueError("visualization default_policy must be an enabled policy")

        return self
