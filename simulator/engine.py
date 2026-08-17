"""Shared page-count simulation event loop."""

from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from typing import Any

from simulator.config.models import ExperimentConfig
from simulator.model import AppMemoryState, AppProfile, CostModel, SimulationState
from simulator.policies import (
    BaselineReclaimer,
    ReclaimContext,
    ReclaimDecision,
    ReclaimPolicy,
)
from simulator.policies.base import TargetAdjustment, bound_target_adjustment
from simulator.workload import LaunchAccessEvent


@dataclass
class EvictionCohort:
    eviction_step: int | None
    pages: int


@dataclass(frozen=True)
class RefaultMatch:
    app_id: str
    memory_class: str
    eviction_step: int
    refault_step: int
    pages: int

    @property
    def distance_events(self) -> int:
        return self.refault_step - self.eviction_step


@dataclass(frozen=True)
class LaunchResult:
    step: int
    timestamp: float
    policy: str
    launched_app: str
    session_duration_seconds: float
    file_hot_accessed: int
    file_cold_accessed: int
    anon_hot_accessed: int
    anon_cold_accessed: int
    accessed_segments: dict[str, tuple[int, ...]]
    free_pages_before: int
    free_pages_after: int
    required_file_refault: int
    required_anon_refault: int
    hot_refault_pages: int
    cold_refault_pages: int
    refault_matches: tuple[RefaultMatch, ...]
    refault_windows_events: tuple[int, ...]
    new_anon_pages: int
    target_adjustment: TargetAdjustment
    reclaim: ReclaimDecision
    reclaim_latency: float
    refault_latency: float
    cumulative_reclaimed_pages: int
    cumulative_scanned_pages: int
    cumulative_over_reclaim_pages: int
    cumulative_refault_pages: int
    cumulative_latency: float

    def to_dict(self, state: SimulationState, include_apps: bool) -> dict[str, Any]:
        result: dict[str, Any] = {
            "step": self.step,
            "timestamp": self.timestamp,
            "policy": self.policy,
            "launched_app": self.launched_app,
            "session_duration_seconds": self.session_duration_seconds,
            "accessed_pages": {
                "file_hot": self.file_hot_accessed,
                "file_cold": self.file_cold_accessed,
                "anon_hot": self.anon_hot_accessed,
                "anon_cold": self.anon_cold_accessed,
            },
            "accessed_segments": self.accessed_segments,
            "memory_before": {
                "free_pages": self.free_pages_before,
                "used_pages": state.capacity_pages - self.free_pages_before,
            },
            "required_pages": {
                "file_refault": self.required_file_refault,
                "anon_refault": self.required_anon_refault,
                "new_anon": self.new_anon_pages,
            },
            "reclaim": {
                "triggered": self.reclaim.target_pages > 0,
                "target_pages": self.reclaim.target_pages,
                "actual_pages": self.reclaim.reclaimed_pages,
                "over_reclaim_pages": self.reclaim.over_reclaim_pages,
                "scanned_pages": self.reclaim.scanned_pages,
                "victims": [asdict(victim) for victim in self.reclaim.victims],
                "latency": self.reclaim_latency,
                "target_prediction": asdict(self.target_adjustment),
            },
            "refault": {
                "file_pages": self.required_file_refault,
                "anon_pages": self.required_anon_refault,
                "hot_pages": self.hot_refault_pages,
                "cold_pages": self.cold_refault_pages,
                "latency": self.refault_latency,
                "eviction_matches": [
                    {
                        **asdict(match),
                        "distance_events": match.distance_events,
                    }
                    for match in self.refault_matches
                ],
                "windowed_pages": {
                    str(window): sum(
                        match.pages
                        for match in self.refault_matches
                        if match.distance_events <= window
                    )
                    for window in self.refault_windows_events
                },
            },
            "launch_penalty": self.reclaim_latency + self.refault_latency,
            "cumulative": {
                "reclaimed_pages": self.cumulative_reclaimed_pages,
                "scanned_pages": self.cumulative_scanned_pages,
                "over_reclaim_pages": self.cumulative_over_reclaim_pages,
                "refault_pages": self.cumulative_refault_pages,
                "latency": self.cumulative_latency,
            },
            "memory_after": {
                "free_pages": self.free_pages_after,
                "used_pages": state.capacity_pages - self.free_pages_after,
            },
        }
        if include_apps:
            result["apps"] = [
                {
                    "app_id": app.profile.app_id,
                    "resident_file_hot": app.resident_file_hot,
                    "resident_file_cold": app.resident_file_cold,
                    "evicted_file_hot": app.evicted_file_hot,
                    "evicted_file_cold": app.evicted_file_cold,
                    "resident_anon_hot": app.resident_anon_hot,
                    "resident_anon_cold": app.resident_anon_cold,
                    "evicted_anon_hot": app.evicted_anon_hot,
                    "evicted_anon_cold": app.evicted_anon_cold,
                    "launches": app.launches,
                    "last_launch_step": app.last_launch_step,
                    "queue_state": app.queue_state,
                }
                for app in sorted(
                    state.apps.values(), key=lambda item: item.profile.app_id
                )
            ]
        return result


