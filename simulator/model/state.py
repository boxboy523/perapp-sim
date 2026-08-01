"""Memory state represented as aggregate page-group counts."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AppProfile:
    app_id: str
    file_pages: int
    initial_anon_pages: int
    max_anon_pages: int
    anon_growth_pages_per_second: float
    file_hot_ratio: float
    anon_hot_ratio: float


@dataclass
class AppMemoryState:
    profile: AppProfile
    resident_file_hot: int = 0
    resident_file_cold: int = 0
    evicted_file_hot: int = 0
    evicted_file_cold: int = 0
    resident_anon_hot: int = 0
    resident_anon_cold: int = 0
    evicted_anon_hot: int = 0
    evicted_anon_cold: int = 0
    launches: int = 0
    last_launch_step: int = -1
    queue_state: str = "inactive"
    group_last_access: dict[str, int] = field(
        default_factory=lambda: {
            "file_hot": -1,
            "file_cold": -1,
            "anon_hot": -1,
            "anon_cold": -1,
        }
    )

    @classmethod
    def from_profile(cls, profile: AppProfile) -> "AppMemoryState":
        file_hot = int(profile.file_pages * profile.file_hot_ratio)
        return cls(
            profile=profile,
            evicted_file_hot=file_hot,
            evicted_file_cold=profile.file_pages - file_hot,
        )

    @property
    def resident_pages(self) -> int:
        return (
            self.resident_file_hot
            + self.resident_file_cold
            + self.resident_anon_hot
            + self.resident_anon_cold
        )

    @property
    def existing_anon_pages(self) -> int:
        return (
            self.resident_anon_hot
            + self.resident_anon_cold
            + self.evicted_anon_hot
            + self.evicted_anon_cold
        )

    def assert_valid(self) -> None:
        values = vars(self)
        if any(
            value < 0
            for key, value in values.items()
            if key.startswith(("resident_", "evicted_"))
        ):
            raise AssertionError(f"negative page count for {self.profile.app_id}")
        file_pages = (
            self.resident_file_hot
            + self.resident_file_cold
            + self.evicted_file_hot
            + self.evicted_file_cold
        )
        if file_pages != self.profile.file_pages:
            raise AssertionError(
                f"file page conservation failed for {self.profile.app_id}"
            )
        if self.existing_anon_pages > self.profile.max_anon_pages:
            raise AssertionError(f"anon maximum exceeded for {self.profile.app_id}")
        if self.queue_state not in {"active", "inactive"}:
            raise AssertionError(f"invalid queue state for {self.profile.app_id}")


@dataclass
class SimulationState:
    capacity_pages: int
    apps: dict[str, AppMemoryState]
    free_pages: int = field(init=False)

    def __post_init__(self) -> None:
        self.free_pages = self.capacity_pages - self.resident_pages
        self.assert_valid()

    @property
    def resident_pages(self) -> int:
        return sum(app.resident_pages for app in self.apps.values())

    def assert_valid(self) -> None:
        for app in self.apps.values():
            app.assert_valid()
        expected_free = self.capacity_pages - self.resident_pages
        if self.free_pages != expected_free:
            raise AssertionError("free page accounting does not match resident pages")
        if not 0 <= self.free_pages <= self.capacity_pages:
            raise AssertionError("free pages outside system capacity")
