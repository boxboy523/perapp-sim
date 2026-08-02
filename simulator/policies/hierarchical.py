"""Hierarchical whole-app then selective reclaim policy."""

from simulator.config.models import HierarchicalPolicySection, TwoQPolicySection
from simulator.model import SimulationState
from simulator.policies.base import (
    ReclaimContext,
    ReclaimDecision,
    Victim,
    partial_reclaim,
)
from simulator.policies.queue import AppQueuePolicyBase, queue_order, reclaim_whole_apps


class HierarchicalPolicy(AppQueuePolicyBase):
    name = "hierarchical"

    def __init__(
        self,
        config: HierarchicalPolicySection,
        queue_config: TwoQPolicySection,
    ) -> None:
        super().__init__(queue_config)
        self.config = config

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        inactive = queue_order(state, "inactive", context.launched_app)
        selected, reclaimed, scanned = reclaim_whole_apps(state, target_pages, inactive)
        victims = [Victim(*item, whole_app_batch=True) for item in selected]
        if reclaimed >= target_pages:
            return ReclaimDecision(target_pages, scanned, tuple(victims))

        active = queue_order(state, "active", context.launched_app)
        groups = [
            (app_id, memory_class)
            for memory_class in self.config.active_reclaim_order
            for app_id in active
        ]
        groups.extend(
            (context.launched_app, memory_class)
            for memory_class in self.config.active_reclaim_order
        )
        tail = partial_reclaim(state, target_pages - reclaimed, groups, context)
        return ReclaimDecision(
            target_pages,
            scanned + tail.scanned_pages,
            tuple(victims) + tail.victims,
        )
