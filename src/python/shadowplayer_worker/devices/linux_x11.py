"""Bounded X11/XWayland window and primary-region capture primitives. OpenAI-Codex_LinuxCapture."""

from __future__ import annotations

import os
import sys

from shadowplayer_worker.privacy.privacy_notice import PRODUCT_VERSION_LABEL


MAX_CAPTURE_PIXELS = 16_777_216
MAX_WINDOW_CANDIDATES = 2_048
MAX_TREE_DEPTH = 12
# OpenAI-Codex_SourceCode03: only registered in-app canvases use this larger bound.
MAX_REGISTERED_CANVAS_DEPTH = 48
MAX_TREE_NODES = 4_096
X11_PIXEL_DPI = 96
APPLICATION_WINDOW_CLASSES = frozenset(("Shadowplayer", "ShadowPlayer"))
X11_FAILURE_CODES = frozenset((
    "none", "platform", "dependency", "display", "extension", "resources",
    "query", "geometry", "unavailable",
))


class LinuxX11Unavailable(OSError):
    """An unavailable X11 backend with a fixed, non-identifying reason code."""

    def __init__(self, code):
        self.code = code if type(code) is str and code in X11_FAILURE_CODES else "unavailable"
        super().__init__("The X11 display or required geometry extension is unavailable")


REGISTRATION_FAILURES = frozenset((
    "none", "tk", "unavailable", "path", "visibility", "class", "title",
    "client_list", "ambiguous", "pid", "verification", "exception",
))
FORBIDDEN_WINDOW_TYPES = (
    "_NET_WM_WINDOW_TYPE_DESKTOP",
    "_NET_WM_WINDOW_TYPE_DOCK",
)
# OpenAI-Codex_SourceCode03: match only shipped application and notice titles.
APPLICATION_WINDOW_TITLES = frozenset((
    "ShadowPlayer",
    "ShadowPlayer UI Test — Screen 2",
    f"{PRODUCT_VERSION_LABEL} — Terms, privacy and data use",
    f"{PRODUCT_VERSION_LABEL} — 條款、私隱與資料使用",
    f"{PRODUCT_VERSION_LABEL} — 條款、隱私與資料使用",
    f"{PRODUCT_VERSION_LABEL} — 条款、隐私与数据使用",
))


# OpenAI-Codex_SourceCode05
def is_wayland_session() -> bool:
    """Identify Wayland even when only its session type or socket is set."""
    session_type = os.environ.get("XDG_SESSION_TYPE", "").strip().casefold()
    return (
        session_type == "wayland"
        or bool(os.environ.get("WAYLAND_DISPLAY"))
        or bool(os.environ.get("WAYLAND_SOCKET", "").strip())
    )


