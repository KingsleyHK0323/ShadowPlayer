"""Synthetic contract checks for the hosted native Sway verifier.

OpenAI-Codex_NativeSwayQAAY
"""

import contextlib
import importlib.util
import io
from pathlib import Path
import unittest
from unittest import mock


_SPEC = importlib.util.spec_from_file_location(
    "verify_native_sway", Path(__file__).with_name("verify_native_sway.py")
)
verify = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(verify)

_RECT = {"x": 0, "y": 0, "width": 1536, "height": 864}


def node(**changes):
    result = {
        "id": 12, "shell": "xdg_shell", "pid": 42, "focused": True, "visible": True,
        "rect": dict(_RECT), "window_rect": dict(_RECT), "window": None, "app_id": "synthetic", "border": "none",
        "nodes": [], "floating_nodes": [],
    }
    result.update(changes)
    return result


def tree(*children, output="HEADLESS-1"):
    return {"type": "output", "name": output, "nodes": list(children), "floating_nodes": []}


class NativeSwayContractTests(unittest.TestCase):
    def refused(self, code, function, *args):
        with self.assertRaises(verify.Failure) as caught:
            function(*args)
        self.assertEqual(caught.exception.code, code)

    def test_view_identity_and_mapping(self):
        self.assertIsNone(verify.view_identity(tree(), "wayland", 42, _RECT))
        self.assertIsNone(verify.view_identity(tree(node(focused=False)), "wayland", 42, _RECT))
        self.assertEqual(verify.view_identity(tree(node()), "wayland", 42, _RECT), (12, None))
        x11 = node(shell="xwayland", pid=0, window=123, app_id=None)
        self.assertEqual(verify.view_identity(tree(x11), "xwayland", 42, _RECT), (12, 123))
        self.assertIsNone(verify.view_identity(tree(dict(x11, window=0)), "xwayland", 42, _RECT))

    def test_reject_foreign_or_confused_views(self):
        self.refused("foreign_view", verify.view_identity, tree(node(), node()), "wayland", 42, _RECT)
        self.refused("view_shell", verify.view_identity, tree(node(), output="OTHER"), "wayland", 42, _RECT)
        self.refused("view_shell", verify.view_identity, tree(node()), "xwayland", 42, _RECT)
        for pid in (None, 0, 43, True, "42"):
            self.refused("view_pid", verify.view_identity, tree(node(pid=pid)), "wayland", 42, _RECT)
        self.refused("view_pid", verify.view_identity,
                     tree(node(shell="xwayland", pid=43, window=123)), "xwayland", 42, _RECT)
        self.refused("xid_identity", verify.view_identity,
                     tree(node(shell="xwayland", pid=0, window=True)), "xwayland", 42, _RECT)
        self.refused("x11_identity", verify.verify_x11_pid, 43, 42)
        self.refused("x11_identity", verify.verify_x11_pid, True, 1)

    def test_client_decoration_content_bounds(self):
        for border in ("none", "csd"):
            self.assertEqual(verify.view_identity(tree(node(border=border)), "wayland", 42, _RECT), (12, None))
            for content in (None, {}, dict(_RECT, x=1), dict(_RECT, y=-1), dict(_RECT, width=1535),
                            dict(_RECT, height=863), dict(_RECT, x=False), dict(_RECT, width=True)):
                self.refused("view_geometry", verify.view_identity,
                             tree(node(border=border, window_rect=content)), "wayland", 42, _RECT)
        for border in ("normal", "pixel", None):
            self.refused("view_geometry", verify.view_identity,
                         tree(node(border=border)), "wayland", 42, _RECT)
        for floating in ("user_on", "auto_on"):
            self.refused("view_geometry", verify.view_identity,
                         tree(node(border="csd", floating=floating)), "wayland", 42, _RECT)

    def test_geometry_and_tree_bounds(self):
        for rect in (dict(_RECT, width=1535), dict(_RECT, x=1), dict(_RECT, height=True),
                     dict(_RECT, y=-1), {}):
            self.refused("view_geometry", verify.view_identity,
                         tree(node(rect=rect)), "wayland", 42, _RECT)
        self.refused("tree_shape", verify.views, {"nodes": [], "floating_nodes": None})
        self.refused("tree_shape", verify.views, tree(*([node()] * 129)))

    def test_exact_output_and_client_scale(self):
        raw = b"SLINT_SHELL_OK backend=xwayland scale=125 client_milli=1000 width=1536 height=864 pages=6\n"
        self.assertEqual(verify.success_line(raw, "xwayland", 125, (1536, 864)), raw.decode("ascii"))
        for bad in (raw + b"extra", raw.rstrip(), raw.replace(b"1000", b"0999"),
                    raw.replace(b"1000", b"2001"), raw.replace(b"pages=6", b"pages=5"),
                    raw.replace(b"width=1536", b"width=1280"), raw.replace(b"scale=125", b"scale=150")):
            self.refused("probe_output", verify.success_line, bad, "xwayland", 125, (1536, 864))
        self.refused("probe_output", verify.success_line, raw, "wayland", 125, (1536, 864))

    def test_deadline_and_output_guard(self):
        with mock.patch.object(verify.time, "monotonic", return_value=10):
            self.assertEqual(verify.remaining(12, 3), 2)
            self.refused("timeout", verify.remaining, 10, 3)
        with mock.patch.object(verify, "ipc", return_value=[{"name": "OTHER", "active": True}]) as ipc:
            self.refused("output_identity", verify.set_scale, "synthetic", 1.25, 100)
            self.assertEqual(ipc.call_count, 1)
        with mock.patch.object(verify, "ipc", side_effect=[
            [{"name": "HEADLESS-1", "active": True}], tree(node())
        ]) as ipc:
            self.refused("session_not_empty", verify.set_scale, "synthetic", 1.25, 100)
            self.assertEqual(ipc.call_count, 2)

    def test_child_environment_has_no_fallback(self):
        env = dict.fromkeys(("HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                             "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_SESSION_TYPE", "WLR_BACKENDS",
                             "WLR_HEADLESS_OUTPUTS", "WLR_RENDERER", "LIBGL_ALWAYS_SOFTWARE",
                             "SLINT_BACKEND"), "synthetic")
        env.update(WAYLAND_DISPLAY="wayland-1", DISPLAY=":4", WAYLAND_SOCKET="9",
                   XAUTHORITY="synthetic", SLINT_SCALE_FACTOR="2", WINIT_X11_SCALE_FACTOR="2",
                   GITHUB_ACTIONS="wrong", RUNNER_ENVIRONMENT="wrong", RUNNER_OS="wrong",
                   SHADOWPLAYER_HEADLESS_SHELL="wrong", SWAYSOCK="synthetic")
        with mock.patch.dict(verify.os.environ, env, clear=True):
            wayland = verify.child_env("wayland", ":4")
            x11 = verify.child_env("xwayland", ":4")
        self.assertNotIn("DISPLAY", wayland)
        self.assertNotIn("WAYLAND_DISPLAY", x11)
        self.assertEqual(x11["DISPLAY"], ":4")
        for child in (wayland, x11):
            for key in ("WAYLAND_SOCKET", "XAUTHORITY", "SLINT_SCALE_FACTOR", "WINIT_X11_SCALE_FACTOR", "SWAYSOCK"):
                self.assertNotIn(key, child)
            self.assertEqual({key: child[key] for key in (
                "GITHUB_ACTIONS", "RUNNER_ENVIRONMENT", "RUNNER_OS", "SHADOWPLAYER_HEADLESS_SHELL"
            )}, {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
                 "RUNNER_OS": "Linux", "SHADOWPLAYER_HEADLESS_SHELL": "1"})

    def test_continuous_visibility_and_final_unmap(self):
        visible = verify.Visibility()
        visible.observe(None, 0)
        for now in (1, 1.5, 2, 2.5):
            visible.observe((12, 123), now)
        visible.observe(None, 2.6)
        visible.observe(None, 2.8)
        visible.finish(3)
        self.refused("view_changed", visible.observe, (12, 123), 3.1)
        self.refused("probe_visibility", visible.finish, 3.3)

    def test_visibility_rejects_switch_gap_and_short_display(self):
        visible = verify.Visibility()
        self.refused("probe_visibility", visible.finish, 0)
        visible.observe((12, None), 0)
        self.refused("view_changed", visible.observe, (13, None), 0.1)
        self.refused("probe_visibility", visible.observe, (12, None), 0.76)
        visible.observe(None, 0.2)
        self.refused("probe_visibility", visible.finish, 0.3)
        self.refused("view_changed", visible.observe, (12, None), 0.3)
        self.refused("view_changed", verify.view_identity,
                     tree(node(focused=False)), "wayland", 42, _RECT, (12, None))
        self.assertIsNone(verify.view_identity(tree(node(focused=False, visible=False)),
                                              "wayland", 42, _RECT, (12, None)))
        self.refused("view_changed", verify.view_identity,
                     tree(node(id=13, focused=False, visible=False)), "wayland", 42, _RECT, (12, None))

    def test_only_fixed_rust_failures_are_reported(self):
        for code in ("hosted-required", "client-size", "timeout", "page-unchanged"):
            raw = ("SLINT_SHELL_FAIL " + code + "\n").encode("ascii")
            self.refused("rust-" + code, verify.probe_result, raw, 1, "wayland", 125, (1536, 864))
            self.refused("probe_output", verify.probe_result, raw, 0, "wayland", 125, (1536, 864))
        for raw in (b"SLINT_SHELL_FAIL private\n", b"SLINT_SHELL_FAIL timeout\nextra",
                    b"SLINT_SHELL_FAIL timeout", b"SLINT_SHELL_FAIL /private\n"):
            self.refused("probe_output", verify.probe_result, raw, 1, "wayland", 125, (1536, 864))
        self.refused("probe_output", verify.probe_result, b"SLINT_SHELL_FAIL timeout\n", 2,
                     "wayland", 125, (1536, 864))

    def test_no_partial_or_untrusted_console_output(self):
        capture = io.StringIO()
        with mock.patch.object(verify.sys, "argv", ["probe"]), \
             mock.patch.object(verify, "check_host", return_value=("socket", 10, ":4", "probe")), \
             mock.patch.object(verify, "set_scale"), \
             mock.patch.object(verify, "run_probe", side_effect=["partial\n", verify.Failure("untrusted")]), \
             contextlib.redirect_stdout(capture):
            self.assertEqual(verify.main(), 1)
        self.assertEqual(capture.getvalue(), "SLINT_SHELL_FAIL internal\n")


if __name__ == "__main__":
    unittest.main()
