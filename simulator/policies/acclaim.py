"""Acclaim approximation: foreground-aware CLOCK plus event-window LWP."""

import math
from collections import deque

from simulator.config.models import AcclaimPolicySection, LruPolicySection
from simulator.policies.base import TargetAdjustment
from simulator.policies.lru import GlobalLruPolicy


class AcclaimPolicy(GlobalLruPolicy):
    """Use background-first CLOCK and historical demand to size reclaim."""

    name = "acclaim"

    def __init__(
        self, lru_config: LruPolicySection, acclaim_config: AcclaimPolicySection
    ) -> None:
        super().__init__(lru_config)
        self.acclaim_config = acclaim_config
        self._demand_history: deque[int] = deque(
            maxlen=2 * acclaim_config.history_window_events
        )

    @property
    def demand_history(self) -> tuple[int, ...]:
        return tuple(self._demand_history)

    def observe_allocation(self, demand_pages: int) -> None:
        if demand_pages < 0:
            raise ValueError("allocation demand must not be negative")
        self._demand_history.append(demand_pages)

    def adjust_target(
        self,
        default_target_pages: int,
        minimum_target_pages: int,
        maximum_target_pages: int,
    ) -> TargetAdjustment:
        if default_target_pages == 0:
            return TargetAdjustment(0, 0, history_events=len(self._demand_history))
        window = self.acclaim_config.history_window_events
        history_events = len(self._demand_history)
        if history_events < 2 * window:
            return TargetAdjustment(
                default_target_pages,
                default_target_pages,
                history_events=history_events,
                warmup=True,
            )

        history = tuple(self._demand_history)
        previous = history[:window]
        current = history[window:]
        previous_sum = sum(previous)
        current_sum = sum(current)
        predicted = current_sum / window
        if previous_sum == 0:
            trend = None if current_sum > 0 else 0.0
            intensive = current_sum > 0
        else:
            trend = current_sum / previous_sum
            intensive = trend >= self.acclaim_config.trend_threshold
        amplification = (
            self.acclaim_config.intensive_amplification
            if intensive
            else self.acclaim_config.sparse_amplification
        )
        predicted_target = math.ceil(predicted * amplification)
        capped_maximum = min(
            maximum_target_pages, self.acclaim_config.max_reclaim_pages
        )
        adjusted = max(
            minimum_target_pages,
            min(predicted_target, capped_maximum),
        )
        return TargetAdjustment(
            default_target_pages,
            adjusted,
            history_events=history_events,
            predicted_demand_pages=predicted,
            demand_trend=trend,
            amplification=amplification,
        )
