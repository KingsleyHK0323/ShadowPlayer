"""Read an owned Settings window's work area on a verified local X11 connection.

OpenAI-Codex_SourceCode05
OpenAI-Codex_SourceCode01
"""

from array import array
import os
import re
from socket import AddressFamily, socket as Socket

from shadowplayer_worker.devices.linux_windows import LinuxWindows
from shadowplayer_worker.devices.linux_x11 import LinuxX11Client, is_wayland_session


Rect = tuple[int, int, int, int]
_AF_UNIX = getattr(AddressFamily, "AF_UNIX", None)
_LOCAL_SCREEN = re.compile(r"(?:unix/|unix)?:([0-9]{1,5})(?:\.([0-9]{1,3}))?\Z")
_MAX_CRTCS = 16
_MAX_DESKTOPS = 64
_UINT32 = (1 << 32) - 1
_MATRIX_FIELDS = tuple(f"matrix{row}{column}" for row in range(1, 4) for column in range(1, 4))
_IDENTITY_TRANSFORM = (65536, 0, 0, 0, 65536, 0, 0, 0, 65536)


def _uint32(value) -> bool:
    return type(value) is int and 0 <= value <= _UINT32


def _screen_key(value: str) -> tuple[int, int] | None:
    match = _LOCAL_SCREEN.fullmatch(value) if type(value) is str else None
    if match is None:
        return None
    return int(match[1]), int(match[2] or "0")


def _same_local_screen(display, tk_screen: str) -> bool:
    key = _screen_key(tk_screen)
    if (key is None or _screen_key(display.get_display_name()) != key
            or display.get_default_screen() != key[1]):
        return False
    transport = display.display.socket
    if _AF_UNIX is None or not isinstance(transport, Socket) or transport.family != _AF_UNIX:
        return False
    peer = os.fsdecode(transport.getpeername())
    endpoint = f"/tmp/.X11-unix/X{key[0]}"
    return peer in (endpoint, "\0" + endpoint)


def _tk_state(root):
    if (root.winfo_exists() != 1 or root.winfo_toplevel() is not root
            or root.winfo_ismapped() != 1):
        return None
    handle = root.winfo_id()
    x, y = root.winfo_rootx(), root.winfo_rooty()
    width, height = root.winfo_width(), root.winfo_height()
    screen = root.winfo_screenwidth(), root.winfo_screenheight()
    if (not _uint32(handle) or handle == 0
            or any(type(value) is not int for value in (x, y, width, height, *screen))
            or min(width, height, *screen) <= 1
            or (root.winfo_vrootx(), root.winfo_vrooty()) != (0, 0)
            or (root.winfo_vrootwidth(), root.winfo_vrootheight()) != screen):
        return None
    return handle, (x, y, x + width, y + height), root.winfo_screen(), screen


def _cardinals(client, window, name: str, limit: int, *, optional=False):
    display, cardinal = client._display, client._Xatom.CARDINAL
    atom = display.intern_atom(name, only_if_exists=True)
    reply = window.get_property(atom, cardinal, 0, limit, delete=False) if atom else None
    if optional and reply is None:
        return None
    values = getattr(reply, "value", None)
    if (getattr(reply, "property_type", None) != cardinal
            or getattr(reply, "format", None) != 32 or getattr(reply, "bytes_after", None) != 0
            or not isinstance(values, array) or values.typecode not in ("I", "L")
            or values.itemsize != 4 or not 0 < len(values) <= limit):
        raise ValueError("Invalid work area property")
    return tuple(values)


def _owns_matching_geometry(client, handle: int, bounds: Rect) -> bool:
    if handle == client._root_id:
        return False
    # The Tk inner window can be the client or an immediate child of its
    # registered wrapper. Never walk above that wrapper or inspect its peers.
    window = client._window(handle)
    tree = window.query_tree()
    if tree.root.id != client._root_id:
        return False
    registered = client._registered_application_windows
    wrapper_id = handle if handle in registered else client._resource_id(tree.parent)
    if wrapper_id is None or wrapper_id == client._root_id or wrapper_id not in registered:
        return False
    wrapper = window if wrapper_id == handle else client._window(wrapper_id)
    if _cardinals(client, wrapper, "_NET_WM_PID", 1) != (os.getpid(),):
        return False
    rect = window.get_geometry()
    position = client._root.translate_coords(window, 0, 0)
    x, y, right, bottom = bounds
    return (rect.root.id == client._root_id and position.same_screen == 1
            and (position.x, position.y, rect.width, rect.height)
            == (x, y, right - x, bottom - y))


def _root_rect(x: int, y: int, width: int, height: int, screen: tuple[int, int]) -> Rect:
    if any(type(value) is not int for value in (x, y, width, height)):
        raise ValueError("Invalid X11 rectangle")
    right, bottom = x + width, y + height
    if not (0 <= x < right <= screen[0] and 0 <= y < bottom <= screen[1]):
        raise ValueError("Work area outside X11 root")
    return x, y, right, bottom


