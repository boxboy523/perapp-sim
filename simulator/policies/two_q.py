"""Application-level 2Q reclaim policy."""

from simulator.config.models import TwoQPolicySection
from simulator.model import SimulationState
from simulator.policies.base import (
    ReclaimContext,
    ReclaimDecision,
    Victim,
    partial_reclaim,
)
from simulator.policies.queue import AppQueuePolicyBase, queue_order, reclaim_whole_apps


class TwoQPolicy(AppQueuePolicyBase):
    name = "2q"

    def __init__(self, config: TwoQPolicySection) -> None:
        super().__init__(config)
        self.config = config

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        return self._reclaim(state, target_pages, context, app_first=False)

    def _reclaim(
        self,
        state: SimulationState,
        target_pages: int,
        context: ReclaimContext,
        *,
        app_first: bool,
    ) -> ReclaimDecision:
        inactive = queue_order(state, "inactive", context.launched_app)
        active = queue_order(state, "active", context.launched_app)
        if self.config.inactive_reclaim_mode == "whole_app":
            selected, reclaimed, scanned = reclaim_whole_apps(
                state, target_pages, inactive
            )
            victims = [Victim(*item, whole_app_batch=True) for item in selected]
            if reclaimed >= target_pages:
                return ReclaimDecision(target_pages, scanned, tuple(victims))
            if app_first:
                remaining_groups = [
                    (app_id, memory_class)
                    for app_id in active
                    for memory_class in self.config.reclaim_order
                ]
            else:
                remaining_groups = [
                    (app_id, memory_class)
                    for memory_class in self.config.reclaim_order
                    for app_id in active
                ]
            remaining_groups.extend(
                (context.launched_app, memory_class)
                for memory_class in self.config.reclaim_order
            )
            tail = partial_reclaim(
                state, target_pages - reclaimed, remaining_groups, context
            )
            return ReclaimDecision(
                target_pages,
                scanned + tail.scanned_pages,
                tuple(victims) + tail.victims,
            )

        if app_first:
            groups = [
                (app_id, memory_class)
                for app_id in inactive + active
                for memory_class in self.config.reclaim_order
            ]
        else:
            groups = [
                (app_id, memory_class)
                for memory_class in self.config.reclaim_order
                for app_id in inactive + active
            ]
        groups.extend(
            (context.launched_app, memory_class)
            for memory_class in self.config.reclaim_order
        )
        return partial_reclaim(state, target_pages, groups, context)


class TwoQOldFirstPolicy(TwoQPolicy):
    """Choose the oldest app in queue order before its memory class."""

    name = "2q-old-first"

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        return self._reclaim(state, target_pages, context, app_first=True)
