"""Deterministic synthetic profiles and pre-generated launch access events."""

from collections import Counter
from dataclasses import dataclass, replace

import numpy as np

from simulator.config.models import ExperimentConfig
from simulator.model import AppProfile
from simulator.workload.lsapp import LaunchRecord


@dataclass(frozen=True)
class LaunchAccessEvent:
    step: int
    timestamp: float
    app_id: str
    file_hot_accessed: int
    file_cold_accessed: int
    anon_hot_accessed: int
    anon_cold_accessed: int
    new_anon_pages: int
    session_duration_seconds: float
    file_hot_segments: tuple[int, ...] = ()
    file_cold_segments: tuple[int, ...] = ()
    anon_hot_segments: tuple[int, ...] = ()
    anon_cold_segments: tuple[int, ...] = ()


def generate_app_profiles(config: ExperimentConfig) -> dict[str, AppProfile]:
    """Generate app profiles without correlating app frequency and footprint."""
    app_ids = tuple(
        f"app-{index:03d}" for index in range(config.workload.synthetic_app_count)
    )
    return generate_app_profiles_for_ids(config, app_ids)


def generate_app_profiles_for_ids(
    config: ExperimentConfig,
    app_ids: tuple[str, ...],
    launch_frequencies: dict[str, int] | None = None,
) -> dict[str, AppProfile]:
    """Generate independent synthetic memory profiles for supplied app IDs."""
    rng = np.random.default_rng(config.experiment.seed)
    settings = config.app_profile
    profiles: dict[str, AppProfile] = {}
    synthetic_profiles: dict[str, AppProfile] = {}
    for app_id in sorted(app_ids):
        pattern_name = settings.app_patterns.get(app_id)
        if pattern_name is not None:
            pattern = settings.patterns[pattern_name]
            profiles[app_id] = AppProfile(
                app_id=app_id,
                file_pages=pattern.file_pages,
                initial_anon_pages=pattern.initial_anon_pages,
                max_anon_pages=pattern.max_anon_pages,
                anon_growth_pages_per_second=pattern.anon_growth_pages_per_second,
                file_hot_ratio=pattern.file_hot_ratio,
                anon_hot_ratio=pattern.anon_hot_ratio,
            )
            continue
        if settings.unmatched_app_strategy == "error":
            raise ValueError(f"no app memory pattern assigned for {app_id!r}")
        initial_anon = int(
            rng.integers(
                settings.min_initial_anon_pages,
                settings.max_initial_anon_pages + 1,
            )
        )
        minimum_max_anon = max(settings.min_max_anon_pages, initial_anon)
        synthetic_profiles[app_id] = AppProfile(
            app_id=app_id,
            file_pages=int(
                rng.integers(settings.min_file_pages, settings.max_file_pages + 1)
            ),
            initial_anon_pages=initial_anon,
            max_anon_pages=int(
                rng.integers(minimum_max_anon, settings.max_max_anon_pages + 1)
            ),
            anon_growth_pages_per_second=float(
                rng.uniform(
                    settings.min_anon_growth_pages_per_second,
                    settings.max_anon_growth_pages_per_second,
                )
            ),
            file_hot_ratio=float(
                rng.uniform(settings.min_file_hot_ratio, settings.max_file_hot_ratio)
            ),
            anon_hot_ratio=float(
                rng.uniform(settings.min_anon_hot_ratio, settings.max_anon_hot_ratio)
            ),
        )
    if launch_frequencies is not None and synthetic_profiles:
        synthetic_profiles = _apply_frequency_correlations(
            synthetic_profiles,
            launch_frequencies,
            settings.frequency_size_correlation,
            settings.frequency_hotness_correlation,
            rng,
        )
    profiles.update(synthetic_profiles)
    if settings.controlled_profile_enabled:
        profiles = _apply_controlled_profile(
            profiles, config.experiment.seed + 3, config
        )
    return profiles


