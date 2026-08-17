"""Common reclaim policy contract and decision values."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from simulator.model import SimulationState
from simulator.workload import LaunchAccessEvent

GROUPS = ("anon_cold", "file_cold", "anon_hot", "file_hot")


@dataclass(frozen=True)
class ReclaimContext:
    step: int
    launched_app: str
    protected_pages: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Victim:
    app_id: str
    memory_class: str
    pages: int
    whole_app_batch: bool = False
    segment_id: str | None = None


@dataclass(frozen=True)
class ReclaimDecision:
    target_pages: int
    scanned_pages: int
    victims: tuple[Victim, ...]
    selection_cost: float | None = None

    @property
    def reclaimed_pages(self) -> int:
        return sum(victim.pages for victim in self.victims)

    @property
    def over_reclaim_pages(self) -> int:
        return max(0, self.reclaimed_pages - self.target_pages)


@dataclass(frozen=True)
class TargetAdjustment:
    default_target_pages: int
    adjusted_target_pages: int
    history_events: int = 0
    predicted_demand_pages: float | None = None
    demand_trend: float | None = None
    amplification: float | None = None
    warmup: bool = False


def bound_target_adjustment(
    adjustment: TargetAdjustment,
    minimum_target_pages: int,
    maximum_target_pages: int,
) -> TargetAdjustment:
    """Apply capacity and protected-page bounds to any target controller."""
    if minimum_target_pages > maximum_target_pages:
        raise MemoryError(
            "current accessed/refault/new allocation working set exceeds capacity: "
            f"need at least {minimum_target_pages} reclaimable pages but only "
            f"{maximum_target_pages} are eligible"
        )
    adjusted = min(
        max(adjustment.adjusted_target_pages, minimum_target_pages),
        maximum_target_pages,
    )
    if adjusted == adjustment.adjusted_target_pages:
        return adjustment
    return TargetAdjustment(
        default_target_pages=adjustment.default_target_pages,
        adjusted_target_pages=adjusted,
        history_events=adjustment.history_events,
        predicted_demand_pages=adjustment.predicted_demand_pages,
        demand_trend=adjustment.demand_trend,
        amplification=adjustment.amplification,
        warmup=adjustment.warmup,
    )


class ReclaimPolicy(Protocol):
    name: str

    def prepare(self, events: tuple[LaunchAccessEvent, ...]) -> None: ...

    def reclaim(
        self,
        state: SimulationState,
        target_pages: int,
        context: ReclaimContext,
    ) -> ReclaimDecision: ...

    def on_launch(self, state: SimulationState, event: LaunchAccessEvent) -> None: ...

    def adjust_target(
        self,
        default_target_pages: int,
        minimum_target_pages: int,
        maximum_target_pages: int,
    ) -> TargetAdjustment: ...

    def observe_allocation(self, demand_pages: int) -> None: ...


class PolicyBase:
    """No-op lifecycle hooks for online policies."""

    def prepare(self, events: tuple[LaunchAccessEvent, ...]) -> None:
        del events

    def on_launch(self, state: SimulationState, event: LaunchAccessEvent) -> None:
        del state, event

    def adjust_target(
        self,
        default_target_pages: int,
        minimum_target_pages: int,
        maximum_target_pages: int,
    ) -> TargetAdjustment:
        del minimum_target_pages, maximum_target_pages
        return TargetAdjustment(default_target_pages, default_target_pages)

    def observe_allocation(self, demand_pages: int) -> None:
        del demand_pages


def partial_reclaim(
    state: SimulationState,
    target_pages: int,
    ordered_groups: Sequence[tuple[str, str]],
    context: ReclaimContext | None = None,
) -> ReclaimDecision:
    """Build a partial page-group decision in the supplied victim order."""
    remaining = target_pages
    scanned = 0
    victims: list[Victim] = []
    for app_id, memory_class in ordered_groups:
        resident = getattr(state.apps[app_id], f"resident_{memory_class}")
        protected = (
            context.protected_pages.get(memory_class, 0)
            if context is not None and app_id == context.launched_app
            else 0
        )
        pages = min(max(0, resident - protected), remaining)
        scanned += pages
        if pages:
            victims.append(Victim(app_id, memory_class, pages))
            remaining -= pages
        if remaining == 0:
            return ReclaimDecision(target_pages, scanned, tuple(victims))
    raise MemoryError(f"unable to reclaim target of {target_pages} pages")
