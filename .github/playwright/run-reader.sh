#!/usr/bin/env bash
# OpenAI-Codex_localization_architect
# Modified by: OpenAI-Codex_GitHubREPOManager01
# Run only in a disposable GitHub-hosted Ubuntu 24.04 job.
# Forward only approved reader diagnostics.
set -uo pipefail
exec 2>/dev/null

emit_fail() {
  printf 'READERQA|FAIL|code=%s\n' "$1"
  exit 1
}

emit_stage() {
  case "$1" in
    SESSION|ENVIRONMENT|AT_SPI_SETUP|AT_SPI_READY|MONITOR|CALIBRATION_CAPTURE|CALIBRATION_PLAYBACK|CALIBRATION_VERIFIED|WINDOW_MANAGER|DISPATCHER|ORCA|READER_CHECKS|SPEECH_CAPTURE_FINISH|SPEECH_PCM|SPEECH_VERIFIED|CLEANUP|CLEANUP_COMPLETE)
      printf 'READERQA|STAGE|code=%s\n' "$1" ;;
    *) emit_fail INVALID_STAGE ;;
  esac
}

if [ "$(printenv GITHUB_ACTIONS 2>/dev/null)" != "true" ] ||
   [ "$(printenv RUNNER_OS 2>/dev/null)" != "Linux" ] ||
   [ "$(printenv RUNNER_ENVIRONMENT 2>/dev/null)" != "github-hosted" ] ||
   [ -z "$(printenv RUNNER_TEMP 2>/dev/null)" ]; then
  emit_fail HOSTED_RUNNER_REQUIRED
fi

if [ ! -r /etc/os-release ] ||
   ! grep -Eq '^ID="?ubuntu"?$' /etc/os-release ||
   ! grep -Eq '^VERSION_ID="?24\.04"?$' /etc/os-release; then
  emit_fail UBUNTU_2404_REQUIRED
fi

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P) || emit_fail SCRIPT_PATH_INVALID
cd "$SCRIPT_DIR" || emit_fail SCRIPT_DIRECTORY_UNAVAILABLE
RUNNER_TEMP=$(printenv RUNNER_TEMP)
if [ ! -d "$RUNNER_TEMP" ]; then
  emit_fail RUNNER_TEMP_UNAVAILABLE
fi

# GitHub-hosted image prerequisites; this script deliberately does not install packages:
# nodejs, google-chrome-stable, orca, speech-dispatcher,
# speech-dispatcher-espeak-ng, espeak-ng, python3, python3-speechd,
# dbus-x11, at-spi2-core, xvfb, xauth, openbox, pulseaudio-utils.
for binary in node python3 orca speech-dispatcher spd-say espeak-ng pactl paplay parec \
              dbus-run-session xvfb-run xauth openbox timeout gdbus dbus-update-activation-environment; do
  command -v "$binary" >/dev/null 2>&1 || emit_fail MISSING_REQUIRED_TOOL
done
if ! command -v google-chrome >/dev/null 2>&1 &&
   ! command -v google-chrome-stable >/dev/null 2>&1; then
  emit_fail MISSING_CHROME
fi

if ! node --input-type=module -e "import fs from 'node:fs'; const source=JSON.parse(fs.readFileSync('package.json','utf8')); const installed=JSON.parse(fs.readFileSync('node_modules/playwright/package.json','utf8')); if ((source.devDependencies?.playwright ?? source.dependencies?.playwright) !== '1.66.0' || installed.version !== '1.66.0') process.exit(2);" >/dev/null 2>&1; then
  emit_fail PLAYWRIGHT_166_REQUIRED
fi

if [ "${PULSE_SERVER:-}" != "unix:$RUNNER_TEMP/shadowplayer-pulse/native" ] ||
   [ ! -S "$RUNNER_TEMP/shadowplayer-pulse/native" ]; then
  emit_fail CI_PULSE_SERVER_REQUIRED
fi

if [ "$(printenv READER_SESSION_READY 2>/dev/null)" != "1" ]; then
  export READER_SESSION_READY=1
  # Modified by: OpenAI-Codex_GitHubREPOManager01
  emit_stage SESSION
  # The session wrapper owns its own process group. Keep server clients below in foreground mode.
  timeout --kill-after=5s 15m dbus-run-session -- xvfb-run -a \
    -s '-screen 0 1440x900x24 -nolisten tcp' bash "$SCRIPT_DIR/run-reader.sh" 2>/dev/null
  case "$?" in
    0) exit 0 ;;
    124|137) emit_fail READER_SESSION_TIMEOUT ;;
    *) emit_fail READER_SESSION_FAILED ;;
  esac
