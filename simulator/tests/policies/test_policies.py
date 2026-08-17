import pytest

from simulator.config import load_config
from simulator.model import AppMemoryState, AppProfile, SimulationState
from simulator.policies import (
    AcclaimPolicy,
    GlobalLruPolicy,
    HierarchicalPolicy,
    OracleAppPolicy,
    OraclePagePolicy,
    PerAppOldFirstPolicy,
    PerAppPolicy,
    ReclaimContext,
    TwoQOldFirstPolicy,
    TwoQPolicy,
)
from simulator.policies.base import TargetAdjustment, bound_target_adjustment
from simulator.workload import LaunchAccessEvent


def state_with_resident_apps() -> SimulationState:
    apps = {}
    for app_id in ("app-a", "app-b", "app-c"):
        profile = AppProfile(app_id, 10, 0, 0, 0.0, 0.5, 0.0)
        app = AppMemoryState.from_profile(profile)
        app.evicted_file_hot = 0
        app.evicted_file_cold = 0
        app.resident_file_hot = 5
        app.resident_file_cold = 5
        apps[app_id] = app
    return SimulationState(100, apps)


def launch(step: int, app_id: str) -> LaunchAccessEvent:
    return LaunchAccessEvent(step, float(step), app_id, 0, 0, 0, 0, 0, 1.0)


def test_global_clock_gives_referenced_segments_a_second_chance() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")
    clock_config = config.policy.lru.model_copy(update={"group_granularity_pages": 5})
    policy = GlobalLruPolicy(clock_config)
    policy.on_launch(
        state,
        LaunchAccessEvent(
            0,
            0.0,
            "app-a",
            5,
            5,
            0,
            0,
            0,
            1.0,
            file_hot_segments=(0,),
            file_cold_segments=(0,),
        ),
    )

    decision = policy.reclaim(state, 4, ReclaimContext(step=5, launched_app="app-c"))

    assert decision.victims[0].app_id == "app-b"
    assert decision.victims[0].memory_class == "file_cold"
    assert decision.victims[0].segment_id == "app-b:file_cold:0"


def test_global_clock_uses_unaccessed_launched_pages_only_as_fallback() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")
    clock_config = config.policy.lru.model_copy(update={"group_granularity_pages": 1})
    policy = GlobalLruPolicy(clock_config)

    decision = policy.reclaim(
        state,
        22,
        ReclaimContext(
            step=5,
            launched_app="app-c",
            protected_pages={"file_hot": 5, "file_cold": 3},
        ),
    )

    assert all(victim.app_id != "app-c" for victim in decision.victims[:-2])
    assert (
        sum(victim.pages for victim in decision.victims if victim.app_id != "app-c")
        == 20
    )
    assert (
        sum(victim.pages for victim in decision.victims if victim.app_id == "app-c")
        == 2
    )


def test_global_clock_can_reclaim_unprotected_tail_inside_segment() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")
    clock_config = config.policy.lru.model_copy(update={"group_granularity_pages": 5})
    policy = GlobalLruPolicy(clock_config)

    decision = policy.reclaim(
        state,
        22,
        ReclaimContext(
            step=5,
            launched_app="app-c",
            protected_pages={"file_hot": 5, "file_cold": 3},
        ),
    )

    assert sum(victim.pages for victim in decision.victims) == 22
    assert decision.victims[-1].app_id == "app-c"
    assert decision.victims[-1].memory_class == "file_cold"
    assert decision.victims[-1].pages == 2


def test_acclaim_fae_matches_background_first_clock_order() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")
    clock_config = config.policy.lru.model_copy(update={"group_granularity_pages": 1})
    lru = GlobalLruPolicy(clock_config)
    acclaim = AcclaimPolicy(clock_config, config.policy.acclaim)
    context = ReclaimContext(step=5, launched_app="app-c")

    lru_decision = lru.reclaim(state, 8, context)
    acclaim_decision = acclaim.reclaim(state, 8, context)

    assert acclaim_decision == lru_decision
    assert all(victim.app_id != "app-c" for victim in acclaim_decision.victims)


def test_acclaim_lwp_uses_only_two_completed_history_windows() -> None:
    config = load_config("configs/default.toml")
    acclaim_config = config.policy.acclaim.model_copy(
        update={"history_window_events": 2, "max_reclaim_pages": 100}
    )
    policy = AcclaimPolicy(config.policy.lru, acclaim_config)
    for demand in (10, 10, 30, 50):
        policy.observe_allocation(demand)

    adjustment = policy.adjust_target(60, 5, 100)

    assert adjustment.predicted_demand_pages == 40
    assert adjustment.demand_trend == 4
    assert adjustment.amplification == 4
    assert adjustment.adjusted_target_pages == 100