class LinuxX11Client:
    """Open one X connection lazily and read only explicitly named drawables."""

    def __init__(self, display_name: str | None = None) -> None:
        if sys.platform != "linux":
            raise LinuxX11Unavailable("platform")
        name = display_name if display_name is not None else os.environ.get("DISPLAY")
        if not isinstance(name, str) or not name.strip():
            raise LinuxX11Unavailable("display")
        try:
            from Xlib import X, Xatom, display
            from Xlib.ext import composite, randr
        except Exception:
            raise LinuxX11Unavailable("dependency") from None

        stage = "display"
        try:
            self._display = display.Display(name)
            self._X = X
            self._Xatom = Xatom
            self._composite = composite
            self._randr = randr
            stage = "resources"
            self._root = self._display.screen().root
            self._root_id = int(self._root.id)
            self._registered_application_windows = set()
            self._closed = False
            stage = "extension"
            if not self._display.has_extension("RANDR"):
                raise LinuxX11Unavailable("extension")
            stage = "geometry"
            self._geometry_snapshot()
        except Exception as error:
            try:
                self._display.close()
            except Exception:
                pass
            code = error.code if isinstance(error, LinuxX11Unavailable) else stage
            raise LinuxX11Unavailable(code) from None


    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._display.close()
        except Exception:
            pass

    def _check_open(self) -> None:
        if self._closed:
            raise OSError("The X11 display session is closed")

    def _window(self, handle: int):
        self._check_open()
        if type(handle) is not int or handle <= 0:
            raise ValueError("Invalid X11 window handle")
        return self._display.create_resource_object("window", handle)

    def _root_request(self, method: str, *args):
        function = getattr(self._root, method, None)
        if not callable(function):
            raise OSError("The X11 monitor geometry request is unavailable")
        return function(*args)


    def _display_request(self, method: str, *args):
        function = getattr(self._display, method, None)
        if not callable(function):
            raise OSError("The X11 monitor geometry request is unavailable")
        return function(*args)

    @staticmethod
    def _resource_id(value) -> int | None:
        if type(value) is int and value > 0:
            return value
        identifier = getattr(value, "id", None)
        return identifier if type(identifier) is int and identifier > 0 else None

    def _geometry_snapshot(self):
        self._check_open()
        try:
            try:
                resources = self._root_request("xrandr_get_screen_resources_current")
            except Exception:
                resources = self._root_request("xrandr_get_screen_resources")
        except Exception:
            raise LinuxX11Unavailable("resources") from None
        timestamp = getattr(resources, "config_timestamp", None)
        outputs = getattr(resources, "outputs", None)
        if type(timestamp) is not int or not isinstance(outputs, (tuple, list)):
            raise LinuxX11Unavailable("resources")
        try:
            primary_reply = self._root_request("xrandr_get_output_primary")
        except Exception:
            raise LinuxX11Unavailable("query") from None
        primary_value = getattr(primary_reply, "output", None)
        primary_id = self._resource_id(primary_value)
        primary_not_set = type(primary_value) is int and primary_value == 0

        active = []
        query_failed = False
        for output_value in outputs[:MAX_WINDOW_CANDIDATES]:
            output_id = self._resource_id(output_value)
            if output_id is None:
                continue
            try:
                info = self._display_request(
                    "xrandr_get_output_info", output_id, timestamp,
                )
                if getattr(info, "status", 0) != 0:
                    raise LinuxX11Unavailable("query")
                if (getattr(info, "connection", None) != getattr(self._randr, "Connected", 0)
                        or not self._resource_id(getattr(info, "crtc", None))):
                    continue
                crtc_id = self._resource_id(info.crtc)
                crtc = self._display_request("xrandr_get_crtc_info", crtc_id, timestamp)
                if getattr(crtc, "status", 0) != 0:
                    raise LinuxX11Unavailable("query")
                x, y = getattr(crtc, "x", None), getattr(crtc, "y", None)
                width, height = getattr(crtc, "width", None), getattr(crtc, "height", None)
                if (any(type(value) is not int for value in (x, y, width, height))
                        or width <= 0 or height <= 0
                        or width * height > MAX_CAPTURE_PIXELS):
                    continue
                active.append((
                    output_id, x, y, width, height,
                    getattr(info, "mm_width", 0), getattr(info, "mm_height", 0),
                ))
            except Exception:
                query_failed = True
                continue
        primary = next((entry for entry in active if entry[0] == primary_id), None)
        if primary is None and primary_not_set and len(active) == 1:
            primary = active[0]
            primary_id = primary[0]
        if primary is None:
            if query_failed:
                raise LinuxX11Unavailable("query")
            raise OSError("The X11 primary monitor geometry could not be verified")
        primary_x, primary_y = primary[1], primary[2]

        from shadowplayer_worker.devices.window_geometry import (
            MonitorGeometry, make_display_geometry,
        )

        monitors = []
        physical_dpi = X11_PIXEL_DPI
        for output_id, x, y, width, height, mm_width, mm_height in active:
            monitors.append(MonitorGeometry(
                output_id,
                (x - primary_x, y - primary_y,
                 x - primary_x + width, y - primary_y + height),
                output_id == primary_id,
            ))
            if output_id == primary_id:
                if type(mm_width) is int and mm_width > 0:
                    physical_dpi = max(1, min(960, round(width * 25.4 / mm_width)))
        primary_size = (primary[3], primary[4])
        topology = tuple(monitors)
        geometry = make_display_geometry(primary_size, physical_dpi, topology)
        return geometry, (primary_x, primary_y), active

    def primary_geometry(self):
        return self._geometry_snapshot()[0]

    def primary_root_origin(self) -> tuple[int, int]:
        return self._geometry_snapshot()[1]

    def primary_size(self) -> tuple[int, int]:
        return self._geometry_snapshot()[0].primary_size

    def display_geometry(self, handle: int):
        geometry, _origin, active = self._geometry_snapshot()
        window = self._window(handle)
        client = window.get_geometry()
        root_x, root_y = self._absolute_origin(window)
        primary_id = next(item.handle for item in geometry.topology if item.primary)
        primary = next(item for item in active if item[0] == primary_id)
        primary_bounds = (primary[1], primary[2], primary[1] + primary[3], primary[2] + primary[4])
        bounds = (root_x, root_y, root_x + int(client.width), root_y + int(client.height))
        if (max(bounds[0], primary_bounds[0]) >= min(bounds[2], primary_bounds[2])
                or max(bounds[1], primary_bounds[1]) >= min(bounds[3], primary_bounds[3])):
            raise OSError("The X11 region selector is not on the primary monitor")
        return geometry

    def window_details(self, handle: int, *, allow_current: bool = False) -> dict | None:
        try:
            window = self._window(handle)
            attributes = window.get_attributes()
            geometry = window.get_geometry()
            if (getattr(attributes, "map_state", None) != self._X.IsViewable
                    or getattr(attributes, "override_redirect", False)
                    or handle == self._root_id
                    or self._window_is_desktop_or_dock(window)):
                return None
            pid = self._window_pid(window)
            if (pid is None or pid <= 0 or (pid == os.getpid() and not allow_current)
                    or not self._same_user_process(pid)):
                return None
            width, height = int(geometry.width), int(geometry.height)
            if min(width, height) <= 0 or width * height > MAX_CAPTURE_PIXELS:
                return None
            class_name = self._window_class(window)
            title = self._window_title(window)
            if not class_name or not title:
                return None
            origin_x, origin_y = self._absolute_origin(window)
            display_geometry, primary_origin, active = self._geometry_snapshot()
            normalized_origin = (origin_x - primary_origin[0], origin_y - primary_origin[1])
            normalized_end = (normalized_origin[0] + width, normalized_origin[1] + height)
            selected = None
            best_area = 0
            selected_dpi = display_geometry.dpi
            for output_id, x, y, output_width, output_height, _mmw, _mmh in active:
                monitor = next((entry for entry in display_geometry.topology
                                if entry.handle == output_id), None)
                if monitor is None:
                    continue
                area = max(0, min(normalized_end[0], monitor.bounds[2])
                           - max(normalized_origin[0], monitor.bounds[0])) * max(
                               0, min(normalized_end[1], monitor.bounds[3])
                               - max(normalized_origin[1], monitor.bounds[1]))
                if area > best_area:
                    selected, best_area = (output_id, monitor), area
                    if type(_mmw) is int and _mmw > 0:
                        selected_dpi = max(
                            1, min(960, round(output_width * 25.4 / _mmw)),
                        )
            if selected is None:
                return None
            dpi = display_geometry.dpi
            from shadowplayer_worker.devices.window_geometry import make_window_geometry

            window_geometry = make_window_geometry(
                (width, height), normalized_origin, normalized_end, selected_dpi,
                selected[0], selected[1].bounds, display_geometry.topology,
            )
            return {
                "handle": handle,
                "pid": pid,
                "thread": handle,
                "title": title,
                "kind": class_name,
                "size": (width, height),
                "geometry": window_geometry,
                "depth": int(geometry.depth),
                "visual": int(attributes.visual),
            }
        except Exception:
            return None

    def _window_path_to_root(self, handle: int) -> tuple[int, ...] | None:
        return self._bounded_window_path_to_root(handle, MAX_TREE_DEPTH)

    def _registered_canvas_path_to_root(self, handle: int) -> tuple[int, ...] | None:
        path = self._bounded_window_path_to_root(handle, MAX_REGISTERED_CANVAS_DEPTH)
        if path is None:
            return None
        clients = tuple(client for client in self._registered_application_windows
                        if client in path[1:-1])
        if len(clients) != 1 or not self._application_window_is_current(clients[0]):
            return None
        return path

    def _bounded_window_path_to_root(self, handle: int, max_depth: int) -> tuple[int, ...] | None:
        try:
            if type(handle) is not int or handle <= 0 or handle == self._root_id:
                return None
            path = []
            current_id = handle
            for _ in range(max_depth):
                if current_id in path:
                    return None
                path.append(current_id)
                if current_id == self._root_id:
                    return tuple(path)
                parent = self._window(current_id).query_tree().parent
                parent_id = self._resource_id(parent)
                if parent_id is None:
                    return None
                current_id = parent_id
            return None
        except Exception:
            return None

    def _net_client_ids(self) -> set[int] | None:
        try:
            atom = self._display.intern_atom("_NET_CLIENT_LIST_STACKING", only_if_exists=True)
            if not atom:
                return None
            prop = self._root.get_full_property(atom, self._X.AnyPropertyType)
            values = getattr(prop, "value", None)
            if (prop is None or getattr(prop, "property_type", None) != self._Xatom.WINDOW
                    or getattr(prop, "format", None) != 32 or values is None
                    or len(values) > MAX_WINDOW_CANDIDATES):
                return None
            return {int(value) for value in values if int(value) > 0}
        except Exception:
            return None

    def _application_window_is_current(self, handle: int) -> bool:
        try:
            window = self._window(handle)
            attributes = window.get_attributes()
            pid = self._window_pid(window)
            return (
                getattr(attributes, "map_state", None) == self._X.IsViewable
                and not getattr(attributes, "override_redirect", False)
                and self._window_class(window) in APPLICATION_WINDOW_CLASSES
                and self._window_title(window) in APPLICATION_WINDOW_TITLES
                and pid == os.getpid()
            )
        except Exception:
            return False

    def register_application_window(self, handle: int) -> bool:
        """Register a Tk toplevel client after checking its X11 parent chain."""
        self._registration_failure = "path"
        try:
            path = self._window_path_to_root(handle)
            if path is None:
                return False
            matches = []
            viewable_seen = class_seen = False
            for index, candidate_id in enumerate(path[:-1]):
                candidate = self._window(candidate_id)
                attributes = candidate.get_attributes()
                if (getattr(attributes, "map_state", None) != self._X.IsViewable
                        or getattr(attributes, "override_redirect", False)):
                    continue
                viewable_seen = True
                if self._window_class(candidate) not in APPLICATION_WINDOW_CLASSES:
                    continue
                class_seen = True
                if self._window_title(candidate) not in APPLICATION_WINDOW_TITLES:
                    continue
                matches.append((index, candidate_id, candidate))
            if not matches:
                self._registration_failure = (
                    "title" if class_seen else "class" if viewable_seen else "visibility"
                )
                return False
            direct = tuple(match for match in matches if match[0] == 0)
            ancestors = tuple(match for match in matches if match[0] > 0)
            if len(direct) > 1:
                self._registration_failure = "ambiguous"
                return False
            if direct:
                _index, client_id, window = direct[0]
            else:
                self._registration_failure = "client_list"
                selected = None
                for attempt in range(3):
                    client_ids = self._net_client_ids()
                    proven = tuple(match for match in ancestors
                                   if client_ids is not None and match[1] in client_ids)
                    if len(proven) > 1:
                        self._registration_failure = "ambiguous"
                        return False
                    if proven:
                        selected = proven[0]
                        break
                    if attempt < 2:
                        self._display.sync()
                if selected is None:
                    return False
                _index, client_id, window = selected
            self._registration_failure = "pid"
            atom = self._display.intern_atom("_NET_WM_PID", only_if_exists=False)
            prop = window.get_full_property(atom, self._X.AnyPropertyType)
            if prop is not None:
                values = getattr(prop, "value", None)
                if (getattr(prop, "property_type", None) != self._Xatom.CARDINAL
                        or getattr(prop, "format", None) != 32 or values is None
                        or len(values) != 1 or int(values[0]) != os.getpid()):
                    return False
            else:
                window.change_property(atom, self._Xatom.CARDINAL, 32, [os.getpid()])
                self._display.sync()
            self._registration_failure = "verification"
            if not self._application_window_is_current(client_id):
                return False
            self._registered_application_windows.add(client_id)
            self._registration_failure = "none"
            return True
        except Exception:
            self._registration_failure = "exception"
            return False


    def _capture_canvas_under_registered_app(self, handle: int, size: tuple[int, int]):
        if (type(size) is not tuple or size != (480, 300)
                or type(handle) is not int or handle <= 0):
            return None
        path = self._registered_canvas_path_to_root(handle)
        if path is None or len(path) < 3:
            return None
        app_clients = tuple(
            client_id for client_id in self._registered_application_windows
            if client_id in path[1:-1]
        )
        if len(app_clients) != 1:
            return None
        app_client = app_clients[0]
        if not self._application_window_is_current(app_client):
            return None
        window = self._window(handle)
        attributes = window.get_attributes()
        geometry = window.get_geometry()
        if (getattr(attributes, "map_state", None) != self._X.IsViewable
                or getattr(attributes, "override_redirect", False)
                or (int(geometry.width), int(geometry.height)) != size):
            return None
        try:
            origin = self._absolute_origin(window, max_depth=MAX_REGISTERED_CANVAS_DEPTH)
        except Exception:
            return None
        pixmap = self._name_window_pixmap(window, size)
        if pixmap is not None:
            image = None
            try:
                try:
                    image = self._read_drawable_image(
                        pixmap, size, int(geometry.depth), int(attributes.visual),
                    )
                except Exception:
                    image = None
                if image is not None:
                    if not self._canvas_capture_is_current(
                            handle, path, app_client, size, origin):
                        return None
                    result, image = image, None
                    return result
            finally:
                if image is not None:
                    image.close()
                try:
                    pixmap.free()
                except Exception:
                    pass
        if (is_wayland_session()
                or not self._stacking_uncovered(
                    handle, (0, 0, *size), *size, registered_canvas_path=path)):
            return None
        image = None
        try:
            image = self._read_drawable_image(
                window, size, int(geometry.depth), int(attributes.visual),
            )
            if (not self._canvas_capture_is_current(handle, path, app_client, size, origin)
                    or not self._stacking_uncovered(
                        handle, (0, 0, *size), *size, registered_canvas_path=path)):
                return None
            result, image = image, None
            return result
        except Exception:
            return None
        finally:
            if image is not None:
                image.close()

    def _canvas_capture_is_current(self, handle, path, app_client, size, origin) -> bool:
        try:
            window = self._window(handle)
            attributes = window.get_attributes()
            geometry = window.get_geometry()
            return (
                self._registered_canvas_path_to_root(handle) == path
                and self._application_window_is_current(app_client)
                and getattr(attributes, "map_state", None) == self._X.IsViewable
                and not getattr(attributes, "override_redirect", False)
                and (int(geometry.width), int(geometry.height)) == size
                and self._absolute_origin(window, max_depth=MAX_REGISTERED_CANVAS_DEPTH) == origin
            )
        except Exception:
            return False

    def capture_canvas(self, handle: int, size: tuple[int, int]):
        """Read only an exact embedded Canvas under a registered app client."""
        self._check_open()
        try:
            return self._capture_canvas_under_registered_app(handle, size)
        except Exception:
            return None

    def window_ids(self) -> tuple[int, ...]:
        self._check_open()
        atom = self._display.intern_atom("_NET_CLIENT_LIST_STACKING", only_if_exists=True)
        if atom:
            try:
                prop = self._root.get_full_property(atom, self._X.AnyPropertyType)
                values = getattr(prop, "value", None)
                if prop is not None and getattr(prop, "format", None) == 32:
                    ids = tuple(value for value in values
                                if type(value) is int and value > 0)
                    if len(ids) <= MAX_WINDOW_CANDIDATES:
                        return tuple(dict.fromkeys(ids))
                    raise OSError("Too many X11 windows to select safely")
            except OSError:
                raise
            except Exception:
                pass
        result, pending = [], list(self._root.query_tree().children)
        visited = 0
        while pending:
            window = pending.pop()
            visited += 1
            if visited > MAX_TREE_NODES:
                raise OSError("The X11 window tree is too large to inspect safely")
            handle = self._resource_id(window)
            if handle is None or handle == self._root_id:
                continue
            if self._window_pid(window) is not None:
                result.append(handle)
                continue
            try:
                children = window.query_tree().children
            except Exception:
                continue
            if len(pending) + len(children) > MAX_TREE_NODES:
                raise OSError("The X11 window tree is too large to inspect safely")
            pending.extend(children)
        return tuple(dict.fromkeys(result[:MAX_WINDOW_CANDIDATES]))

    def foreground_pid(self) -> int:
        handle = self.foreground_window_id()
        if handle is None:
            return 0
        return self._window_pid(self._window(handle)) or 0

    def foreground_window_id(self) -> int | None:
        try:
            focus = self._display.get_input_focus().focus
            handle = self._resource_id(focus)
            if handle is None:
                return None
            current = self._window(handle)
            for _ in range(MAX_TREE_DEPTH):
                if self._window_pid(current) is not None:
                    return self._resource_id(current)
                parent = current.query_tree().parent
                if self._resource_id(parent) == self._root_id:
                    return None
                current = parent
            return None
        except Exception:
            return None

    def set_input_focus(self, handle: int) -> bool:
        try:
            details = self.window_details(handle)
            if details is None:
                return False
            # OpenAI-Codex_SourceCode03: bind the focus request to the verified window.
            focus_error = False

            def on_error(_failure, _request):
                nonlocal focus_error
                focus_error = True
                return True

            self._display.set_input_focus(
                focus=self._window(handle), revert_to=self._X.RevertToParent,
                time=self._X.CurrentTime, onerror=on_error,
            )
            self._display.sync()
            return not focus_error and self.foreground_window_id() == handle
        except Exception:
            return False

    def send_key_event(self, handle: int, direction: str, pressed: bool) -> bool:
        if type(pressed) is not bool or direction not in ("up", "down", "left", "right"):
            return False
        try:
            from Xlib import XK, protocol

            details = self.window_details(handle)
            if details is None:
                return False
            keysym = {
                "up": XK.XK_Up,
                "down": XK.XK_Down,
                "left": XK.XK_Left,
                "right": XK.XK_Right,
            }[direction]
            keycode = self._display.keysym_to_keycode(keysym)
            if type(keycode) is not int or keycode <= 0:
                return False
            event_type = protocol.event.KeyPress if pressed else protocol.event.KeyRelease
            focus = self._window(handle)
            event = event_type(
                detail=keycode,
                time=self._X.CurrentTime,
                root=self._root,
                window=focus,
                child=self._X.NONE,
                root_x=0,
                root_y=0,
                event_x=0,
                event_y=0,
                state=0,
                same_screen=1,
            )
            if self.foreground_window_id() != handle:
                return False
            focus.send_event(event, propagate=False, event_mask=0)
            self._display.sync()
            return self.window_details(handle) is not None
        except Exception:
            return False

    def process_is_descendant(self, pid: int, parent_pid: int) -> bool:
        if (type(pid) is not int or pid <= 0 or type(parent_pid) is not int
                or parent_pid <= 0 or pid == parent_pid):
            return False
        visited = set()
        current = pid
        for _ in range(64):
            if current in visited or current <= 1:
                return False
            visited.add(current)
            try:
                with open(f"/proc/{current}/status", "rt", encoding="ascii", errors="strict") as stream:
                    parent_line = next(
                        (line for line in stream if line.startswith("PPid:")), None,
                    )
                if parent_line is None:
                    return False
                next_pid = int(parent_line.partition(":")[2].strip())
            except (OSError, ValueError, UnicodeError):
                return False
            if next_pid == parent_pid:
                return True
            current = next_pid
        return False

    def capture_window(self, handle: int, size: tuple[int, int], *, allow_current: bool = False):
        self._check_open()
        if (type(size) is not tuple or len(size) != 2
                or any(type(value) is not int or value <= 0 for value in size)
                or size[0] * size[1] > MAX_CAPTURE_PIXELS):
            raise ValueError("The selected X11 window size is invalid")
        window = self._window(handle)
        details = self.window_details(handle, allow_current=allow_current)
        if details is None or details["size"] != size:
            raise OSError("The selected X11 window changed")
        pixmap = self._name_window_pixmap(window, size)
        if pixmap is not None:
            try:
                return self._capture_named_pixmap_image(
                    pixmap, handle, size, details, allow_current,
                )
            except Exception:
                current = self.window_details(handle, allow_current=allow_current)
                if current != details or is_wayland_session():
                    raise OSError("The selected X11 window could not be captured") from None
            finally:
                try:
                    pixmap.free()
                except Exception:
                    pass
        if is_wayland_session():
            raise OSError("The selected X11 window could not be captured")
        return self._capture_visible_window(window, handle, size, details, allow_current)

    def _capture_named_pixmap_image(self, pixmap, handle, size, details, allow_current):
        image = self._read_drawable_image(pixmap, size, details["depth"], details["visual"])
        try:
            current = self.window_details(handle, allow_current=allow_current)
            if current != details:
                raise OSError("The selected X11 window changed during capture")
            result, image = image, None
            return result
        finally:
            if image is not None:
                image.close()

    def _capture_visible_window(self, window, handle, size, details, allow_current):
        rectangle = (0, 0, size[0], size[1])
        if (is_wayland_session()
                or not self._scope_uncovered(
                    handle, rectangle, (), allow_current=allow_current,
                )):
            raise OSError("The selected X11 window is covered or cannot be verified")
        image = None
        try:
            image = self._read_drawable_image(
                window, size, details["depth"], details["visual"],
            )
            current = self.window_details(handle, allow_current=allow_current)
            if (current != details
                    or not self._scope_uncovered(
                        handle, rectangle, (), allow_current=allow_current,
                    )):
                raise OSError("The selected X11 window changed or became covered")
            result, image = image, None
            return result
        except Exception:
            raise OSError("The selected X11 window could not be captured") from None
        finally:
            if image is not None:
                image.close()

    def _read_drawable_image(self, drawable, size, depth, visual):
        reply = drawable.get_image(0, 0, size[0], size[1], self._X.ZPixmap, 0xFFFFFFFF)
        if reply is None or not isinstance(getattr(reply, "data", None), (bytes, bytearray)):
            raise OSError("The X11 drawable did not return pixels")
        return self._decode_image(bytes(reply.data), size, depth, visual)

    def capture_region(self, box: tuple[int, int, int, int]):
        self._check_open()
        if is_wayland_session():
            raise PermissionError("X11 screen-region capture is disabled in a Wayland session")
        if (type(box) is not tuple or len(box) != 4
                or any(type(value) is not int for value in box)):
            raise ValueError("The selected X11 region must use integer bounds")
        left, top, right, bottom = box
        geometry, origin, _active = self._geometry_snapshot()
        width, height = right - left, bottom - top
        if (not (0 <= left < right <= geometry.primary_size[0]
                 and 0 <= top < bottom <= geometry.primary_size[1])
                or width * height > MAX_CAPTURE_PIXELS):
            raise ValueError("The selected X11 region is outside the authorized primary monitor")
        root_x, root_y = left + origin[0], top + origin[1]
        reply = self._root.get_image(
            root_x, root_y, width, height, self._X.ZPixmap, 0xFFFFFFFF,
        )
        if reply is None or not isinstance(getattr(reply, "data", None), (bytes, bytearray)):
            raise OSError("The selected X11 region did not return pixels")
        root_geometry = self._root.get_geometry()
        return self._decode_image(
            bytes(reply.data), (width, height), int(root_geometry.depth),
            int(self._display.screen().root_visual),
        )

    def scope_uncovered(self, handle: int, source_rect, masks=()) -> bool:
        if is_wayland_session():
            return False
        return self._scope_uncovered(handle, source_rect, masks)

    def _scope_uncovered(self, handle: int, source_rect, masks=(), *, allow_current=False) -> bool:
        try:
            details = self.window_details(handle, allow_current=allow_current)
            if details is None:
                return False
            width, height = details["size"]
            if not self._stacking_uncovered(handle, source_rect, width, height, masks):
                return False
            return self.window_details(handle, allow_current=allow_current) == details
        except Exception:
            return False

    def _stacking_uncovered(self, handle: int, source_rect, width: int, height: int,
                            masks=(), *, registered_canvas_path=None) -> bool:
        try:
            rect = self._validated_rect(source_rect, width, height)
            validated_masks = tuple(
                self._validated_rect(mask, width, height) for mask in masks
            )
            if len(validated_masks) > 64:
                return False
            max_depth = MAX_TREE_DEPTH
            if registered_canvas_path is not None:
                if self._registered_canvas_path_to_root(handle) != registered_canvas_path:
                    return False
                max_depth = MAX_REGISTERED_CANVAS_DEPTH
            target = self._window(handle)
            target_x, target_y = self._absolute_origin(target, max_depth=max_depth)
            target_root_rect = (
                target_x + rect[0], target_y + rect[1],
                target_x + rect[2], target_y + rect[3],
            )
            chain = []
            current = target
            for _ in range(max_depth):
                if registered_canvas_path is not None:
                    if (len(chain) >= len(registered_canvas_path) - 1
                            or self._resource_id(current) != registered_canvas_path[len(chain)]):
                        return False
                chain.append(current)
                parent = current.query_tree().parent
                if self._resource_id(parent) == self._root_id:
                    if (registered_canvas_path is not None
                            and len(chain) != len(registered_canvas_path) - 1):
                        return False
                    break
                current = parent
            else:
                return False
            checked_nodes = 0
            for node in reversed(chain):
                parent = node.query_tree().parent
                siblings = parent.query_tree().children
                if registered_canvas_path is not None:
                    checked_nodes += len(siblings)
                    if checked_nodes > MAX_TREE_NODES:
                        return False
                node_id = self._resource_id(node)
                position = next((index for index, value in enumerate(siblings)
                                 if self._resource_id(value) == node_id), None)
                if position is None:
                    return False
                for sibling in siblings[position + 1:]:
                    if not self._viewable(sibling):
                        continue
                    sibling_rect = self._window_root_rect(sibling, max_depth=max_depth)
                    overlap = (
                        max(target_root_rect[0], sibling_rect[0]),
                        max(target_root_rect[1], sibling_rect[1]),
                        min(target_root_rect[2], sibling_rect[2]),
                        min(target_root_rect[3], sibling_rect[3]),
                    )
                    if overlap[0] >= overlap[2] or overlap[1] >= overlap[3]:
                        continue
                    local_overlap = (
                        overlap[0] - target_x, overlap[1] - target_y,
                        overlap[2] - target_x, overlap[3] - target_y,
                    )
                    if not self._rectangle_covered(local_overlap, validated_masks):
                        return False
            return (registered_canvas_path is None
                    or self._registered_canvas_path_to_root(handle) == registered_canvas_path)
        except Exception:
            return False

    # OpenAI-Codex_SourceCode01
    def _name_window_pixmap(self, window, expected_size):
        if not self._display.has_extension("Composite"):
            return None
        window_id = self._resource_id(window)
        owner = window.display
        if window_id is None or owner is not self._display.display:
            raise OSError("The selected X11 window is not on this connection")
        opcode = owner.get_extension_major(self._composite.extname)
        naming_error = None
        expected_error = False

        def on_error(failure, request):
            nonlocal naming_error, expected_error
            naming_error = failure
            expected_error = (
                type(request) is self._composite.NameWindowPixmap
                and failure.sequence_number == request._serial
                and failure.major_opcode == opcode and failure.minor_opcode == 6  # NameWindowPixmap
                and (failure.code == self._X.BadMatch
                     or (failure.code == self._X.BadWindow
                         and self._resource_id(failure.resource_id) == window_id))
            )
            # A false return leaves the usual Xlib handler responsible for the error.
            return expected_error

        name_pixmap = getattr(window, "composite_name_window_pixmap", None)
        if callable(name_pixmap):
            pixmap = name_pixmap(onerror=on_error)
        else:
            name_pixmap = getattr(self._composite, "name_window_pixmap", None)
            if not callable(name_pixmap):
                return None
            pixmap = name_pixmap(window, onerror=on_error)
        identifier = self._resource_id(pixmap)
        if (identifier is None or pixmap.display is not owner or pixmap.owner != 1):
            raise OSError("The X11 Pixmap ownership could not be verified")
        # NameWindowPixmap has no reply. Wait for errors before querying or freeing the Pixmap.
        try:
            self._display.sync()
        except Exception:
            raise OSError("The X11 Pixmap naming result could not be verified") from None
        if naming_error is not None:
            if not expected_error:
                raise OSError("The X11 Pixmap could not be named safely")
            # The server did not create this Pixmap. Return only its client-side reservation.
            owner.free_resource_id(identifier)
            if naming_error.code == self._X.BadMatch:
                return None
            raise OSError("The selected X11 window changed during Pixmap naming")

        accepted = False
        try:
            geometry = pixmap.get_geometry()
            if (int(geometry.width), int(geometry.height)) != expected_size:
                return None
            accepted = True
            return pixmap
        except Exception:
            return None
        finally:
            if not accepted:
                try:
                    pixmap.free()
                except Exception:
                    pass
    def _decode_image(self, data: bytes, size, depth: int, visual_id: int):
        from PIL import Image

        width, height = size
        if width * height > MAX_CAPTURE_PIXELS:
            raise ValueError("The X11 image exceeds the capture limit")
        setup = self._display.display.info
        pixmap_format = next((entry for entry in setup.pixmap_formats
                              if entry.depth == depth), None)
        screen = self._display.screen()
        visual = next((entry for depth_info in screen.allowed_depths
                       for entry in depth_info.visuals
                       if entry.visual_id == visual_id), None)
        if (pixmap_format is None or visual is None
                or getattr(visual, "visual_class", None) != self._X.TrueColor):
            raise OSError("The X11 window pixel format is unsupported")
        bits = int(pixmap_format.bits_per_pixel)
        padding = int(pixmap_format.scanline_pad)
        if bits not in (16, 24, 32) or padding not in (8, 16, 32, 64):
            raise OSError("The X11 window pixel format is unsupported")
        stride = ((width * bits + padding - 1) // padding) * (padding // 8)
        if len(data) != stride * height:
            raise OSError("The X11 window pixel buffer has an invalid size")
        red_mask, green_mask, blue_mask = (
            int(visual.red_mask), int(visual.green_mask), int(visual.blue_mask),
        )
        if not red_mask or not green_mask or not blue_mask:
            raise OSError("The X11 window colour channels are unavailable")
        if setup.image_byte_order not in (self._X.LSBFirst, self._X.MSBFirst):
            raise OSError("The X11 window pixel byte order is unsupported")
        order = "little" if setup.image_byte_order == self._X.LSBFirst else "big"
        if bits == 32 and (red_mask, green_mask, blue_mask) == (0xFF0000, 0x00FF00, 0x0000FF):
            raw_mode = "BGRX" if order == "little" else "XRGB"
            return Image.frombytes("RGB", size, data, "raw", raw_mode, stride, 1)
        if bits == 24 and (red_mask, green_mask, blue_mask) == (0xFF0000, 0x00FF00, 0x0000FF):
            raw_mode = "BGR" if order == "little" else "RGB"
            return Image.frombytes("RGB", size, data, "raw", raw_mode, stride, 1)
        bytes_per_pixel = bits // 8

        def channel(pixel: int, mask: int) -> int:
            shift = (mask & -mask).bit_length() - 1
            maximum = mask >> shift
            return ((pixel & mask) >> shift) * 255 // maximum

        converted = bytearray(width * height * 3)
        output = 0
        for row in range(height):
            start = row * stride
            for column in range(width):
                offset = start + column * bytes_per_pixel
                pixel = int.from_bytes(data[offset:offset + bytes_per_pixel], order)
                converted[output:output + 3] = bytes((
                    channel(pixel, red_mask), channel(pixel, green_mask),
                    channel(pixel, blue_mask),
                ))
                output += 3
        return Image.frombytes("RGB", size, bytes(converted))

    def _window_pid(self, window) -> int | None:
        try:
            atom = self._display.intern_atom("_NET_WM_PID", only_if_exists=True)
            if not atom:
                return None
            prop = window.get_full_property(atom, self._Xatom.CARDINAL)
            values = getattr(prop, "value", None)
            if (prop is None or getattr(prop, "format", None) != 32
                    or values is None or len(values) != 1):
                return None
            pid = int(values[0])
            return pid if pid > 0 else None
        except Exception:
            return None

    def _window_is_desktop_or_dock(self, window) -> bool:
        try:
            atom = self._display.intern_atom("_NET_WM_WINDOW_TYPE", only_if_exists=True)
            if not atom:
                return False
            prop = window.get_full_property(atom, self._X.AnyPropertyType)
            if prop is None:
                return False
            values = getattr(prop, "value", None)
            if (getattr(prop, "property_type", None) != self._Xatom.ATOM
                    or getattr(prop, "format", None) != 32 or values is None
                    or not values or len(values) > 16):
                return True
            forbidden = {
                self._display.intern_atom(name, only_if_exists=False)
                for name in FORBIDDEN_WINDOW_TYPES
            }
            return any(int(value) in forbidden for value in values)
        except Exception:
            return True

    def _window_title(self, window) -> str:
        try:
            atom = self._display.intern_atom("_NET_WM_NAME", only_if_exists=True)
            utf8 = self._display.intern_atom("UTF8_STRING", only_if_exists=True)
            prop = window.get_full_property(atom, utf8) if atom and utf8 else None
            raw = bytes(prop.value) if prop is not None else b""
            title = raw.decode("utf-8", "strict") if raw else window.get_wm_name()
            if isinstance(title, bytes):
                title = title.decode("utf-8", "strict")
            if not isinstance(title, str):
                return ""
            title = " ".join(title.split())
            return title[:160] if title else ""
        except Exception:
            return ""

    def _window_class(self, window) -> str:
        try:
            values = window.get_wm_class()
            if not isinstance(values, (tuple, list)) or len(values) != 2:
                return ""
            value = values[-1]
            if isinstance(value, bytes):
                value = value.decode("utf-8", "strict")
            if not isinstance(value, str):
                return ""
            return value if len(value) <= 120 else ""
        except Exception:
            return ""

    @staticmethod
    def _same_user_process(pid: int) -> bool:
        try:
            return os.stat(f"/proc/{pid}").st_uid == os.getuid()
        except (OSError, ValueError):
            return False

    def _absolute_origin(self, window, *, max_depth=MAX_TREE_DEPTH) -> tuple[int, int]:
        x = y = 0
        current = window
        for _ in range(max_depth):
            geometry = current.get_geometry()
            x += int(geometry.x)
            y += int(geometry.y)
            parent = current.query_tree().parent
            if self._resource_id(parent) == self._root_id:
                return x, y
            if self._resource_id(parent) is None:
                break
            current = parent
        raise OSError("The X11 window origin could not be verified")

    def _window_root_rect(self, window, *, max_depth=MAX_TREE_DEPTH) -> tuple[int, int, int, int]:
        x, y = self._absolute_origin(window, max_depth=max_depth)
        geometry = window.get_geometry()
        return x, y, x + int(geometry.width), y + int(geometry.height)

    def _viewable(self, window) -> bool:
        try:
            return window.get_attributes().map_state == self._X.IsViewable
        except Exception:
            return False

    @staticmethod
    def _validated_rect(value, width: int, height: int) -> tuple[int, int, int, int]:
        if (type(value) not in (tuple, list) or len(value) != 4
                or any(type(item) is not int for item in value)):
            raise ValueError("The X11 source rectangle is invalid")
        left, top, right, bottom = value
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError("The X11 source rectangle is outside the client area")
        return left, top, right, bottom

    @staticmethod
    def _rectangle_covered(rect, masks) -> bool:
        left, top, right, bottom = rect
        xs = {left, right}
        ys = {top, bottom}
        clipped = []
        for mx1, my1, mx2, my2 in masks:
            x1, y1, x2, y2 = max(left, mx1), max(top, my1), min(right, mx2), min(bottom, my2)
            if x1 < x2 and y1 < y2:
                clipped.append((x1, y1, x2, y2))
                xs.update((x1, x2))
                ys.update((y1, y2))
        sorted_x, sorted_y = sorted(xs), sorted(ys)
        for y1, y2 in zip(sorted_y, sorted_y[1:]):
            for x1, x2 in zip(sorted_x, sorted_x[1:]):
                if any(mx1 <= x1 and my1 <= y1 and mx2 >= x2 and my2 >= y2
                       for mx1, my1, mx2, my2 in clipped):
                    continue
                return False
        return True
# Signature: OpenAI-Codex_LinuxCore

# Signature: OpenAI-Codex_SC01

# Signature: OpenAI-Codex_SC01

# Signature: OpenAI-Codex_DualFix03_SC01
# Signature: OpenAI-Codex_DualFix04_SC01
