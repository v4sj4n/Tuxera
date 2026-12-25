#!/bin/bash
# Integration test in a private PipeWire graph. No real camera, no desktop settings.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHON=${PYTHON:-$HOME/.local/share/tuxera/venv/bin/python}
XDG_RUNTIME_DIR=$(mktemp -d)
export XDG_RUNTIME_DIR
trap 'rm -rf "$XDG_RUNTIME_DIR"' EXIT
export XDG_CONFIG_HOME=$XDG_RUNTIME_DIR/config XDG_DATA_HOME=$XDG_RUNTIME_DIR/data
export XDG_STATE_HOME=$XDG_RUNTIME_DIR/state XDG_CACHE_HOME=$XDG_RUNTIME_DIR/cache
export GSETTINGS_BACKEND=keyfile GIO_USE_VFS=local PYTHONDONTWRITEBYTECODE=1
unset PIPEWIRE_REMOTE PIPEWIRE_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS
timeout 40 dbus-run-session bash -eu <<'TEST'
trap 'kill ${viewer:-} ${cam:-} ${wp:-} ${pw:-} 2>/dev/null || true; wait || true' EXIT
cp /usr/share/pipewire/pipewire.conf "$XDG_RUNTIME_DIR/local.conf"
pipewire -c "$XDG_RUNTIME_DIR/local.conf" & pw=$!
sleep 0.5
wireplumber -p policy & wp=$!
mkdir -p "$XDG_RUNTIME_DIR/schemas"
glib-compile-schemas --strict --targetdir="$XDG_RUNTIME_DIR/schemas" extension/schemas
setting() {
    gsettings --schemadir "$XDG_RUNTIME_DIR/schemas" set org.gnome.shell.extensions.tuxera "$@"
}
for effect in center-stage studio-light portrait white-balance; do setting "$effect" true; done
for height in 720 1080; do
    "$PYTHON" service/tuxera_camera.py --schemas "$XDG_RUNTIME_DIR/schemas" \
        --test-source 'videotestsrc is-live=true pattern=ball ! video/x-raw,format=NV12,width=1920,height=1080,framerate=30/1' &
    cam=$!
    sleep 1.5
    timeout 10 gst-launch-1.0 -q pipewiresrc target-object=tuxera_camera num-buffers=90 \
        ! video/x-raw,format=YUY2,height=$height ! fakesink sync=false &
    viewer=$!
    sleep 1.5
    if [[ $height = 720 ]]; then setting full-hd true; fi
    wait "$viewer"
    unset viewer
    echo "Received 90 frames at ${height}p"
    sleep 2.5
    if [[ $height = 720 ]]; then
        # The service exits with the systemd restart code only once idle.
        status=0
        wait "$cam" || status=$?
        test "$status" = 75
    else
        kill "$cam"
        wait "$cam"
    fi
    unset cam
done
TEST