def test_acclaim_lwp_warms_up_and_handles_zero_previous_demand() -> None:
    config = load_config("configs/default.toml")
    acclaim_config = config.policy.acclaim.model_copy(
        update={"history_window_events": 2, "max_reclaim_pages": 100}
    )
    policy = AcclaimPolicy(config.policy.lru, acclaim_config)
    policy.observe_allocation(0)
    assert policy.adjust_target(60, 0, 100).warmup
    for demand in (0, 5, 5):
        policy.observe_allocation(demand)

    adjustment = policy.adjust_target(60, 0, 100)

    assert adjustment.demand_trend is None
    assert adjustment.amplification == 4
    assert adjustment.adjusted_target_pages == 20


def test_common_target_bound_respects_protected_pages_and_capacity() -> None:
    adjustment = TargetAdjustment(107_586, 107_586)

    bounded = bound_target_adjustment(adjustment, 82_000, 100_000)

    assert bounded.default_target_pages == 107_586
    assert bounded.adjusted_target_pages == 100_000


def test_common_target_bound_rejects_working_set_larger_than_capacity() -> None:
    adjustment = TargetAdjustment(120_000, 120_000)

    with pytest.raises(MemoryError, match="working set exceeds capacity"):
        bound_target_adjustment(adjustment, 110_000, 100_000)


def test_perapp_uses_only_current_frequency_and_recency() -> None:
    state = state_with_resident_apps()
    state.apps["app-a"].launches = 10
    state.apps["app-a"].last_launch_step = 9
    state.apps["app-b"].launches = 1
    state.apps["app-b"].last_launch_step = 1
    config = load_config("configs/default.toml")

    decision = PerAppPolicy(config.policy.perapp).reclaim(
        state, 3, ReclaimContext(step=10, launched_app="app-c")
    )

    assert decision.victims[0].app_id == "app-b"
    assert decision.victims[0].memory_class == "file_cold"


def test_perapp_keeps_launched_app_as_protected_fallback() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")

    decision = PerAppPolicy(config.policy.perapp).reclaim(
        state,
        22,
        ReclaimContext(
            step=10,
            launched_app="app-c",
            protected_pages={"file_hot": 5, "file_cold": 3},
        ),
    )

    assert all(victim.app_id != "app-c" for victim in decision.victims[:-1])
    assert decision.victims[-1].app_id == "app-c"
    assert decision.victims[-1].memory_class == "file_cold"
    assert decision.victims[-1].pages == 2


def test_perapp_reclaims_other_apps_cold_before_low_priority_hot() -> None:
    state = state_with_resident_apps()
    state.apps["app-a"].resident_file_cold = 0
    state.apps["app-a"].evicted_file_cold = 5
    state.apps["app-a"].launches = 0
    state.apps["app-b"].launches = 10
    config = load_config("configs/default.toml")

    decision = PerAppPolicy(config.policy.perapp).reclaim(
        state, 3, ReclaimContext(step=10, launched_app="app-c")
    )

    assert decision.victims[0].app_id == "app-b"
    assert decision.victims[0].memory_class == "file_cold"


def test_perapp_old_first_changes_only_reclaim_nesting() -> None:
    state = state_with_resident_apps()
    state.apps["app-a"].launches = 10
    state.apps["app-a"].last_launch_step = 1
    state.apps["app-b"].resident_file_cold = 0
    state.apps["app-b"].evicted_file_cold = 5
    state.apps["app-b"].launches = 0
    state.apps["app-b"].last_launch_step = 9
    config = load_config("configs/default.toml")

    cold_first = PerAppPolicy(config.policy.perapp).reclaim(
        state, 3, ReclaimContext(step=10, launched_app="app-c")
    )
    app_first = PerAppOldFirstPolicy(config.policy.perapp).reclaim(
        state, 3, ReclaimContext(step=10, launched_app="app-c")
    )

    assert cold_first.victims[0].app_id == "app-a"
    assert cold_first.victims[0].memory_class == "file_cold"
    assert app_first.victims[0].app_id == "app-b"
    assert app_first.victims[0].memory_class == "file_hot"


