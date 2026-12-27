"""Bounded X11/XWayland file-drop target for Learning data. OpenAI-Codex_LinuxData."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import re
import sys
from time import monotonic
from urllib.parse import unquote, urlsplit


_MAX_URI_LIST_BYTES = 1024 * 1024
_MAX_URI_COUNT = 128
_MAX_URI_LENGTH = 16 * 1024
_XDND_VERSION = 5
_SELECTION_TIMEOUT_SECONDS = 5


def file_uri_list_to_paths(payload: bytes) -> tuple[PurePosixPath, ...]:
    """Decode only bounded local file URIs from an XdndSelection payload."""
    if type(payload) is not bytes or not payload or len(payload) > _MAX_URI_LIST_BYTES:
        raise ValueError("The local file drop is invalid or too large")
    try:
        text = payload.decode("ascii", errors="strict")
    except UnicodeError as error:
        raise ValueError("The local file drop is not a valid URI list") from error
    if "\r" in text.replace("\r\n", ""):
        raise ValueError("The local file drop has invalid line endings")

    paths = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if not line or line.startswith("#"):
            continue
        if (len(line) > _MAX_URI_LENGTH or line != line.strip()
                or any(ord(character) < 0x20 or ord(character) == 0x7f for character in line)
                or re.search(r"%(?![0-9A-Fa-f]{2})", line)):
            raise ValueError("The local file drop contains an invalid URI")
        try:
            parsed = urlsplit(line)
            if (parsed.scheme.casefold() != "file"
                    or parsed.netloc.casefold() not in ("", "localhost")
                    or parsed.query or parsed.fragment or not parsed.path.startswith("/")):
                raise ValueError
            decoded = unquote(parsed.path, encoding="utf-8", errors="strict")
            path = PurePosixPath(decoded)
            if "\x00" in decoded or not path.is_absolute():
                raise ValueError
        except (UnicodeError, TypeError, ValueError) as error:
            raise ValueError("The local file drop contains a non-local or invalid URI") from error
        paths.append(path)
        if len(paths) > _MAX_URI_COUNT:
            raise ValueError("The local file drop contains too many paths")
    if not paths:
        raise ValueError("Drop one or more local files or folders")
    return tuple(paths)


@dataclass(frozen=True)
class _DropRequest:
    source: int
    timestamp: int
    selection_deadline: float


class _XdndProtocol:
    """Small state machine for the Xdnd v3+ copy and URI-list contract."""

    def __init__(self, *, target_window, xdnd_status, xdnd_finished,
                 xdnd_selection, uri_list_atom, copy_action_atom,
                 send_message, convert_selection, dispatch_paths, report_error=None):
        self.target_window = target_window
        self.xdnd_status = xdnd_status
        self.xdnd_finished = xdnd_finished
        self.xdnd_selection = xdnd_selection
        self.uri_list_atom = uri_list_atom
        self.copy_action_atom = copy_action_atom
        self.send_message = send_message
        self.convert_selection = convert_selection
        self.dispatch_paths = dispatch_paths
        self.report_error = report_error
        self._request = None
        self._dispatching = False
        self._closed = False
        self._reset_hover()

    @property
    def busy(self):
        return self._request is not None

    def _reset_hover(self):
        self.source = None
        self._supports_uri_list = False
        self._offered_actions = ()
        self._position_accepted = False
        self._position_timestamp = 0
        self._hover_blocked = False

    # OpenAI-Codex_SourceCode02: Tk can dispatch another drag during import confirmation.
    def enter(self, source, version, offered_types, offered_actions=()):
        if self._closed or (self.busy and source == self._request.source):
            return False
        self._reset_hover()
        if (type(source) is not int or source <= 0 or type(version) is not int
                or version < 3 or type(offered_types) not in (tuple, list)
                or type(offered_actions) not in (tuple, list)):
            return False
        if (any(type(atom) is not int or atom < 0 for atom in offered_types)
                or any(type(atom) is not int or atom < 0 for atom in offered_actions)):
            return False
        self.source = source
        self._hover_blocked = self.busy
        self._supports_uri_list = self.uri_list_atom in offered_types
        self._offered_actions = tuple(offered_actions)
        return not self._hover_blocked and self._supports_uri_list

    def position(self, source, action, *, timestamp=0):
        if self._closed or self.source is None or source != self.source:
            return False
        copy_available = action == self.copy_action_atom or self.copy_action_atom in self._offered_actions
        accepted = not self._hover_blocked and self._supports_uri_list and copy_available
        self._position_accepted = accepted
        if accepted and type(timestamp) is int and 0 < timestamp <= 0xffffffff:
            self._position_timestamp = timestamp
        self.send_message(
            source, self.xdnd_status,
            (self.target_window, int(accepted), 0, 0,
             self.copy_action_atom if accepted else 0),
        )
        return accepted

    def leave(self, source):
        if self.source == source:
            self._reset_hover()

    def drop(self, source, timestamp):
        if self._closed or self.source is None or source != self.source:
            return False
        if self._hover_blocked:
            self._reset_hover()
            self._send_finished(source, False)
            return False
        if not self._position_accepted:
            return False
        if type(timestamp) is int and timestamp == 0:
            timestamp = self._position_timestamp
        self._reset_hover()
        if type(timestamp) is not int or not 0 < timestamp <= 0xffffffff:
            self._send_finished(source, False)
            return False
        request = _DropRequest(source, timestamp, monotonic() + _SELECTION_TIMEOUT_SECONDS)
        self._request = request
        try:
            self.convert_selection(
                self.xdnd_selection, self.uri_list_atom, self.xdnd_selection, timestamp,
            )
        except Exception:
            self._finish(request, False)
            return False
        return self._request is request

    def expects_selection(self, selection, target, property_atom, timestamp):
        request = self._request
        return (request is not None and not self._dispatching
                and selection == self.xdnd_selection and target == self.uri_list_atom
                and property_atom in (0, self.xdnd_selection) and timestamp == request.timestamp)

    def selection_notify(self, selection, target, property_atom, payload, *, timestamp):
        if not self.expects_selection(selection, target, property_atom, timestamp):
            return False
        request = self._request
        accepted = False
        self._dispatching = True
        try:
            try:
                if property_atom == 0:
                    raise ValueError("The X11 source did not provide a selection")
                accepted = self.dispatch_paths(file_uri_list_to_paths(payload)) is True
            except Exception:
                if self._request is request and self.report_error is not None:
                    self.report_error("The X11 drop was rejected; no workspace files were changed.")
        finally:
            self._dispatching = False
            completed = self._finish(request, accepted)
        return completed and accepted

    def expire_selection(self):
        request = self._request
        if request is not None and not self._dispatching and monotonic() >= request.selection_deadline:
            self._finish(request, False)

    def close(self):
        self._closed = True
        self._reset_hover()
        request = self._request
        if request is not None:
            self._finish(request, False)

    def _finish(self, request, accepted):
        if self._request is not request:
            return False
        # Consume the reply before writing it so close and duplicate events
        # cannot send a second result for this request.
        self._request = None
        self._send_finished(request.source, accepted)
        return True

    def _send_finished(self, source, accepted):
        self.send_message(
            source, self.xdnd_finished,
            (self.target_window, int(accepted),
             self.copy_action_atom if accepted else 0, 0, 0),
        )


class _X11Backend:
    """Own one X11 connection and an input-only child target window."""

    def __init__(self, widget):
        if widget.tk.call("tk", "windowingsystem") != "x11":
            raise OSError("Tk is not using X11")
        from Xlib import X, Xatom, display, protocol

        self.X = X
        self.Xatom = Xatom
        self.protocol = protocol
        self.display = display.Display()
        self.window = None
        try:
            parent_id = int(widget.winfo_id())
            parent = self.display.create_resource_object("window", parent_id)
            width = max(1, int(widget.winfo_width()))
            height = max(1, int(widget.winfo_height()))
            self.window = parent.create_window(
                0, 0, width, height, border_width=0, depth=0,
                window_class=X.InputOnly, visual=0,
                event_mask=X.StructureNotifyMask,
            )
            self.window_id = int(self.window.id)
            self.window.map()
            self.display.sync()
        except BaseException:
            self.close()
            raise

    def intern_atom(self, name):
        return int(self.display.intern_atom(name, only_if_exists=False))

    def advertise(self, aware_atom, type_list_atom, uri_list_atom):
        self.window.change_property(
            aware_atom, self.Xatom.ATOM, 32, [_XDND_VERSION], self.X.PropModeReplace,
        )
        self.window.change_property(
            type_list_atom, self.Xatom.ATOM, 32, [uri_list_atom], self.X.PropModeReplace,
        )
        self.display.flush()

    def configure(self, width, height):
        self.window.configure(x=0, y=0, width=max(1, int(width)), height=max(1, int(height)))
        self.display.flush()

    def send_message(self, recipient, client_type, data):
        message = self.protocol.event.ClientMessage(
            window=recipient, client_type=client_type, data=(32, list(data)),
        )
        target = self.display.create_resource_object("window", recipient)
        target.send_event(message, event_mask=0, propagate=False)
        self.display.flush()

    def convert_selection(self, selection, target, property_atom, timestamp):
        self.window.convert_selection(selection, target, property_atom, timestamp)
        self.display.flush()

    def type_list(self, source, property_atom):
        source_window = self.display.create_resource_object("window", source)
        value = source_window.get_property(property_atom, self.Xatom.ATOM, 0, 64, False)
        if (value is None or value.property_type != self.Xatom.ATOM
                or value.format != 32 or value.bytes_after):
            return ()
        return tuple(int(atom) for atom in value.value)

    def selection_payload(self, property_atom, expected_type):
        value = self.window.get_property(
            property_atom, self.X.AnyPropertyType, 0, (_MAX_URI_LIST_BYTES + 3) // 4, True,
        )
        if (value is None or value.property_type != expected_type or value.format != 8
                or value.bytes_after):
            return None
        payload = bytes(value.value)
        return payload if len(payload) <= _MAX_URI_LIST_BYTES else None

    def pending_events(self):
        return self.display.pending_events()

    def next_event(self):
        return self.display.next_event()

    def close(self):
        window, self.window = self.window, None
        display, self.display = self.display, None
        if window is not None:
            try:
                window.destroy()
            except Exception:
                pass
        if display is not None:
            try:
                display.close()
            except Exception:
                pass


class LinuxXdndTarget:
    """Accept bounded local file URI drops on one mapped Tk widget."""

    def __init__(self, widget, dispatch_paths, on_error=None, *, backend=None):
        self.widget = widget
        self.backend = backend or _X11Backend(widget)
        self._closed = False
        try:
            self._atoms = {
                name: self.backend.intern_atom(name)
                for name in (
                    "XdndAware", "XdndTypeList", "XdndActionList", "text/uri-list", "XdndEnter",
                    "XdndPosition", "XdndLeave", "XdndDrop", "XdndStatus",
                    "XdndFinished", "XdndSelection", "XdndActionCopy",
                )
            }
            self.backend.advertise(
                self._atoms["XdndAware"], self._atoms["XdndTypeList"],
                self._atoms["text/uri-list"],
            )
            self._state = _XdndProtocol(
                target_window=self.backend.window_id,
                xdnd_status=self._atoms["XdndStatus"],
                xdnd_finished=self._atoms["XdndFinished"],
                xdnd_selection=self._atoms["XdndSelection"],
                uri_list_atom=self._atoms["text/uri-list"],
                copy_action_atom=self._atoms["XdndActionCopy"],
                send_message=self.backend.send_message,
                convert_selection=self.backend.convert_selection,
                dispatch_paths=self._dispatch_native_paths(dispatch_paths),
                report_error=on_error,
            )
            self.configure()
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _dispatch_native_paths(dispatch_paths):
        def dispatch(paths):
            if sys.platform.startswith("linux"):
                paths = tuple(Path(path.as_posix()) for path in paths)
            return dispatch_paths(paths)

        return dispatch

    def configure(self):
        if not self._closed:
            self.backend.configure(self.widget.winfo_width(), self.widget.winfo_height())

    @staticmethod
    def _data32(event):
        data = getattr(event, "data", None)
        if type(data) is not tuple or len(data) != 2 or data[0] != 32:
            return None
        values = data[1]
        try:
            items = tuple(values)
        except TypeError:
            return None
        if len(items) != 5 or any(type(item) is not int or not 0 <= item <= 0xffffffff for item in items):
            return None
        return items

    def _client_message(self, event):
        values = self._data32(event)
        if values is None:
            return
        client_type = int(event.client_type)
        if client_type == self._atoms["XdndEnter"]:
            source, flags = values[0], values[1]
            version = (flags >> 24) & 0xff
            if source == 0 or version < 3 or self._state.busy:
                self._state.enter(source, version, ())
                return
            if flags & 1:
                offered = self.backend.type_list(source, self._atoms["XdndTypeList"])
            else:
                offered = tuple(atom for atom in values[2:5] if atom)
            actions = self.backend.type_list(source, self._atoms["XdndActionList"])
            self._state.enter(source, version, offered, actions)
        elif client_type == self._atoms["XdndPosition"]:
            self._state.position(values[0], values[4], timestamp=values[3])
        elif client_type == self._atoms["XdndLeave"]:
            self._state.leave(values[0])
        elif client_type == self._atoms["XdndDrop"]:
            self._state.drop(values[0], values[2])

    def _selection_notify(self, event):
        selection = int(event.selection)
        target = int(event.target)
        property_atom = int(event.property or 0)
        timestamp = int(event.time)
        if not self._state.expects_selection(selection, target, property_atom, timestamp):
            return
        payload = None
        if property_atom:
            try:
                payload = self.backend.selection_payload(property_atom, self._atoms["text/uri-list"])
            except Exception:
                pass
        self._state.selection_notify(selection, target, property_atom, payload, timestamp=timestamp)

    def poll(self):
        if self._closed:
            return
        self._state.expire_selection()
        for _ in range(64):
            if self._closed or not self.backend.pending_events():
                break
            event = self.backend.next_event()
            if event.type == self.backend.X.ClientMessage:
                window = getattr(event, "window", 0)
                if int(getattr(window, "id", window)) == self.backend.window_id:
                    self._client_message(event)
            elif event.type == self.backend.X.SelectionNotify:
                requestor = getattr(event, "requestor", 0)
                if int(getattr(requestor, "id", requestor)) == self.backend.window_id:
                    self._selection_notify(event)

    def close(self):
        if self._closed:
            return
        self._closed = True
        state = getattr(self, "_state", None)
        try:
            if state is not None:
                state.close()
        finally:
            self.backend.close()


# Signature: OpenAI-Codex_LinuxData
# Signature: OpenAI-Codex_LinuxCore
