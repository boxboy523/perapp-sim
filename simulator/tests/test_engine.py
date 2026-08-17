from simulator.config import load_config
from simulator.engine import SimulationEngine
from simulator.metrics import aggregate_metrics
from simulator.model import AppProfile
from simulator.policies import AcclaimPolicy, GlobalLruPolicy, OraclePagePolicy
from simulator.workload import LaunchAccessEvent


def event(
    step: int,
    app_id: str,
    *,
    file_hot: int = 0,
    file_cold: int = 0,
    anon_hot: int = 0,
    anon_cold: int = 0,
    new_anon: int = 0,
) -> LaunchAccessEvent:
    return LaunchAccessEvent(
        step=step,
        timestamp=float(step),
        app_id=app_id,
        file_hot_accessed=file_hot,
        file_cold_accessed=file_cold,
        anon_hot_accessed=anon_hot,
        anon_cold_accessed=anon_cold,
        new_anon_pages=new_anon,
        session_duration_seconds=1.0,
    )


def test_reclaim_restores_high_watermark_and_conserves_pages() -> None:
    config = load_config("configs/default.toml")
    system = config.system.model_copy(
        update={
            "capacity_pages": 100,
            "low_watermark_ratio": 0.2,
            "high_watermark_ratio": 0.4,
        }
    )
    config = config.model_copy(update={"system": system})
    profiles = {
        app_id: AppProfile(app_id, 30, 10, 30, 0.0, 0.5, 0.5)
        for app_id in ("app-a", "app-b")
    }
    engine = SimulationEngine(config, profiles)

    first = engine.step(event(0, "app-a", file_hot=15, file_cold=15, new_anon=10))
    second = engine.step(event(1, "app-b", file_hot=15, file_cold=15, new_anon=10))
    pressured = engine.step(event(2, "app-b", new_anon=10))

    assert first.required_file_refault == 30
    assert first.refault_latency == 90.0
    assert first.reclaim_latency == 0.0
    assert first.new_anon_pages == 10
    assert second.reclaim.target_pages == 0
    assert pressured.reclaim.target_pages == 30
    assert pressured.reclaim.reclaimed_pages == 30
    assert pressured.free_pages_after == config.system.high_watermark_pages
    assert engine.state.free_pages + engine.state.resident_pages == 100
    engine.state.assert_valid()


def test_refault_is_distinct_from_new_allocation() -> None:
    config = load_config("configs/default.toml")
    profile = AppProfile("app-a", 10, 5, 10, 0.0, 0.5, 0.4)
    engine = SimulationEngine(config, {"app-a": profile})

    result = engine.step(event(0, "app-a", file_hot=5, new_anon=5))

    assert result.required_file_refault == 5
    assert result.required_anon_refault == 0
    assert result.new_anon_pages == 5
    assert engine.state.apps["app-a"].existing_anon_pages == 5


def test_current_app_fallback_does_not_refault_pages_reclaimed_same_step() -> None:
    config = load_config("configs/default.toml")
    system = config.system.model_copy(
        update={
            "capacity_pages": 90,
            "low_watermark_ratio": 0.2,
            "high_watermark_ratio": 0.4,
        }
    )
    lru_config = config.policy.lru.model_copy(update={"group_granularity_pages": 10})
    config = config.model_copy(
        update={
            "system": system,
            "policy": config.policy.model_copy(update={"lru": lru_config}),
        }
    )
    profile = AppProfile("app-a", 100, 0, 0, 0.0, 1.0, 0.0)
    engine = SimulationEngine(config, {"app-a": profile}, GlobalLruPolicy(lru_config))
    app = engine.state.apps["app-a"]
    app.resident_file_hot = 80
    app.evicted_file_hot = 20
    engine.state.free_pages = 10

    result = engine.step(event(0, "app-a", file_hot=50))

    assert result.required_file_refault == 20
    assert result.reclaim.reclaimed_pages == 46
    assert result.free_pages_after == system.high_watermark_pages
    assert app.resident_file_hot == 54
    engine.state.assert_valid()