def _desktop_area(client, screen: tuple[int, int]) -> tuple[int, Rect]:
    root = client._root
    desktop, = _cardinals(client, root, "_NET_CURRENT_DESKTOP", 1)
    areas = _cardinals(client, root, "_NET_WORKAREA", 4 * _MAX_DESKTOPS)
    if len(areas) % 4 or desktop >= len(areas) // 4:
        raise ValueError("Invalid current desktop index")
    viewport = _cardinals(client, root, "_NET_DESKTOP_VIEWPORT", 2 * _MAX_DESKTOPS, optional=True)
    if viewport is not None and (len(viewport) != len(areas) // 2
                                 or viewport[2 * desktop:2 * desktop + 2] != (0, 0)):
        raise ValueError("Desktop viewport uses a different origin")
    return desktop, _root_rect(*areas[desktop * 4:desktop * 4 + 4], screen)


def _crtc_resources(client) -> tuple[int, int, tuple[int, ...]]:
    resources = client._root_request("xrandr_get_screen_resources_current")
    stamp, config, ids = resources.timestamp, resources.config_timestamp, resources.crtcs
    if (not _uint32(stamp) or not _uint32(config) or not isinstance(ids, (list, tuple, array))
            or not 0 < len(ids) <= _MAX_CRTCS or any(not _uint32(item) or item == 0 for item in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Invalid RandR resources")
    return stamp, config, tuple(ids)


def _monitor_rects(client, screen: tuple[int, int], config: int, ids: tuple[int, ...]) -> set[Rect]:
    monitors = set()
    for crtc in ids:
        reply = client._display_request("xrandr_get_crtc_info", crtc, config)
        if reply.status != 0 or not _uint32(reply.mode):
            raise ValueError("Invalid RandR CRTC")
        outputs = reply.outputs
        if (not isinstance(outputs, (list, tuple, array)) or len(outputs) > _MAX_CRTCS
                or any(not _uint32(output) or output == 0 for output in outputs)
                or len(set(outputs)) != len(outputs) or bool(reply.mode) != bool(outputs)):
            raise ValueError("Inconsistent RandR CRTC")
        if not reply.mode:
            continue
        transform = client._display_request("xrandr_get_crtc_transform", crtc)
        if transform.status != 0 or transform.has_transforms not in (0, 1):
            raise ValueError("Unverified CRTC transform")
        if transform.has_transforms:
            for matrix in (transform.current_transform, transform.pending_transform):
                if tuple(getattr(matrix, field) for field in _MATRIX_FIELDS) != _IDENTITY_TRANSFORM:
                    raise ValueError("CRTC coordinates use a transform")
        monitors.add(_root_rect(reply.x, reply.y, reply.width, reply.height, screen))
    return monitors


def _intersection(left: Rect, right: Rect) -> Rect | None:
    x, y = max(left[0], right[0]), max(left[1], right[1])
    end_x, end_y = min(left[2], right[2]), min(left[3], right[3])
    return (x, y, end_x, end_y) if x < end_x and y < end_y else None


def _monitor_for(bounds: Rect, monitors: set[Rect]) -> Rect | None:
    best, best_area = None, 0
    for monitor in monitors:
        overlap = _intersection(bounds, monitor)
        if overlap is None:
            continue
        pixels = (overlap[2] - overlap[0]) * (overlap[3] - overlap[1])
        if pixels > best_area:
            best, best_area = monitor, pixels
        elif pixels == best_area:
            best = None
    return best


def settings_work_area(root, linux_api) -> Rect | None:
    """Return bounds in the Tk root coordinate space, or keep Tk placement."""
    # The XWayland root cannot establish the compositor's logical output map.
    try:
        if not isinstance(linux_api, LinuxWindows) or is_wayland_session():
            return None
        # Borrow only state owned by this instance. A restricted adapter may reject dynamic lookup.
        api_state = object.__getattribute__(linux_api, "__dict__")
        if type(api_state) is not dict:
            return None
        lock = api_state.get("_lock")
        if lock is None:
            return None
        state = _tk_state(root)
        if state is None:
            return None
        handle, bounds, tk_screen, screen = state
        if not lock.acquire(blocking=False):
            return None
        try:
            # _get_client() can connect. Borrow only the live registered client.
            client = api_state.get("_client")
            if (api_state.get("_closed") is not False or api_state.get("_connection_failed") is not False
                    or not isinstance(client, LinuxX11Client) or client._closed
                    or not client._registered_application_windows
                    or not _same_local_screen(client._display, tk_screen)):
                return None
            geometry = client._root.get_geometry()
            if ((geometry.width, geometry.height) != screen
                    or not _owns_matching_geometry(client, handle, bounds)):
                return None
            resources = _crtc_resources(client)
            desktop = _desktop_area(client, screen)
            monitor = _monitor_for(bounds, _monitor_rects(client, screen, resources[1], resources[2]))
            if (monitor is None or _crtc_resources(client) != resources
                    or _desktop_area(client, screen) != desktop
                    or _tk_state(root) != state or not _owns_matching_geometry(client, handle, bounds)):
                return None
            end_geometry = client._root.get_geometry()
            if (end_geometry.width, end_geometry.height) != screen:
                return None
            return _intersection(monitor, desktop[1])
        finally:
            lock.release()
    except Exception:
        # Placement is optional. Do not log server replies or coordinates.
        return None
