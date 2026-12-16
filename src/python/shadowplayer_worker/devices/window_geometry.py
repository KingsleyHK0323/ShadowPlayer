"""Immutable numeric snapshots of monitor, window, and display geometry. OpenAI-Codex_beta_geometry."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import islice


INT32_MIN = -(2**31)
INT32_MAX = (2**31) - 1
MAX_MONITORS = 64


def _integer(value, name: str, *, minimum: int | None = None, maximum: int | None = None) -> int:
    if type(value) is not int:
        raise ValueError(f"{name} must be an integer")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be at most {maximum}")
    return value


def _positive_integer(value, name: str) -> int:
    return _integer(value, name, minimum=1)


def _sequence(value, length: int, name: str) -> tuple:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise ValueError(f"{name} must be a sequence of {length} values")
    try:
        declared_length = len(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"{name} must be a sequence of {length} values") from error
    if declared_length != length:
        raise ValueError(f"{name} must contain exactly {length} values")
    try:
        result = tuple(islice(iter(value), length + 1))
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"{name} must be a sequence of {length} values") from error
    if len(result) != length:
        raise ValueError(f"{name} must contain exactly {length} values")
    return result


def _pair(
    value,
    name: str,
    *,
    positive: bool = False,
    signed_32bit: bool = False,
) -> tuple[int, int]:
    first, second = _sequence(value, 2, name)
    if positive:
        return (
            _positive_integer(first, f"{name}[0]"),
            _positive_integer(second, f"{name}[1]"),
        )
    if signed_32bit:
        return (
            _integer(first, f"{name}[0]", minimum=INT32_MIN, maximum=INT32_MAX),
            _integer(second, f"{name}[1]", minimum=INT32_MIN, maximum=INT32_MAX),
        )
    return _integer(first, f"{name}[0]"), _integer(second, f"{name}[1]")


def _rectangle(value, name: str) -> tuple[int, int, int, int]:
    left, top, right, bottom = _sequence(value, 4, name)
    bounds = (
        _integer(left, f"{name}[0]", minimum=INT32_MIN, maximum=INT32_MAX),
        _integer(top, f"{name}[1]", minimum=INT32_MIN, maximum=INT32_MAX),
        _integer(right, f"{name}[2]", minimum=INT32_MIN, maximum=INT32_MAX),
        _integer(bottom, f"{name}[3]", minimum=INT32_MIN, maximum=INT32_MAX),
    )
    if bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
        raise ValueError(f"{name} must have positive area")
    return bounds


def _normalize_topology(topology) -> tuple[MonitorGeometry, ...]:
    if not isinstance(topology, Sequence) or isinstance(topology, (str, bytes, bytearray)):
        raise ValueError("topology must be a sequence of MonitorGeometry values")
    try:
        declared_count = len(topology)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("topology must be a finite sequence") from error
    if not 1 <= declared_count <= MAX_MONITORS:
        raise ValueError(f"topology must contain 1 through {MAX_MONITORS} monitors")
    try:
        entries = tuple(islice(iter(topology), MAX_MONITORS + 1))
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("topology must be a finite sequence") from error
    if len(entries) != declared_count or not 1 <= len(entries) <= MAX_MONITORS:
        raise ValueError(f"topology must contain 1 through {MAX_MONITORS} monitors")

    monitors = []
    handles = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, MonitorGeometry):
            raise ValueError(f"topology[{index}] must be a MonitorGeometry")
        handle = _positive_integer(entry.handle, f"topology[{index}].handle")
        bounds = _rectangle(entry.bounds, f"topology[{index}].bounds")
        if type(entry.primary) is not bool:
            raise ValueError(f"topology[{index}].primary must be a bool")
        if handle in handles:
            raise ValueError("monitor handles must be unique")
        handles.add(handle)
        monitors.append(MonitorGeometry(handle, bounds, entry.primary))

    primary_monitors = [monitor for monitor in monitors if monitor.primary]
    if len(primary_monitors) != 1:
        raise ValueError("topology must contain exactly one primary monitor")
    if primary_monitors[0].bounds[:2] != (0, 0):
        raise ValueError("the primary monitor must start at (0, 0)")

    return tuple(sorted(monitors, key=lambda monitor: monitor.handle))


def _has_area_intersection(
    first: tuple[int, int, int, int],
    second: tuple[int, int, int, int],
) -> bool:
    return (
        max(first[0], second[0]) < min(first[2], second[2])
        and max(first[1], second[1]) < min(first[3], second[3])
    )


@dataclass(frozen=True, slots=True)
class MonitorGeometry:
    """A physical monitor rectangle in signed 32-bit half-open coordinates."""

    handle: int
    bounds: tuple[int, int, int, int]
    primary: bool

    def __post_init__(self):
        object.__setattr__(self, "handle", _positive_integer(self.handle, "handle"))
        object.__setattr__(self, "bounds", _rectangle(self.bounds, "bounds"))
        if type(self.primary) is not bool:
            raise ValueError("primary must be a bool")


@dataclass(frozen=True, slots=True)
class WindowGeometry:
    """An immutable client rectangle tied to one intersecting monitor snapshot."""

    client_size: tuple[int, int]
    client_origin: tuple[int, int]
    client_end: tuple[int, int]
    dpi: int
    monitor_handle: int
    monitor_bounds: tuple[int, int, int, int]
    topology: tuple[MonitorGeometry, ...]

    def __post_init__(self):
        client_size = _pair(self.client_size, "client_size", positive=True)
        client_origin = _pair(self.client_origin, "client_origin", signed_32bit=True)
        client_end = _pair(self.client_end, "client_end", signed_32bit=True)
        if (
            client_end[0] - client_origin[0] != client_size[0]
            or client_end[1] - client_origin[1] != client_size[1]
        ):
            raise ValueError("client_end must equal client_origin plus client_size")

        dpi = _positive_integer(self.dpi, "dpi")
        monitor_handle = _positive_integer(self.monitor_handle, "monitor_handle")
        monitor_bounds = _rectangle(self.monitor_bounds, "monitor_bounds")
        topology = _normalize_topology(self.topology)

        selected = next(
            (monitor for monitor in topology if monitor.handle == monitor_handle),
            None,
        )
        if selected is None:
            raise ValueError("monitor_handle must be present in topology")
        if selected.bounds != monitor_bounds:
            raise ValueError("monitor_bounds must match the selected topology monitor")

        client_bounds = (
            client_origin[0],
            client_origin[1],
            client_end[0],
            client_end[1],
        )
        if not _has_area_intersection(client_bounds, monitor_bounds):
            raise ValueError("the client rectangle must intersect its selected monitor")

        object.__setattr__(self, "client_size", client_size)
        object.__setattr__(self, "client_origin", client_origin)
        object.__setattr__(self, "client_end", client_end)
        object.__setattr__(self, "dpi", dpi)
        object.__setattr__(self, "monitor_handle", monitor_handle)
        object.__setattr__(self, "monitor_bounds", monitor_bounds)
        object.__setattr__(self, "topology", topology)


@dataclass(frozen=True, slots=True)
class DisplayGeometry:
    """An immutable primary-display size and complete monitor topology snapshot."""

    primary_size: tuple[int, int]
    dpi: int
    topology: tuple[MonitorGeometry, ...]

    def __post_init__(self):
        primary_size = _pair(self.primary_size, "primary_size", positive=True)
        dpi = _positive_integer(self.dpi, "dpi")
        topology = _normalize_topology(self.topology)
        primary = next(monitor for monitor in topology if monitor.primary)
        primary_bounds = primary.bounds
        if primary_size != (
            primary_bounds[2] - primary_bounds[0],
            primary_bounds[3] - primary_bounds[1],
        ):
            raise ValueError("primary_size must match the primary monitor dimensions")

        object.__setattr__(self, "primary_size", primary_size)
        object.__setattr__(self, "dpi", dpi)
        object.__setattr__(self, "topology", topology)


def make_window_geometry(
    client_size,
    client_origin,
    client_end,
    dpi,
    monitor_handle,
    monitor_bounds,
    topology,
) -> WindowGeometry:
    """Validate and return a canonical immutable window geometry snapshot."""
    return WindowGeometry(
        client_size=client_size,
        client_origin=client_origin,
        client_end=client_end,
        dpi=dpi,
        monitor_handle=monitor_handle,
        monitor_bounds=monitor_bounds,
        topology=topology,
    )


def make_display_geometry(primary_size, dpi, topology) -> DisplayGeometry:
    """Validate and return a canonical immutable display geometry snapshot."""
    return DisplayGeometry(primary_size=primary_size, dpi=dpi, topology=topology)


def _validated_window_geometry(value) -> WindowGeometry | None:
    if not isinstance(value, WindowGeometry):
        return None
    try:
        return WindowGeometry(
            client_size=value.client_size,
            client_origin=value.client_origin,
            client_end=value.client_end,
            dpi=value.dpi,
            monitor_handle=value.monitor_handle,
            monitor_bounds=value.monitor_bounds,
            topology=value.topology,
        )
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def _validated_display_geometry(value) -> DisplayGeometry | None:
    if not isinstance(value, DisplayGeometry):
        return None
    try:
        return DisplayGeometry(
            primary_size=value.primary_size,
            dpi=value.dpi,
            topology=value.topology,
        )
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def same_window_geometry(expected, current) -> bool:
    """Return true only when both valid window snapshots have identical fields."""
    expected_snapshot = _validated_window_geometry(expected)
    current_snapshot = _validated_window_geometry(current)
    return (
        expected_snapshot is not None
        and current_snapshot is not None
        and expected_snapshot == current_snapshot
    )


def same_display_geometry(expected, current) -> bool:
    """Return true only when both valid display snapshots have identical fields."""
    expected_snapshot = _validated_display_geometry(expected)
    current_snapshot = _validated_display_geometry(current)
    return (
        expected_snapshot is not None
        and current_snapshot is not None
        and expected_snapshot == current_snapshot
    )