def test_acclaim_predictor_observes_demand_only_after_each_step() -> None:
    config = load_config("configs/default.toml")
    acclaim_config = config.policy.acclaim.model_copy(
        update={"history_window_events": 1, "max_reclaim_pages": 100}
    )
    system = config.system.model_copy(
        update={
            "capacity_pages": 100,
            "low_watermark_ratio": 0.2,
            "high_watermark_ratio": 0.4,
        }
    )
    config = config.model_copy(
        update={
            "system": system,
            "policy": config.policy.model_copy(update={"acclaim": acclaim_config}),
        }
    )
    profiles = {
        app_id: AppProfile(app_id, 30, 10, 30, 0.0, 0.5, 0.5)
        for app_id in ("app-a", "app-b")
    }
    policy = AcclaimPolicy(config.policy.lru, config.policy.acclaim)
    engine = SimulationEngine(config, profiles, policy)

    first = engine.step(event(0, "app-a", file_hot=10))
    second = engine.step(event(1, "app-b", file_hot=20))

    assert first.target_adjustment.history_events == 0
    assert second.target_adjustment.history_events == 1
    assert policy.demand_history == (10, 15)


def test_oracle_page_has_lower_refault_on_small_deterministic_trace() -> None:
    config = load_config("configs/default.toml")
    system = config.system.model_copy(
        update={
            "capacity_pages": 30,
            "low_watermark_ratio": 0.2,
            "high_watermark_ratio": 0.4,
        }
    )
    config = config.model_copy(update={"system": system})
    profiles = {
        app_id: AppProfile(app_id, 10, 0, 0, 0.0, 1.0, 0.0)
        for app_id in ("app-a", "app-b", "app-c")
    }
    events = (
        event(0, "app-a", file_hot=10),
        event(1, "app-b", file_hot=10),
        event(2, "app-c", file_hot=10),
        event(3, "app-a", file_hot=10),
    )
    lru = SimulationEngine(config, profiles, GlobalLruPolicy(config.policy.lru))
    oracle = SimulationEngine(
        config,
        profiles,
        OraclePagePolicy(config.policy.oracle.decision_cost),
    )

    lru_results = lru.run(events)
    oracle_results = oracle.run(events)

    assert sum(result.required_file_refault for result in oracle_results) < sum(
        result.required_file_refault for result in lru_results
    )


def test_windowed_refault_tracks_eviction_distance_and_censoring() -> None:
    config = load_config("configs/default.toml")
    system = config.system.model_copy(
        update={
            "capacity_pages": 20,
            "low_watermark_ratio": 0.2,
            "high_watermark_ratio": 0.4,
        }
    )
    metrics_config = config.metrics.model_copy(
        update={"refault_windows_events": (1, 2)}
    )
    config = config.model_copy(update={"system": system, "metrics": metrics_config})
    profiles = {
        app_id: AppProfile(app_id, 10, 0, 0, 0.0, 1.0, 0.0)
        for app_id in ("app-a", "app-b")
    }
    engine = SimulationEngine(config, profiles, GlobalLruPolicy(config.policy.lru))

    results = engine.run(
        (
            event(0, "app-a", file_hot=10),
            event(1, "app-b", file_hot=10),
            event(2, "app-a", file_hot=10),
            event(3, "app-a"),
        )
    )
    matches = results[2].refault_matches
    metrics = aggregate_metrics({"lru": results})["lru"]

    assert len(matches) == 1
    assert matches[0].eviction_step == 1
    assert matches[0].distance_events == 1
    assert matches[0].pages == 8
    assert metrics.windowed_refault_pages == {1: 8, 2: 8}
    assert metrics.windowed_refault_eligible_pages == {1: 16, 2: 8}
    assert metrics.windowed_refault_rates == {1: 0.5, 2: 1.0}
