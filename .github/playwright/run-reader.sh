#!/usr/bin/env bash
# OpenAI-Codex_localization_architect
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
for binary in node python3 orca speech-dispatcher espeak-ng pactl paplay parec \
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

if [ -z "$(printenv PULSE_SERVER 2>/dev/null)" ]; then
  emit_fail PULSE_SERVER_REQUIRED
fi
if ! pactl list short sinks 2>/dev/null | awk '$2 == "shadowplayer_ci" { found=1 } END { exit !found }'; then
  emit_fail CI_AUDIO_SINK_MISSING
fi
if ! pactl list short sources 2>/dev/null | awk '$2 == "shadowplayer_ci.monitor" { found=1 } END { exit !found }'; then
  emit_fail CI_AUDIO_MONITOR_MISSING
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
CAPTURE_PID=
stop_capture() {
  if [ -n "$CAPTURE_PID" ]; then
    kill -INT "$CAPTURE_PID" 2>/dev/null || true
    wait "$CAPTURE_PID" 2>/dev/null || true
    CAPTURE_PID=
  fi
}
cleanup_owned_processes() {
  stop_capture
  if [ -n "$ORCA_PID" ]; then
    kill -TERM "$ORCA_PID" 2>/dev/null || true
    wait "$ORCA_PID" 2>/dev/null || true
    ORCA_PID=
  fi
  if [ -n "$OPENBOX_PID" ]; then
    kill -TERM "$OPENBOX_PID" 2>/dev/null || true
    wait "$OPENBOX_PID" 2>/dev/null || true
    OPENBOX_PID=
  fi
}
trap cleanup_owned_processes EXIT
trap 'exit 130' INT TERM

openbox >"$PRIVATE_ROOT/window-manager.log" 2>&1 &
OPENBOX_PID=$!
sleep 1
kill -0 "$OPENBOX_PID" 2>/dev/null || emit_fail WINDOW_MANAGER_START_FAILED

CHROME_BIN=google-chrome
if ! command -v "$CHROME_BIN" >/dev/null 2>&1; then
  CHROME_BIN=google-chrome-stable
fi
chrome_version=$("$CHROME_BIN" --version 2>/dev/null | sed -nE 's/.*([0-9]+(\.[0-9]+){1,3}).*/\1/p' | head -n 1)
orca_version=$(orca --version 2>/dev/null | sed -nE 's/.*([0-9]+(\.[0-9]+){1,3}).*/\1/p' | head -n 1)
speech_version=$(speech-dispatcher --version 2>/dev/null | sed -nE 's/.*([0-9]+(\.[0-9]+){1,3}).*/\1/p' | head -n 1)
if [ -z "$chrome_version" ]; then chrome_version=present; fi
if [ -z "$orca_version" ]; then orca_version=present; fi
if [ -z "$speech_version" ]; then speech_version=present; fi
printf 'READERQA|ENV|os=ubuntu-24.04|chrome=%s|orca=%s|speech-dispatcher=%s\n' \
  "$chrome_version" "$orca_version" "$speech_version"

python3 - "$PRIVATE_ROOT/ci-tone.wav" <<'PY'
import math
import struct
import sys
import wave

rate = 16000
count = rate // 3
samples = (int(10000 * math.sin(2 * math.pi * 880 * i / rate)) for i in range(count))
with wave.open(sys.argv[1], "wb") as wav:
    wav.setnchannels(1)
    wav.setsampwidth(2)
    wav.setframerate(rate)
    wav.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))
PY
if [ "$?" -ne 0 ]; then
  emit_fail AUDIO_CALIBRATION_CREATE_FAILED
fi

parec --device=shadowplayer_ci.monitor --format=s16le --rate=16000 --channels=1 \
  --file-format=wav "$PRIVATE_ROOT/audio-calibration.wav" >/dev/null 2>&1 &
CAPTURE_PID=$!
sleep 1
kill -0 "$CAPTURE_PID" 2>/dev/null || emit_fail AUDIO_CAPTURE_START_FAILED
if ! paplay --device=shadowplayer_ci "$PRIVATE_ROOT/ci-tone.wav" >/dev/null 2>&1; then
  emit_fail AUDIO_PLAYBACK_FAILED
fi
sleep 1
stop_capture

verify_wav_signal() {
  python3 - "$1" "$2" "$3" <<'PY'
import struct
import sys
import wave

code = sys.argv[2]
source = sys.argv[3]
try:
    with wave.open(sys.argv[1], "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getframerate() != 16000:
            raise ValueError
        samples = wav.readframes(wav.getnframes())
    if len(samples) < 64 or len(samples) % 2:
        raise ValueError
    peak = max(abs(value[0]) for value in struct.iter_unpack("<h", samples))
    if peak < 128:
        raise ValueError
except Exception:
    print("READERQA|FAIL|code=" + code)
    raise SystemExit(1)
print("READERQA|AUDIO_SIGNAL_PASS|source=" + source)
PY
}
verify_wav_signal "$PRIVATE_ROOT/audio-calibration.wav" AUDIO_CALIBRATION_SILENT calibration_tone || exit 1

orca --debug-file="$READER_ORCA_DEBUG_FILE" -e speech -d braille \
  >"$PRIVATE_ROOT/orca-process.log" 2>&1 &
ORCA_PID=$!
sleep 2

parec --device=shadowplayer_ci.monitor --format=s16le --rate=16000 --channels=1 \
  --file-format=wav "$PRIVATE_ROOT/orca-browser-audio.wav" >/dev/null 2>&1 &
CAPTURE_PID=$!
sleep 1
kill -0 "$CAPTURE_PID" 2>/dev/null || emit_fail AUDIO_CAPTURE_START_FAILED

node "$SCRIPT_DIR/check-reader.mjs" >"$PRIVATE_ROOT/check-reader.log" 2>&1
NODE_STATUS=$?
stop_capture
while IFS= read -r line; do
  case "$line" in
    'READERQA|'*) printf '%s\n' "$line" ;;
  esac
done <"$PRIVATE_ROOT/check-reader.log"

verify_wav_signal "$PRIVATE_ROOT/orca-browser-audio.wav" ORCA_AUDIO_NOT_OBSERVED orca_browser_capture
AUDIO_STATUS=$?
if [ "$NODE_STATUS" -ne 0 ] || [ "$AUDIO_STATUS" -ne 0 ]; then
  printf 'READERQA|SUMMARY|status=fail|node=%s|audio=%s\n' "$NODE_STATUS" "$AUDIO_STATUS"
  exit 1
fi
printf 'READERQA|SUMMARY|status=pass|locales=3|ax=chromium|orca=speech-markers-and-audio\n'

# OpenAI-Codex_Website03UXQA
