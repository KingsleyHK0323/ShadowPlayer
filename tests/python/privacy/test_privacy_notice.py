"""Offline consent, disclosure, and keyboard-dialog tests. OpenAI-Codex_beta_protocol."""

import ast
import copy
from contextlib import contextmanager
import importlib
import io
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.privacy import privacy_notice as notice
from shadowplayer_worker.app import privacy_notice_ui as notice_ui


class MemoryReader:
    def __init__(self, raw):
        self.raw = raw
        self.read_sizes = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size):
        self.read_sizes.append(size)
        return self.raw[:size]


def regular_info(mode):
    return SimpleNamespace(st_mode=mode, st_file_attributes=0)


def memory_path_info(path, *, parent_attributes=0, file_mode=None, file_attributes=0):
    path = Path(path)
    parent = path.parent

    def lstat(candidate):
        candidate = Path(candidate)
        if candidate == parent:
            return SimpleNamespace(st_mode=stat.S_IFDIR | 0o700,
                                   st_file_attributes=parent_attributes)
        if candidate == path:
            return SimpleNamespace(
                st_mode=file_mode if file_mode is not None else stat.S_IFREG | 0o600,
                st_file_attributes=file_attributes,
            )
        raise FileNotFoundError(str(candidate))

    return lstat


class FakeVar:
    def __init__(self, value=False):
        self.value = value
        self.traces = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in self.traces:
            callback("", "", "write")

    def trace_add(self, _mode, callback):
        self.traces.append(callback)


class FakeWidget:
    def __init__(self, master=None, **options):
        self.master = master
        self.options = dict(options)
        self.children = []
        self.bindings = {}
        self.focus_count = 0
        self.destroyed = False
        self.gridded = False
        self.root_y = 0
        self.height = 20
        if master is not None and hasattr(master, "children"):
            master.children.append(self)

    def grid(self, **_kwargs):
        self.gridded = True

    def grid_remove(self):
        self.gridded = False

    def pack(self, **_kwargs):
        return None

    def configure(self, **options):
        self.options.update(options)
        if "text" in options:
            self.text = options["text"]

    config = configure

    def bind(self, event, callback, *, add=None):
        previous = self.bindings.get(event)
        if add == "+" and previous is not None:
            def combined(value):
                if previous(value) == "break":
                    return "break"
                return callback(value)

            self.bindings[event] = combined
        else:
            self.bindings[event] = callback

    def rowconfigure(self, *_args, **_kwargs):
        return None

    def columnconfigure(self, *_args, **_kwargs):
        return None

    def insert(self, *_args):
        return None

    def yview(self, *_args):
        return None

    def set(self, *_args):
        return None

    def focus_set(self):
        self.focus_count += 1

    def tk_focusNext(self):
        return self

    def tk_focusPrev(self):
        return self

    def protocol(self, event, callback):
        self.protocols[event] = callback

    def after(self, _delay, callback):
        callback()

    def title(self, value=None):
        if value is not None:
            self.title_value = value
        return self.title_value

    def geometry(self, value):
        self.geometry_value = value

    def minsize(self, *_args):
        return None

    def resizable(self, *_args):
        return None

    def transient(self, *_args):
        return None

    def configure_background(self, *_args):
        return None

    def winfo_children(self):
        return list(self.children)

    def winfo_exists(self):
        return not self.destroyed

    def winfo_rooty(self):
        return self.root_y

    def winfo_height(self):
        return self.height

    def winfo_fpixels(self, value):
        if value != "1i":
            raise AssertionError("Unexpected desktop theme distance")
        return 96.0

    def winfo_screenwidth(self):
        return 1600

    def winfo_screenheight(self):
        return 900

    def destroy(self):
        self.destroyed = True

    def mainloop(self):
        if self.mainloop_action:
            self.mainloop_action(self)


class FakeButton(FakeWidget):
    def invoke(self):
        if self.options.get("state") == "disabled":
            return None
        command = self.options.get("command")
        return command() if command else None


class FakeText(FakeWidget):
    contents = ""

    def insert(self, _index, text):
        self.contents = text

    def delete(self, *_indexes):
        self.contents = ""


class FakeCanvas(FakeWidget):
    def __init__(self, master=None, **options):
        super().__init__(master, **options)
        self.window_items = {}
        self.scroll_fraction = 0.0
        self.height = 200

    def create_window(self, x, y, **options):
        item = len(self.window_items) + 1
        self.window_items[item] = {"x": x, "y": y, **options}
        return item

    def itemconfigure(self, item, **options):
        self.window_items[item].update(options)

    def bbox(self, item):
        if item != "all":
            raise AssertionError("Unexpected canvas bounds query")
        window = self.window_items[1]
        return (0, 0, window.get("width", 1), window["window"].winfo_height())

    def canvasy(self, value):
        inset = self.options["highlightthickness"] + self.options["borderwidth"]
        return value - inset + self.scroll_fraction * self.bbox("all")[3]

    def yview_moveto(self, fraction):
        self.scroll_fraction = fraction


class FakeCombobox(FakeWidget):
    def current(self, index):
        self.selection = self.options["values"][index]

    def get(self):
        return self.selection


class FakeStyle:
    def __init__(self, master):
        master.style = self
        self.theme = None
        self.configurations = {}
        self.maps = {}

    def theme_names(self):
        return ("default", "clam")

    def theme_use(self, theme):
        self.theme = theme

    def configure(self, style, **options):
        self.configurations.setdefault(style, {}).update(options)

    def map(self, style, **options):
        self.maps.setdefault(style, {}).update(options)


class FakeTtk:
    def __init__(self):
        self.widgets = []

    def _widget(self, kind, *args, **kwargs):
        cls = {"Button": FakeButton, "Combobox": FakeCombobox}.get(kind, FakeWidget)
        result = cls(args[0] if args else None, **kwargs)
        if "text" in kwargs:
            result.text = kwargs["text"]
        self.widgets.append(result)
        return result

    def Frame(self, *args, **kwargs):
        return self._widget("Frame", *args, **kwargs)

    def LabelFrame(self, *args, **kwargs):
        return self._widget("LabelFrame", *args, **kwargs)

    def Label(self, *args, **kwargs):
        return self._widget("Label", *args, **kwargs)

    def Button(self, *args, **kwargs):
        return self._widget("Button", *args, **kwargs)

    def Checkbutton(self, *args, **kwargs):
        return self._widget("Checkbutton", *args, **kwargs)

    def Combobox(self, *args, **kwargs):
        return self._widget("Combobox", *args, **kwargs)

    def Scrollbar(self, *args, **kwargs):
        return self._widget("Scrollbar", *args, **kwargs)


class FakeTk:
    def __init__(self, action=None):
        self.action = action
        self.root = None
        self.variables = []
        self.text_widgets = []

    def Tk(self):
        root = FakeWidget()
        root.children = []
        root.protocols = {}
        root.mainloop_action = self.action
        self.root = root
        return root

    def Toplevel(self, parent=None):
        window = FakeWidget(parent)
        window.children = []
        window.protocols = {}
        window.mainloop_action = None
        return window

    def BooleanVar(self, master=None, value=False):
        variable = FakeVar(value)
        self.variables.append(variable)
        return variable

    def Text(self, *args, **kwargs):
        widget = FakeText(args[0] if args else None, **kwargs)
        self.text_widgets.append(widget)
        return widget

    def Canvas(self, master, **kwargs):
        self.canvas = FakeCanvas(master, **kwargs)
        return self.canvas


class FakeFont:
    def __init__(self, *_args, **kwargs):
        self.options = kwargs

    def configure(self, **kwargs):
        self.options.update(kwargs)


@contextmanager
def fake_tkinter_font():
    """Run production theming and dialogs against isolated Tk font and style ports."""
    from shadowplayer_worker.app import desktop_theme

    tkinter_module = ModuleType("tkinter")
    tkinter_module.__path__ = []
    font_module = ModuleType("tkinter.font")
    font_module.Font = FakeFont
    font_module.families = lambda _root: ("DejaVu Sans", "Noto Sans CJK TC", "DejaVu Sans Mono")
    ttk_module = ModuleType("tkinter.ttk")
    ttk_module.Style = FakeStyle
    tkinter_module.font = font_module
    tkinter_module.ttk = ttk_module
    with (
        patch.dict(sys.modules, {
            "tkinter": tkinter_module, "tkinter.font": font_module, "tkinter.ttk": ttk_module,
        }),
        patch.object(desktop_theme, "tkfont", font_module),
        patch.object(desktop_theme, "ttk", ttk_module),
        patch.object(notice_ui.language, "_CURRENT_LANGUAGE", "en-US"),
        patch.object(notice_ui.language, "_SELECTION_SERIAL", 0),
    ):
        yield desktop_theme


class BuildIdentityTests(unittest.TestCase):
    def _layout(self, directory, marker_bytes=None):
        package = Path(directory) / "shadowplayer_worker"
        module_path = package / "privacy" / "privacy_notice.py"
        asset_dir = package / "assets"
        module_path.parent.mkdir(parents=True)
        asset_dir.mkdir()
        module_path.write_bytes(b"# fake module path")
        marker = asset_dir / "build-commit.txt"
        if marker_bytes is not None:
            marker.write_bytes(marker_bytes)
        return module_path, marker

    def test_source_checkout_label_does_not_read_a_build_marker(self):
        newline = bytes((10,))
        with tempfile.TemporaryDirectory() as directory:
            module_path, _marker = self._layout(directory, b"a" * 40 + newline)
            with patch.object(notice, "__file__", str(module_path)):
                with patch.object(notice.sys, "frozen", False, create=True):
                    with patch.object(Path, "open", side_effect=AssertionError("source mode must not read a marker")):
                        self.assertIsNone(notice.read_packaged_build_commit())
                        self.assertEqual(
                            notice.build_identity_label(),
                            "Development build from source checkout · Build source not verified",
                        )

    def test_frozen_build_accepts_only_exact_lowercase_commit_marker(self):
        newline = bytes((10,))
        commit = "a1b2c3d4" * 5
        with tempfile.TemporaryDirectory() as directory:
            module_path, _marker = self._layout(directory, commit.encode("ascii") + newline)
            with patch.object(notice, "__file__", str(module_path)):
                with patch.object(notice.sys, "frozen", True, create=True):
                    self.assertEqual(notice.read_packaged_build_commit(), commit)
                    self.assertEqual(
                        notice.build_identity_label(),
                        f"Acceptance build · source commit {commit}",
                    )

    def test_missing_or_malformed_frozen_marker_is_unverified(self):
        newline = bytes((10,))
        crlf = bytes((13, 10))
        invalid_markers = (
            b"a" * 39 + newline,
            b"a" * 40,
            b"A" * 40 + newline,
            b"a" * 40 + crlf,
            b"a" * 40 + newline + newline,
            b"a" * 40 + b"x",
            bytes((255,)) * 40 + newline,
            b"a" * 40 + newline + b"X",
        )
        with tempfile.TemporaryDirectory() as directory:
            module_path, marker = self._layout(directory, b"a" * 40 + newline)
            with patch.object(notice, "__file__", str(module_path)):
                with patch.object(notice.sys, "frozen", True, create=True):
                    for payload in invalid_markers:
                        with self.subTest(payload=payload[:8], length=len(payload)):
                            marker.write_bytes(payload)
                            self.assertIsNone(notice.read_packaged_build_commit())
                            self.assertEqual(
                                notice.build_identity_label(),
                                "Acceptance build · Build source not verified",
                            )
                    marker.unlink()
                    self.assertIsNone(notice.read_packaged_build_commit())
                    self.assertEqual(
                        notice.build_identity_label(),
                        "Acceptance build · Build source not verified",
                    )


