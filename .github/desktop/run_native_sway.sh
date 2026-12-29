#!/usr/bin/env bash
# Authored by: OpenAI-Codex_NativeSwayCIAY
# Run the native shell probe only inside the hosted, isolated Sway session.
set -euo pipefail
umask 077
set -o noclobber

fail() {
  local code=${1:-session}
  case "$code" in
    session|session-no-result|session-no-status|session-process|session-timeout|session-status|session-socket-inode|session-inspection) ;;
    *) code=session ;;
  esac
  printf '%s\n' "SLINT_SHELL_FAIL $code" >&2
  exit 1
}

if [[ ${1:-} == --session ]]; then
  [[ $# == 1 && $EUID != 0 && ${SHADOWPLAYER_HEADLESS_SHELL:-} == 1 ]] || fail
  work="$SHADOWPLAYER_SHELL_WORK"
  finish() {
    local status=$?
    trap - EXIT
    printf '%s\n' "$status" > "$work/session-status" || status=1
    if [[ -n ${SWAYSOCK:-} && -S "$SWAYSOCK" && -O "$SWAYSOCK" &&
          ${SWAYSOCK%/*} == "$XDG_RUNTIME_DIR" ]]; then
      /usr/bin/timeout --kill-after=1s 3s /usr/bin/swaymsg -s "$SWAYSOCK" -q exit >/dev/null 2>&1 || status=1
    else
      status=1
    fi
    exit "$status"
  }
  trap finish EXIT
  [[ -S ${SWAYSOCK:-} && -O "$SWAYSOCK" && ${SWAYSOCK%/*} == "$XDG_RUNTIME_DIR" ]] || fail
  [[ ${WAYLAND_DISPLAY:-} =~ ^wayland-[0-9]{1,6}$ &&
     -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" && -O "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]] || fail
  [[ ${DISPLAY:-} =~ ^:[0-9]{1,6}(\.0)?$ ]] || fail
  # Resolve the hosted workspace before the Sway child invokes the verifier.
  [[ ${GITHUB_WORKSPACE:-} =~ ^/[A-Za-z0-9_./-]+$ && -d "$GITHUB_WORKSPACE" &&
     "$GITHUB_WORKSPACE" == "$(/usr/bin/realpath -e -- "$GITHUB_WORKSPACE" 2>/dev/null)" ]] || fail
  cd -- "$GITHUB_WORKSPACE" 2>/dev/null || fail
  /usr/bin/python3 -I -B "$GITHUB_WORKSPACE/tests/python/integration/verify_native_sway.py" \
    > "$work/probe-output" 2>&1
  exit 0
fi

[[ $# == 0 && $EUID != 0 && ${GITHUB_ACTIONS:-} == true &&
   ${RUNNER_ENVIRONMENT:-} == github-hosted && ${RUNNER_OS:-} == Linux &&
   ${RUNNER_ARCH:-} == X64 && ${GITHUB_JOB:-} == native &&
   ${GITHUB_REPOSITORY:-} == KingsleyHK0323/ShadowPlayer &&
   ${GITHUB_REF:-} == refs/heads/Source_Code &&
   ${GITHUB_SHA:-} =~ ^[0-9a-f]{40}$ ]] || fail
[[ ${RUNNER_TEMP:-} =~ ^/[A-Za-z0-9_./-]+$ && -d "$RUNNER_TEMP" &&
   "$RUNNER_TEMP" == "$(/usr/bin/realpath -e -- "$RUNNER_TEMP")" &&
   ${GITHUB_WORKSPACE:-} =~ ^/[A-Za-z0-9_./-]+$ &&
   "$GITHUB_WORKSPACE" == "$(/usr/bin/realpath -e -- "$GITHUB_WORKSPACE")" &&
   ${CARGO_TARGET_DIR:-} == "$RUNNER_TEMP/shadowplayer-desktop-target" ]] || fail
probe="$CARGO_TARGET_DIR/release/examples/linux_shell_probe"
for file in "$probe" "$GITHUB_WORKSPACE/tests/python/integration/verify_native_sway.py" \
            "$GITHUB_WORKSPACE/.github/desktop/run_native_sway.sh"; do
  [[ -f "$file" && ! -L "$file" && "$file" == "$(/usr/bin/realpath -e -- "$file")" ]] || fail
done
[[ -x "$probe" && "$(/usr/bin/git -C "$GITHUB_WORKSPACE" rev-parse HEAD)" == "$GITHUB_SHA" ]] || fail
for tool in /usr/bin/sway /usr/bin/swaymsg /usr/bin/Xwayland /usr/bin/dbus-run-session \
            /usr/bin/unshare /usr/bin/setpriv /usr/bin/python3; do
  [[ -x "$tool" ]] || fail
done

work="$(/usr/bin/mktemp -d "$RUNNER_TEMP/shadowplayer-sway.XXXXXXXX")"
[[ "$work" == "$RUNNER_TEMP"/shadowplayer-sway.* && ! -L "$work" && -O "$work" ]] || fail
/usr/bin/install -d -m 700 "$work/home" "$work/runtime" "$work/config" "$work/cache" "$work/data" "$work/state"
{
  printf '%s\n' 'xwayland force' 'default_border none' 'gaps inner 0' 'gaps outer 0'
  printf '%s\n' 'output * mode 1920x1080 scale 1'
  printf 'exec /bin/bash "%s/.github/desktop/run_native_sway.sh" --session\n' "$GITHUB_WORKSPACE"
} > "$work/sway.conf"

# Only namespace setup uses sudo. No runner credentials or display overrides enter Sway.
status=0
/usr/bin/timeout --signal=TERM --kill-after=5s 210s \
  /usr/bin/sudo -n /usr/bin/unshare --net --pid --fork --mount-proc --kill-child=SIGKILL -- \
  /usr/bin/setpriv --reuid "$(/usr/bin/id -u)" --regid "$(/usr/bin/id -g)" --clear-groups --no-new-privs \
  /usr/bin/env -i PATH=/usr/bin:/bin LC_ALL=C.UTF-8 \
    GITHUB_ACTIONS="$GITHUB_ACTIONS" GITHUB_REPOSITORY="$GITHUB_REPOSITORY" \
    GITHUB_REF="$GITHUB_REF" GITHUB_SHA="$GITHUB_SHA" GITHUB_WORKSPACE="$GITHUB_WORKSPACE" \
    GITHUB_JOB=native RUNNER_TEMP="$RUNNER_TEMP" RUNNER_OS="$RUNNER_OS" \
    RUNNER_ENVIRONMENT="$RUNNER_ENVIRONMENT" RUNNER_ARCH="$RUNNER_ARCH" CARGO_TARGET_DIR="$CARGO_TARGET_DIR" \
    SHADOWPLAYER_HEADLESS_SHELL=1 SHADOWPLAYER_SHELL_WORK="$work" \
    HOME="$work/home" XDG_RUNTIME_DIR="$work/runtime" XDG_CONFIG_HOME="$work/config" \
    XDG_DATA_HOME="$work/data" XDG_STATE_HOME="$work/state" XDG_CACHE_HOME="$work/cache" \
    XDG_SESSION_TYPE=wayland WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 \
    WLR_RENDERER=pixman LIBGL_ALWAYS_SOFTWARE=1 SLINT_BACKEND=winit-software \
    /usr/bin/dbus-run-session -- /usr/bin/sway --config "$work/sway.conf" \
    >/dev/null 2>&1 || status=$?
# A completed PID namespace has no surviving session processes. Socket files may be stale.
if [[ "$status" == 124 || "$status" == 137 ]]; then fail session-timeout; fi
[[ "$status" == 0 ]] || fail session-process
[[ -f "$work/probe-output" && ! -L "$work/probe-output" ]] || fail session-no-result
[[ -f "$work/session-status" && ! -L "$work/session-status" ]] || fail session-no-status
[[ "$(/usr/bin/stat -c %s "$work/session-status" 2>/dev/null)" -le 3 ]] || fail session-status
probe_status="$(<"$work/session-status")"
[[ "$probe_status" =~ ^[0-9]{1,3}$ ]] && (( 10#$probe_status <= 255 )) || fail session-status
sockets="$(/usr/bin/find "$work/runtime" -type s -print -quit 2>/dev/null)" || fail session-inspection
[[ -z "$sockets" ]] || fail session-socket-inode
[[ "$(/usr/bin/stat -c %s "$work/probe-output" 2>/dev/null)" -le 2048 ]] || fail
mapfile -t rows < "$work/probe-output"
if [[ ${#rows[@]} == 1 && ${rows[0]} =~ ^SLINT_SHELL_FAIL\ [a-z0-9_-]{1,60}$ ]]; then
  printf '%s\n' "${rows[0]}" >&2
  exit 1
fi
[[ "$probe_status" == 0 ]] || fail session-process
[[ ${#rows[@]} == 4 ]] || fail
for i in 0 1 2 3; do
  if (( i % 2 == 0 )); then backend=wayland; else backend=xwayland; fi
  if (( i < 2 )); then scale=125; width=1536; height=864; else scale=150; width=1280; height=720; fi
  pattern="^SLINT_SHELL_OK backend=$backend scale=$scale client_milli=([0-9]{4}) width=$width height=$height pages=6$"
  [[ ${rows[i]} =~ $pattern ]] || fail
  milli=${BASH_REMATCH[1]}
  (( 10#$milli >= 1000 && 10#$milli <= 2000 )) || fail
done
printf '%s\n' "${rows[@]}"
