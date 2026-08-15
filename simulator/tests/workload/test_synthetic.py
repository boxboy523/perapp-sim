from statistics import pvariance

import pytest

from simulator.config import load_config
from simulator.workload import (
    generate_app_profiles,
    generate_app_profiles_for_ids,
    generate_synthetic_access_trace,
)


def test_same_seed_generates_identical_profiles_and_access_trace() -> None:
    config = load_config("configs/default.toml")

    first_profiles = generate_app_profiles(config)
    second_profiles = generate_app_profiles(config)
    first_trace = generate_synthetic_access_trace(config, first_profiles)
    second_trace = generate_synthetic_access_trace(config, second_profiles)

    assert first_profiles == second_profiles
    assert first_trace == second_trace


def test_playground_has_three_apps_with_one_hundred_pages_each() -> None:
    config = load_config("configs/playground.toml")
    profiles = generate_app_profiles(config)

    assert len(profiles) == 3
    assert {
        profile.file_pages + profile.initial_anon_pages for profile in profiles.values()
    } == {100}


def test_explicit_app_memory_pattern_overrides_synthetic_generation() -> None:
    config = load_config("configs/lsapp.toml")

    profiles = generate_app_profiles_for_ids(
        config, ("Google Chrome", "unassigned-app")
    )

    chrome = profiles["Google Chrome"]
    assert chrome.file_pages == 90_000
    assert chrome.initial_anon_pages == 24_000
    assert chrome.max_anon_pages == 120_000
    assert chrome.anon_growth_pages_per_second == 24.0
    assert "unassigned-app" in profiles


def test_missing_app_pattern_can_fail_instead_of_using_synthetic_fallback() -> None:
    config = load_config("configs/lsapp.toml")
    profile_config = config.app_profile.model_copy(
        update={"unmatched_app_strategy": "error"}
    )
    strict_config = config.model_copy(update={"app_profile": profile_config})

    with pytest.raises(ValueError, match="no app memory pattern assigned"):
        generate_app_profiles_for_ids(strict_config, ("unknown-app",))


def test_anon_growth_never_exceeds_profile_maximum() -> None:
    config = load_config("configs/default.toml")
    profiles = generate_app_profiles(config)
    trace = generate_synthetic_access_trace(config, profiles)
    allocated = dict.fromkeys(profiles, 0)

    for launch in trace:
        allocated[launch.app_id] += launch.new_anon_pages
        assert allocated[launch.app_id] <= profiles[launch.app_id].max_anon_pages


def test_positive_frequency_correlations_reorder_size_and_hotness() -> None:
    config = load_config("configs/default.toml")
    profile_config = config.app_profile.model_copy(
        update={
            "frequency_size_correlation": 1.0,
            "frequency_hotness_correlation": 1.0,
        }
    )
    config = config.model_copy(update={"app_profile": profile_config})
    frequencies = {"rare": 1, "medium": 5, "frequent": 10}

    profiles = generate_app_profiles_for_ids(config, tuple(frequencies), frequencies)

    assert profiles["rare"].file_pages <= profiles["medium"].file_pages
    assert profiles["medium"].file_pages <= profiles["frequent"].file_pages
    assert profiles["rare"].file_hot_ratio <= profiles["medium"].file_hot_ratio
    assert profiles["medium"].file_hot_ratio <= profiles["frequent"].file_hot_ratio


def test_controlled_profile_changes_dispersion_without_changing_mean() -> None:
    config = load_config("configs/default.toml")

    def profiles_for(sigma: float) -> dict[str, object]:
        settings = config.app_profile.model_copy(
            update={
                "controlled_profile_enabled": True,
                "target_mean_total_pages": 80_000,
                "size_dispersion_sigma": sigma,
                "override_hot_ratio": 0.4,
            }
        )
        return generate_app_profiles(
            config.model_copy(update={"app_profile": settings})
        )

    uniform = profiles_for(0.0)
    dispersed = profiles_for(1.0)
    uniform_totals = [
        profile.file_pages + profile.max_anon_pages for profile in uniform.values()
    ]
    dispersed_totals = [
        profile.file_pages + profile.max_anon_pages for profile in dispersed.values()
    ]

    assert sum(uniform_totals) / len(uniform_totals) == 80_000
    assert sum(dispersed_totals) / len(dispersed_totals) == 80_000
    assert pvariance(uniform_totals) == 0
    assert pvariance(dispersed_totals) > 0
    assert all(profile.file_hot_ratio == 0.4 for profile in dispersed.values())
    assert all(profile.anon_hot_ratio == 0.4 for profile in dispersed.values())
