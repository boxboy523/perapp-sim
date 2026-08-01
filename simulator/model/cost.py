"""Configurable normalized or real-time page operation costs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from simulator.config.models import CostSection

if TYPE_CHECKING:
    from simulator.policies.base import ReclaimDecision


@dataclass(frozen=True)
class CostModel:
    unit: str
    page_scan_cost: float
    app_selection_cost: float
    anon_reclaim_cost_per_page: float
    file_reclaim_cost_per_page: float
    anon_refault_cost_per_page: float
    file_refault_cost_per_page: float
    whole_app_batch_fixed_cost: float
    whole_app_batch_cost_per_page: float

    @classmethod
    def from_config(cls, config: CostSection) -> CostModel:
        return cls(**config.model_dump())

    def reclaim_latency(self, decision: ReclaimDecision) -> float:
        if decision.target_pages == 0:
            return 0.0
        selection_cost = (
            self.app_selection_cost
            if decision.selection_cost is None
            else decision.selection_cost
        )
        latency = selection_cost + decision.scanned_pages * self.page_scan_cost
        batch_apps: set[str] = set()
        for victim in decision.victims:
            if victim.whole_app_batch:
                batch_apps.add(victim.app_id)
                latency += victim.pages * self.whole_app_batch_cost_per_page
            elif victim.memory_class.startswith("anon_"):
                latency += victim.pages * self.anon_reclaim_cost_per_page
            else:
                latency += victim.pages * self.file_reclaim_cost_per_page
        latency += len(batch_apps) * self.whole_app_batch_fixed_cost
        return latency

    def refault_latency(self, file_pages: int, anon_pages: int) -> float:
        return (
            file_pages * self.file_refault_cost_per_page
            + anon_pages * self.anon_refault_cost_per_page
        )