fi

umask 077
PRIVATE_ROOT=$(mktemp -d "$RUNNER_TEMP/shadowplayer-readerqa.XXXXXX") || emit_fail PRIVATE_TEMP_UNAVAILABLE
chmod 700 "$PRIVATE_ROOT" || emit_fail PRIVATE_TEMP_UNAVAILABLE
mkdir -m 700 "$PRIVATE_ROOT/home" "$PRIVATE_ROOT/home/.config" \
  "$PRIVATE_ROOT/home/.cache" "$PRIVATE_ROOT/tmp" "$PRIVATE_ROOT/runtime" || emit_fail PRIVATE_TEMP_UNAVAILABLE
export HOME="$PRIVATE_ROOT/home"
export XDG_RUNTIME_DIR="$PRIVATE_ROOT/runtime"
export XDG_CONFIG_HOME="$PRIVATE_ROOT/home/.config"
export XDG_CACHE_HOME="$PRIVATE_ROOT/home/.cache"
export TMPDIR="$PRIVATE_ROOT/tmp"
export READER_ORCA_DEBUG_FILE="$PRIVATE_ROOT/orca-debug.log"

OPENBOX_PID=
OPENBOX_ID=
ORCA_PID=
ORCA_ID=
SPEECHD_PID=
SPEECHD_ID=
CAPTURE_PID=
CAPTURE_ID=
READER_MODULE=
READER_PARENT_PID=$BASHPID
READER_SINK=shadowplayer_reader_ci
READER_SOURCE="$READER_SINK.monitor"
PCM_RATE=16000
PCM_CHUNK=1600

owned_child() {
  timeout --kill-after=1s 5s python3 - "$1" "$2" "$3" "$READER_PARENT_PID" 2>/dev/null <<'PY'
import os
from pathlib import Path
import select
import signal
import sys

action, pid, expected_start, parent = sys.argv[1:]
pid = int(pid)
if pid == os.getpid():
    raise SystemExit(3)
try:
    fd = os.pidfd_open(pid)
except ProcessLookupError:
    raise SystemExit(3) from None
try:
    poller = select.poll()
    poller.register(fd, select.POLLIN)
    if poller.poll(0):
        raise SystemExit(3)
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()
    except FileNotFoundError:
        raise SystemExit(3) from None
    state, ppid, start = fields[0], fields[1], fields[19]
    if state == "Z" or ppid != parent or (expected_start and start != expected_start):
        raise SystemExit(3)
    if action == "identify":
        print(start)
    elif action == "stop":
        try:
            signal.pidfd_send_signal(fd, signal.SIGTERM)
        except ProcessLookupError:
            raise SystemExit(3) from None
        if not poller.poll(2000):
            try:
                signal.pidfd_send_signal(fd, signal.SIGKILL)
            except ProcessLookupError:
                raise SystemExit(0) from None
            if not poller.poll(1000):
                raise SystemExit(1)
    else:
        raise SystemExit(1)
finally:
    os.close(fd)
PY
}

stop_capture() {
  [ -n "$CAPTURE_PID" ] && [ -n "$CAPTURE_ID" ] || return 1
  owned_child stop "$CAPTURE_PID" "$CAPTURE_ID" || return 1
  local status=0
  # Reap the recorded child only after its pidfd reports exit. Preserve its wait status.
  wait "$CAPTURE_PID" 2>/dev/null || status=$?
  CAPTURE_PID=
  CAPTURE_ID=
  return "$status"
}

clean_child() {
  local pid="$1" identity="$2" status
  [ -n "$pid" ] || return 0
  if [ -z "$identity" ]; then
    owned_child identify "$pid" "" >/dev/null
    status=$?
    [ "$status" -eq 3 ]
    return
  fi
  owned_child stop "$pid" "$identity"
  status=$?
  case "$status" in
    0) wait "$pid" 2>/dev/null || true ;;
    3) ;; # The recorded child has already exited.
    *) return 1 ;;
  esac
}

