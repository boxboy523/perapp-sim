import pytest

from simulator.config import load_config
from simulator.model import CostModel
from simulator.policies import ReclaimDecision, Victim


def test_regular_reclaim_cost_keeps_scan_and_page_types_separate() -> None:
    cost = CostModel.from_config(load_config("configs/default.toml").cost)
    decision = ReclaimDecision(
        target_pages=10,
        scanned_pages=12,
        victims=(
            Victim("app-a", "anon_cold", 4),
            Victim("app-a", "file_cold", 6),
        ),
    )

    assert cost.reclaim_latency(decision) == pytest.approx(
        5.0 + 12 * 0.2 + 4 * 1.0 + 6 * 0.15
    )


def test_whole_app_cost_is_fixed_once_per_app_plus_batch_pages() -> None:
    cost = CostModel.from_config(load_config("configs/default.toml").cost)
    decision = ReclaimDecision(
        target_pages=5,
        scanned_pages=10,
        victims=(
            Victim("app-a", "anon_cold", 4, whole_app_batch=True),
            Victim("app-a", "file_hot", 6, whole_app_batch=True),
        ),
    )

    assert cost.reclaim_latency(decision) == pytest.approx(
        5.0 + 10 * 0.2 + 20.0 + 10 * 0.4
    )


def test_refault_cost_separates_file_and_anon_pages() -> None:
    cost = CostModel.from_config(load_config("configs/default.toml").cost)

    assert cost.refault_latency(file_pages=3, anon_pages=2) == pytest.approx(
        3 * 3.0 + 2 * 1.2
    )


def test_policy_can_override_selection_cost_for_offline_oracle() -> None:
    cost = CostModel.from_config(load_config("configs/default.toml").cost)
    decision = ReclaimDecision(
        target_pages=1,
        scanned_pages=1,
        victims=(Victim("app-a", "file_cold", 1),),
        selection_cost=0.0,
    )

    assert cost.reclaim_latency(decision) == pytest.approx(0.2 + 0.15)
