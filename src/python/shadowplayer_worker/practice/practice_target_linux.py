"""X11/XWayland backend for the fixed first-party practice child.

The backend opens only its own non-input window. X11 and Tk dependencies are
loaded when the child starts, never when the package is imported.

OpenAI-Codex_LinuxPractice
"""

from __future__ import annotations

import importlib
import os
import select
import sys
import time


FRAME_SIZE = (480, 300)
# Tk title-cases the X11 WM_CLASS class component.
TK_PRACTICE_WINDOW_CLASS = "Shadowplayerpracticev1"
MAX_READ_BYTES = 513
MAPPING_TIMEOUT_SECONDS = 1.0
MAPPING_POLL_SECONDS = 0.01


class LinuxPracticeDependencyError(OSError):
    """A required Linux practice module could not be loaded."""


class LinuxPracticeDisplayError(OSError):
    """The authorized X11 display connection could not be opened."""


class LinuxPracticeWindowError(OSError):
    def __init__(self, code):
        super().__init__("Linux practice window could not be verified")
        self.code = code


class ShadowPlayerPracticeLinuxV1:
    """Provide the shared child protocol with one fixed non-activating X11 window."""

    def __init__(self, *, window_title, window_class_name, tk_module=None,
                 photo_factory=None, display_factory=None, x_module=None,
                 xatom_module=None, monotonic=time.monotonic, sleeper=time.sleep):
        if not sys.platform.startswith("linux"):
            raise OSError("The Linux practice target requires Linux")
        if (type(window_title) is not str or window_title != "ShadowPlayer Practice"
                or type(window_class_name) is not str
                or window_class_name != "ShadowPlayerPracticeV1"
                or not callable(monotonic) or not callable(sleeper)):
            raise OSError("The Linux practice target identity is invalid")

        injected = any(value is not None for value in (
            tk_module, photo_factory, display_factory, x_module, xatom_module,
            monotonic if monotonic is not time.monotonic else None,
            sleeper if sleeper is not time.sleep else None,
        ))
        try:
            if tk_module is None:
                tk_module = importlib.import_module("tkinter")
            if photo_factory is None:
                image_tk = importlib.import_module("PIL.ImageTk")
                photo_factory = image_tk.PhotoImage
            if (display_factory is None or x_module is None or xatom_module is None):
                x_display = importlib.import_module("Xlib.display")
                if display_factory is None:
                    display_factory = x_display.Display
                if x_module is None:
                    x_module = importlib.import_module("Xlib.X")
                if xatom_module is None:
                    xatom_module = importlib.import_module("Xlib.Xatom")
        except Exception:
            raise LinuxPracticeDependencyError("Linux practice dependencies are unavailable") from None

        self._tk = tk_module
        self._photo_factory = photo_factory
        try:
            self._display = display_factory()
        except Exception:
            raise LinuxPracticeDisplayError("Linux practice display is unavailable") from None
        self._x = x_module
        self._xatom = xatom_module
        self._monotonic = monotonic
        self._sleeper = sleeper
        self._window_title = window_title
        self._window_class_name = window_class_name
        self._root = None
        self._label = None
        self._photo = None
        self._xid = None
        self._tk_inner_xid = None
        self._window_binding = None
        self._closed = False
        self._opened = False
        self._display_closed = False
        self._real_native_backend = not injected

    def monotonic(self):
        value = self._monotonic()
        if type(value) not in (int, float):
            raise OSError("The Linux practice clock is unavailable")
        return float(value)

    @staticmethod
    def _query_xid(value):
        xid = value if type(value) is int else getattr(value, "id", None)
        if type(xid) is not int or not 0 < xid < (1 << 32):
            return None
        return xid

    def _same_tk_xid_prefix(self, first_xid, second_xid):
        try:
            connection = self._display.display
            resource_mask = connection.info.resource_id_mask
        except Exception:
            return False
        if (type(resource_mask) is not int or not 0 <= resource_mask < (1 << 32)
                or type(first_xid) is not int or type(second_xid) is not int):
            return False
        prefix_mask = ((1 << 32) - 1) ^ resource_mask
        return bool(prefix_mask and (first_xid & prefix_mask) == (second_xid & prefix_mask))

    def _window_is_viewable(self, window):
        try:
            attributes = window.get_attributes()
            geometry = window.get_geometry()
        except Exception:
            return False
        return (
            getattr(attributes, "map_state", None) == self._x.IsViewable
            and not getattr(attributes, "override_redirect", False)
            and type(getattr(geometry, "width", None)) is int
            and type(getattr(geometry, "height", None)) is int
            and (geometry.width, geometry.height) == FRAME_SIZE
        )

    def _has_window_identity(self, window):
        try:
            wm_class = window.get_wm_class()
            title = window.get_wm_name()
            if isinstance(title, bytes):
                title = title.decode("utf-8", "strict")
            if (not isinstance(wm_class, (tuple, list)) or len(wm_class) != 2
                    or not isinstance(title, str)):
                return False
            instance, class_name = wm_class
            if isinstance(instance, bytes):
                instance = instance.decode("ascii", "strict")
            if isinstance(class_name, bytes):
                class_name = class_name.decode("ascii", "strict")
            return (
                isinstance(instance, str) and bool(instance)
                and isinstance(class_name, str)
                and class_name in (self._window_class_name, TK_PRACTICE_WINDOW_CLASS)
                and title == self._window_title
            )
        except Exception:
            return False

    def _existing_pid_status(self, window):
        try:
            atom = self._display.intern_atom("_NET_WM_PID")
            property_value = window.get_full_property(atom, self._xatom.CARDINAL)
        except Exception:
            return False
        if property_value is None:
            return None
        try:
            values = tuple(property_value.value)
        except (AttributeError, TypeError):
            return False
        return (
            getattr(property_value, "property_type", None) == self._xatom.CARDINAL
            and type(getattr(property_value, "format", None)) is int
            and property_value.format == 32 and len(values) == 1
            and type(values[0]) is int and values[0] == os.getpid()
        )

    def _mapped_client_binding(self, inner_xid, *, require_pid=False):
        if type(inner_xid) is not int or not 0 < inner_xid < (1 << 32):
            return None
        try:
            inner = self._display.create_resource_object("window", inner_xid)
            inner_tree = inner.query_tree()
            root_xid = self._query_xid(inner_tree.root)
            parent_xid = self._query_xid(inner_tree.parent)
        except Exception:
            return None
        if (root_xid is None or parent_xid is None or inner_xid == root_xid
                or inner_xid == parent_xid or not self._window_is_viewable(inner)):
            return None

        if self._has_window_identity(inner):
            pid_status = self._existing_pid_status(inner)
            if pid_status is False or (require_pid and pid_status is not True):
                raise OSError("The Linux practice window identity could not be verified")
            return (inner_xid, root_xid, parent_xid, parent_xid)

        if (parent_xid == root_xid
                or not self._same_tk_xid_prefix(inner_xid, parent_xid)):
            return None
        try:
            wrapper = self._display.create_resource_object("window", parent_xid)
            wrapper_tree = wrapper.query_tree()
            wrapper_root_xid = self._query_xid(wrapper_tree.root)
            wrapper_parent_xid = self._query_xid(wrapper_tree.parent)
            children = tuple(self._query_xid(child) for child in wrapper_tree.children)
        except Exception:
            return None
        if (wrapper_root_xid != root_xid or wrapper_parent_xid is None
                or parent_xid == wrapper_root_xid or parent_xid == wrapper_parent_xid
                or inner_xid not in children or not self._window_is_viewable(wrapper)
                or not self._has_window_identity(wrapper)):
            return None
        pid_status = self._existing_pid_status(wrapper)
        if pid_status is False or (require_pid and pid_status is not True):
            raise OSError("The Linux practice window identity could not be verified")
        return (parent_xid, root_xid, parent_xid, wrapper_parent_xid)

    def _set_window_properties(self, inner_xid, client_xid):
        binding = self._mapped_client_binding(inner_xid)
        if binding is None or binding[0] != client_xid:
            raise OSError("The Linux practice window identity could not be verified")
        window = self._display.create_resource_object("window", client_xid)
        cardinal = self._xatom.CARDINAL
        replace = self._x.PropModeReplace
        window.change_property(
            self._display.intern_atom("_NET_WM_PID"), cardinal, 32,
            [os.getpid()], replace,
        )
        window.change_property(
            self._display.intern_atom("_NET_WM_USER_TIME"), cardinal, 32,
            [0], replace,
        )
        wm_hints = self._display.intern_atom("WM_HINTS")
        window.change_property(
            wm_hints, wm_hints, 32,
            [1, 0, 0, 0, 0, 0, 0, 0, 0], replace,
        )
        self._display.sync()

    def _wait_for_mapped_client(self, root, inner_xid):
        deadline = self.monotonic() + MAPPING_TIMEOUT_SECONDS
        while True:
            root.update_idletasks()
            root.update()
            if (self._closed or self._root is not root
                    or root.winfo_id() != inner_xid):
                raise OSError("The Linux practice window identity changed during mapping")
            binding = self._mapped_client_binding(inner_xid)
            if binding is not None:
                return binding
            remaining = deadline - self.monotonic()
            if remaining <= 0:
                raise OSError("The Linux practice window could not be mapped safely")
            self._sleeper(min(MAPPING_POLL_SECONDS, remaining))

    def _verify_window_binding(self, root):
        inner_xid = self._tk_inner_xid
        binding = self._window_binding
        if (type(inner_xid) is not int or root.winfo_id() != inner_xid
                or self._xid is None or type(binding) is not tuple
                or len(binding) != 4 or binding[0] != self._xid
                or self._mapped_client_binding(inner_xid, require_pid=True) != binding):
            raise OSError("The Linux practice window identity changed")
        return inner_xid

    def open(self, image):
        from PIL import Image

        if (self._closed or self._opened or self._root is not None or not isinstance(image, Image.Image)
                or image.size != FRAME_SIZE or image.mode not in ("RGB", "RGBA")):
            raise OSError("The Linux practice frame is invalid")
        try:
            root = self._tk.Tk(className=self._window_class_name)
        except Exception:
            self.close()
            raise LinuxPracticeWindowError("window_tk_error") from None
        self._root = root
        stage = "window_tk_error"
        try:
            root.withdraw()
            root.title(self._window_title)
            root.geometry(f"{FRAME_SIZE[0]}x{FRAME_SIZE[1]}")
            root.resizable(False, False)
            root.focusmodel("passive")
            root.protocol("WM_DELETE_WINDOW", self._on_user_close)
            stage = "window_image_error"
            photo = self._photo_factory(image, master=root)
            label = self._tk.Label(
                root, image=photo, borderwidth=0, highlightthickness=0,
                padx=0, pady=0, takefocus=False,
            )
            label.pack(fill="both", expand=False)
            self._photo = photo
            self._label = label
            stage = "window_map_error"
            root.update_idletasks()
            xid = root.winfo_id()
            if type(xid) is not int or not 0 < xid < (1 << 32):
                raise OSError("The Linux practice window identity is unavailable")
            self._tk_inner_xid = xid
            root.deiconify()
            initial_binding = self._wait_for_mapped_client(root, xid)
            client_xid = initial_binding[0]
            stage = "window_identity_error"
            self._set_window_properties(xid, client_xid)
            root.update_idletasks()
            root.update()
            final_binding = self._mapped_client_binding(xid, require_pid=True)
            if (self._closed or self._root is not root or root.winfo_id() != xid
                    or (root.winfo_width(), root.winfo_height()) != FRAME_SIZE
                    or final_binding is None or final_binding[0] != client_xid):
                raise OSError("The Linux practice window could not be verified")
            self._xid = client_xid
            self._window_binding = final_binding
            self._opened = True
            return client_xid
        except Exception:
            self.close()
            raise LinuxPracticeWindowError(stage) from None
        except BaseException:
            self.close()
            raise

    def open_error_code(self, error):
        if type(error) is LinuxPracticeWindowError and error.code in (
            "window_tk_error", "window_image_error", "window_map_error", "window_identity_error",
        ):
            return error.code
        return "window_error"

    def update(self, image):
        from PIL import Image

        root = self._root
        if (self._closed or root is None or self._label is None
                or not isinstance(image, Image.Image) or image.size != FRAME_SIZE
                or image.mode not in ("RGB", "RGBA")):
            raise OSError("The Linux practice window is unavailable")
        self._verify_window_binding(root)
        photo = self._photo_factory(image, master=root)
        self._label.configure(image=photo)
        self._photo = photo
        root.update_idletasks()
        root.update()
        if self._closed or self._root is not root:
            raise OSError("The Linux practice window was closed")
        self._verify_window_binding(root)

    def pump_messages(self):
        root = self._root
        if self._closed:
            return False
        if root is None:
            # Only the initial, never-opened state may wait for the open command.
            return not self._opened
        if not self._opened:
            return False
        try:
            root.update()
            return not self._closed and self._root is root
        except Exception:
            return False

    def _on_user_close(self):
        self._closed = True
        root = self._root
        self._root = None
        self._label = None
        self._photo = None
        self._xid = None
        self._tk_inner_xid = None
        self._window_binding = None
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass

    def read_available(self, stream, limit):
        if type(limit) is not int or not 1 <= limit <= MAX_READ_BYTES:
            raise OSError("The Linux practice pipe read limit is invalid")
        descriptor = stream.fileno()
        if type(descriptor) is not int or descriptor < 0:
            raise OSError("The Linux practice pipe is unavailable")
        readable, _writable, _exceptional = select.select([descriptor], [], [], 0)
        if not readable:
            return b""
        try:
            payload = os.read(descriptor, limit)
        except BlockingIOError:
            return b""
        return payload if payload else None

    def close(self):
        self._closed = True
        root = self._root
        self._root = None
        self._label = None
        self._photo = None
        self._xid = None
        self._tk_inner_xid = None
        self._window_binding = None
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
        if not self._display_closed:
            self._display_closed = True
            try:
                self._display.close()
            except Exception:
                pass


# OpenAI-Codex_LinuxPractice
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode03