def _apply_controlled_profile(
    profiles: dict[str, AppProfile], seed: int, config: ExperimentConfig
) -> dict[str, AppProfile]:
    """Control mean footprint, size dispersion, and hotness independently."""
    if not profiles:
        return {}
    settings = config.app_profile
    app_ids = tuple(sorted(profiles))
    rng = np.random.default_rng(seed)
    samples = rng.lognormal(
        mean=-(settings.size_dispersion_sigma**2) / 2,
        sigma=settings.size_dispersion_sigma,
        size=len(app_ids),
    )
    normalized = samples / samples.mean()
    raw_totals = normalized * settings.target_mean_total_pages
    totals = np.floor(raw_totals).astype(np.int64)
    remainder = settings.target_mean_total_pages * len(app_ids) - int(totals.sum())
    fractions = raw_totals - totals
    order = np.argsort(-fractions, kind="stable")
    for index in order[:remainder]:
        totals[int(index)] += 1

    result: dict[str, AppProfile] = {}
    for index, app_id in enumerate(app_ids):
        profile = profiles[app_id]
        original_total = profile.file_pages + profile.max_anon_pages
        file_share = profile.file_pages / original_total if original_total else 0.5
        total = int(totals[index])
        file_pages = int(round(total * file_share))
        max_anon = total - file_pages
        initial_share = (
            profile.initial_anon_pages / profile.max_anon_pages
            if profile.max_anon_pages
            else 0.0
        )
        initial_anon = min(max_anon, int(round(max_anon * initial_share)))
        scale = total / original_total if original_total else 1.0
        result[app_id] = replace(
            profile,
            file_pages=file_pages,
            initial_anon_pages=initial_anon,
            max_anon_pages=max_anon,
            anon_growth_pages_per_second=profile.anon_growth_pages_per_second * scale,
            file_hot_ratio=settings.override_hot_ratio,
            anon_hot_ratio=settings.override_hot_ratio,
        )
    return result


def _rank_for_correlation(
    app_ids: tuple[str, ...],
    frequencies: dict[str, int],
    correlation: float,
    rng: np.random.Generator,
) -> dict[str, int]:
    frequency = np.asarray(
        [frequencies.get(app_id, 0) for app_id in app_ids], dtype=float
    )
    if float(frequency.std()) > 0:
        frequency = (frequency - frequency.mean()) / frequency.std()
    else:
        frequency = np.zeros_like(frequency)
    noise = rng.normal(size=len(app_ids))
    score = correlation * frequency + np.sqrt(max(0.0, 1 - correlation**2)) * noise
    order = np.argsort(score, kind="stable")
    return {app_ids[int(index)]: rank for rank, index in enumerate(order)}


def _apply_frequency_correlations(
    profiles: dict[str, AppProfile],
    frequencies: dict[str, int],
    size_correlation: float,
    hotness_correlation: float,
    rng: np.random.Generator,
) -> dict[str, AppProfile]:
    app_ids = tuple(sorted(profiles))
    result = dict(profiles)
    if size_correlation != 0:
        ranks = _rank_for_correlation(app_ids, frequencies, size_correlation, rng)
        size_payloads = sorted(
            (
                profile.file_pages,
                profile.initial_anon_pages,
                profile.max_anon_pages,
                profile.anon_growth_pages_per_second,
            )
            for profile in profiles.values()
        )
        for app_id in app_ids:
            file_pages, initial_anon, max_anon, growth = size_payloads[ranks[app_id]]
            result[app_id] = replace(
                result[app_id],
                file_pages=file_pages,
                initial_anon_pages=initial_anon,
                max_anon_pages=max_anon,
                anon_growth_pages_per_second=growth,
            )
    if hotness_correlation != 0:
        ranks = _rank_for_correlation(app_ids, frequencies, hotness_correlation, rng)
        hotness_payloads = sorted(
            (profile.file_hot_ratio, profile.anon_hot_ratio)
            for profile in profiles.values()
        )
        for app_id in app_ids:
            file_hot, anon_hot = hotness_payloads[ranks[app_id]]
            result[app_id] = replace(
                result[app_id], file_hot_ratio=file_hot, anon_hot_ratio=anon_hot
            )
    return result


def generate_synthetic_launch_records(
    config: ExperimentConfig,
) -> tuple[LaunchRecord, ...]:
    """Generate only the app launch sequence, independently of profiles."""
    app_ids = tuple(
        f"app-{index:03d}" for index in range(config.workload.synthetic_app_count)
    )
    rng = np.random.default_rng(config.experiment.seed + 1)
    return tuple(
        LaunchRecord(
            timestamp=step * config.workload.synthetic_interarrival_seconds,
            app_id=app_ids[int(rng.integers(0, len(app_ids)))],
        )
        for step in range(config.workload.max_events)
    )


