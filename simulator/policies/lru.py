"""Global segment-level CLOCK (second-chance) reclaim policy."""

from dataclasses import dataclass

from simulator.config.models import LruPolicySection
from simulator.model import SimulationState
from simulator.policies.base import (
    GROUPS,
    PolicyBase,
    ReclaimContext,
    ReclaimDecision,
    Victim,
)
from simulator.workload import LaunchAccessEvent


@dataclass
class ClockSegment:
    app_id: str
    memory_class: str
    index: int
    pages: int
    resident_pages: int = 0
    referenced: bool = False

    @property
    def segment_id(self) -> str:
        return f"{self.app_id}:{self.memory_class}:{self.index}"


class GlobalLruPolicy(PolicyBase):
    """Approximate global page reclaim with a segment CLOCK hand."""

    name = "lru"

    def __init__(self, config: LruPolicySection) -> None:
        self.config = config
        self._segments: list[ClockSegment] = []
        self._by_group: dict[tuple[str, str], list[ClockSegment]] = {}
        self._hand = 0

    @property
    def clock_hand(self) -> int:
        return self._hand

    def on_launch(self, state: SimulationState, event: LaunchAccessEvent) -> None:
        self._sync(state)
        if event.step % self.config.reference_aging_interval_events != 0:
            return
        for memory_class in GROUPS:
            indices = getattr(event, f"{memory_class}_segments")
            segments = self._by_group.get((event.app_id, memory_class), [])
            for index in indices:
                if index < len(segments):
                    segments[index].referenced = True

    def reclaim(
        self, state: SimulationState, target_pages: int, context: ReclaimContext
    ) -> ReclaimDecision:
        self._sync(state)
        external_eligible = sum(
            segment.resident_pages
            for segment in self._segments
            if segment.app_id != context.launched_app
        )
        fallback_by_group = {
            memory_class: max(
                0,
                getattr(state.apps[context.launched_app], f"resident_{memory_class}")
                - context.protected_pages.get(memory_class, 0),
            )
            for memory_class in GROUPS
        }
        eligible = external_eligible + sum(fallback_by_group.values())
        if eligible < target_pages:
            raise MemoryError(f"unable to reclaim target of {target_pages} pages")

        victims: list[Victim] = []
        reclaimed = 0
        scanned = 0
        external_target = min(target_pages, external_eligible)
        while reclaimed < target_pages:
            segment = self._segments[self._hand]
            self._hand = (self._hand + 1) % len(self._segments)
            using_launched_fallback = reclaimed >= external_target
            reclaimable = segment.resident_pages
            if segment.app_id == context.launched_app:
                reclaimable = min(
                    reclaimable,
                    fallback_by_group[segment.memory_class],
                )
            if reclaimable == 0 or (
                segment.app_id == context.launched_app and not using_launched_fallback
            ):
                continue
            scanned += segment.resident_pages
            if segment.referenced:
                segment.referenced = False
                continue
            pages = min(reclaimable, target_pages - reclaimed)
            segment.resident_pages -= pages
            if segment.app_id == context.launched_app:
                fallback_by_group[segment.memory_class] -= pages
            reclaimed += pages
            victims.append(
                Victim(
                    segment.app_id,
                    segment.memory_class,
                    pages,
                    segment_id=segment.segment_id,
                )
            )
        return ReclaimDecision(target_pages, scanned, tuple(victims))

    def _sync(self, state: SimulationState) -> None:
        for app in sorted(state.apps.values(), key=lambda item: item.profile.app_id):
            for memory_class in GROUPS:
                resident = getattr(app, f"resident_{memory_class}")
                evicted = getattr(app, f"evicted_{memory_class}")
                self._sync_group(
                    app.profile.app_id,
                    memory_class,
                    resident,
                    resident + evicted,
                )

    def _sync_group(
        self,
        app_id: str,
        memory_class: str,
        desired_resident: int,
        total_pages: int,
    ) -> None:
        key = (app_id, memory_class)
        segments = self._by_group.setdefault(key, [])
        represented = sum(segment.pages for segment in segments)
        while represented < total_pages:
            pages = min(self.config.group_granularity_pages, total_pages - represented)
            segment = ClockSegment(app_id, memory_class, len(segments), pages)
            segments.append(segment)
            self._segments.append(segment)
            represented += pages

        current_resident = sum(segment.resident_pages for segment in segments)
        if current_resident < desired_resident:
            remaining = desired_resident - current_resident
            candidates = sorted(
                segments,
                key=lambda segment: (not segment.referenced, segment.index),
            )
            for segment in candidates:
                available = segment.pages - segment.resident_pages
                pages = min(available, remaining)
                segment.resident_pages += pages
                remaining -= pages
                if remaining == 0:
                    break
        elif current_resident > desired_resident:
            remaining = current_resident - desired_resident
            for segment in reversed(segments):
                pages = min(segment.resident_pages, remaining)
                segment.resident_pages -= pages
                remaining -= pages
                if remaining == 0:
                    break