class NoticeStorageTests(unittest.TestCase):
    def test_verified_writer_import_supports_package_and_direct_module_modes(self):
        self.assertTrue(callable(notice.write_verified_exclusive))
        module_directory = Path(notice.__file__).resolve().parent
        module_path = str(module_directory)
        sys.path.insert(0, module_path)
        try:
            direct_notice = importlib.import_module("privacy_notice")
            self.assertTrue(callable(direct_notice.write_verified_exclusive))
        finally:
            sys.modules.pop("privacy_notice", None)
            sys.modules.pop("verified_storage", None)
            if module_path in sys.path:
                sys.path.remove(module_path)

    def test_acceptance_path_is_independent_and_does_not_create_files(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            path = notice.notice_acceptance_path(str(base))
            self.assertEqual(path, base / "ShadowPlayer" / "notice-acceptance.json")
            self.assertFalse(path.parent.exists())
        with patch.dict("os.environ", {"LOCALAPPDATA": "", "XDG_CONFIG_HOME": ""}):
            if sys.platform.startswith("linux"):
                self.assertEqual(
                    notice.notice_acceptance_path(None),
                    Path.home() / ".config" / "ShadowPlayer" / "notice-acceptance.json",
                )
            else:
                self.assertIsNone(notice.notice_acceptance_path(None))
        self.assertIsNone(notice.notice_acceptance_path("relative/appdata"))

    def test_reads_only_exact_utf8_version_record(self):
        path = Path("C:/local/ShadowPlayer/notice-acceptance.json")
        raw = b'{"version":"2026-12-13-r1"}'
        reader = MemoryReader(raw)
        info = memory_path_info(path)
        self.assertEqual(notice.read_notice_version(
            path, file_info=info, open_binary=lambda _path: reader,
        ), "2026-12-13-r1")
        self.assertEqual(reader.read_sizes, [notice.NOTICE_ACCEPTANCE_MAX_BYTES + 1])

    def test_previous_notice_record_is_readable_but_requires_fresh_acceptance(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            path.parent.mkdir()
            path.write_bytes(b'{"version":"2026-12-13-r1"}')
            self.assertEqual(notice.read_notice_version(path), "2026-12-13-r1")
            self.assertFalse(notice.notice_is_current(path))
    def test_rejects_duplicate_keys_including_same_and_conflicting_values(self):
        path = Path("C:/local/ShadowPlayer/notice-acceptance.json")
        samples = (
            b'{"version":"2026-12-13","version":"2026-12-13-r1"}',
            b'{"version":"2026-12-13-r1","version":"2026-12-13-r1"}',
        )
        for raw in samples:
            with self.subTest(raw=raw):
                self.assertIsNone(notice.read_notice_version(
                    path, file_info=memory_path_info(path),
                    open_binary=lambda _path, value=raw: io.BytesIO(value),
                ))

    def test_reading_bounds_bytes_and_rejects_corruption_invalid_versions_and_extra_keys(self):
        path = Path("C:/local/ShadowPlayer/notice-acceptance.json")
        invalid = (
            b"{", b"\xff", b'{"version":null}', b'{"version":7}',
            b'{"version":"2026-02-30"}', b'{"version":"2026-12-13-r0"}',
            b'{"version":"2026-12-12","other":true}',
            b" " * (notice.NOTICE_ACCEPTANCE_MAX_BYTES + 1),
        )
        for raw in invalid:
            with self.subTest(raw=raw[:32]):
                self.assertIsNone(notice.read_notice_version(
                    path, file_info=memory_path_info(path),
                    open_binary=lambda _path, value=raw: io.BytesIO(value),
                ))

    def test_rejects_file_and_shadowplayer_directory_symlinks_or_junctions_before_open(self):
        path = Path("C:/local/ShadowPlayer/notice-acceptance.json")
        cases = (
            memory_path_info(path, file_mode=stat.S_IFLNK | 0o777),
            memory_path_info(path, file_attributes=0x400),
            memory_path_info(path, parent_attributes=0x400),
        )
        for info in cases:
            with self.subTest(info=info):
                open_binary = Mock()
                self.assertIsNone(notice.read_notice_version(
                    path, file_info=info, open_binary=open_binary,
                ))
                open_binary.assert_not_called()

    def test_atomic_writer_rejects_mocked_directory_or_file_reparse_point_before_create(self):
        safe_guard = notice._safe_notice_target
        for info_options in (
            {"parent_attributes": 0x400},
            {"file_attributes": 0x400},
            {"file_mode": stat.S_IFLNK | 0o777},
        ):
            with self.subTest(info_options=info_options):
                with tempfile.TemporaryDirectory() as directory:
                    target = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
                    info = memory_path_info(target, **info_options)
                    verified_writer = Mock()
                    with patch.object(
                        notice, "_safe_notice_target",
                        side_effect=lambda candidate, path_info=info: safe_guard(candidate, path_info),
                    ), patch.object(notice, "write_verified_exclusive", verified_writer):
                        self.assertFalse(notice._atomic_write_notice_payload(target, b'{"version":"2026-12-13-r1"}'))
                    self.assertFalse(target.parent.exists())
                    verified_writer.assert_not_called()

    def test_atomic_writer_rejects_none_and_preserves_existing_record(self):
        original = b'{"version":"2026-12-12"}'
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            target.parent.mkdir()
            target.write_bytes(original)
            verified_writer = Mock()

            with patch.object(notice, "write_verified_exclusive", verified_writer):
                self.assertFalse(notice._atomic_write_notice_payload(target, None))

            self.assertEqual(target.read_bytes(), original)
            self.assertEqual({entry.name for entry in target.parent.iterdir()}, {target.name})
            verified_writer.assert_not_called()

    def test_atomic_writer_rejects_short_false_success_corrupt_extra_and_disk_failures(self):
        payload = b'{"version":"2026-12-13-r1"}'
        original = b'{"version":"2026-12-12"}'
        modes = ("short", "missing", "reported", "corrupt", "extra", "disk")
        for mode in modes:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                target = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
                target.parent.mkdir()
                target.write_bytes(original)

                def stage_writer(stage, data):
                    staged_path = Path(stage)
                    if mode == "short":
                        staged_path.write_bytes(data[:-1])
                    elif mode == "reported":
                        return True
                    elif mode == "corrupt":
                        staged_path.write_bytes(bytes((data[0] ^ 1,)) + data[1:])
                    elif mode == "extra":
                        staged_path.write_bytes(data + b"unexpected trailing bytes")
                    elif mode == "disk":
                        raise OSError("simulated disk failure")
                    return None

                with patch.object(notice, "write_verified_exclusive", side_effect=stage_writer):
                    self.assertFalse(notice._atomic_write_notice_payload(target, payload))

                self.assertEqual(target.read_bytes(), original)
                self.assertEqual({entry.name for entry in target.parent.iterdir()}, {target.name})

    def test_atomic_writer_preserves_temporary_path_collision(self):
        original = b'{"version":"2026-12-12"}'
        collision_bytes = b"created by another writer"
        payload = b'{"version":"2026-12-13-r1"}'
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            target.parent.mkdir()
            target.write_bytes(original)
            collision = target.parent / ".notice-acceptance-fixed.tmp"
            collision.write_bytes(collision_bytes)
            verified_writer = Mock()

            with patch.object(notice.uuid, "uuid4", return_value=SimpleNamespace(hex="fixed")), \
                    patch.object(notice, "write_verified_exclusive", verified_writer):
                self.assertFalse(notice._atomic_write_notice_payload(target, payload))

            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(collision.read_bytes(), collision_bytes)
            verified_writer.assert_not_called()

    def test_atomic_writer_does_not_remove_a_temporary_collision_created_during_write(self):
        original = b'{"version":"2026-12-12"}'
        collision_bytes = b"created by a competing writer"
        payload = b'{"version":"2026-12-13-r1"}'
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            target.parent.mkdir()
            target.write_bytes(original)
            collision = target.parent / ".notice-acceptance-racing.tmp"

            def racing_writer(stage, _data):
                Path(stage).write_bytes(collision_bytes)
                raise FileExistsError("simulated exclusive-name collision")

            with patch.object(notice.uuid, "uuid4", return_value=SimpleNamespace(hex="racing")), \
                    patch.object(notice, "write_verified_exclusive", side_effect=racing_writer):
                self.assertFalse(notice._atomic_write_notice_payload(target, payload))

            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(collision.read_bytes(), collision_bytes)

    def test_atomic_writer_verifies_bytes_before_replacing_original(self):
        payload = b'{"version":"2026-12-13-r1"}'
        original = b'{"version":"2026-12-12"}'
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            target.parent.mkdir()
            target.write_bytes(original)

            self.assertTrue(notice._atomic_write_notice_payload(target, payload))

            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual({entry.name for entry in target.parent.iterdir()}, {target.name})

    def test_atomic_writer_preserves_existing_file_on_fsync_failure(self):
        original = b'{"version":"2026-12-12"}'
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            target.parent.mkdir()
            target.write_bytes(original)

            with patch.object(notice.os, "fsync", side_effect=OSError("simulated disk failure")):
                self.assertFalse(notice._atomic_write_notice_payload(target, b'{"version":"2026-12-13-r1"}'))

            self.assertEqual(target.read_bytes(), original)
            self.assertEqual({entry.name for entry in target.parent.iterdir()}, {target.name})

    def test_access_failure_fails_closed(self):
        path = Path("C:/local/ShadowPlayer/notice-acceptance.json")

        def lstat(candidate):
            if Path(candidate) == path.parent:
                return regular_info(stat.S_IFDIR | 0o700)
            raise PermissionError("blocked")

        opener = Mock()
        self.assertIsNone(notice.read_notice_version(path, file_info=lstat, open_binary=opener))
        opener.assert_not_called()

    def test_current_old_future_same_day_revision_and_invalid_expected_versions(self):
        versions = (
            "2026-12-13", "2026-12-12", "2026-12-14", "2026-12-13-r2",
            notice.NOTICE_VERSION,
        )
        for stored in versions:
            with self.subTest(stored=stored):
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
                    path.parent.mkdir()
                    path.write_text(json.dumps({"version": stored}), encoding="utf-8")
                    self.assertEqual(notice.notice_is_current(path), stored == notice.NOTICE_VERSION)
        self.assertFalse(notice.notice_is_current(None, None))
        self.assertFalse(notice.notice_is_current(None, "invalid"))

    def test_cancel_and_unremembered_acceptance_do_not_write(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            cancelled = notice.complete_notice_decision(path, False, True)
            accepted = notice.complete_notice_decision(path, True, False)
            self.assertFalse(cancelled.accepted)
            self.assertTrue(accepted.accepted)
            self.assertFalse(accepted.remembered)
            self.assertFalse(path.parent.exists())

    def test_remember_write_failure_stays_session_only_and_shows_warning(self):
        decision = notice.complete_notice_decision(None, True, True)
        self.assertTrue(decision.accepted)
        self.assertFalse(decision.remembered)
        self.assertFalse(decision.persistence_succeeded)
        source = (Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py").read_text(encoding="utf-8")
        self.assertIn("if notice_storage_warning:", source)
        self.assertIn("the device decision could not be saved", source)

    def test_opted_in_acceptance_writes_only_current_version(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            result = notice.complete_notice_decision(path, True, True)
            self.assertTrue(result.accepted)
            self.assertTrue(result.remembered)
            self.assertTrue(result.persistence_succeeded)
            self.assertEqual(
                path.read_bytes(),
                ('{"version":"' + notice.NOTICE_VERSION + '"}').encode("utf-8"),
            )
            self.assertTrue(notice.notice_is_current(path))

    def test_revoke_missing_record_does_not_create_directory_or_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            self.assertTrue(notice.invalidate_notice_decision(path))
            self.assertFalse(path.parent.exists())
            self.assertFalse(path.exists())

    def test_revoke_existing_record_writes_null_marker_and_fails_closed_for_all_versions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ShadowPlayer" / "notice-acceptance.json"
            path.parent.mkdir()
            path.write_text(json.dumps({"version": notice.NOTICE_VERSION}), encoding="utf-8")
            self.assertTrue(notice.invalidate_notice_decision(path))
            self.assertEqual(path.read_bytes(), b'{"version":null}')
            self.assertIsNone(notice.read_notice_version(path))
            for version in (None, "2026-12-12", "2026-12-13", "2026-12-14", "2026-12-13-r2", notice.NOTICE_VERSION):
                with self.subTest(version=version):
                    self.assertFalse(notice.notice_is_current(path, version))

    def test_notice_font_geometry_and_current_version_are_readable(self):
        self.assertEqual(notice.scaled_font_size(11, -100), 9)
        self.assertEqual(notice.scaled_font_size(11, 100), 26)
        self.assertEqual(notice.notice_dialog_geometry(1600, 900), (1024, 820, 288, 40))
        self.assertEqual(notice.NOTICE_VERSION, "2026-12-16-r1")
        body = notice.build_disclosure_text(2026)
        self.assertIn(f"Notice version: {notice.NOTICE_VERSION}", body)
        self.assertIn("Last updated: 2026-12-16", body)
        self.assertIn(notice.DEVELOPMENT_BUILD_LABEL, body)
        self.assertIn("does not request location or collect device identifiers", body)
        self.assertIn("Window titles and process IDs are read only after you choose to open Game Monitor or refresh its target list", body)
        self.assertIn("printable, whitespace-trimmed title shortened to 80 characters", body)
        self.assertIn("The confirmation prompt is not included in learning examples or learning ZIPs.", body)
        self.assertIn("Selected-window action is separate from Signal Catch and screen-rectangle review.", body)
        self.assertIn("a keyboard suggestion backed by at least two supported demonstrations", body)
        self.assertIn("revokes existing capture and AI access", body)
        self.assertIn("tries one fixed key-down/key-up pair", body)
        self.assertIn("does not retry, and does not restart capture or AI access", body)
        self.assertIn("ShadowPlayer Snapshot v1.1.1", body)  # OpenAI-Codex_SourceCode01, OpenAI-Codex_SourceCode05
        self.assertIn("Development build from source checkout · Build source not verified", body)
        self.assertIn("A missing action remains unknown and distinct from an observed 0.0 action.", body)
        self.assertIn("The fixed on-screen Imitate pane presents each bounded direction as one attempt.", body)
        self.assertIn("no global input listener is installed", body)
        self.assertIn("Historical review is limited to an explicitly selected local Ollama text model.", body)
        self.assertIn("Mask pixels replace the retained image itself", body)
        self.assertIn("The separate read-only selected-region mode sends one prepared masked image", body)
        self.assertIn("The app does not automatically switch providers or models", body)
        self.assertIn("DeepSeek, Anthropic, OpenAI, OpenRouter, Kimi (Moonshot), or Ollama Cloud", body)
        self.assertIn("Select a link to view the Windows app terms, privacy practices, copyright, or accessibility information in your browser.", body)
        readme = (Path(__file__).resolve().parents[3] / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"version `{notice.NOTICE_VERSION}`", readme)
        self.assertIn(notice.DEVELOPMENT_BUILD_LABEL, readme.replace("`", ""))
        for internal_word in ("Main", "Fork", "planned"):
            self.assertNotIn(internal_word, body)


class DialogMockTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode05: check the summary without changing notice acceptance.
    def test_notice_summary_marks_ai_unavailable_in_each_language(self):
        messages = ("AI assist is unavailable. No local or cloud model requests are sent.", "AI assist is unavailable. No local or cloud model requests are sent.", "AI 輔助尚未開放，不會傳送本機或雲端模型要求。", "AI 輔助尚未開放，不會傳送本機或雲端模型請求。", "AI 辅助暂未开放，不会发送本地或云端模型请求。")
        for code, message in zip(("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"), messages):
            with self.subTest(code=code):
                self.assertIn(message, notice_ui._notice_guidance(code)[1])
    def run_notice(self, action):
        tk = FakeTk(action)
        ttk = FakeTtk()
        opened = []
        with fake_tkinter_font():
            result = notice_ui.run_startup_notice(tk, ttk, opened.append)
        return result, tk, ttk, opened

    def test_startup_and_about_show_product_build_status_and_full_commit(self):
        commit = "0123456789abcdef" * 2 + "01234567"
        label = f"Acceptance build · source commit {commit}"

        def action(root):
            texts = [getattr(widget, "text", "") for widget in ttk.widgets]
            self.assertIn(notice.PRODUCT_VERSION_LABEL, texts)
            self.assertTrue(any(label in text for text in texts))
            self.assertIn(notice.PRODUCT_VERSION_LABEL, root.title_value)
            tk.variables[0].set(True)
            next(widget for widget in ttk.widgets if getattr(widget, "text", "") == "Continue").invoke()

        tk = FakeTk(action)
        ttk = FakeTtk()
        with patch.object(notice_ui, "build_identity_label", return_value=label):
            with patch.object(notice, "build_identity_label", return_value=label):
                with fake_tkinter_font():
                    accepted, _remembered = notice_ui.run_startup_notice(tk, ttk, lambda _url: None)
        self.assertTrue(accepted)
        self.assertIn(notice.PRODUCT_VERSION_LABEL, tk.root.title_value)
        self.assertTrue(any(label in getattr(widget, "text", "") for widget in ttk.widgets))

        about_tk = FakeTk()
        about_ttk = FakeTtk()
        with patch.object(notice_ui, "build_identity_label", return_value=label):
            with patch.object(notice, "build_identity_label", return_value=label):
                with fake_tkinter_font():
                    dialog = notice_ui.open_about_dialog(
                        FakeWidget(), about_tk, about_ttk, lambda _url: None, lambda: None,
                    )
        self.assertIn(notice.PRODUCT_VERSION_LABEL, dialog.title_value)
        self.assertTrue(any(
            notice.PRODUCT_VERSION_LABEL in getattr(widget, "text", "")
            and label in getattr(widget, "text", "")
            for widget in about_ttk.widgets
        ))

    def test_localized_snapshot_notice_titles_match_the_exact_x11_allowlist(self):
        # OpenAI-Codex_SourceCode03: compare real dialog titles with the native contract.
        from shadowplayer_worker.devices.linux_x11 import APPLICATION_WINDOW_TITLES

        expected_suffixes = {
            "en-GB": "Terms, privacy and data use",
            "en-US": "Terms, privacy and data use",
            "zh-HK": "條款、私隱與資料使用",
            "zh-TW": "條款、隱私與資料使用",
            "zh-CN": "条款、隐私与数据使用",
        }
        startup_titles = set()
        for code, suffix in expected_suffixes.items():
            with self.subTest(code=code):
                title = f"ShadowPlayer Snapshot v1.1.1 — {suffix}"
                tk = FakeTk(lambda root: root.bindings["<Escape>"](None))
                ttk = FakeTtk()
                open_link = Mock()
                tk.register_tk_window = Mock(side_effect=lambda _window, text: text in APPLICATION_WINDOW_TITLES)
                with fake_tkinter_font(), patch.object(notice_ui.language, "_CURRENT_LANGUAGE", code):
                    self.assertEqual(notice_ui.run_startup_notice(tk, ttk, open_link), (False, False))
                tk.register_tk_window.assert_called_once_with(tk.root, title)
                self.assertEqual(tk.root.title(), title)
                self.assertTrue(ttk.widgets)
                self.assertTrue(tk.root.destroyed)
                open_link.assert_not_called()
                startup_titles.add(title)
        self.assertEqual(APPLICATION_WINDOW_TITLES,
                         startup_titles | {"ShadowPlayer", "ShadowPlayer UI Test — Screen 2"})

    def test_cancel_escape_and_window_close_do_not_accept(self):
        for action_name in ("cancel", "escape", "close"):
            with self.subTest(action=action_name):
                def action(root):
                    buttons = {getattr(item, "text", ""): item for item in ttk.widgets}
                    if action_name == "cancel":
                        buttons["Continue"].invoke()
                        buttons["Cancel"].invoke()
                    elif action_name == "escape":
                        root.bindings["<Escape>"](None)
                    else:
                        root.protocols["WM_DELETE_WINDOW"]()
                tk = FakeTk(action)
                ttk = FakeTtk()
                with fake_tkinter_font():
                    result = notice_ui.run_startup_notice(tk, ttk, lambda _url: None)
                self.assertEqual(result, (False, False))
                self.assertTrue(tk.root.destroyed)

    def test_continue_requires_checkbox_and_remember_is_independent(self):
        def action(root):
            buttons = {getattr(item, "text", ""): item for item in ttk.widgets}
            self.assertEqual([var.get() for var in tk.variables], [False, False])
            buttons["Continue"].invoke()
            self.assertFalse(root.destroyed)
            tk.variables[0].set(True)
            buttons["Continue"].invoke()

        tk = FakeTk(action)
        ttk = FakeTtk()
        with fake_tkinter_font():
            result = notice_ui.run_startup_notice(tk, ttk, lambda _url: None)
        self.assertEqual(result, (True, False))

    def test_remember_requires_explicit_second_checkbox(self):
        def action(_root):
            buttons = {getattr(item, "text", ""): item for item in ttk.widgets}
            tk.variables[0].set(True)
            tk.variables[1].set(True)
            buttons["Continue"].invoke()

        tk = FakeTk(action)
        ttk = FakeTtk()
        with fake_tkinter_font():
            result = notice_ui.run_startup_notice(tk, ttk, lambda _url: None)
        self.assertEqual(result, (True, True))

    def test_all_eight_links_open_only_after_each_button_is_invoked(self):
        def action(_root):
            self.assertEqual(opened, [])
            for label, _url in (*notice.LEGAL_LINKS, *notice.DEPENDENCY_LINKS):
                next(button for button in ttk.widgets if getattr(button, "text", None) == label).invoke()
            ttk_by_text = {getattr(item, "text", ""): item for item in ttk.widgets}
            tk.variables[0].set(True)
            ttk_by_text["Continue"].invoke()

        tk = FakeTk(action)
        ttk = FakeTtk()
        opened = []
        with fake_tkinter_font():
            result = notice_ui.run_startup_notice(tk, ttk, opened.append)
        self.assertEqual(result, (True, False))
        self.assertEqual(opened, [url for _label, url in (*notice.LEGAL_LINKS, *notice.DEPENDENCY_LINKS)])

    def test_text_tab_keys_escape_tk_text_class_and_font_scale_reverses_at_clamps(self):
        ttk = FakeTtk()
        parent = FakeWidget()
        reader = notice_ui._text_area(parent, FakeTk(), ttk, "Readable", FakeFont(), label="Notice")
        self.assertEqual(reader.bindings["<Tab>"](None), "break")
        self.assertEqual(reader.bindings["<Shift-Tab>"](None), "break")
        self.assertEqual(reader.focus_count, 2)
        font = FakeFont(size=11)
        scale = [0]
        controls = notice_ui._font_controls(parent, ttk, font, 11, scale)
        buttons = [item for item in ttk.widgets if getattr(item, "text", None) in ("A−", "A+")]
        increase = next(item for item in buttons if item.text == "A+")
        decrease = next(item for item in buttons if item.text == "A−")
        for _ in range(50):
            increase.invoke()
        self.assertEqual(scale[0], 8)
        self.assertEqual(font.options["size"], 26)
        decrease.invoke()
        self.assertEqual(scale[0], 7)
        self.assertEqual(font.options["size"], 25)
        for _ in range(50):
            decrease.invoke()
        self.assertEqual(scale[0], -1)
        self.assertEqual(font.options["size"], 9)
        increase.invoke()
        self.assertEqual(scale[0], 0)
        self.assertEqual(font.options["size"], 11)

    # OpenAI-Codex_SourceCode04
    def test_startup_theme_and_scroll_callbacks_keep_consent_unselected(self):
        def action(root):
            canvas = tk.canvas
            body = canvas.window_items[1]["window"]
            reader, = tk.text_widgets
            self.assertEqual(root.style.theme, "clam")
            self.assertEqual(root.options["background"], theme.COLORS["background"])
            self.assertEqual(reader.options["font"].options["family"], "DejaVu Sans")
            self.assertIs(canvas.options["takefocus"], True)
            self.assertEqual(canvas.options["highlightthickness"], 2)
            self.assertEqual(canvas.options["borderwidth"], 0)
            self.assertEqual(canvas.options["highlightcolor"], theme.COLORS["focus"])
            self.assertEqual(canvas.options["highlightbackground"], theme.COLORS["background"])

            body.height = 600
            summary_text = notice_ui._notice_guidance("en-US")[1]
            summary = next(item for item in ttk.widgets if getattr(item, "text", None) == summary_text)
            resize = canvas.bindings["<Configure>"]
            for outer_width, inner_width, wraplength in (
                (500, 496, 456), (6, 2, 100), (4, 1, 100), (1, 1, 100), (324, 320, 280),
            ):
                with self.subTest(outer_width=outer_width):
                    resize(SimpleNamespace(width=outer_width))
                    self.assertEqual(canvas.window_items[1]["width"], inner_width)
                    self.assertEqual(summary.options["wraplength"], wraplength)
            body.bindings["<Configure>"](None)
            self.assertEqual(canvas.options["scrollregion"], (0, 0, 320, 600))

            buttons = {getattr(item, "text", ""): item for item in ttk.widgets}
            link = buttons["Privacy"]
            focus = link.bindings["<FocusIn>"]
            focus_event = SimpleNamespace(widget=link)
            # The 200 px canvas has a 196 px interior. Reveal only the clipped pixels.
            link.root_y = 196 - link.height
            focus(focus_event)
            self.assertEqual(canvas.scroll_fraction, 0.0)
            link.root_y += 1
            focus(focus_event)
            self.assertAlmostEqual(canvas.scroll_fraction, 1 / 600)
            link.root_y = 350
            focus(focus_event)
            self.assertAlmostEqual(canvas.scroll_fraction, (350 + link.height - 196) / 600)
            self.assertEqual(opened, [])

            selector = next(item for item in ttk.widgets if isinstance(item, FakeCombobox))
            selector.current(selector.options["values"].index(notice_ui.language.LANGUAGE_NAMES["zh-HK"]))
            self.assertEqual(selector.bindings["<<ComboboxSelected>>"](None), "break")
            self.assertEqual(root.style.configurations["."]["font"][0], "Noto Sans CJK TC")
            self.assertEqual(reader.options["font"].options["family"], "Noto Sans CJK TC")
            self.assertEqual([var.get() for var in tk.variables], [False, False])
            self.assertEqual(buttons["Continue"].options["state"], "disabled")
            buttons["Cancel"].invoke()

        tk = FakeTk(action)
        ttk = FakeTtk()
        opened = []
        with fake_tkinter_font() as theme:
            result = notice_ui.run_startup_notice(tk, ttk, opened.append)
        self.assertEqual(result, (False, False))
        self.assertTrue(tk.root.destroyed)
        self.assertEqual(opened, [])

    def test_about_text_links_and_withdraw_action_are_visible_but_not_automatic(self):
        tk = FakeTk()
        ttk = FakeTtk()
        parent = FakeWidget()
        opened = []
        revoked = []
        with fake_tkinter_font() as theme:
            dialog = notice_ui.open_about_dialog(parent, tk, ttk, opened.append, lambda: revoked.append(True))
        self.assertEqual(dialog.options["background"], theme.COLORS["background"])
        self.assertEqual(dialog.style.theme, "clam")
        header = next(child for child in dialog.children if "<Configure>" in child.bindings)
        header.bindings["<Configure>"](SimpleNamespace(width=600))
        labels = [child for child in header.children
                  if child.options.get("style") in ("Title.TLabel", "Muted.TLabel")]
        self.assertEqual(len(labels), 2)
        self.assertTrue(all(label.options["wraplength"] == 576 for label in labels))
        self.assertEqual(opened, [])
        self.assertEqual(revoked, [])
        next(item for item in ttk.widgets if getattr(item, "text", None) == "Privacy").invoke()
        self.assertEqual(opened, [dict(notice.LEGAL_LINKS)["Privacy"]])
        next(item for item in ttk.widgets if getattr(item, "text", None) == "Withdraw notice acceptance and close app").invoke()
        self.assertEqual(revoked, [True])
        self.assertTrue(dialog.bindings["<Escape>"])


class AppWiringTests(unittest.TestCase):
    def assert_notice_startup_contract(self, module):
        """Check notice, read-only profile and persistence ordering without running the UI."""
        def expression(node, source):
            return ast.dump(node) == ast.dump(ast.parse(source, mode="eval").body)

        def one(nodes, description):
            self.assertEqual(len(nodes), 1, description)
            return nodes[0]

        def calls(node, name):
            return [item for item in ast.walk(node) if isinstance(item, ast.Call)
                    and isinstance(item.func, ast.Name) and item.func.id == name]

        def branch(statements, condition):
            return one([item for item in statements if isinstance(item, ast.If)
                        and expression(item.test, condition)], condition)

        def returns(node, value):
            return any(isinstance(item, ast.Return) and expression(item.value, value)
                       for item in node.body if isinstance(item, ast.Return))

        main = one([item for item in module.body if isinstance(item, ast.FunctionDef)
                    and item.name == "main"], "main")
        gate = branch(main.body,
                      '(profile_read_only and not read_only_preferences.get("notice_current", False)) '
                      'or (not profile_read_only and not notice_is_current(notice_path))')
        notice = one(calls(gate, "run_startup_notice"), "primary notice")
        decline = branch(gate.body, "not accepted")
        self.assertTrue(returns(decline, "0"))
        accepted = one([item for item in gate.body if isinstance(item, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == "notice_accepted_this_session"
                                for target in item.targets)], "accepted session")
        self.assertTrue(expression(accepted.value, "True"))
        self.assertLess(gate.body.index(decline), gate.body.index(accepted))
        self.assertLess(notice.lineno, decline.lineno)
        options = one([item for item in gate.body if isinstance(item, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == "notice_options"
                               for target in item.targets)], "notice options")
        self.assertTrue(expression(options.value,
                                   '{"storage_available": False} if linux_storage_disabled or profile_read_only else {}'))

        windows = branch(gate.body, 'sys.platform != "linux"')
        windows_write = branch(windows.body, "remember_notice and not ensure_profile_write()")
        self.assertFalse(calls(windows_write.body[0], "complete_notice_decision"))
        windows_decision = one(calls(windows_write.orelse[0], "complete_notice_decision"), "Windows notice decision")
        self.assertTrue(expression(windows_decision, "complete_notice_decision(notice_path, True, remember_notice)"))

        linux = branch(main.body, 'sys.platform == "linux" and notice_accepted_this_session')
        disabled = branch(linux.body, "linux_storage_disabled")
        self.assertEqual(len(disabled.orelse), 1)
        remember = branch(disabled.orelse, "remember_notice")
        transaction = one([item for item in remember.body if isinstance(item, ast.Try)], "Linux notice write")
        self.assertIsInstance(transaction.body[0], ast.If)
        write_guard = transaction.body[0]
        self.assertTrue(expression(write_guard.test, "not ensure_profile_write()"))
        self.assertIsInstance(write_guard.body[0], ast.Raise)
        directory = one(calls(transaction, "_ensure_platform_state_directory"), "Linux private directory")
        linux_decision = one(calls(transaction, "complete_notice_decision"), "Linux notice decision")
        self.assertTrue(expression(linux_decision, "complete_notice_decision(notice_path, True, True)"))
        directory_index = one([i for i, item in enumerate(transaction.body) if directory in ast.walk(item)],
                              "Linux directory statement")
        decision_index = one([i for i, item in enumerate(transaction.body) if linux_decision in ast.walk(item)],
                             "Linux decision statement")
        self.assertLess(directory_index, decision_index)
        self.assertGreater(directory_index, 0)
        self.assertTrue(expression(one(calls(remember.orelse[0], "complete_notice_decision"),
                                       "session-only notice decision"),
                                   "complete_notice_decision(notice_path, True, False)"))
        decisions = calls(main, "complete_notice_decision")
        allowed = {id(item) for node in (gate, linux) for item in calls(node, "complete_notice_decision")}
        self.assertTrue(all(id(item) in allowed for item in decisions))

        frozen = branch(main.body, "frozen_desktop")
        readonly = branch(next(item for item in frozen.body if isinstance(item, ast.Try)).body,
                          "profile_plan.read_only")
        self.assertTrue(any(isinstance(item, ast.Assign)
                            and expression(item.value, "load_read_only_preferences(profile_plan)")
                            for item in readonly.body))
        self.assertTrue(any(isinstance(item, ast.Assign) and expression(item.value, "True")
                            and any(isinstance(target, ast.Name) and target.id == "profile_read_only"
                                    for target in item.targets) for item in readonly.body))
        clear_path = branch(main.body, "profile_read_only")
        self.assertTrue(any(isinstance(item, ast.Assign) and expression(item.value, "None")
                            and any(isinstance(target, ast.Name) and target.id == "notice_path"
                                    for target in item.targets) for item in clear_path.body))
        profile_write = one([item for item in main.body if isinstance(item, ast.FunctionDef)
                             and item.name == "ensure_profile_write"], "profile write guard")
        self.assertIsInstance(profile_write.body[0], ast.If)
        self.assertTrue(expression(profile_write.body[0].test, "profile_read_only"))
        self.assertTrue(returns(profile_write.body[0], "False"))
        preferences_gate = one([
            item for item in main.body if isinstance(item, ast.If)
            and expression(item.test, "not ui_test_screen2 and not linux_storage_disabled and not profile_read_only")
            and calls(item, "_platform_local_storage_paths")
        ], "preference path resolution gate")
        self.assertEqual(len(calls(preferences_gate, "_platform_local_storage_paths")), 1)
        self.assertLess(main.body.index(gate), main.body.index(preferences_gate))
        self.assertLess(main.body.index(preferences_gate), main.body.index(linux))
        saved = one([item for item in main.body if isinstance(item, ast.Assign)
                     and any(isinstance(target, ast.Name) and target.id == "saved_preferences"
                             for target in item.targets)], "saved preferences")
        self.assertTrue(expression(saved.value,
                                   "read_only_preferences if profile_read_only else load_app_preferences(preferences_file)"))
        persist = one([item for item in main.body if isinstance(item, ast.FunctionDef)
                       and item.name == "persist_configured_preferences"], "preference writer")
        self.assertIsInstance(persist.body[0], ast.If)
        self.assertTrue(expression(persist.body[0].test, "preferences_file is None or not ensure_profile_write()"))
        self.assertTrue(returns(persist.body[0], "False"))
        self.assertEqual(len(calls(persist, "save_app_preferences")), 1)
        self.assertLess(main.body.index(gate), main.body.index(persist))
        return gate
    def assert_ai_consent_contract(self, module):
        """Check the request-specific consent boundary without opening a window."""
        main = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        functions = {n.name: n for n in ast.walk(main) if isinstance(n, ast.FunctionDef)}
        inspect = functions["inspect_with_ai"]

        def expression(node, source):
            return ast.dump(node) == ast.dump(ast.parse(source, mode="eval").body)

        # The retained review implementation must fail closed while AI assist is unavailable.
        self.assertIsInstance(inspect.body[0], ast.If)
        self.assertTrue(expression(inspect.body[0].test, "not AI_ASSIST_AVAILABLE"))
        self.assertIsInstance(inspect.body[0].body[0], ast.Return)
        def call_named(node, name):
            return [n for n in ast.walk(node) if isinstance(n, ast.Call)
                    and (expression(n.func, name) if "." in name else
                         isinstance(n.func, ast.Name) and n.func.id == name)]

        def assignment(name):
            matches = [n for n in ast.walk(inspect) if isinstance(n, ast.Assign)
                       and isinstance(n.value, ast.Call)
                       and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
            self.assertEqual(len(matches), 1, name)
            return matches[0]

        def guard(condition, start, end, *, statements=None):
            if statements is None:
                statements = inspect.body
            matches = [n for n in statements if isinstance(n, ast.If)
                       and start < n.lineno < end and expression(n.test, condition)
                       and any(isinstance(s, ast.Return) for s in n.body)]
            self.assertTrue(matches, condition)
            return matches[0]

        prepare = assignment("prepared_request")
        self.assertIsInstance(prepare.value, ast.Call)
        self.assertIsInstance(prepare.value.func, ast.Attribute)
        self.assertEqual(prepare.value.func.attr, "prepare_request")
        review = assignment("request_review")
        self.assertTrue(expression(review.value.func, "build_request_review"))
        self.assertTrue(expression(review.value.args[0], "prepared_request"))
        self.assertTrue(expression(review.value.args[1], "image_png"))
        confirmed = assignment("confirmed")
        self.assertTrue(expression(confirmed.value.func, "review_ai_request"))
        self.assertTrue(expression(confirmed.value.args[1], "request_review"))
        self.assertTrue(any(k.arg == "is_current" and expression(k.value, "review_is_current")
                            for k in confirmed.value.keywords))
        arms = call_named(inspect, "ai_send_gate.arm")
        self.assertEqual(len(arms), 1)
        arm = arms[0]
        self.assertLess(prepare.lineno, review.lineno)
        self.assertLess(review.lineno, confirmed.lineno)
        self.assertLess(confirmed.lineno, arm.lineno)

        # OpenAI-Codex_SourceCode03: start timing before any post-confirmation source check.
        confirmation_block = next(
            block for block in inspect.body if isinstance(block, ast.Try) and confirmed in block.body
        )
        self.assertIs(confirmation_block.body[0], confirmed)
        self.assertEqual(len(confirmation_block.body), 2)
        start = confirmation_block.body[1]
        self.assertIsInstance(start, ast.If)
        self.assertTrue(expression(start.test, "confirmed is True"))
        self.assertEqual(len(start.body), 1)
        self.assertFalse(start.orelse)
        self.assertIsInstance(start.body[0], ast.Expr)
        self.assertTrue(expression(start.body[0].value, "mailbox.start_review_deadline()"))
        self.assertEqual(len(call_named(inspect, "mailbox.start_review_deadline")), 1)

        # OpenAI-Codex_SourceCode01: only the selected local text review can bind an extended wait.
        extend_local = functions["extend_local_signal_wait"]
        current_calls = sorted(
            call_named(extend_local, "review_is_current"),
            key=lambda call: (call.lineno, call.col_offset),
        )
        select_calls = call_named(extend_local, "select_wait")
        bind_calls = call_named(extend_local, "mailbox.bind_local_signal_wait")
        self.assertEqual(len(current_calls), 2)
        self.assertEqual(len(select_calls), 1)
        self.assertEqual(len(bind_calls), 1)
        select = select_calls[0]
        bind = bind_calls[0]
        self.assertLess(current_calls[0].lineno, select.lineno)
        self.assertLess(select.lineno, bind.lineno)
        self.assertLess(bind.lineno, current_calls[1].lineno)
        self.assertTrue(expression(select.args[0], "prepared_request"))
        self.assertTrue(any(k.arg == "proof" and expression(k.value, "request_local_model_proof")
                            for k in select.keywords))
        self.assertTrue(any(k.arg == "preflight_is_current" and expression(k.value, "send_scope_is_current")
                            for k in select.keywords))
        extend_try = next(n for n in extend_local.body if isinstance(n, ast.Try))
        guard("review is not request_review or not review_is_current()", extend_try.lineno,
              select.lineno, statements=extend_try.body)
        guard("type(selection) is not LocalSignalWaitSelection", select.lineno,
              bind.lineno, statements=extend_try.body)
        self.assertTrue(call_named(extend_local, "mailbox.revoke_local_signal_wait"))
        opt_in_guards = [n for n in inspect.body if isinstance(n, ast.If) and expression(
            n.test, 'purpose == "signal_review" and request_config.provider == "ollama_local" '
            'and getattr(request_config, "mode", None) == "local" and request_config.modality == "text" '
            'and image_png is None and not request_config.api_key '
            'and isinstance(request_local_model_proof, VerifiedLocalModel) '
            'and "completion" in request_local_model_proof.capabilities',
        )]
        self.assertEqual(len(opt_in_guards), 1, "Full local signal wait eligibility must guard the extension")
        opt_in = opt_in_guards[0]
        eligibility = next(n for n in ast.walk(opt_in) if isinstance(n, ast.If) and n is not opt_in)
        self.assertTrue(expression(eligibility.test,
                                   "callable(can_extend) and callable(select_wait) and callable(cancel_wait) "
                                   "and can_extend(prepared_request, proof=request_local_model_proof) is True"))
        self.assertEqual(ast.unparse(eligibility.body[0]),
                         "review_options['on_extend_local_signal'] = extend_local_signal_wait")
        self.assertTrue(any(k.arg is None and expression(k.value, "review_options")
                            for k in confirmed.value.keywords))

        guard("not _current_visual_source_is_current(target, source_label)", 0, prepare.lineno)
        # OpenAI-Codex_SourceCode03: require strict vision consent on both sides of confirmation.
        initial_vision = [n for n in inspect.body if isinstance(n, ast.If)
                          and n.lineno < prepare.lineno
                          and expression(n.test, 'ai_config.modality == "vision"')]
        self.assertEqual(len(initial_vision), 1)
        guard("vision_scope_reviewed.get() is not True", initial_vision[0].lineno,
              prepare.lineno, statements=initial_vision[0].body)
        decline = guard("confirmed is not True", confirmed.lineno, arm.lineno)
        guard("not request_scope_is_current()", confirmed.lineno, arm.lineno)
        guard('request_config.modality == "vision" and vision_scope_reviewed.get() is not True',
              decline.lineno, arm.lineno)

        # OpenAI-Codex_SourceCode03: bind both initial and in-flight checks to the authorized source.
        source_check = functions["_current_visual_source_is_current"]
        window_branch = next(n for n in source_check.body
                             if isinstance(n, ast.If) and expression(n.test, "check_target is not None"))
        self.assertTrue(any(isinstance(n, ast.Return)
                            and expression(n.value, "authorized_source_is_current(api, check_target, check_source)")
                            for n in window_branch.body))
        self.assertTrue(any(isinstance(n, ast.Return) and expression(
            n.value,
            "authorized_visual_source_is_current(api, None, check_source, visual_scope_display_geometry, "
            "source_size, primary_display_dpi_window[0])",
        ) for n in source_check.body))
        display_check = next(n for n in module.body
                             if isinstance(n, ast.FunctionDef)
                             and n.name == "authorized_visual_source_is_current")
        self.assertTrue(any(expression(
            n, "authorized_source_is_current(api, target, source_label, application_pid)"
        ) for n in call_named(display_check, "authorized_source_is_current")))
        self.assertTrue(any(expression(
            n, "primary_display_scope_is_current(api, dpi_window, expected_geometry, expected_size)"
        ) for n in call_named(display_check, "primary_display_scope_is_current")))
        display_authorization_guard = next(
            n for n in display_check.body if isinstance(n, ast.If)
            and expression(n.test, "not authorized_source_is_current(api, target, source_label, application_pid)")
        )
        self.assertTrue(any(isinstance(n, ast.Return) and expression(n.value, "False")
                            for n in display_authorization_guard.body))
        display_window_branch = next(
            n for n in display_check.body if isinstance(n, ast.If)
            and expression(n.test, "target is not None")
        )
        self.assertTrue(any(isinstance(n, ast.Return) and expression(n.value, "True")
                            for n in display_window_branch.body))
        self.assertTrue(expression(
            display_check.body[-1].value,
            "primary_display_scope_is_current(api, dpi_window, expected_geometry, expected_size)",
        ))

        request_source_check = functions["request_visual_source_is_current"]
        self.assertTrue(any(isinstance(n, ast.Return) and expression(
            n.value,
            "_source_callback_is_current(lambda: _request_visual_source_is_current("
            "request_target, request_source, request_display_geometry, request_source_size, "
            "request_display_dpi_window), api, request_target, request_source, None)",
        ) for n in request_source_check.body))
        request_snapshot_check = functions["_request_visual_source_is_current"]
        # A pending mask selection must invalidate the captured review scope.
        self.assertIsInstance(request_snapshot_check.body[0], ast.If)
        self.assertTrue(expression(request_snapshot_check.body[0].test, "mask_mode is not False"))
        self.assertTrue(isinstance(request_snapshot_check.body[0].body[0], ast.Return)
                        and expression(request_snapshot_check.body[0].body[0].value, "False"))
        self.assertTrue(any(isinstance(n, ast.If) and expression(
            n.test,
            "check_target is not target or check_source != source_label or "
            "expected_geometry is not visual_scope_display_geometry or "
            "expected_size != source_size or dpi_window != primary_display_dpi_window[0]",
        ) and any(isinstance(s, ast.Return) and expression(s.value, "False") for s in n.body)
            for n in request_snapshot_check.body))
        self.assertTrue(any(expression(
            n, "primary_display_scope_is_current(api, dpi_window, expected_geometry, expected_size)"
        ) for n in call_named(request_snapshot_check, "primary_display_scope_is_current")))
        snapshot_window_branch = next(
            n for n in request_snapshot_check.body if isinstance(n, ast.If)
            and expression(n.test, "check_target is not None")
        )
        self.assertTrue(any(isinstance(n, ast.Return) and expression(n.value, "True")
                            for n in snapshot_window_branch.body))
        self.assertTrue(expression(
            request_snapshot_check.body[-1].value,
            "primary_display_scope_is_current(api, dpi_window, expected_geometry, expected_size)",
        ))

        live_review = next(n for n in inspect.body
                           if isinstance(n, ast.FunctionDef) and n.name == "review_is_current")
        returns = [n for n in live_review.body if isinstance(n, ast.Return)]
        self.assertEqual(len(returns), 1)
        self.assertTrue(expression(returns[0].value,
            'request_scope_is_current() and request_reading_reference_is_current() and '
            '(request_config.modality != "vision" or vision_scope_reviewed.get() is True)'))
        def returned_checks(function_name):
            matches = [n for n in inspect.body
                       if isinstance(n, ast.FunctionDef) and n.name == function_name]
            self.assertEqual(len(matches), 1, function_name)
            function = matches[0]
            self.assertEqual(len(function.body), 1, function_name)
            self.assertIsInstance(function.body[0], ast.Return)
            condition = function.body[0].value
            self.assertIsInstance(condition, ast.BoolOp)
            self.assertIsInstance(condition.op, ast.And)
            return condition.values

        scope_checks = returned_checks("request_scope_is_current")
        deadline_check = "not mailbox.deadline_reached()"
        epoch_check = "ai_review_epoch.current(review_ticket)"
        self.assertTrue(expression(scope_checks[0], deadline_check))
        self.assertTrue(expression(scope_checks[1], epoch_check))
        self.assertTrue(expression(scope_checks[-1], epoch_check))
        snapshot_indices = [i for i, check in enumerate(scope_checks)
                            if expression(check, "request_visual_snapshot_is_current()")]
        self.assertEqual(len(snapshot_indices), 1)
        snapshot_index = snapshot_indices[0]
        self.assertGreater(snapshot_index, 1)
        self.assertLess(snapshot_index + 1, len(scope_checks) - 1)
        self.assertTrue(expression(scope_checks[snapshot_index + 1], deadline_check))
        self.assertEqual(sum(expression(check, deadline_check) for check in scope_checks), 2)

        send_scope_checks = returned_checks("send_scope_is_current")
        self.assertEqual(len(send_scope_checks), 3)
        self.assertTrue(expression(send_scope_checks[0], deadline_check))
        self.assertTrue(expression(send_scope_checks[1], "request_scope_is_current()"))
        self.assertTrue(expression(send_scope_checks[2], deadline_check))

        snapshot_checks = returned_checks("request_visual_snapshot_is_current")
        self.assertEqual(len(snapshot_checks), 5)
        self.assertTrue(expression(snapshot_checks[0], "active_page == request_page"))
        self.assertTrue(expression(
            snapshot_checks[1], "visual_scope_generation == request_scope_generation",
        ))
        self.assertTrue(expression(
            snapshot_checks[2],
            "ai_result_scope_is_current(session, scope_generation, api, request_target, target, "
            "request_source, source_label, frame, request_frame, "
            "tuple(source_rect) if source_rect is not None else None, request_rect, "
            "tuple(source_size) if source_size is not None else None, request_source_size, "
            "tuple(vision_masks), request_masks, ai_config, request_config, "
            "source_is_current=request_visual_source_is_current)",
        ))
        self.assertTrue(expression(snapshot_checks[3], "visual_frame_id == request_frame_id"))
        self.assertTrue(expression(
            snapshot_checks[4], "visual_frame_captured_at_ms == request_frame_captured_at_ms",
        ))
        result_scope = next(n for n in module.body
                            if isinstance(n, ast.FunctionDef)
                            and n.name == "ai_result_scope_is_current")
        self.assertTrue(any(expression(
            n, "target_identity_matches(api, request_target, current_target)"
        ) for n in call_named(result_scope, "target_identity_matches")))
        self.assertTrue(any(expression(
            n, "_source_callback_is_current(source_is_current, api, request_target, "
            "request_source, application_pid)"
        ) for n in call_named(result_scope, "_source_callback_is_current")))
        for condition in (
                "request_source == current_source",
                "current_frame is request_frame",
                "current_rect == request_rect",
                "current_source_size == request_source_size",
                "tuple(current_masks) == tuple(request_masks)",
                "current_config is request_config"):
            self.assertTrue(any(expression(n, condition) for n in ast.walk(result_scope)), condition)
        callback_validator = next(n for n in module.body
                                  if isinstance(n, ast.FunctionDef)
                                  and n.name == "_source_callback_is_current")
        callback_authorization_guards = [
            n for n in callback_validator.body if isinstance(n, ast.If)
            and expression(n.test, "not authorized_source_is_current(api, target, source_label, application_pid)")
        ]
        self.assertEqual(len(callback_authorization_guards), 1)
        callback_authorization_guard = callback_authorization_guards[0]
        self.assertEqual(callback_validator.body[0], callback_authorization_guard)
        self.assertEqual(len(callback_authorization_guard.body), 1)
        self.assertTrue(isinstance(callback_authorization_guard.body[0], ast.Return)
                        and expression(callback_authorization_guard.body[0].value, "False"))
        self.assertTrue(any(expression(n, "source_is_current() is True")
                            for n in ast.walk(callback_validator)))

        # Capture must be authorized on both sides, and a failed post-check closes the image.
        capture = next(n for n in module.body if isinstance(n, ast.FunctionDef)
                       and n.name == "authorized_monitor_snapshot")
        foreground_condition = "not foreground_scope_is_current(api, target, application_pid)"
        pre_guards = [n for n in capture.body if isinstance(n, ast.If)
                      and expression(n.test, foreground_condition)]
        self.assertEqual(len(pre_guards), 1)
        capture_calls = call_named(capture, "capture_masked_monitor_snapshot")
        self.assertEqual(len(capture_calls), 1)
        capture_try = next(n for n in capture.body if isinstance(n, ast.Try))
        post_guards = [n for n in capture_try.body if isinstance(n, ast.If)
                       and expression(n.test, foreground_condition)]
        self.assertEqual(len(post_guards), 1)
        self.assertLess(pre_guards[0].lineno, capture_calls[0].lineno)
        self.assertLess(capture_calls[0].lineno, post_guards[0].lineno)
        self.assertIsInstance(post_guards[0].body[0], ast.Raise)
        self.assertTrue(call_named(capture_try.handlers[0], "image.close"))
        self.assertTrue(call_named(capture, "_validated_exclusion_masks"))
        transport = next(n for n in module.body
                         if isinstance(n, ast.FunctionDef) and n.name == "authorize_ai_transport")
        source_callback_calls = call_named(transport, "_source_callback_is_current")
        self.assertEqual(len(source_callback_calls), 2)
        expected_source_callback = (
            "_source_callback_is_current(source_is_current, api, target, source_label, application_pid)"
        )
        self.assertTrue(all(expression(n, expected_source_callback)
                            for n in source_callback_calls))
        source_guards = [n for n in transport.body if isinstance(n, ast.If)
                         and expression(n.test, "not " + expected_source_callback)]
        self.assertEqual(len(source_guards), 2)
        for source_guard in source_guards:
            self.assertEqual(len(source_guard.body), 2)
            self.assertTrue(isinstance(source_guard.body[0], ast.Expr)
                            and expression(source_guard.body[0].value, "gate.revoke(token)"))
            self.assertTrue(isinstance(source_guard.body[1], ast.Return)
                            and expression(source_guard.body[1].value, "False"))
        authorization_guard = next(
            n for n in transport.body if isinstance(n, ast.If)
            and expression(n.test, "not gate.authorize(token)")
        )
        self.assertEqual(len(authorization_guard.body), 1)
        self.assertTrue(isinstance(authorization_guard.body[0], ast.Return)
                        and expression(authorization_guard.body[0].value, "False"))
        self.assertLess(source_guards[0].lineno, authorization_guard.lineno)
        self.assertLess(authorization_guard.lineno, source_guards[1].lineno)
        self.assertTrue(expression(transport.body[-1].value, "True"))
        self.assertEqual(len(call_named(transport, "gate.authorize")), 1)
        send = next(n for n in ast.walk(inspect)
                    if isinstance(n, ast.FunctionDef) and n.name == "request_once")
        self.assertTrue(call_named(send, "mailbox.authorize_send"))
        send_authorization_calls = call_named(send, "authorize_ai_transport")
        self.assertEqual(len(send_authorization_calls), 1)
        self.assertTrue(any(k.arg == "source_is_current"
                            and expression(k.value, "request_visual_source_is_current")
                            for k in send_authorization_calls[0].keywords))
        self.assertTrue(call_named(send, "send_scope_is_current"))
        self.assertTrue(call_named(send, "request_reading_reference_is_current"))
        sends = call_named(send, "request_client.inspect")
        self.assertEqual(len(sends), 1)
        authorizers = [n for n in ast.walk(send) if isinstance(n, ast.FunctionDef)
                       and n.name == "authorize_after_preflight"]
        self.assertEqual(len(authorizers), 1)
        authorize = authorizers[0]
        transactions = [n for n in send.body if isinstance(n, ast.Try) and authorize in n.body]
        self.assertEqual(len(transactions), 1)
        self.assertIn(sends[0], list(ast.walk(transactions[0])))
        authorize_transport = call_named(authorize, "authorize_ai_transport")
        self.assertEqual(len(authorize_transport), 1)
        mailbox_send = call_named(authorize, "mailbox.authorize_send")
        self.assertEqual(len(mailbox_send), 1)
        self.assertLess(authorize_transport[0].lineno, mailbox_send[0].lineno)
        self.assertTrue(any(k.arg == "authorize_send" and expression(k.value, "authorize_after_preflight")
                            for k in sends[0].keywords))
        self.assertTrue(call_named(authorize, "ai_send_gate.revoke"))
        self.assertTrue(call_named(authorize, "send_scope_is_current"))
        self.assertTrue(call_named(authorize, "request_reading_reference_is_current"))
        self.assertTrue(any(k.arg == "confirmed" and expression(k.value, "True")
                            for k in sends[0].keywords))
        self.assertTrue(any(k.arg == "prepared_request" and expression(k.value, "prepared_request")
                            for k in sends[0].keywords))
        self.assertTrue(any(k.arg == "preflight_is_current"
                            and expression(k.value, "send_scope_is_current")
                            for k in sends[0].keywords))
        self.assertTrue(any(k.arg == "authorize_send" for k in sends[0].keywords))
        self.assertTrue(any(k.arg is None and expression(k.value, "wait_options")
                            for k in sends[0].keywords))
        offer_to_worker = next(n for n in ast.walk(send) if isinstance(n, ast.If) and expression(
            n.test, "local_signal_wait_selection is not None",
        ))
        self.assertEqual(ast.unparse(offer_to_worker.body[0]),
                         "wait_options['local_signal_wait_selection'] = local_signal_wait_selection")
        self.assertLess(offer_to_worker.lineno, sends[0].lineno)

        # Coming soon is displayed only in the unavailable branch; legacy controls remain unmounted.
        coming_soon = [n for n in main.body if isinstance(n, ast.If)
                       and expression(n.test, "not AI_ASSIST_AVAILABLE")
                       and call_named(n, "ai_coming_soon.pack")]
        self.assertEqual(len(coming_soon), 1)
        self.assertTrue(any(isinstance(n, ast.Assign)
                            and expression(n.value, 'ttk.Frame(ai_content, style="Panel.TFrame")')
                            and any(isinstance(t, ast.Name) and t.id == "ai_content" for t in n.targets)
                            for n in coming_soon[0].body))
        # Window selection, first-use notice and per-request vision consent stay separate.
        allow = functions["allow"]
        self.assertFalse(any(isinstance(n, ast.Name) and n.id == "vision_scope_reviewed"
                             for n in ast.walk(allow)))
        self.assertFalse(call_named(allow, "complete_notice_decision"))
        self.assertFalse(call_named(allow, "ai_send_gate.arm"))
        self.assert_notice_startup_contract(module)

        self.assertTrue(any(isinstance(n, ast.Call) and expression(n.func, "ttk.Checkbutton")
                            and any(k.arg == "variable" and expression(k.value, "vision_scope_reviewed")
                                    for k in n.keywords) for n in ast.walk(main)))
        self.assertTrue(any(isinstance(n, ast.Assign)
                            and any(isinstance(t, ast.Name) and t.id == "vision_scope_reviewed"
                                    for t in n.targets)
                            and expression(n.value, "tk.BooleanVar(value=False)")
                            for n in ast.walk(main)))
        buttons = [n for n in ast.walk(main) if isinstance(n, ast.Call)
                   and expression(n.func, "ttk.Button")
                   and any(k.arg == "text" and expression(k.value, '"Allow selected window"')
                           for k in n.keywords)]
        self.assertEqual(len(buttons), 1)
        self.assertTrue(any(k.arg == "command" and isinstance(k.value, ast.Lambda)
                            and expression(k.value.body, "confirm_monitor_window()")
                            for k in buttons[0].keywords))
        # OpenAI-Codex_SourceCode03: the button must deny a cancelled or stale selection.
        confirm = functions["confirm_monitor_window"]
        guarded_checks = (
            'active_page != "monitor" or ui_test_screen2',
            'not 0 <= index < len(items)',
            'not monitor_ui.confirm_window(messagebox, root, selected.title, selected.pid, language.current())',
            'active_page != "monitor" or generation != visual_scope_generation'
            ' or picker.current() != index or not 0 <= index < len(items) or items[index] is not selected',
        )
        guards = [node for node in confirm.body if isinstance(node, ast.If)]
        self.assertEqual(len(guards), len(guarded_checks))
        for node, condition in zip(guards, guarded_checks):
            self.assertTrue(expression(node.test, condition), condition)
            self.assertIsInstance(node.body[-1], ast.Return)
            self.assertIsNone(node.body[-1].value)
        self.assertEqual(len(call_named(confirm, "monitor_ui.confirm_window")), 1)
        self.assertEqual(len(call_named(confirm, "allow")), 1)
        self.assertIsInstance(confirm.body[-1], ast.Return)
        self.assertTrue(expression(confirm.body[-1].value, "allow()"))
        self.assertFalse(call_named(confirm, "complete_notice_decision"))
        self.assertFalse(call_named(confirm, "ai_send_gate.arm"))
        self.assertFalse(any(isinstance(node, ast.Name) and node.id == "vision_scope_reviewed"
                             for node in ast.walk(confirm)))

    def test_ai_consent_contract_rejects_in_memory_mutations(self):
        # OpenAI-Codex
        path = (Path(__file__).resolve().parents[3] / "src" / "python"
                / "shadowplayer_worker" / "app" / "scope_preview.py")
        original = ast.parse(path.read_text(encoding="utf-8"))
        for mutation in (
                "truthy_confirmation", "truthy_deadline_start", "initial_truthy_vision", "late_truthy_vision",
                "extension_wrong_review", "extension_wrong_preflight", "extension_truthy_eligibility",
                "extension_missing_completion",
                "send_scope_check_bypassed", "always_current", "source_guard_removed",
                "source_authorization_bypassed", "source_callback_removed",
                "snapshot_call_bypassed", "post_snapshot_deadline_bypassed",
                "snapshot_checks_are_alternatives",
                "preflight_callback_removed", "source_callback_authorization_bypassed",
                "transport_first_check_bypassed", "transport_second_check_bypassed",
                "transport_revoke_removed", "pending_mask_guard_bypassed", "capture_precheck_bypassed",
                "capture_postcheck_bypassed", "capture_close_removed", "send_callback_bypassed",
                "unavailable_ai_guard_bypassed",
                "window_confirmation_bypassed",
                "window_confirmation_stale_selection_allowed"):
            altered = copy.deepcopy(original)
            inspect = next(n for n in ast.walk(altered)
                           if isinstance(n, ast.FunctionDef) and n.name == "inspect_with_ai")
            if mutation == "truthy_confirmation":
                guard = next(n for n in inspect.body if isinstance(n, ast.If)
                             and ast.unparse(n.test) == "confirmed is not True"
                             and any(isinstance(s, ast.Return) for s in n.body))
                guard.test = ast.parse("confirmed is False", mode="eval").body
            elif mutation == "truthy_deadline_start":
                start = next(n for n in ast.walk(inspect) if isinstance(n, ast.If)
                             and ast.unparse(n.test) == "confirmed is True")
                start.test = ast.Name(id="confirmed", ctx=ast.Load())
            elif mutation in ("extension_wrong_review", "extension_wrong_preflight"):
                extend = next(n for n in inspect.body if isinstance(n, ast.FunctionDef)
                              and n.name == "extend_local_signal_wait")
                if mutation == "extension_wrong_review":
                    guard = next(n for n in ast.walk(extend) if isinstance(n, ast.If)
                                 and "review is not request_review" in ast.unparse(n.test))
                    guard.test.values[0] = ast.Constant(value=False)
                else:
                    selection = next(n for n in ast.walk(extend) if isinstance(n, ast.Call)
                                     and ast.unparse(n.func) == "select_wait")
                    next(k for k in selection.keywords if k.arg == "preflight_is_current").value = (
                        ast.Name(id="review_is_current", ctx=ast.Load())
                    )
            elif mutation == "extension_truthy_eligibility":
                eligibility = next(n for n in ast.walk(inspect) if isinstance(n, ast.If)
                                   and "can_extend(prepared_request" in ast.unparse(n.test))
                eligibility.test.values[-1] = eligibility.test.values[-1].left
            elif mutation == "extension_missing_completion":
                completion = "'completion' in request_local_model_proof.capabilities"
                predicates, index = next(
                    (branch.test.values, index)
                    for branch in inspect.body
                    if isinstance(branch, ast.If) and isinstance(branch.test, ast.BoolOp)
                    and isinstance(branch.test.op, ast.And)
                    for index, condition in enumerate(branch.test.values)
                    if ast.unparse(condition) == completion
                )
                del predicates[index]
            elif mutation == "initial_truthy_vision":
                vision_branch = next(n for n in inspect.body if isinstance(n, ast.If)
                                     and ast.unparse(n.test) == "ai_config.modality == 'vision'")
                guard = next(n for n in vision_branch.body if isinstance(n, ast.If)
                             and ast.unparse(n.test) == "vision_scope_reviewed.get() is not True")
                guard.test = ast.parse("not vision_scope_reviewed.get()", mode="eval").body
            elif mutation == "late_truthy_vision":
                guard = next(n for n in inspect.body if isinstance(n, ast.If)
                             and ast.unparse(n.test) ==
                             "request_config.modality == 'vision' and vision_scope_reviewed.get() is not True")
                guard.test.values[1] = ast.parse("not vision_scope_reviewed.get()", mode="eval").body
            elif mutation == "send_scope_check_bypassed":
                send_scope = next(n for n in inspect.body
                                  if isinstance(n, ast.FunctionDef) and n.name == "send_scope_is_current")
                send_scope.body[0].value.values[1] = ast.Constant(value=True)
            elif mutation == "always_current":
                live = next(n for n in inspect.body
                            if isinstance(n, ast.FunctionDef) and n.name == "review_is_current")
                live.body = [ast.Return(value=ast.Constant(value=True))]
            elif mutation == "source_guard_removed":
                guard = next(n for n in inspect.body if isinstance(n, ast.If)
                             and ast.unparse(n.test)
                             == "not _current_visual_source_is_current(target, source_label)")
                guard.test = ast.Constant(value=False)
            elif mutation == "source_authorization_bypassed":
                source_check = next(n for n in ast.walk(altered)
                                    if isinstance(n, ast.FunctionDef)
                                    and n.name == "_current_visual_source_is_current")
                window_branch = next(n for n in source_check.body
                                     if isinstance(n, ast.If)
                                     and ast.unparse(n.test) == "check_target is not None")
                window_return = next(n for n in window_branch.body if isinstance(n, ast.Return))
                window_return.value = ast.Constant(value=True)
            elif mutation in ("snapshot_call_bypassed", "post_snapshot_deadline_bypassed"):
                scope_check = next(n for n in inspect.body
                                   if isinstance(n, ast.FunctionDef)
                                   and n.name == "request_scope_is_current")
                checks = scope_check.body[0].value.values
                snapshot_index = next(i for i, condition in enumerate(checks)
                                      if ast.unparse(condition) == "request_visual_snapshot_is_current()")
                if mutation == "post_snapshot_deadline_bypassed":
                    snapshot_index += 1
                checks[snapshot_index] = ast.Constant(value=True)
            elif mutation in ("source_callback_removed", "snapshot_checks_are_alternatives"):
                snapshot_check = next(n for n in inspect.body
                                      if isinstance(n, ast.FunctionDef)
                                      and n.name == "request_visual_snapshot_is_current")
                condition = snapshot_check.body[0].value
                if mutation == "snapshot_checks_are_alternatives":
                    condition.op = ast.Or()
                else:
                    result_call = next(n for n in condition.values
                                       if isinstance(n, ast.Call)
                                       and isinstance(n.func, ast.Name)
                                       and n.func.id == "ai_result_scope_is_current")
                    source_keyword = next(k for k in result_call.keywords if k.arg == "source_is_current")
                    source_keyword.value = ast.Constant(value=None)
            elif mutation == "preflight_callback_removed":
                request_once = next(n for n in ast.walk(inspect)
                                    if isinstance(n, ast.FunctionDef) and n.name == "request_once")
                inspect_call = next(n for n in ast.walk(request_once)
                                    if isinstance(n, ast.Call)
                                    and isinstance(n.func, ast.Attribute)
                                    and isinstance(n.func.value, ast.Name)
                                    and n.func.value.id == "request_client"
                                    and n.func.attr == "inspect")
                preflight_keyword = next(k for k in inspect_call.keywords
                                         if k.arg == "preflight_is_current")
                preflight_keyword.value = ast.Constant(value=None)
            elif mutation == "source_callback_authorization_bypassed":
                callback_validator = next(n for n in altered.body
                                          if isinstance(n, ast.FunctionDef)
                                          and n.name == "_source_callback_is_current")
                callback_guard = next(n for n in callback_validator.body
                                      if isinstance(n, ast.If)
                                      and ast.unparse(n.test)
                                      == "not authorized_source_is_current(api, target, source_label, application_pid)")
                callback_guard.test = ast.Constant(value=False)
            elif mutation in ("capture_precheck_bypassed", "capture_postcheck_bypassed", "capture_close_removed"):
                capture = next(n for n in altered.body if isinstance(n, ast.FunctionDef)
                               and n.name == "authorized_monitor_snapshot")
                transaction = next(n for n in capture.body if isinstance(n, ast.Try))
                if mutation == "capture_close_removed":
                    transaction.handlers[0].body.pop(0)
                else:
                    statements = capture.body if mutation == "capture_precheck_bypassed" else transaction.body
                    guard = next(n for n in statements if isinstance(n, ast.If)
                                 and ast.unparse(n.test) == "not foreground_scope_is_current(api, target, application_pid)")
                    guard.test = ast.Constant(value=False)
            elif mutation == "unavailable_ai_guard_bypassed":
                inspect.body[0].test = ast.Constant(value=False)
            elif mutation == "send_callback_bypassed":
                request_once = next(n for n in ast.walk(inspect) if isinstance(n, ast.FunctionDef)
                                    and n.name == "request_once")
                inspect_call = next(n for n in ast.walk(request_once) if isinstance(n, ast.Call)
                                    and ast.unparse(n.func) == "request_client.inspect")
                next(k for k in inspect_call.keywords if k.arg == "authorize_send").value = ast.Constant(value=None)
            elif mutation == "pending_mask_guard_bypassed":
                snapshot = next(n for n in ast.walk(altered) if isinstance(n, ast.FunctionDef)
                                and n.name == "_request_visual_source_is_current")
                snapshot.body[0].test = ast.Constant(value=False)
            elif mutation == "window_confirmation_bypassed":
                button = next(node for node in ast.walk(altered) if isinstance(node, ast.Call)
                              and ast.unparse(node.func) == "ttk.Button"
                              and any(item.arg == "text" and isinstance(item.value, ast.Constant)
                                      and item.value.value == "Allow selected window"
                                      for item in node.keywords))
                command = next(item.value for item in button.keywords if item.arg == "command")
                command.body = ast.parse("allow()", mode="eval").body
            elif mutation == "window_confirmation_stale_selection_allowed":
                confirm = next(node for node in ast.walk(altered)
                               if isinstance(node, ast.FunctionDef) and node.name == "confirm_monitor_window")
                guard = next(node for node in confirm.body if isinstance(node, ast.If)
                             and "generation != visual_scope_generation" in ast.unparse(node.test))
                guard.test = ast.Constant(value=False)
            else:
                transport = next(n for n in altered.body
                                 if isinstance(n, ast.FunctionDef)
                                 and n.name == "authorize_ai_transport")
                source_guards = [n for n in transport.body if isinstance(n, ast.If)
                                 and ast.unparse(n.test)
                                 == "not _source_callback_is_current(source_is_current, api, target, source_label, application_pid)"]
                self.assertEqual(len(source_guards), 2)
                if mutation == "transport_first_check_bypassed":
                    source_guards[0].test = ast.Constant(value=False)
                elif mutation == "transport_second_check_bypassed":
                    source_guards[1].test = ast.Constant(value=False)
                else:
                    source_guards[0].body.pop(0)
            with self.subTest(mutation=mutation):
                with self.assertRaises(AssertionError) as rejection:
                    self.assert_ai_consent_contract(altered)
                if mutation == "extension_missing_completion":
                    self.assertIn("Full local signal wait eligibility must guard the extension",
                                  str(rejection.exception))

    def test_notice_startup_contract_rejects_in_memory_mutations(self):
        # OpenAI-Codex_native111_privacy: mutations remain in memory.
        path = (Path(__file__).resolve().parents[3] / "src" / "python"
                / "shadowplayer_worker" / "app" / "scope_preview.py")
        original = ast.parse(path.read_text(encoding="utf-8"))
        for mutation in ("notice_read_only_bypassed", "decline_allowed", "windows_write_guard_bypassed",
                         "linux_write_guard_bypassed", "linux_directory_before_guard",
                         "profile_write_bypassed", "preference_read_bypassed",
                         "preference_write_bypassed", "read_only_preferences_ignored",
                         "read_only_profile_not_loaded", "read_only_notice_path_used"):
            altered = copy.deepcopy(original)
            main = next(item for item in altered.body if isinstance(item, ast.FunctionDef) and item.name == "main")
            gate = next(item for item in main.body if isinstance(item, ast.If)
                        and "notice_is_current" in ast.unparse(item.test))
            if mutation == "notice_read_only_bypassed":
                gate.test = ast.parse("not notice_is_current(notice_path)", mode="eval").body
            elif mutation == "decline_allowed":
                decline = next(item for item in gate.body if isinstance(item, ast.If)
                               and ast.unparse(item.test) == "not accepted")
                decline.test = ast.Constant(value=False)
            elif mutation == "windows_write_guard_bypassed":
                windows = next(item for item in gate.body if isinstance(item, ast.If)
                               and ast.unparse(item.test) == "sys.platform != 'linux'")
                guard = next(item for item in windows.body if isinstance(item, ast.If))
                guard.test = ast.Constant(value=False)
            elif mutation in ("linux_write_guard_bypassed", "linux_directory_before_guard"):
                linux = next(item for item in main.body if isinstance(item, ast.If)
                             and ast.unparse(item.test) == "sys.platform == 'linux' and notice_accepted_this_session")
                remember = linux.body[0].orelse[0]
                transaction = next(item for item in remember.body if isinstance(item, ast.Try))
                if mutation == "linux_write_guard_bypassed":
                    transaction.body[0].test = ast.Constant(value=False)
                else:
                    transaction.body[0], transaction.body[1] = transaction.body[1], transaction.body[0]
            elif mutation == "read_only_profile_not_loaded":
                frozen = next(item for item in main.body if isinstance(item, ast.If)
                              and ast.unparse(item.test) == "frozen_desktop")
                plan = next(item for item in frozen.body if isinstance(item, ast.Try))
                guard = next(item for item in plan.body if isinstance(item, ast.If)
                             and ast.unparse(item.test) == "profile_plan.read_only")
                guard.test = ast.Constant(value=False)
            elif mutation == "read_only_notice_path_used":
                guard = next(item for item in main.body if isinstance(item, ast.If)
                             and ast.unparse(item.test) == "profile_read_only")
                guard.test = ast.Constant(value=False)
            elif mutation in ("profile_write_bypassed", "preference_write_bypassed"):
                name = "ensure_profile_write" if mutation == "profile_write_bypassed" else "persist_configured_preferences"
                function = next(item for item in main.body if isinstance(item, ast.FunctionDef) and item.name == name)
                function.body[0].test = ast.Constant(value=False)
            elif mutation == "preference_read_bypassed":
                gate = next(item for item in main.body if isinstance(item, ast.If)
                            and "not ui_test_screen2" in ast.unparse(item.test)
                            and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                                    and call.func.id == "_platform_local_storage_paths"
                                    for call in ast.walk(item)))
                gate.test = ast.Constant(value=True)
            else:
                saved = next(item for item in main.body if isinstance(item, ast.Assign)
                             and any(isinstance(target, ast.Name) and target.id == "saved_preferences"
                                     for target in item.targets))
                saved.value.test = ast.Constant(value=False)
            with self.subTest(mutation=mutation):
                with self.assertRaises(AssertionError):
                    self.assert_notice_startup_contract(altered)

    def test_notice_gate_precedes_windows_api_and_preference_loading(self):
        # OpenAI-Codex_SourceCode05
        source_path = (Path(__file__).resolve().parents[3] / "src" / "python"
                       / "shadowplayer_worker" / "app" / "scope_preview.py")
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = [node for node in ast.walk(main) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name)]
        resolvers = sorted((node for node in calls if node.func.id == "_platform_local_storage_paths"),
                           key=lambda node: node.lineno)
        self.assertEqual(len(resolvers), 2)
        first = {item.arg: item.value for item in resolvers[0].keywords}
        second = {item.arg: item.value for item in resolvers[1].keywords}
        self.assertIsInstance(first["notice_path_factory"], ast.Name)
        self.assertEqual(first["notice_path_factory"].id, "notice_acceptance_path")
        self.assertIsInstance(first["preferences_path_factory"], ast.Constant)
        self.assertIsNone(first["preferences_path_factory"].value)
        self.assertIsInstance(second["notice_path_factory"], ast.Constant)
        self.assertIsNone(second["notice_path_factory"].value)
        self.assertIsInstance(second["preferences_path_factory"], ast.Name)
        self.assertEqual(second["preferences_path_factory"].id, "app_preferences_path")

        gate = self.assert_notice_startup_contract(module)

        notice_call = next(node for node in ast.walk(gate) if isinstance(node, ast.Call)
                           and isinstance(node.func, ast.Name) and node.func.id == "run_startup_notice")
        decline = next(node for node in gate.body if isinstance(node, ast.If)
                       and ast.unparse(node.test) == "not accepted")
        self.assertTrue(any(isinstance(node, ast.Return) and isinstance(node.value, ast.Constant)
                            and node.value.value == 0 for node in decline.body))
        runtime = next(node for node in calls if node.func.id == "_create_platform_runtime")
        windows_factory = next(item.value for item in runtime.keywords if item.arg == "windows_factory")
        self.assertIsInstance(windows_factory, ast.Name)
        self.assertEqual(windows_factory.id, "Windows")
        self.assertLess(resolvers[0].lineno, gate.lineno)
        self.assertLess(gate.lineno, notice_call.lineno)
        self.assertLess(notice_call.lineno, decline.lineno)
        self.assertLess(decline.lineno, resolvers[1].lineno)
        self.assertLess(resolvers[1].lineno, runtime.lineno)
        for name in ("load_saved_display_language", "load_app_preferences"):
            self.assertTrue(any(node.func.id == name for node in calls))
            self.assertTrue(all(node.lineno > decline.lineno for node in calls if node.func.id == name))
        factory = next(node for node in module.body if isinstance(node, ast.FunctionDef)
                       and node.name == "_create_platform_runtime")
        windows = next(node for node in factory.body if isinstance(node, ast.If)
                       and ast.unparse(node.test) == "platform_name == 'win32'")
        self.assertTrue(any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                            and node.func.id == "windows_factory" for node in ast.walk(windows)))

    def test_public_links_and_ai_capture_consents_remain_independent(self):
        self.assertEqual([url.rsplit("#", 1)[1] for _, url in notice.LEGAL_LINKS], [
            "app-terms", "app-privacy", "app-ip", "app-accessibility",
        ])
        module = ast.parse((Path(__file__).resolve().parents[3] / "src" / "python"
                            / "shadowplayer_worker" / "app" / "scope_preview.py").read_text(encoding="utf-8"))
        self.assert_ai_consent_contract(module)
        self.assertIn("text=\"Allow selected window\"", (
            Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        ).read_text(encoding="utf-8"))
        source = (Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py").read_text(encoding="utf-8")
        self.assertIn('text="Privacy & data use…"', source)
        self.assertIn("command=lambda: open_about(dialog)", source)

    def test_notice_build_version_and_links_match_shared_settings_data(self):
        settings = notice_ui.build_settings_data_summary(2026)
        self.assertIn(f"notice version {notice.NOTICE_VERSION}", settings)
        self.assertIn("withdraw notice acceptance", settings.casefold())
        self.assertEqual(notice.LEGAL_LINKS, (
            ("Terms of use", "https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-terms"),
            ("Privacy", "https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-privacy"),
            ("Copyright and IP", "https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-ip"),
            ("Accessibility", "https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-accessibility"),
        ))
        self.assertTrue(all(anchor in url for (label, url), anchor in zip(
            notice.LEGAL_LINKS, ("#app-terms", "#app-privacy", "#app-ip", "#app-accessibility"),
        )))

    def test_disabled_text_color_contrast_is_computed_above_four_point_five(self):
        source_path = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        source = source_path.read_text(encoding="utf-8")
        self.assertEqual(source.count('foreground=[("disabled", "#78888B")]'), 2)

        def luminance(hex_color):
            channels = [int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
            linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
                      for value in channels]
            return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

        foreground, background = luminance("#78888B"), luminance("#111516")
        ratio = (max(foreground, background) + 0.05) / (min(foreground, background) + 0.05)
        self.assertGreaterEqual(ratio, 4.5)


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_LinuxData
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_SourceCode03
# OpenAI-Codex_snapshot111_identity
# OpenAI-Codex_native111_privacy