def generate_synthetic_access_trace(
    config: ExperimentConfig, profiles: dict[str, AppProfile]
) -> tuple[LaunchAccessEvent, ...]:
    """Generate the policy-independent access trace once for all later runs."""
    records = generate_synthetic_launch_records(config)
    return generate_access_trace(config, profiles, records)


def profile_frequencies(records: tuple[LaunchRecord, ...]) -> dict[str, int]:
    """Count launches for profile correlation without exposing future to policies."""
    return dict(Counter(record.app_id for record in records))


def generate_access_trace(
    config: ExperimentConfig,
    profiles: dict[str, AppProfile],
    records: tuple[LaunchRecord, ...],
) -> tuple[LaunchAccessEvent, ...]:
    """Attach deterministic memory accesses to an existing launch sequence."""
    rng = np.random.default_rng(config.experiment.seed + 2)
    anon_hot_totals = dict.fromkeys(profiles, 0)
    anon_cold_totals = dict.fromkeys(profiles, 0)
    events: list[LaunchAccessEvent] = []
    workload = config.workload
    for step, record in enumerate(records[: workload.max_events]):
        app_id = record.app_id
        profile = profiles[app_id]
        duration = float(
            np.clip(
                rng.lognormal(
                    mean=(
                        np.log(workload.session_duration_mean_seconds)
                        - workload.session_duration_sigma**2 / 2
                    ),
                    sigma=workload.session_duration_sigma,
                ),
                workload.session_duration_min_seconds,
                workload.session_duration_max_seconds,
            )
        )
        anon_hot = anon_hot_totals[app_id]
        anon_cold = anon_cold_totals[app_id]
        existing_anon = anon_hot + anon_cold
        initial = profile.initial_anon_pages if existing_anon == 0 else 0
        growth = (
            int(profile.anon_growth_pages_per_second * duration)
            if config.memory_behavior.anon_growth_enabled
            else 0
        )
        new_anon = min(initial + growth, profile.max_anon_pages - existing_anon)
        file_hot = int(profile.file_pages * profile.file_hot_ratio)
        file_hot_accessed = int(rng.binomial(file_hot, config.access.hot_access_rate))
        file_cold_pages = profile.file_pages - file_hot
        file_cold_accessed = int(
            rng.binomial(file_cold_pages, config.access.cold_access_rate)
        )
        anon_hot_accessed = int(rng.binomial(anon_hot, config.access.hot_access_rate))
        anon_cold_accessed = int(
            rng.binomial(anon_cold, config.access.cold_access_rate)
        )
        granularity = config.policy.lru.group_granularity_pages
        events.append(
            LaunchAccessEvent(
                step=step,
                timestamp=record.timestamp,
                app_id=app_id,
                file_hot_accessed=file_hot_accessed,
                file_cold_accessed=file_cold_accessed,
                anon_hot_accessed=anon_hot_accessed,
                anon_cold_accessed=anon_cold_accessed,
                new_anon_pages=new_anon,
                session_duration_seconds=duration,
                file_hot_segments=_touched_segments(
                    file_hot_accessed, file_hot, granularity, rng
                ),
                file_cold_segments=_touched_segments(
                    file_cold_accessed, file_cold_pages, granularity, rng
                ),
                anon_hot_segments=_touched_segments(
                    anon_hot_accessed, anon_hot, granularity, rng
                ),
                anon_cold_segments=_touched_segments(
                    anon_cold_accessed, anon_cold, granularity, rng
                ),
            )
        )
        initial_pages = min(initial, new_anon)
        initial_hot = int(initial_pages * profile.anon_hot_ratio)
        growth_pages = new_anon - initial_pages
        growth_hot = (
            growth_pages
            if config.memory_behavior.new_anon_initial_class == "hot"
            else 0
        )
        anon_hot_totals[app_id] += initial_hot + growth_hot
        anon_cold_totals[app_id] += (
            initial_pages - initial_hot + growth_pages - growth_hot
        )
    return tuple(events)


def _touched_segments(
    accessed_pages: int,
    total_pages: int,
    granularity: int,
    rng: np.random.Generator,
) -> tuple[int, ...]:
    if accessed_pages == 0 or total_pages == 0:
        return ()
    segment_count = (total_pages + granularity - 1) // granularity
    touched_count = min(
        segment_count, (accessed_pages + granularity - 1) // granularity
    )
    return tuple(
        sorted(
            int(index)
            for index in rng.choice(segment_count, size=touched_count, replace=False)
        )
    )