cleanup_owned_processes() {
  local status=$? failed=0
  trap - EXIT
  trap '' INT TERM
  emit_stage CLEANUP
  clean_child "$CAPTURE_PID" "$CAPTURE_ID" || failed=1
  clean_child "$ORCA_PID" "$ORCA_ID" || failed=1
  clean_child "$SPEECHD_PID" "$SPEECHD_ID" || failed=1
  clean_child "$OPENBOX_PID" "$OPENBOX_ID" || failed=1
  if [[ "$READER_MODULE" =~ ^[0-9]+$ ]]; then
    timeout --foreground --kill-after=2s 5s pactl unload-module "$READER_MODULE" >/dev/null 2>&1 || failed=1
  fi
  [ "$failed" -eq 0 ] || emit_fail CLEANUP_FAILED
  emit_stage CLEANUP_COMPLETE
  if [ "$status" -eq 0 ]; then
    printf 'READERQA|SUMMARY|status=pass|locales=3|ax=chromium|orca=speech-markers-and-audio\n'
  fi
  exit "$status"
}
trap cleanup_owned_processes EXIT
trap 'emit_fail READER_SESSION_INTERRUPTED' INT TERM

version_token() {
  local token
  token=$(
    LC_ALL=C timeout --foreground --kill-after=2s 5s "$@" 2>/dev/null |
      LC_ALL=C grep -Eo '[0-9]+(\.[0-9]+){1,3}' | sed -n '1p'
  ) || return 1
  [[ "$token" =~ ^[0-9]{1,6}(\.[0-9]{1,6}){1,3}$ ]] || return 1
  printf '%s\n' "$token"
}
CHROME_BIN=google-chrome
if ! command -v "$CHROME_BIN" >/dev/null 2>&1; then
  CHROME_BIN=google-chrome-stable
fi
chrome_version=$(version_token "$CHROME_BIN" --version) || emit_fail CHROME_VERSION_UNAVAILABLE
orca_version=$(version_token orca --version) || emit_fail ORCA_VERSION_UNAVAILABLE
speech_version=$(version_token speech-dispatcher --version) || emit_fail SPEECH_DISPATCHER_VERSION_UNAVAILABLE
printf 'READERQA|ENV|os=ubuntu-24.04|chrome=%s|orca=%s|speech-dispatcher=%s\n' \
  "$chrome_version" "$orca_version" "$speech_version"
emit_stage ENVIRONMENT

# Activate AT-SPI inside the private Xvfb session before Chrome starts.
emit_stage AT_SPI_SETUP
session_address=${DBUS_SESSION_BUS_ADDRESS:-}
if [[ ! "$session_address" =~ ^unix:(path=|abstract=) || "$session_address" == *";"* ||
  ! "${DISPLAY:-}" =~ ^:[0-9]+(\.[0-9]+)?$ ]] ||
  [ -z "${XAUTHORITY:-}" ] || [ ! -f "$XAUTHORITY" ]; then
  emit_fail AT_SPI_PRIVATE_SESSION_REQUIRED
fi
unset AT_SPI_BUS_ADDRESS NO_AT_BRIDGE
export GSETTINGS_BACKEND=memory
timeout --foreground --kill-after=2s 5s dbus-update-activation-environment \
  DISPLAY XAUTHORITY HOME XDG_CONFIG_HOME XDG_CACHE_HOME XDG_RUNTIME_DIR GSETTINGS_BACKEND \
  >/dev/null 2>&1 || emit_fail AT_SPI_ACTIVATION_ENV_FAILED

a11y_bus_call() {
  timeout --foreground --kill-after=2s 5s gdbus call --session --timeout 3 \
    --dest org.a11y.Bus --object-path /org/a11y/bus --method "$@" 2>/dev/null
}
a11y_bus_call org.freedesktop.DBus.Properties.Set org.a11y.Status IsEnabled '<true>' \
  >/dev/null || emit_fail AT_SPI_ENABLE_FAILED
a11y_enabled=$(a11y_bus_call org.freedesktop.DBus.Properties.Get org.a11y.Status IsEnabled) ||
  emit_fail AT_SPI_STATUS_UNAVAILABLE
[ "$a11y_enabled" = '(<true>,)' ] || emit_fail AT_SPI_ENABLE_FAILED
a11y_address=$(a11y_bus_call org.a11y.Bus.GetAddress) || emit_fail AT_SPI_ADDRESS_UNAVAILABLE
a11y_socket="$XDG_RUNTIME_DIR/at-spi/bus${DISPLAY/:/_}"
if [[ "$a11y_address" != "('unix:path=$a11y_socket',)" &&
      "$a11y_address" != "('unix:path=$a11y_socket,guid="* ]] || [ ! -S "$a11y_socket" ]; then
  emit_fail AT_SPI_PRIVATE_SOCKET_REQUIRED
