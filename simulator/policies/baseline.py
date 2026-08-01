"""Minimal deterministic reclaimer used until comparison policies are added."""

from simulator.model import SimulationState
from simulator.policies.base import (
    GROUPS,
    PolicyBase,
    ReclaimContext,
    ReclaimDecision,
    partial_reclaim,
)


class BaselineReclaimer(PolicyBase):
    """Select cold groups from least-recently launched non-foreground apps."""

    name = "baseline"

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        candidates = sorted(
            (
                app
                for app in state.apps.values()
                if app.profile.app_id != context.launched_app
            ),
            key=lambda app: (app.last_launch_step, app.profile.app_id),
        )
        groups = [
            (app.profile.app_id, memory_class)
            for app in candidates
            for memory_class in GROUPS
        ]
        return partial_reclaim(state, target_pages, groups)
