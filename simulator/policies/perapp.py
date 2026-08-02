"""Online per-application priority reclaim policy."""

from simulator.config.models import PerAppPolicySection
from simulator.model import SimulationState
from simulator.policies.base import (
    PolicyBase,
    ReclaimContext,
    ReclaimDecision,
    partial_reclaim,
)


class PerAppPolicy(PolicyBase):
    name = "perapp"

    def __init__(self, config: PerAppPolicySection) -> None:
        self.config = config

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        candidates = [
            app
            for app in state.apps.values()
            if app.profile.app_id != context.launched_app and app.resident_pages > 0
        ]
        max_frequency = max((app.launches for app in candidates), default=1)

        def priority(app_id: str) -> tuple[float, str]:
            app = state.apps[app_id]
            frequency = app.launches / max(1, max_frequency)
            recency = 1.0 / max(1, context.step - app.last_launch_step)
            strategy = self.config.priority_strategy
            if strategy == "frequency":
                score = frequency
            elif strategy == "recency":
                score = recency
            elif strategy == "tier":
                score = float(int(frequency * 3)) + recency
            else:
                score = (
                    self.config.frequency_weight * frequency
                    + self.config.recency_weight * recency
                )
            return score, app_id

        app_ids = sorted((app.profile.app_id for app in candidates), key=priority)
        groups = [
            (app_id, memory_class)
            for memory_class in self.config.reclaim_order
            for app_id in app_ids
        ]
        return partial_reclaim(state, target_pages, groups)


class PerAppOldFirstPolicy(PerAppPolicy):
    """Select the oldest app before considering its hot/cold classes."""

    name = "perapp-old-first"

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        candidates = [
            app
            for app in state.apps.values()
            if app.profile.app_id != context.launched_app and app.resident_pages > 0
        ]
        app_ids = sorted(
            (app.profile.app_id for app in candidates),
            key=lambda app_id: (state.apps[app_id].last_launch_step, app_id),
        )
        groups = [
            (app_id, memory_class)
            for app_id in app_ids
            for memory_class in self.config.reclaim_order
        ]
        return partial_reclaim(state, target_pages, groups)