fi
emit_stage AT_SPI_READY

# Give the reader its own monitor. The browser and other QA jobs retain the original sink.
READER_MODULE=$(timeout --foreground --kill-after=2s 5s pactl load-module module-null-sink \
  "sink_name=$READER_SINK" format=s16le "rate=$PCM_RATE" channels=1 channel_map=mono 2>/dev/null) ||
  emit_fail READER_SINK_CREATE_FAILED
[[ "$READER_MODULE" =~ ^[0-9]+$ ]] || emit_fail READER_SINK_CREATE_FAILED
sources=$(timeout --foreground --kill-after=2s 5s pactl list short sources 2>/dev/null) || emit_fail READER_MONITOR_MISSING
if ! awk -v name="$READER_SOURCE" '$2 == name { count++ } END { exit count != 1 }' <<<"$sources"; then
  emit_fail READER_MONITOR_MISSING
fi
emit_stage MONITOR

wait_for_pcm_bytes() {
  local output="$1" minimum="$2" size attempt
  for ((attempt=0; attempt<40; attempt++)); do
    kill -0 "$CAPTURE_PID" 2>/dev/null || return 1
    size=$(stat -c %s -- "$output") || return 1
    if ((size >= minimum)); then return 0; fi
    sleep 0.05
  done
  return 1
}

start_capture() {
  local output="$1"
  # An explicit fragment latency keeps a short tone from straddling the server's default buffer.
  parec --raw --device="$READER_SOURCE" --format=s16le --rate="$PCM_RATE" \
    --channels=1 --latency-msec=50 >"$output" 2>"$output.log" &
  CAPTURE_PID=$!
  CAPTURE_ID=$(owned_child identify "$CAPTURE_PID" "") || emit_fail AUDIO_CAPTURE_NOT_READY
  wait_for_pcm_bytes "$output" "$PCM_CHUNK" || emit_fail AUDIO_CAPTURE_NOT_READY
}

finish_capture() {
  local output="$1" size
  size=$(stat -c %s -- "$output") || emit_fail AUDIO_CAPTURE_READ_FAILED
  wait_for_pcm_bytes "$output" "$((size + PCM_CHUNK))" || emit_fail AUDIO_CAPTURE_STALLED
  local status=0
  stop_capture || status=$?
  case "$status" in
    0) ;;
    137|143) emit_fail AUDIO_CAPTURE_TERMINATED ;;
    *) emit_fail AUDIO_CAPTURE_STOP_FAILED ;;
  esac
}

timeout --kill-after=2s 5s python3 - "$PRIVATE_ROOT/ci-tone.pcm" "$PCM_RATE" 2>/dev/null <<'PY' || emit_fail AUDIO_CALIBRATION_CREATE_FAILED
import math
import struct
import sys

