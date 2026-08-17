"""Reclaim decision interfaces and the temporary baseline selector."""

from simulator.policies.acclaim import AcclaimPolicy
from simulator.policies.base import (
    ReclaimContext,
    ReclaimDecision,
    ReclaimPolicy,
    Victim,
)
from simulator.policies.baseline import BaselineReclaimer
from simulator.policies.hierarchical import HierarchicalPolicy
from simulator.policies.lru import GlobalLruPolicy
from simulator.policies.oracle import OracleAppPolicy, OraclePagePolicy
from simulator.policies.perapp import PerAppOldFirstPolicy, PerAppPolicy
from simulator.policies.two_q import TwoQOldFirstPolicy, TwoQPolicy

__all__ = [
    "BaselineReclaimer",
    "AcclaimPolicy",
    "GlobalLruPolicy",
    "HierarchicalPolicy",
    "OracleAppPolicy",
    "OraclePagePolicy",
    "PerAppPolicy",
    "PerAppOldFirstPolicy",
    "TwoQPolicy",
    "TwoQOldFirstPolicy",
    "ReclaimContext",
    "ReclaimDecision",
    "ReclaimPolicy",
    "Victim",
]
