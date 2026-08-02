"""Workload and access-trace generation."""

from simulator.workload.lsapp import (
    LaunchRecord,
    TraceFormatError,
    TraceStatistics,
    load_lsapp_trace,
    preprocess_lsapp,
    trace_statistics,
)
from simulator.workload.synthetic import (
    LaunchAccessEvent,
    generate_access_trace,
    generate_app_profiles,
    generate_app_profiles_for_ids,
    generate_synthetic_access_trace,
    generate_synthetic_launch_records,
    profile_frequencies,
)

__all__ = [
    "LaunchAccessEvent",
    "LaunchRecord",
    "TraceFormatError",
    "TraceStatistics",
    "generate_access_trace",
    "generate_app_profiles",
    "generate_app_profiles_for_ids",
    "generate_synthetic_access_trace",
    "generate_synthetic_launch_records",
    "load_lsapp_trace",
    "preprocess_lsapp",
    "profile_frequencies",
    "trace_statistics",
]