class SimulationEngine:
    """Apply pre-generated accesses and centralized state mutations."""

    def __init__(
        self,
        config: ExperimentConfig,
        profiles: dict[str, AppProfile],
        policy: ReclaimPolicy | None = None,
    ) -> None:
        self.config = config
        self.policy = policy or BaselineReclaimer()
        self.cost_model = CostModel.from_config(config.cost)
        self.cumulative_reclaimed_pages = 0
        self.cumulative_scanned_pages = 0
        self.cumulative_over_reclaim_pages = 0
        self.cumulative_refault_pages = 0
        self.cumulative_latency = 0.0
        self.state = SimulationState(
            capacity_pages=config.system.capacity_pages,
            apps={
                app_id: AppMemoryState.from_profile(profile)
                for app_id, profile in profiles.items()
            },
        )
        self._eviction_cohorts: defaultdict[tuple[str, str], deque[EvictionCohort]] = (
            defaultdict(deque)
        )
        for app_id, app in self.state.apps.items():
            for memory_class in (
                "file_hot",
                "file_cold",
                "anon_hot",
                "anon_cold",
            ):
                pages = getattr(app, f"evicted_{memory_class}")
                if pages:
                    self._eviction_cohorts[(app_id, memory_class)].append(
                        EvictionCohort(None, pages)
                    )

    def run(self, events: tuple[LaunchAccessEvent, ...]) -> tuple[LaunchResult, ...]:
        self.prepare(events)
        return tuple(self.step(event) for event in events)

    def prepare(self, events: tuple[LaunchAccessEvent, ...]) -> None:
        self.policy.prepare(events)

    def step(self, event: LaunchAccessEvent) -> LaunchResult:
        app = self.state.apps[event.app_id]
        self.policy.on_launch(self.state, event)
        free_before = self.state.free_pages
        file_hot_refault = min(event.file_hot_accessed, app.evicted_file_hot)
        file_cold_refault = min(event.file_cold_accessed, app.evicted_file_cold)
        anon_hot_refault = min(event.anon_hot_accessed, app.evicted_anon_hot)
        anon_cold_refault = min(event.anon_cold_accessed, app.evicted_anon_cold)
        file_refault = file_hot_refault + file_cold_refault
        anon_refault = anon_hot_refault + anon_cold_refault
        refault_by_class = {
            "file_hot": file_hot_refault,
            "file_cold": file_cold_refault,
            "anon_hot": anon_hot_refault,
            "anon_cold": anon_cold_refault,
        }
        required = file_refault + anon_refault + event.new_anon_pages
        expected_free = free_before - required
        default_target = (
            self.config.system.high_watermark_pages - expected_free
            if expected_free < self.config.system.low_watermark_pages
            else 0
        )
        protected_pages = {
            "file_hot": min(
                app.resident_file_hot,
                event.file_hot_accessed - file_hot_refault,
            ),
            "file_cold": min(
                app.resident_file_cold,
                event.file_cold_accessed - file_cold_refault,
            ),
            "anon_hot": min(
                app.resident_anon_hot,
                event.anon_hot_accessed - anon_hot_refault,
            ),
            "anon_cold": min(
                app.resident_anon_cold,
                event.anon_cold_accessed - anon_cold_refault,
            ),
        }
        maximum_target = self.state.resident_pages - sum(protected_pages.values())
        minimum_target = max(0, -expected_free)
        target_adjustment = bound_target_adjustment(
            self.policy.adjust_target(
                default_target,
                minimum_target,
                maximum_target,
            ),
            minimum_target,
            maximum_target,
        )
        target = target_adjustment.adjusted_target_pages
        decision = (
            self.policy.reclaim(
                self.state,
                target,
                ReclaimContext(
                    event.step,
                    event.app_id,
                    protected_pages,
                ),
            )
            if target
            else ReclaimDecision(0, 0, ())
        )
        self._apply_reclaim(decision, event.step)
        refault_matches = self._apply_refault(app, event, refault_by_class)
        self._apply_new_anon(app, event.new_anon_pages)
        reclaim_latency = self.cost_model.reclaim_latency(decision)
        refault_latency = self.cost_model.refault_latency(file_refault, anon_refault)
        self.cumulative_reclaimed_pages += decision.reclaimed_pages
        self.cumulative_scanned_pages += decision.scanned_pages
        self.cumulative_over_reclaim_pages += decision.over_reclaim_pages
        self.cumulative_refault_pages += file_refault + anon_refault
        self.cumulative_latency += reclaim_latency + refault_latency
        self.policy.observe_allocation(required)
        app.launches += 1
        app.last_launch_step = event.step
        for memory_class, accessed in (
            ("file_hot", event.file_hot_accessed),
            ("file_cold", event.file_cold_accessed),
            ("anon_hot", event.anon_hot_accessed),
            ("anon_cold", event.anon_cold_accessed),
        ):
            if accessed:
                app.group_last_access[memory_class] = event.step
        self.state.assert_valid()
        return LaunchResult(
            step=event.step,
            timestamp=event.timestamp,
            policy=self.policy.name,
            launched_app=event.app_id,
            session_duration_seconds=event.session_duration_seconds,
            file_hot_accessed=event.file_hot_accessed,
            file_cold_accessed=event.file_cold_accessed,
            anon_hot_accessed=event.anon_hot_accessed,
            anon_cold_accessed=event.anon_cold_accessed,
            accessed_segments={
                "file_hot": event.file_hot_segments,
                "file_cold": event.file_cold_segments,
                "anon_hot": event.anon_hot_segments,
                "anon_cold": event.anon_cold_segments,
            },
            free_pages_before=free_before,
            free_pages_after=self.state.free_pages,
            required_file_refault=file_refault,
            required_anon_refault=anon_refault,
            hot_refault_pages=file_hot_refault + anon_hot_refault,
            cold_refault_pages=file_cold_refault + anon_cold_refault,
            refault_matches=refault_matches,
            refault_windows_events=self.config.metrics.refault_windows_events,
            new_anon_pages=event.new_anon_pages,
            target_adjustment=target_adjustment,
            reclaim=decision,
            reclaim_latency=reclaim_latency,
            refault_latency=refault_latency,
            cumulative_reclaimed_pages=self.cumulative_reclaimed_pages,
            cumulative_scanned_pages=self.cumulative_scanned_pages,
            cumulative_over_reclaim_pages=self.cumulative_over_reclaim_pages,
            cumulative_refault_pages=self.cumulative_refault_pages,
            cumulative_latency=self.cumulative_latency,
        )

    def _apply_reclaim(self, decision: ReclaimDecision, step: int) -> None:
        for victim in decision.victims:
            app = self.state.apps[victim.app_id]
            resident_name = f"resident_{victim.memory_class}"
            evicted_name = f"evicted_{victim.memory_class}"
            setattr(app, resident_name, getattr(app, resident_name) - victim.pages)
            setattr(app, evicted_name, getattr(app, evicted_name) + victim.pages)
            self._eviction_cohorts[(victim.app_id, victim.memory_class)].append(
                EvictionCohort(step, victim.pages)
            )
            self.state.free_pages += victim.pages

    def _apply_refault(
        self,
        app: AppMemoryState,
        event: LaunchAccessEvent,
        refault_by_class: dict[str, int],
    ) -> tuple[RefaultMatch, ...]:
        matches: list[RefaultMatch] = []
        for memory_class, pages in refault_by_class.items():
            evicted_name = f"evicted_{memory_class}"
            resident_name = f"resident_{memory_class}"
            remaining = pages
            cohorts = self._eviction_cohorts[(app.profile.app_id, memory_class)]
            while remaining:
                if not cohorts:
                    raise AssertionError("evicted page has no matching eviction cohort")
                cohort = cohorts[0]
                matched = min(remaining, cohort.pages)
                if cohort.eviction_step is not None:
                    matches.append(
                        RefaultMatch(
                            app.profile.app_id,
                            memory_class,
                            cohort.eviction_step,
                            event.step,
                            matched,
                        )
                    )
                cohort.pages -= matched
                remaining -= matched
                if cohort.pages == 0:
                    cohorts.popleft()
            setattr(app, evicted_name, getattr(app, evicted_name) - pages)
            setattr(app, resident_name, getattr(app, resident_name) + pages)
            self.state.free_pages -= pages
        return tuple(matches)

    def _apply_new_anon(self, app: AppMemoryState, pages: int) -> None:
        if pages == 0:
            return
        initial_pages = min(
            pages, max(0, app.profile.initial_anon_pages - app.existing_anon_pages)
        )
        initial_hot = int(initial_pages * app.profile.anon_hot_ratio)
        growth_pages = pages - initial_pages
        growth_hot = (
            growth_pages
            if self.config.memory_behavior.new_anon_initial_class == "hot"
            else 0
        )
        app.resident_anon_hot += initial_hot + growth_hot
        app.resident_anon_cold += (
            initial_pages - initial_hot + growth_pages - growth_hot
        )
        self.state.free_pages -= pages
