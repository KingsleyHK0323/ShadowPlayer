"""Synthetic identity checks for the hosted XWayland probe.

OpenAI-Codex_SourceCode04
"""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests.python.integration import verify_linux_xwayland as probe


_TITLE = "ShadowPlayer hosted XWayland synthetic"
_INNER_ID = 0x200001
_WRAPPER_ID = 0x200002
_SCREEN_ID = 0x100
_VIEWABLE = 2
_LOGICAL = (1536, 864)


class TkWrapperTests(unittest.TestCase):
    def setUp(self):
        self.screen = SimpleNamespace(id=_SCREEN_ID)
        self.wrapper = Mock(id=_WRAPPER_ID)
        self.wrapper.get_attributes.return_value = SimpleNamespace(
            override_redirect=False, map_state=_VIEWABLE,
        )
        self.wrapper.get_wm_class.return_value = ("synthetic", probe._WINDOW_CLASS)
        self.wrapper.get_wm_name.return_value = _TITLE
        self.inner = Mock(id=_INNER_ID)
        self.inner.query_tree.return_value = SimpleNamespace(root=self.screen, parent=self.wrapper)
        self.root = Mock()
        self.root.winfo_id.return_value = _INNER_ID
        self.root.wm_frame.return_value = hex(_INNER_ID)
        self.connection = Mock()
        self.connection.screen.return_value = SimpleNamespace(root=self.screen)
        self.connection.create_resource_object.return_value = self.inner

    def read_wrapper(self, *, expected_xid=None):
        return probe._tk_wrapper(self.connection, self.root, _TITLE, viewable_state=_VIEWABLE,
                                 expected_xid=expected_xid)

    def test_only_the_direct_tk_wrapper_is_read_when_wm_frame_is_the_inner_id(self):
        self.assertEqual(self.read_wrapper(), (self.inner, self.wrapper, True))
        self.connection.create_resource_object.assert_called_once_with("window", _INNER_ID)
        self.wrapper.query_tree.assert_not_called()
        self.root.wm_frame.assert_not_called()

    def test_waits_for_wrapper_metadata_without_resolving_the_screen_root(self):
        self.inner.query_tree.return_value.parent = self.screen
        self.assertIsNone(self.read_wrapper())
        self.wrapper.get_attributes.assert_not_called()
        self.inner.query_tree.return_value.parent = self.wrapper
        self.wrapper.get_wm_name.side_effect = (None, _TITLE)
        self.assertEqual(self.read_wrapper(), (self.inner, self.wrapper, False))
        self.assertEqual(self.read_wrapper(), (self.inner, self.wrapper, True))

    def test_changed_xid_is_rejected_before_reading_incomplete_metadata(self):
        self.wrapper.id += 1
        self.wrapper.get_wm_name.return_value = None
        with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_IDENTITY$"):
            self.read_wrapper(expected_xid=_WRAPPER_ID)
        self.wrapper.get_wm_name.assert_not_called()

    def test_class_title_override_and_screen_must_match(self):
        cases = (
            ("class", self.wrapper.get_wm_class, ("synthetic", "OtherClass")),
            ("title", self.wrapper.get_wm_name, "Other window"),
            ("override", self.wrapper.get_attributes,
             SimpleNamespace(override_redirect=True, map_state=_VIEWABLE)),
            ("screen", self.inner.query_tree,
             SimpleNamespace(root=SimpleNamespace(id=9), parent=self.wrapper)),
        )
        for field, method, value in cases:
            with self.subTest(field=field):
                with patch.object(method, "return_value", value):
                    with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_IDENTITY$"):
                        self.read_wrapper()