def test_oracle_app_selects_app_used_farthest_in_future() -> None:
    state = state_with_resident_apps()
    events = (
        launch(0, "app-c"),
        launch(1, "app-a"),
        launch(2, "app-c"),
        launch(3, "app-b"),
    )
    policy = OracleAppPolicy()
    policy.prepare(events)
    policy.on_launch(state, events[0])

    decision = policy.reclaim(state, 5, ReclaimContext(step=0, launched_app="app-c"))

    assert decision.victims[0].app_id == "app-b"


def test_oracle_prefers_never_used_again_over_any_future_use() -> None:
    state = state_with_resident_apps()
    events = (launch(0, "app-c"), launch(1, "app-a"))
    policy = OracleAppPolicy()
    policy.prepare(events)
    policy.on_launch(state, events[0])

    decision = policy.reclaim(state, 5, ReclaimContext(step=0, launched_app="app-c"))

    assert decision.victims[0].app_id == "app-b"


def test_oracle_page_selects_group_used_farthest_in_future() -> None:
    state = state_with_resident_apps()
    events = (
        LaunchAccessEvent(0, 0.0, "app-c", 1, 0, 0, 0, 0, 1.0),
        LaunchAccessEvent(1, 1.0, "app-a", 5, 0, 0, 0, 0, 1.0),
        LaunchAccessEvent(2, 2.0, "app-b", 0, 5, 0, 0, 0, 1.0),
    )
    policy = OraclePagePolicy()
    policy.prepare(events)
    policy.on_launch(state, events[0])

    decision = policy.reclaim(state, 3, ReclaimContext(step=0, launched_app="app-c"))

    assert decision.victims[0].app_id == "app-a"
    assert decision.victims[0].memory_class == "file_cold"


def test_two_q_promotes_reused_app_and_demotes_stale_app() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")
    queue_config = config.policy.two_q.model_copy(
        update={"promotion_window_events": 5, "demotion_after_events": 3}
    )
    policy = TwoQPolicy(queue_config)

    policy.on_launch(state, launch(0, "app-a"))
    assert state.apps["app-a"].queue_state == "inactive"
    state.apps["app-a"].last_launch_step = 0
    policy.on_launch(state, launch(2, "app-a"))
    assert state.apps["app-a"].queue_state == "active"
    state.apps["app-a"].last_launch_step = 2
    policy.on_launch(state, launch(5, "app-b"))
    assert state.apps["app-a"].queue_state == "inactive"


def test_hierarchical_whole_app_reclaim_records_over_reclaim() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")
    state.apps["app-a"].queue_state = "inactive"
    state.apps["app-b"].queue_state = "active"
    policy = HierarchicalPolicy(config.policy.hierarchical, config.policy.two_q)

    decision = policy.reclaim(state, 3, ReclaimContext(step=5, launched_app="app-c"))

    assert decision.reclaimed_pages == 10
    assert decision.over_reclaim_pages == 7
    assert {victim.app_id for victim in decision.victims} == {"app-a"}
    assert all(victim.whole_app_batch for victim in decision.victims)


def test_two_q_reclaims_inactive_before_active() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")
    state.apps["app-a"].queue_state = "inactive"
    state.apps["app-b"].queue_state = "active"
    policy = TwoQPolicy(config.policy.two_q)

    decision = policy.reclaim(state, 3, ReclaimContext(step=5, launched_app="app-c"))

    assert decision.victims[0].app_id == "app-a"


def test_two_q_reclaims_active_cold_before_inactive_hot() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")
    state.apps["app-a"].queue_state = "inactive"
    state.apps["app-a"].resident_file_cold = 0
    state.apps["app-a"].evicted_file_cold = 5
    state.apps["app-b"].queue_state = "active"

    decision = TwoQPolicy(config.policy.two_q).reclaim(
        state, 3, ReclaimContext(step=5, launched_app="app-c")
    )

    assert decision.victims[0].app_id == "app-b"
    assert decision.victims[0].memory_class == "file_cold"


def test_two_q_old_first_reclaims_inactive_hot_before_active_cold() -> None:
    state = state_with_resident_apps()
    config = load_config("configs/default.toml")
    state.apps["app-a"].queue_state = "inactive"
    state.apps["app-a"].resident_file_cold = 0
    state.apps["app-a"].evicted_file_cold = 5
    state.apps["app-a"].last_launch_step = 1
    state.apps["app-b"].queue_state = "active"
    state.apps["app-b"].last_launch_step = 9

    decision = TwoQOldFirstPolicy(config.policy.two_q).reclaim(
        state, 3, ReclaimContext(step=10, launched_app="app-c")
    )

    assert decision.victims[0].app_id == "app-a"
    assert decision.victims[0].memory_class == "file_hot"
