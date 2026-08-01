"""Global page-group LRU approximation."""

from dataclasses import replace
from math import ceil

from simulator.config.models import LruPolicySection
from simulator.model import SimulationState
from simulator.policies.base import (
    GROUPS,
    PolicyBase,
    ReclaimContext,
    ReclaimDecision,
    partial_reclaim,
)


class GlobalLruPolicy(PolicyBase):
    """Reclaim aggregate groups by their last access step."""

    name = "lru"

    def __init__(self, config: LruPolicySection) -> None:
        self.config = config

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        groups = [
            (app.profile.app_id, memory_class)
            for app in state.apps.values()
            if app.profile.app_id != context.launched_app
            for memory_class in GROUPS
            if getattr(app, f"resident_{memory_class}") > 0
        ]
        groups.sort(
            key=lambda item: (
                state.apps[item[0]].group_last_access[item[1]]
                // self.config.reference_aging_interval_events,
                item[0],
                item[1],
            )
        )
        decision = partial_reclaim(state, target_pages, groups)
        granularity = self.config.group_granularity_pages
        scanned = sum(
            min(
                getattr(state.apps[victim.app_id], f"resident_{victim.memory_class}"),
                ceil(victim.pages / granularity) * granularity,
            )
            for victim in decision.victims
        )
        return replace(decision, scanned_pages=scanned)
