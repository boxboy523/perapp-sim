"""Offline app-level oracle using future launch positions."""

from collections import defaultdict, deque
from dataclasses import replace
from math import inf

from simulator.model import SimulationState
from simulator.policies.base import (
    GROUPS,
    PolicyBase,
    ReclaimContext,
    ReclaimDecision,
    partial_reclaim,
)
from simulator.workload import LaunchAccessEvent


class OracleAppPolicy(PolicyBase):
    name = "oracle-app"

    def __init__(self, decision_cost: float = 0.0) -> None:
        self._future: dict[str, deque[int]] = {}
        self.decision_cost = decision_cost

    def prepare(self, events: tuple[LaunchAccessEvent, ...]) -> None:
        positions: defaultdict[str, deque[int]] = defaultdict(deque)
        for event in events:
            positions[event.app_id].append(event.step)
        self._future = dict(positions)

    def on_launch(self, state: SimulationState, event: LaunchAccessEvent) -> None:
        del state
        future = self._future.get(event.app_id)
        if future and future[0] == event.step:
            future.popleft()

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        def next_use(app_id: str) -> float:
            future = self._future.get(app_id)
            return float(future[0]) if future else inf

        app_ids = [
            app.profile.app_id
            for app in state.apps.values()
            if app.profile.app_id != context.launched_app and app.resident_pages > 0
        ]
        app_ids.sort(key=lambda app_id: (-next_use(app_id), app_id))
        if state.apps[context.launched_app].resident_pages > 0:
            app_ids.append(context.launched_app)
        groups = [
            (app_id, memory_class) for app_id in app_ids for memory_class in GROUPS
        ]
        return replace(
            partial_reclaim(state, target_pages, groups, context),
            selection_cost=self.decision_cost,
        )


class OraclePagePolicy(PolicyBase):
    """Offline oracle over the aggregate page groups used by this model."""

    name = "oracle-page"

    def __init__(self, decision_cost: float = 0.0) -> None:
        self._future: dict[tuple[str, str], deque[int]] = {}
        self.decision_cost = decision_cost

    def prepare(self, events: tuple[LaunchAccessEvent, ...]) -> None:
        positions: defaultdict[tuple[str, str], deque[int]] = defaultdict(deque)
        for event in events:
            for memory_class, accessed in (
                ("file_hot", event.file_hot_accessed),
                ("file_cold", event.file_cold_accessed),
                ("anon_hot", event.anon_hot_accessed),
                ("anon_cold", event.anon_cold_accessed),
            ):
                if accessed:
                    positions[(event.app_id, memory_class)].append(event.step)
        self._future = dict(positions)

    def on_launch(self, state: SimulationState, event: LaunchAccessEvent) -> None:
        del state
        for memory_class in GROUPS:
            future = self._future.get((event.app_id, memory_class))
            if future and future[0] == event.step:
                future.popleft()

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        def next_use(group: tuple[str, str]) -> float:
            future = self._future.get(group)
            return float(future[0]) if future else inf

        groups = [
            (app.profile.app_id, memory_class)
            for app in state.apps.values()
            if app.profile.app_id != context.launched_app
            for memory_class in GROUPS
            if getattr(app, f"resident_{memory_class}") > 0
        ]
        groups.sort(key=lambda group: (-next_use(group), group[0], group[1]))
        groups.extend(
            (context.launched_app, memory_class)
            for memory_class in GROUPS
            if getattr(state.apps[context.launched_app], f"resident_{memory_class}") > 0
        )
        return replace(
            partial_reclaim(state, target_pages, groups, context),
            selection_cost=self.decision_cost,
        )
