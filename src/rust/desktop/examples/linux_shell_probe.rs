//! Hosted-only synthetic Slint shell probe. No product services are started.
//! OpenAI-Codex_LinuxShellAY

#[cfg(not(target_os = "linux"))]
fn main() {
    println!("SLINT_SHELL_FAIL platform");
    std::process::exit(1);
}

#[cfg(target_os = "linux")]
mod linux {
    use slint::platform::WindowEvent;
    use slint::winit_030::WinitWindowAccessor;
    use slint::winit_030::winit::raw_window_handle::{
        HasDisplayHandle, HasWindowHandle, RawDisplayHandle, RawWindowHandle,
    };
    use slint::{ComponentHandle, Timer, TimerMode};
    use std::cell::{Cell, RefCell};
    use std::rc::Rc;
    use std::time::{Duration, Instant};

    slint::include_modules!();

    type Check<T> = Result<T, &'static str>;

    #[derive(Clone, Copy, PartialEq)]
    enum Backend {
        Wayland,
        Xwayland,
    }

    impl Backend {
        fn name(self) -> &'static str {
            match self {
                Self::Wayland => "wayland",
                Self::Xwayland => "xwayland",
            }
        }
    }

    #[derive(Clone, Copy)]
    struct Config {
        backend: Backend,
        scale: u32,
    }

    impl Config {
        fn dimensions(self) -> (u32, u32) {
            if self.scale == 125 { (1536, 864) } else { (1280, 720) }
        }
    }

    fn config() -> Check<Config> {
        let args: Vec<_> = std::env::args_os().skip(1).collect();
        if args.len() != 4 || args[0] != "--backend" || args[2] != "--scale" {
            return Err("arguments");
        }
        let backend = match args[1].to_str() {
            Some("wayland") => Backend::Wayland,
            Some("xwayland") => Backend::Xwayland,
            _ => return Err("arguments"),
        };
        let scale = match args[3].to_str() {
            Some("125") => 125,
            Some("150") => 150,
            _ => return Err("arguments"),
        };
        for (key, expected) in [
            ("GITHUB_ACTIONS", "true"), ("RUNNER_ENVIRONMENT", "github-hosted"),
            ("RUNNER_OS", "Linux"), ("SHADOWPLAYER_HEADLESS_SHELL", "1"),
        ] {
            if std::env::var(key).ok().as_deref() != Some(expected) {
                return Err("hosted-required");
            }
        }
        if std::env::var_os("SLINT_SCALE_FACTOR").is_some()
            || std::env::var_os("WINIT_X11_SCALE_FACTOR").is_some()
        {
            return Err("scale-override");
        }
        Ok(Config { backend, scale })
    }

    // The hosted wrapper independently verifies Sway output geometry and window ownership.
    // Bind real Winit handles without exposing their values or opening an IPC connection.
    #[derive(Clone, Copy, PartialEq, Eq)]
    struct Client {
        milli: u32,
        width: u32,
        height: u32,
        handles: (usize, usize),
    }

    fn client(ui: &DeskWindow, cfg: Config) -> Check<Client> {
        let window = ui.window();
        let scale = f64::from(window.scale_factor());
        // The wrapper accepts this bounded range. Client and compositor scales may differ.
        if !scale.is_finite() || !(1.0..=2.0).contains(&scale) { return Err("client-scale"); }
        let size = window.size();
        let result = window.with_winit_window(|w| -> Check<(usize, usize)> {
            let wh = w.window_handle().map_err(|_| "raw-handle")?.as_raw();
            let dh = w.display_handle().map_err(|_| "raw-handle")?.as_raw();
            let handles = match (cfg.backend, wh, dh) {
                (Backend::Wayland, RawWindowHandle::Wayland(w), RawDisplayHandle::Wayland(d)) =>
                    (w.surface.as_ptr() as usize, d.display.as_ptr() as usize),
                (Backend::Xwayland, RawWindowHandle::Xlib(w), RawDisplayHandle::Xlib(d))
                    if w.window != 0 =>
                    (w.window as usize, d.display.ok_or("raw-handle")?.as_ptr() as usize),
                (Backend::Xwayland, RawWindowHandle::Xcb(w), RawDisplayHandle::Xcb(d)) =>
                    (w.window.get() as usize, d.connection.ok_or("raw-handle")?.as_ptr() as usize),
                _ => return Err("raw-backend"),
            };
            if handles.0 == 0 || handles.1 == 0 { return Err("raw-handle"); }
            let wscale = w.scale_factor();
            if !wscale.is_finite() || (wscale - scale).abs() > 0.02 { return Err("client-scale"); }
            let inner = w.inner_size();
            if inner.width.abs_diff(size.width) > 1 || inner.height.abs_diff(size.height) > 1 {
                return Err("client-size");
            }
            if !w.has_focus() { return Err("client-focus"); }
            Ok(handles)
        }).ok_or("raw-handle")?;
        let handles = result?;
        let (width, height) = cfg.dimensions();
        if (f64::from(size.width) / scale - f64::from(width)).abs() > 1.0
            || (f64::from(size.height) / scale - f64::from(height)).abs() > 1.0
        {
            return Err("client-size");
        }
        Ok(Client {
            milli: (scale * 1000.0).round() as u32,
            width: (f64::from(size.width) / scale).round() as u32,
            height: (f64::from(size.height) / scale).round() as u32,
            handles,
        })
    }
    // Inspect only the synthetic client content. Pixels and hashes never leave memory.
    fn frame(ui: &DeskWindow, page: i32) -> Check<u64> {
        if ui.global::<Desk>().get_page() != page { return Err("page-state"); }
        let window = ui.window();
        let scale = window.scale_factor();
        let image = window.take_snapshot().map_err(|_| "snapshot")?;
        let width = image.width() as usize;
        let height = image.height() as usize;
        let pixels = image.as_slice();
        if width.checked_mul(height) != Some(pixels.len()) { return Err("snapshot"); }
        let x0 = (196.0 * scale).ceil() as usize;
        let y0 = (56.0 * scale).ceil() as usize;
        let y1 = height.saturating_sub((36.0 * scale).ceil() as usize);
        if x0 >= width || y0 >= y1 { return Err("snapshot"); }
        let step = (width / 180).max(1);
        let mut colors = [false; 4096];
        let mut opaque = 0usize;
        let mut count = 0usize;
        let mut hash = 14695981039346656037u64;
        for y in (y0..y1).step_by(step) {
            for x in (x0..width).step_by(step) {
                let p = pixels[y * width + x];
                colors[((p.r as usize >> 4) << 8) | ((p.g as usize >> 4) << 4) | (p.b as usize >> 4)] = true;
                opaque += usize::from(p.a != 0);
                count += 1;
                for channel in [p.r, p.g, p.b, p.a] {
                    hash = (hash ^ u64::from(channel)).wrapping_mul(1099511628211);
                }
            }
        }
        if count < 100 || opaque < count / 2 || colors.iter().filter(|&&c| c).count() < 4 {
            return Err("content-blank");
        }
        Ok(hash)
    }

    fn tab(ui: &DeskWindow) {
        ui.window().dispatch_event(WindowEvent::KeyPressed { text: "\t".into() });
        ui.window().dispatch_event(WindowEvent::KeyReleased { text: "\t".into() });
    }

    #[derive(Clone, Copy)]
    enum Phase { Ready, Seek(u8), AfterTab, Observe }

    struct Probe {
        page: i32,
        phase: Phase,
        started: Instant,
        visible_since: Option<Instant>,
        last_hash: Option<u64>,
        decorations_set: bool,
        client: Option<Client>,
        result: Option<Check<Client>>,
    }

    fn set_page(ui: &DeskWindow, page: i32) {
        let desk = ui.global::<Desk>();
        desk.set_consented(true);
        desk.set_profile_ready(true);
        desk.set_reset_required(false);
        desk.set_confirming(false);
        desk.set_busy(false);
        desk.set_running(false);
        desk.set_paused(false);
        desk.set_trained(true);
        desk.set_training_ready(true);
        desk.set_status("Synthetic shell".into());
        desk.set_target_name("Synthetic target".into());
        let samples = |values: &[&str]| {
            slint::ModelRc::new(slint::VecModel::from(
                values.iter().map(|value| slint::SharedString::from(*value)).collect::<Vec<_>>(),
            ))
        };
        desk.set_sources(samples(&["Synthetic source"]));
        desk.set_roots(samples(&["Synthetic workspace"]));
        desk.set_files(samples(&["Synthetic sample"]));
        desk.set_steps(samples(&["Synthetic edit"]));
        desk.set_records(samples(&["Synthetic record"]));
        desk.set_devices(samples(&["Synthetic input"]));
        desk.set_source_index(0);
        desk.set_root_index(0);
        desk.set_file_index(0);
        desk.set_record_index(0);
        desk.set_document("Synthetic document content.".into());
        desk.set_page(page);
    }

    fn tick(ui: &DeskWindow, cfg: Config, probe: &mut Probe, unexpected: bool) -> Check<()> {
        let elapsed = probe.started.elapsed();
        if elapsed >= Duration::from_secs(30) { return Err("timeout"); }
        if unexpected { return Err("unexpected-action"); }
        if matches!(probe.phase, Phase::Ready) {
            // Configure decorations once after Winit creates the native window.
            if !probe.decorations_set {
                probe.decorations_set = ui.window().with_winit_window(|w| {
                    w.set_decorations(false);
                    // Request activation once; client() still requires actual Winit focus.
                    w.focus_window();
                }).is_some();
                if !probe.decorations_set {
                    if elapsed >= Duration::from_secs(10) { return Err("raw-handle"); }
                    return Ok(());
                }
            }
            match client(ui, cfg) {
                Ok(c) => {
                    probe.client = Some(c);
                    probe.phase = Phase::Seek(0);
                }
                Err(code) if elapsed >= Duration::from_secs(10) => return Err(code),
                Err(_) => {}
            }
            return Ok(());
        }
        let current = client(ui, cfg)?;
        if Some(current) != probe.client { return Err("client-changed"); }
        if ui.global::<Desk>().get_page() != probe.page { return Err("page-state"); }
        match probe.phase {
            Phase::Ready => unreachable!(),
            Phase::Seek(n) => {
                if ui.get_shell_focus_ready() {
                    tab(ui);
                    probe.phase = Phase::AfterTab;
                } else if n >= 64 {
                    return Err("focus-unreachable");
                } else {
                    tab(ui);
                    probe.phase = Phase::Seek(n + 1);
                }
            }
            Phase::AfterTab => {
                if ui.get_shell_focus_ready() { return Err("focus-traversal"); }
                probe.phase = Phase::Observe;
            }
            Phase::Observe => {
                let hash = frame(ui, probe.page)?;
                if probe.visible_since.is_none() {
                    if probe.last_hash == Some(hash) { return Err("page-unchanged"); }
                    probe.visible_since = Some(Instant::now());
                }
                if probe.visible_since.unwrap().elapsed() >= Duration::from_millis(1500) {
                    probe.last_hash = Some(hash);
                    if probe.page == 5 {
                        probe.result = Some(Ok(current));
                    } else {
                        probe.page += 1;
                        set_page(ui, probe.page);
                        probe.visible_since = None;
                        probe.phase = Phase::Seek(0);
                    }
                }
            }
        }
        Ok(())
    }

    fn run(cfg: Config) -> Check<Client> {
        let ui = DeskWindow::new().map_err(|_| "window-create")?;
        ui.set_windows_typography(false);
        let unexpected = Rc::new(Cell::new(false));
        let action_seen = unexpected.clone();
        ui.global::<Desk>().on_action(move |_, _| action_seen.set(true));
        set_page(&ui, 0);
        ui.show().map_err(|_| "window-show")?;
        let probe = Rc::new(RefCell::new(Probe {
            page: 0, phase: Phase::Ready, started: Instant::now(), visible_since: None,
            last_hash: None, decorations_set: false, client: None, result: None,
        }));
        let timer = Timer::default();
        let weak = ui.as_weak();
        let state = probe.clone();
        timer.start(TimerMode::Repeated, Duration::from_millis(150), move || {
            let mut state = state.borrow_mut();
            if let Some(ui) = weak.upgrade() {
                if let Err(code) = tick(&ui, cfg, &mut state, unexpected.get()) {
                    state.result = Some(Err(code));
                }
            } else {
                state.result = Some(Err("window-lost"));
            }
            if state.result.is_some() { let _ = slint::quit_event_loop(); }
        });
        let loop_result = slint::run_event_loop();
        timer.stop();
        let _ = ui.hide();
        if loop_result.is_err() { return Err("event-loop"); }
        let result = probe.borrow_mut().result.take().unwrap_or(Err("incomplete"));
        result
    }


    // OpenAI-Codex_SwayFocusBD: provide a real keyboard seat to the isolated headless compositor.
    // No key events are sent. The compositor still determines and reports window focus.
    mod seat {
        use std::ffi::{c_char, c_int, c_void, CStr};
        use std::io::{Read, Seek, SeekFrom, Write};
        use std::os::fd::{AsRawFd, FromRawFd};
        use std::ptr::{addr_of, null, null_mut};

        #[repr(C)]
        struct Interface {
            name: *const c_char, version: c_int, method_count: c_int, methods: *const Message,
            event_count: c_int, events: *const Message,
        }
        #[repr(C)]
        struct Message { name: *const c_char, signature: *const c_char, types: *const *const Interface }
        struct Types<const N: usize>([*const Interface; N]);
        unsafe impl Sync for Types<2> {}
        unsafe impl Sync for Types<5> {}
        unsafe impl Sync for Interface {}
        unsafe impl Sync for Message {}

        #[link(name = "libwayland-client.so.0", kind = "dylib", modifiers = "+verbatim")]
        extern "C" {
            static wl_registry_interface: Interface;
            static wl_seat_interface: Interface;
            fn wl_display_connect(name: *const c_char) -> *mut c_void;
            fn wl_display_disconnect(display: *mut c_void);
            fn wl_display_roundtrip(display: *mut c_void) -> c_int;
            fn wl_proxy_marshal_flags(proxy: *mut c_void, opcode: u32, interface: *const Interface,
                version: u32, flags: u32, ...) -> *mut c_void;
            fn wl_proxy_add_listener(proxy: *mut c_void, listener: *mut c_void, data: *mut c_void) -> c_int;
        }
        #[link(name = "libxkbcommon.so.0", kind = "dylib", modifiers = "+verbatim")]
        extern "C" {
            fn xkb_context_new(flags: u32) -> *mut c_void;
            fn xkb_context_unref(context: *mut c_void);
            fn xkb_keymap_new_from_names(context: *mut c_void, names: *const Names, flags: u32) -> *mut c_void;
            fn xkb_keymap_get_as_string(keymap: *mut c_void, format: u32) -> *mut c_char;
            fn xkb_keymap_unref(keymap: *mut c_void);
        }
        #[repr(C)]
        struct Names {
            rules: *const c_char, model: *const c_char, layout: *const c_char,
            variant: *const c_char, options: *const c_char,
        }
        extern "C" {
            fn memfd_create(name: *const c_char, flags: u32) -> c_int;
            fn free(ptr: *mut c_void);
        }

        static NULL_TYPES: Types<5> = Types([null(); 5]);
        static KEY_REQUESTS: [Message; 4] = [
            Message { name: b"keymap\0".as_ptr().cast(), signature: b"uhu\0".as_ptr().cast(), types: NULL_TYPES.0.as_ptr() },
            Message { name: b"key\0".as_ptr().cast(), signature: b"uuu\0".as_ptr().cast(), types: NULL_TYPES.0.as_ptr() },
            Message { name: b"modifiers\0".as_ptr().cast(), signature: b"uuuuu\0".as_ptr().cast(), types: NULL_TYPES.0.as_ptr() },
            Message { name: b"destroy\0".as_ptr().cast(), signature: b"\0".as_ptr().cast(), types: NULL_TYPES.0.as_ptr() },
        ];
        static KEYBOARD: Interface = Interface {
            name: b"zwp_virtual_keyboard_v1\0".as_ptr().cast(), version: 1,
            method_count: 4, methods: KEY_REQUESTS.as_ptr(), event_count: 0, events: null(),
        };
        static CREATE_TYPES: Types<2> = Types([unsafe { addr_of!(wl_seat_interface) }, addr_of!(KEYBOARD)]);
        static MANAGER_REQUESTS: [Message; 2] = [
            Message { name: b"create_virtual_keyboard\0".as_ptr().cast(), signature: b"on\0".as_ptr().cast(), types: CREATE_TYPES.0.as_ptr() },
            Message { name: b"destroy\0".as_ptr().cast(), signature: b"\0".as_ptr().cast(), types: NULL_TYPES.0.as_ptr() },
        ];
        static MANAGER: Interface = Interface {
            name: b"zwp_virtual_keyboard_manager_v1\0".as_ptr().cast(), version: 1,
            method_count: 2, methods: MANAGER_REQUESTS.as_ptr(), event_count: 0, events: null(),
        };

        #[derive(Default)]
        struct Globals { seats: Vec<u32>, managers: Vec<u32>, removed: bool }
        unsafe extern "C" fn global(data: *mut c_void, _: *mut c_void, name: u32, iface: *const c_char, version: u32) {
            if iface.is_null() || version == 0 { return; }
            let globals = &mut *data.cast::<Globals>();
            let iface = CStr::from_ptr(iface).to_bytes();
            if iface == b"wl_seat" { globals.seats.push(name); }
            if iface == b"zwp_virtual_keyboard_manager_v1" { globals.managers.push(name); }
        }
        unsafe extern "C" fn removed(data: *mut c_void, _: *mut c_void, _: u32) {
            (*data.cast::<Globals>()).removed = true;
        }
        unsafe extern "C" fn capabilities(_: *mut c_void, _: *mut c_void, _: u32) {}
        #[repr(C)]
        struct RegistryListener {
            global: unsafe extern "C" fn(*mut c_void, *mut c_void, u32, *const c_char, u32),
            removed: unsafe extern "C" fn(*mut c_void, *mut c_void, u32),
        }
        #[repr(C)]
        struct SeatListener { capabilities: unsafe extern "C" fn(*mut c_void, *mut c_void, u32) }

        unsafe fn keymap_file() -> Option<(std::fs::File, u32)> {
            let context = xkb_context_new(0);
            if context.is_null() { return None; }
            let names = Names { rules: null(), model: null(), layout: b"us\0".as_ptr().cast(),
                variant: null(), options: null() };
            let map = xkb_keymap_new_from_names(context, &names, 0);
            if map.is_null() { xkb_context_unref(context); return None; }
            let text = xkb_keymap_get_as_string(map, 1);
            xkb_keymap_unref(map);
            xkb_context_unref(context);
            if text.is_null() { return None; }
            let bytes = CStr::from_ptr(text).to_bytes_with_nul();
            let size = u32::try_from(bytes.len()).ok().filter(|n| *n > 1 && *n <= 1_048_576);
            let fd = memfd_create(b"shadowplayer-keymap\0".as_ptr().cast(), 1);
            let result = if let (Some(size), true) = (size, fd >= 0) {
                let mut file = std::fs::File::from_raw_fd(fd);
                if file.write_all(bytes).is_ok() && file.seek(SeekFrom::Start(0)).is_ok() {
                    Some((file, size))
                } else { None }
            } else {
                if fd >= 0 { drop(std::fs::File::from_raw_fd(fd)); }
                None
            };
            free(text.cast());
            result
        }

        unsafe fn serve(display: *mut c_void) -> bool {
            let registry = wl_proxy_marshal_flags(display, 1, addr_of!(wl_registry_interface), 1, 0, null_mut::<c_void>());
            if registry.is_null() { return false; }
            let mut globals = Globals::default();
            let listener = RegistryListener { global, removed };
            if wl_proxy_add_listener(registry, (&listener as *const RegistryListener).cast_mut().cast(),
                (&mut globals as *mut Globals).cast()) != 0 || wl_display_roundtrip(display) < 0 ||
                globals.removed || globals.seats.len() != 1 || globals.managers.len() != 1 {
                return false;
            }
            let seat = wl_proxy_marshal_flags(registry, 0, addr_of!(wl_seat_interface), 1, 0,
                globals.seats[0], (*addr_of!(wl_seat_interface)).name, 1u32, null_mut::<c_void>());
            let manager = wl_proxy_marshal_flags(registry, 0, &MANAGER, 1, 0,
                globals.managers[0], MANAGER.name, 1u32, null_mut::<c_void>());
            if seat.is_null() || manager.is_null() { return false; }
            let seat_listener = SeatListener { capabilities };
            if wl_proxy_add_listener(seat, (&seat_listener as *const SeatListener).cast_mut().cast(), null_mut()) != 0 {
                return false;
            }
            let keyboard = wl_proxy_marshal_flags(manager, 0, &KEYBOARD, 1, 0, seat, null_mut::<c_void>());
            if keyboard.is_null() { return false; }
            let Some((file, size)) = keymap_file() else { return false; };
            wl_proxy_marshal_flags(keyboard, 0, null(), 1, 0, 1u32, file.as_raw_fd(), size);
            if wl_display_roundtrip(display) < 0 || globals.removed { return false; }
            drop(file);
            println!("SHADOWPLAYER_SEAT_READY");
            if std::io::stdout().flush().is_err() { return false; }
            let mut command = [0u8; 1];
            // Keep the Wayland objects and listeners alive until the supervisor releases the seat.
            let done = std::io::stdin().read_exact(&mut command).is_ok() && command == [b'q'];
            std::hint::black_box((&listener, &seat_listener, &globals));
            done
        }

        pub fn run() -> bool {
            if std::env::var("GITHUB_ACTIONS").as_deref() != Ok("true") ||
                std::env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted") ||
                std::env::var("RUNNER_OS").as_deref() != Ok("Linux") ||
                std::env::var("SHADOWPLAYER_HEADLESS_SHELL").as_deref() != Ok("1") {
                return false;
            }
            unsafe {
                let display = wl_display_connect(null());
                if display.is_null() { return false; }
                let result = serve(display);
                wl_display_disconnect(display);
                result
            }
        }
    }

    pub fn main() {
        if std::env::args_os().nth(1).as_deref() == Some(std::ffi::OsStr::new("--seat"))
            && std::env::args_os().nth(2).is_none() {
            if !seat::run() { std::process::exit(1); }
            return;
        }
        let result = config().and_then(|cfg| run(cfg).map(|milli| (cfg, milli)));
        match result {
            Ok((cfg, client)) => {
                println!("SLINT_SHELL_OK backend={} scale={} client_milli={} width={} height={} pages=6",
                         cfg.backend.name(), cfg.scale, client.milli, client.width, client.height);
            }
            Err(code) => {
                println!("SLINT_SHELL_FAIL {code}");
                std::process::exit(1);
            }
        }
    }
}

#[cfg(target_os = "linux")]
fn main() {
    linux::main();
}