class SwayViewIdentityTests(unittest.TestCase):
    def setUp(self):
        self.geometry = probe._ClientGeometry(
            (1920, 1080), (8, 24, 1024, 640), (8, 24, 1024, 640), (1024, 640),
        )
        self.read_owned_client = Mock(return_value=(_WRAPPER_ID, self.geometry))
        self.output = ("HEADLESS-1", {"x": 0, "y": 0, "width": 1536, "height": 864})
        self.view = {
            "window": _WRAPPER_ID, "pid": os.getpid(), "name": _TITLE, "shell": "xwayland",
            "rect": {"x": 0, "y": 0, "width": 1040, "height": 672},
            "window_rect": {"x": 8, "y": 0, "width": 1024, "height": 640},
            "focused": True, "visible": True,
        }

    def verify(self, *, settling=False, views=None, logical=_LOGICAL, expected_xid=None):
        with patch.object(probe, "_views", return_value=(
            [(self.output, self.view)] if views is None else views
        )):
            return probe._verify_owned_view(
                None, self.read_owned_client, _TITLE, logical,
                expected_xid=expected_xid, settling=settling,
            )

    def test_joins_sway_only_to_the_verified_wrapper_not_the_inner_window(self):
        self.assertIsNone(self.verify())
        self.view["window"] = _INNER_ID
        with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_IDENTITY$"):
            self.verify(settling=True)

    def test_missing_publication_can_wait_at_both_scales_but_final_check_refuses(self):
        for logical in (_LOGICAL, (1280, 720)):
            with self.subTest(logical=logical):
                self.output[1].update(width=logical[0], height=logical[1])
                with patch.dict(self.view, {"name": None, "window": 0}):
                    self.read_owned_client.return_value = (None, None)
                    self.assertEqual(self.verify(settling=True, logical=logical,
                                                 expected_xid=_WRAPPER_ID), "XWAYLAND_VIEW_IDENTITY")
                    with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_IDENTITY$"):
                        self.verify(logical=logical, expected_xid=_WRAPPER_ID)
                self.read_owned_client.return_value = (_WRAPPER_ID, self.geometry)
                self.assertIsNone(self.verify(logical=logical, expected_xid=_WRAPPER_ID))

    def test_pinned_sway_xid_mismatch_is_rejected_even_if_x11_has_not_reappeared(self):
        self.view["window"] = _WRAPPER_ID + 1
        self.read_owned_client.return_value = (None, None)
        with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_IDENTITY$"):
            self.verify(settling=True, expected_xid=_WRAPPER_ID)
        self.read_owned_client.assert_not_called()

    def test_geometry_uses_client_size_and_requires_real_containment(self):
        self.assertIsNone(self.verify())
        for geometry in (
            None,
            probe._ClientGeometry((1000, 640), self.geometry.wrapper, self.geometry.inner, (1024, 640)),
            probe._ClientGeometry((1920, 1080), self.geometry.wrapper, (7, 24, 1024, 640), (1024, 640)),
            probe._ClientGeometry((1920, 1080), self.geometry.wrapper, self.geometry.inner, (1000, 640)),
        ):
            with self.subTest(geometry=geometry):
                self.read_owned_client.return_value = (_WRAPPER_ID, geometry)
                self.assertEqual(self.verify(settling=True), "XWAYLAND_VIEW_GEOMETRY")
                with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_GEOMETRY$"):
                    self.verify()
        self.read_owned_client.return_value = (_WRAPPER_ID, self.geometry)
        self.view["window_rect"]["width"] -= 1
        self.assertEqual(self.verify(settling=True), "XWAYLAND_VIEW_GEOMETRY")
        with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_GEOMETRY$"):
            self.verify()
        self.view["window_rect"]["width"] += 1
        self.assertIsNone(self.verify())

    def test_extra_wrong_shell_wrong_title_and_wrong_pid_fail_closed(self):
        with self.assertRaisesRegex(probe._Failure, "^SWAY_FOREIGN_VIEW$"):
            self.verify(views=[(self.output, self.view), (self.output, dict(self.view))])
        for field, value, code in (
            ("shell", "xdg_shell", "XWAYLAND_VIEW_IDENTITY"),
            ("name", "Other window", "XWAYLAND_VIEW_IDENTITY"),
            ("pid", os.getpid() + 1, "XWAYLAND_VIEW_PID"),
        ):
            with self.subTest(field=field), patch.dict(self.view, {field: value}):
                with self.assertRaisesRegex(probe._Failure, f"^{code}$"):
                    self.verify(settling=True)


class TransitionDeadlineTests(unittest.TestCase):
    def test_metadata_arriving_after_deadline_does_not_pass(self):
        with patch.object(probe.time, "monotonic", side_effect=(0, 0, 0, 5.1)):
            with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_IDENTITY$"):
                probe._await(lambda: True, "XWAYLAND_VIEW_IDENTITY")