rate = int(sys.argv[2])
with open(sys.argv[1], "wb") as tone:
    for i in range(rate // 3):
        tone.write(struct.pack("<h", int(10000 * math.sin(2 * math.pi * 880 * i / rate))))
PY

verify_pcm_signal() {
  timeout --kill-after=2s 10s python3 - "$1" "$2" "$PCM_RATE" 2>/dev/null <<'PY'
import math
from pathlib import Path
import struct
import sys

path, source, rate = sys.argv[1:]
if source not in {"calibration_tone", "orca_browser_capture"}:
    raise SystemExit(1)
rate = int(rate)

try:
    data = Path(path).read_bytes()
    if len(data) < 64 or len(data) % 2:
        raise ValueError("Missing or incomplete PCM frames")
    frame_length = rate // 50
    frame_bytes = frame_length * 2
    calibration = source == "calibration_tone"
    cosine = [math.cos(2 * math.pi * 880 * i / rate) for i in range(frame_length)]
    sine = [math.sin(2 * math.pi * 880 * i / rate) for i in range(frame_length)]
    active_frames = 0
    for offset in range(0, len(data) - frame_bytes + 1, frame_bytes):
        frame = struct.unpack_from(f"<{frame_length}h", data, offset)
        power = sum(sample * sample for sample in frame)
        if max(map(abs, frame)) < 128 or power < frame_length * 64**2:
            continue
        if calibration:
            real = sum(sample * weight for sample, weight in zip(frame, cosine))
            imaginary = sum(sample * weight for sample, weight in zip(frame, sine))
            if 2 * (real**2 + imaginary**2) < 0.5 * frame_length * power:
                continue
        active_frames += 1
    if active_frames < 3:
        raise ValueError("Required signal was absent")
except (OSError, ValueError, struct.error):
    raise SystemExit(1)
print("READERQA|AUDIO_SIGNAL_PASS|source=" + source + "|active_frames=" + str(active_frames))
PY
}

calibration="$PRIVATE_ROOT/audio-calibration.pcm"
emit_stage CALIBRATION_CAPTURE
start_capture "$calibration"
emit_stage CALIBRATION_PLAYBACK
timeout --foreground --kill-after=2s 8s paplay --raw --device="$READER_SINK" --format=s16le --rate="$PCM_RATE" \
  --channels=1 --latency-msec=50 "$PRIVATE_ROOT/ci-tone.pcm" >/dev/null 2>&1 ||
  emit_fail AUDIO_PLAYBACK_FAILED
finish_capture "$calibration"
verify_pcm_signal "$calibration" calibration_tone ||
  emit_fail AUDIO_CALIBRATION_SILENT
emit_stage CALIBRATION_VERIFIED

emit_stage WINDOW_MANAGER
openbox >"$PRIVATE_ROOT/window-manager.log" 2>&1 &
OPENBOX_PID=$!
OPENBOX_ID=$(owned_child identify "$OPENBOX_PID" "") || emit_fail WINDOW_MANAGER_START_FAILED
sleep 1
kill -0 "$OPENBOX_PID" 2>/dev/null || emit_fail WINDOW_MANAGER_START_FAILED

# Use a private dispatcher socket and route only its speech to the reader sink.
speech_config="$PRIVATE_ROOT/speech-dispatcher"
speech_socket="$PRIVATE_ROOT/speechd.sock"
mkdir -m 700 "$speech_config" "$speech_config/modules" || emit_fail SPEECH_DISPATCHER_CONFIG_FAILED
cp /etc/speech-dispatcher/modules/espeak-ng.conf "$speech_config/modules/" ||
  emit_fail SPEECH_DISPATCHER_CONFIG_FAILED
cat >"$speech_config/speechd.conf" <<'CONF' || emit_fail SPEECH_DISPATCHER_CONFIG_FAILED
AudioOutputMethod "pulse"
AudioPulseDevice "shadowplayer_reader_ci"
AddModule "espeak-ng" "sd_espeak-ng" "espeak-ng.conf"
DefaultModule "espeak-ng"
CONF
export SPEECHD_ADDRESS="unix_socket:$speech_socket"
emit_stage DISPATCHER
PULSE_SINK="$READER_SINK" speech-dispatcher --run-single --communication-method unix_socket \
  --socket-path "$speech_socket" --config-dir "$speech_config" \
  --pid-file "$PRIVATE_ROOT/speechd.pid" --log-dir "$PRIVATE_ROOT" --timeout 0 \
  >"$PRIVATE_ROOT/speech-dispatcher.log" 2>&1 &
SPEECHD_PID=$!
SPEECHD_ID=$(owned_child identify "$SPEECHD_PID" "") || emit_fail SPEECH_DISPATCHER_START_FAILED
for ((attempt=0; attempt<40; attempt++)); do
  kill -0 "$SPEECHD_PID" 2>/dev/null || emit_fail SPEECH_DISPATCHER_START_FAILED
  [ ! -S "$speech_socket" ] || break
  sleep 0.05
done
[ -S "$speech_socket" ] || emit_fail SPEECH_DISPATCHER_START_FAILED
speech_modules=$(timeout --foreground --kill-after=2s 3s spd-say --list-output-modules 2>"$PRIVATE_ROOT/speech-modules.log") ||
  emit_fail SPEECH_DISPATCHER_MODULE_UNAVAILABLE
grep -Fxq espeak-ng <<<"$speech_modules" || emit_fail SPEECH_DISPATCHER_MODULE_UNAVAILABLE

emit_stage ORCA
orca --debug-file="$READER_ORCA_DEBUG_FILE" -e speech -d braille \
  >"$PRIVATE_ROOT/orca-process.log" 2>&1 &
ORCA_PID=$!
ORCA_ID=$(owned_child identify "$ORCA_PID" "") || emit_fail ORCA_START_FAILED
for ((attempt=0; attempt<40; attempt++)); do
  kill -0 "$ORCA_PID" 2>/dev/null || emit_fail ORCA_START_FAILED
  [ ! -s "$READER_ORCA_DEBUG_FILE" ] || break
  sleep 0.05
done
[ -s "$READER_ORCA_DEBUG_FILE" ] || emit_fail ORCA_START_FAILED

# This list mirrors the fixed output vocabulary in check-reader.mjs.
forward_reader_output() {
  timeout --foreground --kill-after=2s 13m python3 -u -c '
import re
import sys

stages = set(b"""
PAGE_START SKIP_LINK SITE_LOCALE_FOCUS SITE_LOCALE_SELECT SITE_LOCALE_APPLIED COPY
SITE_LOCALE_PLAYER_ISOLATION FILM_ENTRY_FOCUS FILM_OPEN SPEED_FOCUS CAPTION_FOCUS
CAPTION_ALTERNATE_SELECT CAPTION_ALTERNATE_LOAD CAPTION_SELECT CAPTION_LOAD
ACCESSIBILITY_TREE CLOSE_FOCUS FILM_CLOSE CONTEXT_CLOSE ORCA_LOG_START BROWSER_START
BROWSER_CLOSE ORCA_MARKERS
""".split())
failure_codes = set(b"""
KEYBOARD_SELECT_FOCUS SELECT_OPTIONS_ORDER SELECT_OPTION_MISSING FILM_COPY_MISSING
FILM_COPY_KEY_MISSING LOCALE_COPY_KEY_MISSING AX_TREE_UNAVAILABLE AX_LOCALE_NAME
LOCALE_SELECTOR_STATE PLAYER_HEADING_COPY VIDEO_ARIA_LABEL_COPY FILM_CARD_PRESSED
AX_LOCALE_SELECTED AX_PLAYER_HEADING AX_VIDEO_NAME AX_CLOSE_NAME AX_SPEED_NAME
AX_MUTE_INITIAL_STATE AX_CAPTION_NAME AX_FILM_CARD AX_FILM_CARD_STATE AX_CAPTION_VALUE
CAPTION_TRACK_STATE CAPTION_TRACK_NOT_SHOWING PAGE_RESPONSE KEYBOARD_SKIP_LINK
KEYBOARD_NAVIGATION_FOCUS KEYBOARD_LOCALE_FOCUS KEYBOARD_FILM_ENTRY
KEYBOARD_LOCALE_TAB_STABILITY KEYBOARD_SPEED_FOCUS KEYBOARD_CAPTION_FOCUS RTL_DIRECTION
KEYBOARD_CLOSE_FOCUS KEYBOARD_CAPTION_TAB_STABILITY NON_SITE_REQUEST_BLOCKED PAGE_ERROR
ORCA_DEBUG_LOG_TRUNCATED HOSTED_RUNNER_REQUIRED PRIVATE_ORCA_SESSION_REQUIRED
ORCA_SPEECH_OUTPUT_NOT_CONFIRMED SPEECH_SKIP_LINK SPEECH_LOCALE_CONTROL
SPEECH_LOCALE_OPTION SPEECH_FILM_ENTRY SPEECH_FILM_TITLE SPEECH_SPEED_CONTROL
SPEECH_CAPTION_CONTROL SPEECH_CLOSE_CONTROL KEYBOARD_CLOSE_FOCUS_PATH
SITE_LOCALE_OPENED_PLAYER CAPTION_ALTERNATE_SELECTION CAPTION_SELECTION
FILM_SHARE_URL_BASELINE
""".split())
failure_codes |= {
    stage + suffix
    for stage in stages | {b"STARTUP"}
    for suffix in (b"_TIMEOUT", b"_ERROR", b"_HARD_DEADLINE")
}
coded = re.compile(rb"READERQA\|(STAGE|FAIL)\|code=([A-Z_]+)\|locale=(en|zh-Hant|ar|none)")
locale_pass = re.compile(rb"READERQA\|LOCALE_PASS\|locale=(en|zh-Hant|ar)\|checks=ax,keyboard,rtl,captions")
caption_state = re.compile(
    rb"READERQA\|CAPTION_STATE\|phase=(ALTERNATE_COMMITTED|ALTERNATE_LOADED|TARGET_COMMITTED|TARGET_LOADED"
    rb"|BEFORE_SHIFT_TAB|FIRST_SHIFT_TAB|CLOSE_REACHED|REVERSE_FOCUS|CLOSE_BEFORE_ACTIVATION)"
    rb"\|locale=(en|zh-Hant|ar)\|focus=(OTHER|CAPTION|SPEED|MUTE|VIDEO|CLOSE)"
    rb"\|select=(OK|FAIL)\|srclang=(OK|FAIL)\|mode=(SHOWING|HIDDEN|DISABLED|ABSENT)"
    rb"\|ready=(OK|FAIL)\|site=(OK|FAIL)"
    rb"\|picker=(OK|FAIL)\|lang=(OK|FAIL)\|dir=(OK|FAIL)\|url=(OK|FAIL)"
)
ax_evidence = re.compile(rb"READERQA\|AX_EVIDENCE\|code=CHROME_AX_CONTROLS_CONFIRMED\|locale=(en|zh-Hant|ar)")
orca_evidence = re.compile(
    rb"READERQA\|ORCA_EVIDENCE\|code=(MARKER_KIND_COUNT_[0-5]|EXPECTED_PHRASE_COUNT_[0-8]"
    rb"|KIND_(FOCUS_EVENT|WINDOW_EVENT|SCRIPT_EVENT|EMPTY_SPEECH_OUTPUT|SPEECH_OUTPUT)"
    rb"|CHROME_(AT_SPI_EVENT|ACTIVE_SCRIPT)_OBSERVED|CHROME_LINK_UNCONFIRMED)"
)
summary_failure = re.compile(rb"READERQA\|SUMMARY\|status=fail\|failureCodes=[1-9][0-9]?")
fixed_lines = {
    b"READERQA|ORCA_SPEECH_PASS|source=orca-speech-output-markers|phrases=8",
    b"READERQA|SUMMARY|status=pass|locales=3|engine=google-chrome|orca=confirmed",
}

def approved(line):
    match = coded.fullmatch(line)
    if match:
        event, code, _ = match.groups()
        return code in (stages if event == b"STAGE" else failure_codes)
    return line in fixed_lines or any(
        pattern.fullmatch(line)
        for pattern in (locale_pass, caption_state, ax_evidence, orca_evidence, summary_failure)
    )

maximum_line = 192
maximum_records = 256
maximum_bytes = 131072
discarding = False
over_limit = False
total = records = 0
while True:
    chunk = sys.stdin.buffer.readline(maximum_line + 2)
    if not chunk:
        break
    total += len(chunk)
    if total > maximum_bytes:
        over_limit = True
    complete = chunk.endswith(b"\n")
    if discarding or not complete or len(chunk) > maximum_line + 1:
        discarding = not complete
        continue
    if over_limit or not approved(chunk[:-1]):
        continue
    if records >= maximum_records:
        over_limit = True
        continue
    sys.stdout.buffer.write(chunk)
    records += 1
raise SystemExit(2 if over_limit else 0)
'
}

speech_capture="$PRIVATE_ROOT/orca-browser-audio.pcm"
start_capture "$speech_capture"
emit_stage READER_CHECKS
ACCESSIBILITY_ENABLED=1 timeout --kill-after=3s 12m node "$SCRIPT_DIR/check-reader.mjs" 2>&1 | forward_reader_output
reader_status=("${PIPESTATUS[@]}")
NODE_STATUS=${reader_status[0]}
FILTER_STATUS=${reader_status[1]}
case "$FILTER_STATUS" in
  0) ;;
  2) printf 'READERQA|FAIL|code=READER_LOG_LIMIT\n' ;;
  *) printf 'READERQA|FAIL|code=READER_LOG_FILTER_FAILED\n' ;;
esac
case "$NODE_STATUS" in
  0) ;;
  124|137) printf 'READERQA|FAIL|code=READER_CHECKS_TIMEOUT\n' ;;
  *) printf 'READERQA|FAIL|code=READER_CHECKS_FAILED\n' ;;
esac
emit_stage SPEECH_CAPTURE_FINISH
finish_capture "$speech_capture"
emit_stage SPEECH_PCM
verify_pcm_signal "$speech_capture" orca_browser_capture || emit_fail ORCA_AUDIO_NOT_OBSERVED
[ "$NODE_STATUS" -eq 0 ] && [ "$FILTER_STATUS" -eq 0 ] || exit 1
emit_stage SPEECH_VERIFIED
exit 0

# OpenAI-Codex_Website03UXQA
