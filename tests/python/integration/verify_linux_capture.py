"""Hosted Xvfb checks for bounded X11 capture. OpenAI-Codex_LinuxCapture."""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import sys


EXPECTED_REPOSITORY = "KingsleyHK0323/ShadowPlayer"
EXPECTED_REF = "refs/heads/Source_Code"
PRACTICE_SIZE = (480, 300)


def _hosted_x11_environment() -> bool:
    return (
        sys.platform == "linux"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("GITHUB_REPOSITORY") == EXPECTED_REPOSITORY
        and os.environ.get("GITHUB_REF") == EXPECTED_REF
        and os.environ.get("RUNNER_OS") == "Linux"
        and os.environ.get("SHADOWPLAYER_HOSTED_LINUX_X11") == "1"
        and bool(os.environ.get("DISPLAY"))
        and not os.environ.get("WAYLAND_DISPLAY")
    )


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments:
        print("SHADOWPLAYER_LINUX_CAPTURE_FAILED stage=arguments")
        return 1
    if not _hosted_x11_environment():
        print("SHADOWPLAYER_LINUX_CAPTURE_FAILED stage=host_gate")
        return 1

    source_root = Path(__file__).resolve().parents[3]
    python_source = source_root / "src" / "python"
    if not python_source.is_dir():
        print("SHADOWPLAYER_LINUX_CAPTURE_FAILED stage=source_path")
        return 1
    sys.path.insert(0, str(python_source))

    root = canvas = api = host = None
    canvas_image = region_image = full_image = masked_image = None
    stage = "imports"
    try:
        import tkinter as tk

        from shadowplayer_worker.app.scope_preview import capture_masked_monitor_snapshot
        from shadowplayer_worker.devices.linux_windows import LinuxWindows
        from shadowplayer_worker.perception import region_preview
        from shadowplayer_worker.practice.practice_host import PracticeHost

        api = LinuxWindows()
        if not api.region_available():
            stage = "region_capability"
            raise RuntimeError

        stage = "app_window"
        root = tk.Tk(className="ShadowPlayer")
        root.title("ShadowPlayer")
        root.geometry("520x340+0+0")
        root.resizable(False, False)
        canvas = tk.Canvas(
            root, width=PRACTICE_SIZE[0], height=PRACTICE_SIZE[1],
            background="#123456", highlightthickness=0, borderwidth=0,
        )
        canvas.pack(anchor="nw")
        canvas.create_rectangle(10, 10, 30, 30, fill="#e04020", outline="#e04020")
        root.update_idletasks()
        root.deiconify()
        root.update()
        if api.register_application_window(root) is not True:
            print(f"SHADOWPLAYER_LINUX_REGISTRATION_DIAGNOSTIC reason={api.registration_failure()}")
            raise RuntimeError

        stage = "canvas_capture"
        canvas_image = api.capture_canvas(canvas.winfo_id(), PRACTICE_SIZE)
        if (canvas_image is None or canvas_image.size != PRACTICE_SIZE
                or canvas_image.getpixel((15, 15)) != (224, 64, 32)
                or canvas_image.getpixel((40, 40)) != (18, 52, 86)
                or api.capture_canvas(canvas.winfo_id(), (479, 300)) is not None):
            raise RuntimeError

        stage = "region_capture"
        origin_x, origin_y = api.primary_root_origin()
        box = (
            canvas.winfo_rootx() - origin_x,
            canvas.winfo_rooty() - origin_y,
            canvas.winfo_rootx() - origin_x + PRACTICE_SIZE[0],
            canvas.winfo_rooty() - origin_y + PRACTICE_SIZE[1],
        )
        primary_size = api.primary_size()
        expected_display = api.display_geometry(root.winfo_id())
        region_image = region_preview.capture(
            box, primary_size, api,
            expected_geometry=expected_display,
            dpi_window=root.winfo_id(),
        )
        if (region_image is None or region_image.size != PRACTICE_SIZE
                or region_image.getpixel((15, 15)) != (224, 64, 32)):
            raise RuntimeError

        stage = "practice_launch"
        root.withdraw()
        root.update_idletasks()
        host = PracticeHost.launch(secrets.token_hex(16), "dry", 0, api=api)
        handle, pid = host.hwnd, host.pid
        target = api.identify(handle)
        if (target is None or target.handle != handle or target.pid != pid
                or target.title != "ShadowPlayer Practice"
                or target.kind != "Shadowplayerpracticev1"
                or target.size != PRACTICE_SIZE):
            raise RuntimeError

        stage = "selected_window_capture"
        if api.scope_uncovered(target, (0, 0, *PRACTICE_SIZE), ()) is not True:
            raise RuntimeError
        full_image = api.render(handle, PRACTICE_SIZE)
        masked_image = capture_masked_monitor_snapshot(
            api, target, (0, 0, *PRACTICE_SIZE), ((10, 10, 30, 30),),
        )
        if (full_image is None or masked_image is None
                or full_image.size != PRACTICE_SIZE or masked_image.size != PRACTICE_SIZE
                or masked_image.getpixel((15, 15)) != (0, 0, 0)
                or full_image.getpixel((40, 40)) != masked_image.getpixel((40, 40))
                or full_image.tobytes() == masked_image.tobytes()):
            raise RuntimeError

        stage = "stale_target_rejection"
        process = host._process
        host.stop()
        process.wait(timeout=5.0)
        host = None
        if process.poll() is None or api.identify(handle) is not None:
            raise RuntimeError
        try:
            api.render(handle, PRACTICE_SIZE)
        except OSError:
            pass
        else:
            raise RuntimeError

        print("SHADOWPLAYER_LINUX_CAPTURE_OK canvas=1 region=1 mask=1 stale=1")
        return 0
    except BaseException:
        print(f"SHADOWPLAYER_LINUX_CAPTURE_FAILED stage={stage}")
        return 1
    finally:
        for image in (masked_image, full_image, region_image, canvas_image):
            if image is not None:
                try:
                    image.close()
                except Exception:
                    pass
        if host is not None:
            try:
                process = host._process
                host.stop()
                process.wait(timeout=5.0)
            except Exception:
                pass
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
        if api is not None:
            api.close()


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_LinuxCapture
# Signature: OpenAI-Codex_LinuxCore

# Signature: OpenAI-Codex_SC01

# Signature: OpenAI-Codex_DualFix03_SC01
