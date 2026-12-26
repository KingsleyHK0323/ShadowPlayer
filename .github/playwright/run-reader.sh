#!/usr/bin/env bash
# OpenAI-Codex_localization_architect
# Modified by: OpenAI-Codex_GitHubREPOManager01
# Run only in a disposable GitHub-hosted Ubuntu 24.04 job.
set -uo pipefail

emit_fail() {
  printf 'READERQA|FAIL|code=%s\n' "$1"
  exit 1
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
              dbus-run-session xvfb-run xauth openbox; do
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
  exec dbus-run-session -- xvfb-run -a \
    -s '-screen 0 1440x900x24 -nolisten tcp' bash "$SCRIPT_DIR/run-reader.sh"
fi

umask 077
PRIVATE_ROOT=$(mktemp -d "$RUNNER_TEMP/shadowplayer-readerqa.XXXXXX") || emit_fail PRIVATE_TEMP_UNAVAILABLE
chmod 700 "$PRIVATE_ROOT" || emit_fail PRIVATE_TEMP_UNAVAILABLE
mkdir -m 700 "$PRIVATE_ROOT/home" "$PRIVATE_ROOT/home/.config" \
  "$PRIVATE_ROOT/home/.cache" "$PRIVATE_ROOT/tmp" || emit_fail PRIVATE_TEMP_UNAVAILABLE
export HOME="$PRIVATE_ROOT/home"
export XDG_CONFIG_HOME="$PRIVATE_ROOT/home/.config"
export XDG_CACHE_HOME="$PRIVATE_ROOT/home/.cache"
export TMPDIR="$PRIVATE_ROOT/tmp"
export READER_ORCA_DEBUG_FILE="$PRIVATE_ROOT/orca-debug.log"

OPENBOX_PID=
ORCA_PID=
SPEECHD_PID=
CAPTURE_PID=
READER_MODULE=
READER_SINK=shadowplayer_reader_ci
READER_SOURCE="$READER_SINK.monitor"
PCM_RATE=16000
PCM_CHUNK=1600

stop_capture() {
  local pid="$CAPTURE_PID"
  local status
  [ -n "$pid" ] || return 1
  kill -TERM "$pid" 2>/dev/null || return 1
  wait "$pid"
  status=$?
  CAPTURE_PID=
  return "$status"
}

cleanup_owned_processes() {
  local pid
  for pid in "$CAPTURE_PID" "$ORCA_PID" "$SPEECHD_PID" "$OPENBOX_PID"; do
    [ -n "$pid" ] || continue
    kill -TERM "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  done
  if [[ "$READER_MODULE" =~ ^[0-9]+$ ]]; then
    pactl unload-module "$READER_MODULE" >/dev/null 2>&1 || true
  fi
}
trap cleanup_owned_processes EXIT
trap 'exit 130' INT TERM

version_token() {
  LC_ALL=C "$@" 2>/dev/null |
    LC_ALL=C grep -Eo '[0-9]+(\.[0-9]+)+([+~_-][[:alnum:].+~_-]+)?' |
    sed -n '1p'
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

# Give the reader its own monitor. The browser and other QA jobs retain the original sink.
READER_MODULE=$(pactl load-module module-null-sink \
  "sink_name=$READER_SINK" format=s16le "rate=$PCM_RATE" channels=1 channel_map=mono) ||
  emit_fail READER_SINK_CREATE_FAILED
[[ "$READER_MODULE" =~ ^[0-9]+$ ]] || emit_fail READER_SINK_CREATE_FAILED
sources=$(pactl list short sources) || emit_fail READER_MONITOR_MISSING
if ! awk -v name="$READER_SOURCE" '$2 == name { count++ } END { exit count != 1 }' <<<"$sources"; then
  emit_fail READER_MONITOR_MISSING
fi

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
  wait_for_pcm_bytes "$output" "$PCM_CHUNK" || emit_fail AUDIO_CAPTURE_NOT_READY
}

finish_capture() {
  local output="$1" size
  size=$(stat -c %s -- "$output") || emit_fail AUDIO_CAPTURE_READ_FAILED
  wait_for_pcm_bytes "$output" "$((size + PCM_CHUNK))" || emit_fail AUDIO_CAPTURE_STALLED
  stop_capture || emit_fail AUDIO_CAPTURE_STOP_FAILED
}

python3 - "$PRIVATE_ROOT/ci-tone.pcm" "$PCM_RATE" <<'PY' || emit_fail AUDIO_CALIBRATION_CREATE_FAILED
import math
import struct
import sys

rate = int(sys.argv[2])
with open(sys.argv[1], "wb") as tone:
    for i in range(rate // 3):
        tone.write(struct.pack("<h", int(10000 * math.sin(2 * math.pi * 880 * i / rate))))
PY

verify_pcm_signal() {
  python3 - "$1" "$2" "$3" "$PCM_RATE" <<'PY'
import math
from pathlib import Path
import struct
import sys

path, code, source, rate = sys.argv[1:]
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
    print("READERQA|FAIL|code=" + code)
    raise SystemExit(1)
print("READERQA|AUDIO_SIGNAL_PASS|source=" + source + "|active_frames=" + str(active_frames))
PY
}

calibration="$PRIVATE_ROOT/audio-calibration.pcm"
start_capture "$calibration"
paplay --raw --device="$READER_SINK" --format=s16le --rate="$PCM_RATE" \
  --channels=1 --latency-msec=50 "$PRIVATE_ROOT/ci-tone.pcm" >/dev/null 2>&1 ||
  emit_fail AUDIO_PLAYBACK_FAILED
finish_capture "$calibration"
verify_pcm_signal "$calibration" AUDIO_CALIBRATION_SILENT calibration_tone || exit 1

openbox >"$PRIVATE_ROOT/window-manager.log" 2>&1 &
OPENBOX_PID=$!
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
PULSE_SINK="$READER_SINK" speech-dispatcher --run-single --communication-method unix_socket \
  --socket-path "$speech_socket" --config-dir "$speech_config" \
  --pid-file "$PRIVATE_ROOT/speechd.pid" --log-dir "$PRIVATE_ROOT" --timeout 0 \
  >"$PRIVATE_ROOT/speech-dispatcher.log" 2>&1 &
SPEECHD_PID=$!
for ((attempt=0; attempt<40; attempt++)); do
  kill -0 "$SPEECHD_PID" 2>/dev/null || emit_fail SPEECH_DISPATCHER_START_FAILED
  [ ! -S "$speech_socket" ] || break
  sleep 0.05
done
[ -S "$speech_socket" ] || emit_fail SPEECH_DISPATCHER_START_FAILED
speech_modules=$(timeout 3s spd-say --list-output-modules 2>"$PRIVATE_ROOT/speech-modules.log") ||
  emit_fail SPEECH_DISPATCHER_MODULE_UNAVAILABLE
grep -Fxq espeak-ng <<<"$speech_modules" || emit_fail SPEECH_DISPATCHER_MODULE_UNAVAILABLE

orca --debug-file="$READER_ORCA_DEBUG_FILE" -e speech -d braille \
  >"$PRIVATE_ROOT/orca-process.log" 2>&1 &
ORCA_PID=$!
for ((attempt=0; attempt<40; attempt++)); do
  kill -0 "$ORCA_PID" 2>/dev/null || emit_fail ORCA_START_FAILED
  [ ! -s "$READER_ORCA_DEBUG_FILE" ] || break
  sleep 0.05
done
[ -s "$READER_ORCA_DEBUG_FILE" ] || emit_fail ORCA_START_FAILED

speech_capture="$PRIVATE_ROOT/orca-browser-audio.pcm"
start_capture "$speech_capture"
node "$SCRIPT_DIR/check-reader.mjs" >"$PRIVATE_ROOT/check-reader.log" 2>&1
NODE_STATUS=$?
finish_capture "$speech_capture"
while IFS= read -r line; do
  case "$line" in
    'READERQA|'*) printf '%s\n' "$line" ;;
  esac
done <"$PRIVATE_ROOT/check-reader.log"

verify_pcm_signal "$speech_capture" ORCA_AUDIO_NOT_OBSERVED orca_browser_capture
AUDIO_STATUS=$?
if [ "$NODE_STATUS" -ne 0 ] || [ "$AUDIO_STATUS" -ne 0 ]; then
  printf 'READERQA|SUMMARY|status=fail|node=%s|audio=%s\n' "$NODE_STATUS" "$AUDIO_STATUS"
  exit 1
fi
printf 'READERQA|SUMMARY|status=pass|locales=3|ax=chromium|orca=speech-markers-and-audio\n'

# OpenAI-Codex_Website03UXQA
