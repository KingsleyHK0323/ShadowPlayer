//! Scoped pointer evidence for the Signal Catch canvas.
//! OpenAI-Codex_CanvasInput
//! OpenAI-Codex_PenCanvasX

use slint::winit_030::winit::event::{ElementState, MouseButton, TouchPhase, WindowEvent};
use std::time::{Duration, Instant};

// A delayed Slint callback cannot turn an old press into a new hold.
const PRESS_LIFETIME: Duration = Duration::from_millis(250);
const MAX_CONTACTS: usize = 32;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum PointerEffect {
    None,
    Release,
    Interrupt,
    // Reserved for a caller that can identify a relevant unsupported canvas action.
    #[allow(dead_code)]
    Unsupported,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Source {
    SystemPointer,
    Touch,
    #[cfg_attr(not(windows), allow(dead_code))]
    Pen,
}

impl Source {
    fn mask(self) -> i32 {
        match self {
            Self::SystemPointer => 2,
            Self::Touch => 4,
            Self::Pen => 8,
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Token {
    Mouse,
    // A transient Winit contact token, never a device identifier or saved data.
    Touch(u64),
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
struct Contact {
    token: Token,
    source: Option<Source>,
}

#[derive(Clone, Copy)]
#[cfg_attr(not(windows), allow(dead_code))]
enum Signal {
    Down(Contact),
    Move(Contact),
    Up(Contact),
    Cancel(Contact),
    Promoted(Source, bool),
    Conflict,
    Leave,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
#[cfg_attr(not(windows), allow(dead_code))]
enum MouseKind {
    System,
    Promoted(Source),
    Unsupported,
}

#[cfg(any(windows, test))]
fn classify_mouse_type(device_type: i32) -> MouseKind {
    match device_type {
        // An unknown Winit mouse event is only evidence of the system pointer.
        0 | 2 | 16 => MouseKind::System,
        4 => MouseKind::Promoted(Source::Touch),
        8 => MouseKind::Promoted(Source::Pen),
        _ => MouseKind::Unsupported,
    }
}

#[cfg(any(windows, test))]
fn classify_pointer_type(pointer_type: i32) -> Option<Source> {
    match pointer_type {
        2 => Some(Source::Touch),
        3 => Some(Source::Pen),
        _ => None,
    }
}

#[cfg(any(windows, test))]
fn pointer_id(id: u64) -> Option<u32> { u32::try_from(id).ok() }

#[cfg(windows)]
mod platform {
    use super::{classify_mouse_type, classify_pointer_type, pointer_id, MouseKind, Source};

    #[repr(C)]
    struct InputMessageSource {
        device_type: i32,
        origin_id: i32,
    }

    #[link(name = "user32")]
    unsafe extern "system" {
        fn GetCurrentInputMessageSource(source: *mut InputMessageSource) -> i32;
        fn GetPointerType(pointer_id: u32, pointer_type: *mut i32) -> i32;
    }

    // These queries are valid only while handling the current window message.
    pub(super) fn mouse_kind() -> MouseKind {
        let mut source = InputMessageSource { device_type: 0, origin_id: 0 };
        let available = unsafe { GetCurrentInputMessageSource(&mut source) } != 0;
        if available { classify_mouse_type(source.device_type) } else { MouseKind::System }
    }

    pub(super) fn touch_source(id: u64) -> Option<Source> {
        let id = pointer_id(id)?;
        let mut pointer_type = 0_i32;
        if unsafe { GetPointerType(id, &mut pointer_type) } == 0 { return None; }
        classify_pointer_type(pointer_type)
    }
}

#[cfg(not(windows))]
mod platform {
    use super::{MouseKind, Source};

    pub(super) fn mouse_kind() -> MouseKind { MouseKind::System }
    // Winit touch events identify touch, but system pointer events cannot identify a pen.
    pub(super) fn touch_source(_id: u64) -> Option<Source> { Some(Source::Touch) }
}

#[cfg(target_os = "linux")]
fn linux_mouse_source(source: super::canvas_x11::ContactSource, selected: i32) -> Option<Source> {
    use super::canvas_x11::ContactSource;
    match source {
        ContactSource::Pen if selected & 8 != 0 => Some(Source::Pen),
        ContactSource::Pointer | ContactSource::Unavailable if selected & 2 != 0 => Some(Source::SystemPointer),
        _ => None,
    }
}

/// Tracks only a current window gesture. No coordinates or hardware IDs are retained.
#[derive(Default)]
pub struct CanvasInput {
    contacts: Vec<Contact>,
    promoted: u8,
    ambiguous: bool,
    overflow: bool,
    armed_at: Option<Instant>,
    engaged: bool,
    #[cfg(target_os = "linux")]
    pen_release_pending: bool,
}

impl CanvasInput {
    pub fn revoke(&mut self) {
        #[cfg(target_os = "linux")]
        let pending_release = self.pen_release_pending || self.has_pen_contact();
        self.contacts.clear();
        self.promoted = 0;
        self.ambiguous = false;
        self.overflow = false;
        self.armed_at = None;
        self.engaged = false;
        #[cfg(target_os = "linux")]
        { self.pen_release_pending = pending_release; }
    }

    fn interrupt(&mut self) -> PointerEffect {
        self.armed_at = None;
        self.ambiguous = true;
        if std::mem::take(&mut self.engaged) { PointerEffect::Interrupt } else { PointerEffect::None }
    }

    fn reset_if_clear(&mut self) {
        if self.contacts.is_empty() && self.promoted == 0 && !self.overflow {
            self.ambiguous = false;
            self.armed_at = None;
            self.engaged = false;
        }
    }

    fn single_selected(&self, selected: i32) -> bool {
        !self.ambiguous && !self.overflow && self.promoted == 0 && self.contacts.len() == 1
            && self.contacts[0].source.is_some_and(|source| selected & source.mask() != 0)
    }

    fn add_contact(&mut self, contact: Contact) -> bool {
        if self.contacts.iter().any(|c| c.token == contact.token) { return false; }
        if self.contacts.len() >= MAX_CONTACTS {
            // Fail closed until an explicit revoke if the contact limit is exceeded.
            self.overflow = true;
            return false;
        }
        self.contacts.push(contact);
        true
    }

    fn apply(&mut self, signal: Signal, selected: i32, active: bool, now: Instant) -> PointerEffect {
        if !active {
            let engaged = self.engaged;
            self.revoke();
            return if engaged { PointerEffect::Interrupt } else { PointerEffect::None };
        }
        let forced = if self.engaged && !self.single_selected(selected) {
            self.interrupt()
        } else { PointerEffect::None };
        if self.armed_at.is_some() && !self.single_selected(selected) { self.armed_at = None; }
        let effect = match signal {
            Signal::Down(contact) => {
                let clean = self.contacts.is_empty() && self.promoted == 0 && !self.ambiguous && !self.overflow;
                let added = self.add_contact(contact);
                if clean && added && contact.source.is_some_and(|s| selected & s.mask() != 0) {
                    self.armed_at = Some(now);
                    PointerEffect::None
                } else if clean && added && contact.source.is_some() {
                    // A source not selected at press time cannot be armed later.
                    self.armed_at = None;
                    PointerEffect::None
                } else {
                    self.interrupt()
                }
            }
            Signal::Move(contact) => {
                if self.contacts.iter().any(|c| c.token == contact.token && c.source == contact.source)
                    && contact.source.is_some() { PointerEffect::None }
                else {
                    self.add_contact(Contact { token: contact.token, source: None });
                    self.interrupt()
                }
            }
            Signal::Up(contact) | Signal::Cancel(contact) => {
                let cancelled = matches!(signal, Signal::Cancel(_));
                let position = self.contacts.iter().position(|c| c.token == contact.token);
                let same = position.is_some_and(|i| self.contacts[i].source.is_some()
                    && self.contacts[i].source == contact.source);
                let effect = if self.engaged && same && !cancelled && self.single_selected(selected) {
                    self.engaged = false;
                    self.armed_at = None;
                    PointerEffect::Release
                } else if cancelled || !same {
                    self.interrupt()
                } else {
                    self.armed_at = None;
                    PointerEffect::None
                };
                if let Some(i) = position { self.contacts.remove(i); }
                if let Some(source) = contact.source {
                    if !self.contacts.iter().any(|c| c.source == Some(source)) {
                        self.promoted &= !(source.mask() as u8);
                    }
                }
                self.reset_if_clear();
                effect
            }
            Signal::Promoted(source, down) => {
                let bit = source.mask() as u8;
                if down {
                    // A promoted mouse event never creates a pointer authorization.
                    let same_touch = self.contacts.iter().any(|c|
                        matches!(c.token, Token::Touch(_)) && c.source == Some(source));
                    if same_touch { PointerEffect::None }
                    else {
                        self.promoted |= bit;
                        self.interrupt()
                    }
                } else {
                    let mismatched = self.engaged && !self.contacts.iter().any(|c|
                        matches!(c.token, Token::Touch(_)) && c.source == Some(source));
                    self.promoted &= !bit;
                    let effect = if mismatched { self.interrupt() } else { PointerEffect::None };
                    self.reset_if_clear();
                    effect
                }
            }
            Signal::Conflict => {
                if !self.contacts.is_empty() || self.promoted != 0 { self.interrupt() }
                else { PointerEffect::None }
            }
            Signal::Leave => {
                let engaged = self.engaged;
                self.revoke();
                if engaged { PointerEffect::Interrupt } else { PointerEffect::None }
            }
        };
        if forced == PointerEffect::Interrupt { forced } else { effect }
    }

    /// Observe only this window's events. The caller must allow normal Winit dispatch.
    pub fn window_event(&mut self, event: &WindowEvent, selected: i32, active: bool) -> PointerEffect {
        if !active {
            let engaged = self.engaged;
            self.revoke();
            return if engaged { PointerEffect::Interrupt } else { PointerEffect::None };
        }
        #[cfg(target_os = "linux")]
        if self.consume_late_release(event) { return PointerEffect::None; }
        let signal = match event {
            WindowEvent::MouseInput { button: MouseButton::Left, state, .. } => {
                let down = *state == ElementState::Pressed;
                match platform::mouse_kind() {
                    MouseKind::System => {
                        let contact = Contact { token: Token::Mouse, source: Some(Source::SystemPointer) };
                        if down { Signal::Down(contact) } else { Signal::Up(contact) }
                    }
                    MouseKind::Promoted(source) => Signal::Promoted(source, down),
                    MouseKind::Unsupported => {
                        let contact = Contact { token: Token::Mouse, source: None };
                        if down { Signal::Down(contact) } else { Signal::Up(contact) }
                    }
                }
            }
            WindowEvent::MouseInput { state: ElementState::Pressed, .. } => Signal::Conflict,
            WindowEvent::Touch(touch) => {
                let contact = Contact { token: Token::Touch(touch.id), source: platform::touch_source(touch.id) };
                match touch.phase {
                    TouchPhase::Started => Signal::Down(contact),
                    TouchPhase::Moved => Signal::Move(contact),
                    TouchPhase::Ended => Signal::Up(contact),
                    TouchPhase::Cancelled => Signal::Cancel(contact),
                }
            }
            WindowEvent::Focused(false) | WindowEvent::CursorLeft { .. }
            | WindowEvent::Destroyed | WindowEvent::CloseRequested => Signal::Leave,
            _ => {
                if self.engaged && !self.single_selected(selected) { return self.interrupt(); }
                if !self.single_selected(selected) { self.armed_at = None; }
                return PointerEffect::None;
            }
        };
        self.apply(signal, selected, active, Instant::now())
    }

    #[cfg(target_os = "linux")]
    fn take_pen_release(&mut self) -> bool {
        let pending = std::mem::take(&mut self.pen_release_pending);
        pending && !self.contacts.iter().any(|c| c.token == Token::Mouse)
    }

    #[cfg(target_os = "linux")]
    fn consume_late_release(&mut self, event: &WindowEvent) -> bool {
        match event {
            WindowEvent::MouseInput { button: MouseButton::Left, state: ElementState::Pressed, .. } => {
                self.pen_release_pending = false;
                false
            }
            WindowEvent::MouseInput { button: MouseButton::Left, state: ElementState::Released, .. } => {
                self.take_pen_release()
            }
            _ => false,
        }
    }

    #[cfg(target_os = "linux")]
    pub fn has_pen_contact(&self) -> bool {
        self.contacts.iter().any(|c| c.token == Token::Mouse && c.source == Some(Source::Pen))
    }

    /// End a verified pen once, even if Winit has not delivered its release yet.
    #[cfg(target_os = "linux")]
    pub fn end_pen(&mut self, released: bool, selected: i32) -> PointerEffect {
        if !self.has_pen_contact() { return PointerEffect::None; }
        let contact = Contact { token: Token::Mouse, source: Some(Source::Pen) };
        let signal = if released { Signal::Up(contact) } else { Signal::Cancel(contact) };
        let effect = self.apply(signal, selected, true, Instant::now());
        self.pen_release_pending = true;
        effect
    }

    // The Winit release has already arrived, so no late release remains to consume.
    #[cfg(target_os = "linux")]
    pub fn end_pen_window(&mut self, released: bool, selected: i32) -> PointerEffect {
        let effect = self.end_pen(released, selected);
        self.pen_release_pending = false;
        effect
    }

    /// Join a verified X11 source only to this window's current left-button event.
    #[cfg(target_os = "linux")]
    pub fn window_event_with_pen(&mut self, event: &WindowEvent, selected: i32, active: bool,
        source: super::canvas_x11::ContactSource) -> PointerEffect
    {
        if !active { return self.window_event(event, selected, false); }
        if self.consume_late_release(event) { return PointerEffect::None; }
        if let WindowEvent::MouseInput { button: MouseButton::Left, state, .. } = event {
            let source = if *state == ElementState::Pressed {
                linux_mouse_source(source, selected)
            } else {
                // Release can only end the existing contact; it never creates permission.
                self.contacts.iter().find(|c| c.token == Token::Mouse).and_then(|c| c.source)
            };
            let contact = Contact { token: Token::Mouse, source };
            let signal = if *state == ElementState::Pressed { Signal::Down(contact) } else { Signal::Up(contact) };
            return self.apply(signal, selected, active, Instant::now());
        }
        self.window_event(event, selected, active)
    }

    fn permit_at(&mut self, direction: i32, selected: i32, active: bool, now: Instant) -> bool {
        if !active {
            self.revoke();
            return false;
        }
        if !matches!(direction, -1 | 0 | 1) || !self.single_selected(selected) {
            self.armed_at = None;
            if self.engaged { self.ambiguous = true; }
            return false;
        }
        if direction == 0 {
            self.armed_at = None;
            if !self.engaged { return false; }
            self.engaged = false;
            self.armed_at = None;
            return true;
        }
        if self.engaged { return true; }
        let fresh = self.armed_at.is_some_and(|at|
            now.checked_duration_since(at).is_some_and(|age| age <= PRESS_LIFETIME));
        self.armed_at = None;
        if fresh { self.engaged = true; }
        fresh
    }

    /// Permit a Slint pointer action only for the current, selected window hold.
    pub fn permit(&mut self, direction: i32, selected: i32, active: bool) -> bool {
        self.permit_at(direction, selected, active, Instant::now())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn contact(token: Token, source: Source) -> Contact {
        Contact { token, source: Some(source) }
    }

    fn down(input: &mut CanvasInput, c: Contact, selected: i32, now: Instant) {
        assert_eq!(input.apply(Signal::Down(c), selected, true, now), PointerEffect::None);
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn pen_hold_release_and_invalid_end_only_once() {
        let now = Instant::now();
        let pen = contact(Token::Mouse, Source::Pen);
        let touch = contact(Token::Touch(9), Source::Touch);
        let mut input = CanvasInput::default();
        down(&mut input, pen, 8, now);
        assert!(input.has_pen_contact());
        assert!(input.permit_at(1, 8, true, now));
        assert_eq!(input.end_pen(true, 8), PointerEffect::Release);
        assert!(!input.has_pen_contact());
        assert_eq!(input.end_pen(true, 8), PointerEffect::None);
        assert!(!input.permit_at(1, 8, true, now));
        // A delayed release must not be interpreted as the end of a touch.
        assert!(input.pen_release_pending);
        input.revoke();
        assert!(input.pen_release_pending);
        assert!(!input.has_pen_contact());
        down(&mut input, touch, 4, now);
        assert!(input.permit_at(-1, 4, true, now));
        assert!(input.take_pen_release());
        assert!(!input.take_pen_release());
        assert!(input.permit_at(-1, 4, true, now));
        assert_eq!(input.apply(Signal::Up(touch), 4, true, now), PointerEffect::Release);
        down(&mut input, pen, 8, now);
        assert!(input.permit_at(1, 8, true, now));
        assert_eq!(input.end_pen(false, 8), PointerEffect::Interrupt);
        assert!(!input.permit_at(1, 8, true, now));
        assert_eq!(input.end_pen(false, 8), PointerEffect::None);
        input.revoke();
        down(&mut input, pen, 8, now);
        assert!(input.permit_at(1, 8, true, now));
        assert_eq!(input.end_pen_window(true, 8), PointerEffect::Release);
        assert!(!input.pen_release_pending);
        assert_eq!(input.end_pen_window(false, 8), PointerEffect::None);
        down(&mut input, pen, 8, now);
        assert!(input.permit_at(1, 8, true, now));
        // Winit arrived first and no verified XI release was available.
        assert_eq!(input.end_pen_window(false, 8), PointerEffect::Interrupt);
        assert!(!input.pen_release_pending);
        assert!(!input.permit_at(1, 8, true, now));
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn x11_pen_requires_verified_press_and_never_reuses_revoked_evidence() {
        use super::super::canvas_x11::ContactSource;
        assert_eq!(linux_mouse_source(ContactSource::Pen, 8), Some(Source::Pen));
        assert_eq!(linux_mouse_source(ContactSource::Pen, 2), None);
        assert_eq!(linux_mouse_source(ContactSource::Pointer, 8), None);
        assert_eq!(linux_mouse_source(ContactSource::Unavailable, 8), None);
        assert_eq!(linux_mouse_source(ContactSource::Unavailable, 2 | 8), Some(Source::SystemPointer));
        assert_eq!(linux_mouse_source(ContactSource::Pointer, 2 | 8), Some(Source::SystemPointer));

        let now = Instant::now();
        let pen = contact(Token::Mouse, Source::Pen);
        let mut input = CanvasInput::default();
        down(&mut input, pen, 8, now);
        assert!(input.permit_at(1, 8, true, now));
        assert_eq!(input.apply(Signal::Down(pen), 8, true, now), PointerEffect::Interrupt);
        assert!(!input.permit_at(1, 8, true, now));
        input.revoke();
        assert!(!input.permit_at(1, 8, true, now));
        down(&mut input, pen, 8, now);
        assert!(!input.permit_at(1, 2, true, now));
        assert!(!input.permit_at(1, 8, true, now));
    }

    #[test]
    fn selection_and_fresh_press_are_required() {
        let now = Instant::now();
        let mouse = contact(Token::Mouse, Source::SystemPointer);
        let mut input = CanvasInput::default();
        down(&mut input, mouse, 1, now);
        assert!(!input.permit_at(-1, 2, true, now));
        assert_eq!(input.apply(Signal::Up(mouse), 2, true, now), PointerEffect::None);
        down(&mut input, mouse, 2, now);
        assert!(!input.permit_at(-1, 2, true, now + PRESS_LIFETIME + Duration::from_millis(1)));
        assert!(!input.permit_at(-1, 2, true, now + PRESS_LIFETIME));
        assert_eq!(input.apply(Signal::Up(mouse), 2, true, now), PointerEffect::None);
        down(&mut input, mouse, 2, now);
        assert!(input.permit_at(-1, 2 | 4, true, now));
        assert_eq!(input.apply(Signal::Up(mouse), 2, true, now), PointerEffect::Release);
        assert!(!input.permit_at(0, 2, true, now));
        assert!(!input.permit_at(1, 2, true, now));
    }

    #[test]
    fn zero_is_a_single_release_not_a_new_hold() {
        let now = Instant::now();
        let touch = contact(Token::Touch(7), Source::Touch);
        let mut input = CanvasInput::default();
        down(&mut input, touch, 4, now);
        assert!(!input.permit_at(0, 4, true, now));
        assert!(!input.permit_at(1, 4, true, now));
        assert_eq!(input.apply(Signal::Up(touch), 4, true, now), PointerEffect::None);
        down(&mut input, touch, 4, now);
        assert!(input.permit_at(1, 4, true, now));
        assert!(input.permit_at(0, 4, true, now + Duration::from_secs(2)));
        assert!(!input.permit_at(0, 4, true, now));
        assert!(!input.permit_at(-1, 4, true, now));
        assert_eq!(input.apply(Signal::Up(touch), 4, true, now), PointerEffect::None);
    }

    #[test]
    fn overlapping_contacts_cancel_and_require_a_new_press() {
        let now = Instant::now();
        let first = contact(Token::Touch(7), Source::Touch);
        let second = contact(Token::Touch(8), Source::Touch);
        let mut input = CanvasInput::default();
        down(&mut input, first, 4 | 8, now);
        assert!(input.permit_at(-1, 4 | 8, true, now));
        assert_eq!(input.apply(Signal::Down(second), 4 | 8, true, now), PointerEffect::Interrupt);
        assert!(!input.permit_at(1, 4 | 8, true, now));
        assert_eq!(input.apply(Signal::Up(first), 4 | 8, true, now), PointerEffect::None);
        assert!(!input.permit_at(1, 4 | 8, true, now));
        assert_eq!(input.apply(Signal::Up(second), 4 | 8, true, now), PointerEffect::None);
        down(&mut input, first, 4, now);
        assert!(input.permit_at(1, 4, true, now));
        assert_eq!(input.apply(Signal::Cancel(first), 4, true, now), PointerEffect::Interrupt);
        assert!(!input.permit_at(0, 4, true, now));
    }

    #[test]
    fn focus_leave_cross_contact_and_unselected_events_do_not_release_other_sources() {
        let now = Instant::now();
        let pen = contact(Token::Touch(1), Source::Pen);
        let other = contact(Token::Touch(2), Source::Touch);
        let mut input = CanvasInput::default();
        assert_eq!(input.apply(Signal::Leave, 1, true, now), PointerEffect::None);
        down(&mut input, pen, 8, now);
        assert!(input.permit_at(1, 8, true, now));
        assert_eq!(input.apply(Signal::Up(other), 8, true, now), PointerEffect::Interrupt);
        assert!(!input.permit_at(0, 8, true, now));
        input.revoke();
        down(&mut input, pen, 8, now);
        assert!(input.permit_at(-1, 8, true, now));
        assert_eq!(input.apply(Signal::Leave, 8, true, now), PointerEffect::Interrupt);
        assert_eq!(input.apply(Signal::Move(pen), 8, true, now), PointerEffect::None);
        assert!(!input.permit_at(1, 8, true, now));
        input.revoke();
        down(&mut input, pen, 8, now);
        assert!(input.permit_at(1, 8, true, now));
        assert_eq!(input.apply(Signal::Move(pen), 8, false, now), PointerEffect::Interrupt);
        assert!(!input.permit_at(1, 8, true, now));
        down(&mut input, pen, 8, now);
        assert!(input.permit_at(1, 8, true, now));
        assert_eq!(input.apply(Signal::Move(pen), 2, true, now), PointerEffect::Interrupt);
        assert!(!input.permit_at(0, 2, true, now));
    }

    #[test]
    fn unknown_sources_and_contact_overflow_fail_closed() {
        let now = Instant::now();
        let mut input = CanvasInput::default();
        let unknown = Contact { token: Token::Touch(0), source: None };
        down(&mut input, unknown, 4 | 8, now);
        assert!(!input.permit_at(1, 4 | 8, true, now));
        assert_eq!(input.apply(Signal::Up(unknown), 4 | 8, true, now), PointerEffect::None);
        for id in 0..=MAX_CONTACTS {
            let c = contact(Token::Touch(id as u64), Source::Touch);
            assert_eq!(input.apply(Signal::Down(c), 4, true, now), PointerEffect::None);
        }
        assert!(input.overflow);
        for id in 0..MAX_CONTACTS {
            let c = contact(Token::Touch(id as u64), Source::Touch);
            input.apply(Signal::Up(c), 4, true, now);
        }
        down_after_overflow(&mut input, now);
        input.revoke();
        let mouse = contact(Token::Mouse, Source::SystemPointer);
        down(&mut input, mouse, 2, now);
        assert!(input.permit_at(1, 2, true, now));
    }

    fn down_after_overflow(input: &mut CanvasInput, now: Instant) {
        let c = contact(Token::Mouse, Source::SystemPointer);
        input.apply(Signal::Down(c), 2, true, now);
        assert!(!input.permit_at(1, 2, true, now));
    }

    #[test]
    fn promoted_and_unknown_events_never_authorize_a_system_pointer() {
        let now = Instant::now();
        let touch = contact(Token::Touch(5), Source::Touch);
        let mouse = contact(Token::Mouse, Source::SystemPointer);
        let mut input = CanvasInput::default();
        assert_eq!(classify_mouse_type(0), MouseKind::System);
        assert_eq!(classify_mouse_type(2), MouseKind::System);
        assert_eq!(classify_mouse_type(16), MouseKind::System);
        assert_eq!(classify_mouse_type(4), MouseKind::Promoted(Source::Touch));
        assert_eq!(classify_mouse_type(8), MouseKind::Promoted(Source::Pen));
        assert_eq!(classify_mouse_type(1), MouseKind::Unsupported);
        assert_eq!(classify_pointer_type(2), Some(Source::Touch));
        assert_eq!(classify_pointer_type(3), Some(Source::Pen));
        assert_eq!(classify_pointer_type(4), None);
        assert_eq!(pointer_id(u64::from(u32::MAX)), Some(u32::MAX));
        assert_eq!(pointer_id(u64::from(u32::MAX) + 1), None);
        assert_eq!(input.apply(Signal::Promoted(Source::Touch, true), 2, true, now), PointerEffect::None);
        assert!(!input.permit_at(1, 2, true, now));
        assert_eq!(input.apply(Signal::Promoted(Source::Touch, false), 2, true, now), PointerEffect::None);
        down(&mut input, touch, 4, now);
        assert!(input.permit_at(-1, 4, true, now));
        assert_eq!(input.apply(Signal::Promoted(Source::Touch, true), 4, true, now), PointerEffect::None);
        assert_eq!(input.apply(Signal::Promoted(Source::Touch, false), 4, true, now), PointerEffect::None);
        assert_eq!(input.apply(Signal::Up(touch), 4, true, now), PointerEffect::Release);
        down(&mut input, mouse, 2, now);
        assert!(input.permit_at(1, 2, true, now));
        assert_eq!(input.apply(Signal::Promoted(Source::Pen, true), 2 | 8, true, now), PointerEffect::Interrupt);
        assert!(!input.permit_at(0, 2 | 8, true, now));
    }
}
