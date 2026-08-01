"""Shared app-level active/inactive queue transitions."""

from collections import defaultdict, deque

from simulator.config.models import TwoQPolicySection
from simulator.model import SimulationState
from simulator.policies.base import PolicyBase
from simulator.workload import LaunchAccessEvent


class AppQueuePolicyBase(PolicyBase):
    """Maintain deterministic 2Q-style application membership."""

    def __init__(self, queue_config: TwoQPolicySection) -> None:
        self.queue_config = queue_config
        self._recent_launches: defaultdict[str, deque[int]] = defaultdict(deque)

    def on_launch(self, state: SimulationState, event: LaunchAccessEvent) -> None:
        for app in state.apps.values():
            if (
                app.queue_state == "active"
                and app.last_launch_step >= 0
                and event.step - app.last_launch_step
                >= self.queue_config.demotion_after_events
            ):
                app.queue_state = "inactive"

        history = self._recent_launches[event.app_id]
        window_start = event.step - self.queue_config.promotion_window_events
        while history and history[0] < window_start:
            history.popleft()
        if len(history) >= self.queue_config.promotion_required_reuses:
            state.apps[event.app_id].queue_state = "active"
        history.append(event.step)


def queue_order(
    state: SimulationState, queue_state: str, launched_app: str
) -> list[str]:
    """Return oldest queue members first with stable app-id tie breaking."""
    apps = [
        app
        for app in state.apps.values()
        if app.queue_state == queue_state
        and app.profile.app_id != launched_app
        and app.resident_pages > 0
    ]
    apps.sort(key=lambda app: (app.last_launch_step, app.profile.app_id))
    return [app.profile.app_id for app in apps]


def reclaim_whole_apps(
    state: SimulationState,
    target_pages: int,
    app_ids: list[str],
) -> tuple[list[tuple[str, str, int]], int, int]:
    """Select complete resident footprints until the target is met or apps end."""
    selected: list[tuple[str, str, int]] = []
    reclaimed = 0
    scanned = 0
    for app_id in app_ids:
        app = state.apps[app_id]
        for memory_class in ("anon_cold", "file_cold", "anon_hot", "file_hot"):
            pages = getattr(app, f"resident_{memory_class}")
            scanned += pages
            if pages:
                selected.append((app_id, memory_class, pages))
                reclaimed += pages
        if reclaimed >= target_pages:
            break
    return selected, reclaimed, scanned
