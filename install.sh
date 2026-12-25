#!/bin/bash
# Installs Tuxera for the current user. Run it again to update. Needs no root.
# Usage: ./install.sh [--gnome] [--kde]    Without options, sets up every desktop it finds.
set -euo pipefail
cd "$(dirname "$0")"

UUID=tuxera@vasjan.com
APP=$HOME/.local/share/tuxera
EXTENSION=$HOME/.local/share/gnome-shell/extensions/$UUID
UNITS=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user

gnome=0 kde=0
for option in "$@"; do
    case $option in
        --gnome) gnome=1 ;;
        --kde) kde=1 ;;
        *)
            echo "Usage: $0 [--gnome] [--kde]" >&2
            exit 2
            ;;
    esac
done
if [[ $# == 0 ]]; then
    if command -v gnome-shell >/dev/null; then gnome=1; fi
    if command -v plasmashell >/dev/null; then kde=1; fi
    if [[ $gnome$kde == 00 ]]; then
        echo "Found neither GNOME Shell nor KDE Plasma. Use --gnome or --kde to install anyway." >&2
        exit 1
    fi
fi

needed=(cc python3 fuser pw-dump glib-compile-schemas gst-inspect-1.0)
if [[ $gnome == 1 ]]; then needed+=(gjs); fi
if [[ $kde == 1 ]]; then needed+=(kpackagetool6 kwriteconfig6 gdbus); fi
for command in "${needed[@]}"; do
    command -v "$command" >/dev/null || {
        echo "Missing: $command" >&2
        exit 1
    }
done
python3 -c 'import gi' || {
    echo "Missing: python-gobject" >&2
    exit 1
}
python3 -c 'from gi.repository import Gio; raise SystemExit(type(Gio.SettingsBackend.get_default()).__name__ != "DConfSettingsBackend")' ||
    {
        echo "Missing: dconf, which stores the settings" >&2
        exit 1
    }
gst-inspect-1.0 --exists pipewiresink || {
    echo "Missing: gst-plugin-pipewire" >&2
    exit 1
}
for plugin in pipewiresrc videorate videoscale videoflip videoconvert appsink; do
    gst-inspect-1.0 --exists "$plugin" || {
        echo "Missing GStreamer plugin: $plugin" >&2
        exit 1
    }
done
command -v aurora-camera-denoise >/dev/null ||
    echo "Note: aurora-camera-denoise is not installed, so only Edge Light will work." >&2
[[ -r /usr/share/aurora-camera-denoise/framing/face_detection_yunet_2023mar.onnx ]] ||
    echo "Center Stage needs the YuNet model from aurora-camera-denoise-framing." >&2

echo "Installing the camera service..."
mkdir -p "$APP/models" "$UNITS"
# Rebuilt when the system's Python changes, because its compiled packages would stop loading.
if ! "$APP/venv/bin/python" -c "import sys; sys.exit('$(python3 -V)' != 'Python ' + sys.version.split()[0])" 2>/dev/null; then
    python3 -m venv --clear --system-site-packages "$APP/venv"
fi
"$APP/venv/bin/python" -m pip install --quiet --disable-pip-version-check -r service/requirements.txt
cc -O2 -fPIC -shared service/loopback.c -o "$APP/libtuxera.so.new"
mv "$APP/libtuxera.so.new" "$APP/libtuxera.so"
install -m 644 service/tuxera_camera.py service/effects.py service/picture.py service/loopback.py service/framing.py service/owners.py "$APP/"
rm -f "$APP"/models/*
install -m 644 service/models/* "$APP/models/"
install -m 644 service/tuxera-camera.service "$UNITS/"

# Keep WirePlumber from advertising a second copy of our native device if
# it enumerates cameras after the service has already started writing.
WP=${XDG_CONFIG_HOME:-$HOME/.config}/wireplumber/wireplumber.conf.d
mkdir -p "$WP"
cat >"$WP/90-tuxera.conf" <<'EOF'
monitor.v4l2.rules = [
    {
        matches = [ { api.v4l2.cap.driver = "v4l2 loopback" api.v4l2.cap.card = "Tuxera" } ]
        actions = { update-props = { node.disabled = true } }
    }
]
EOF

mkdir -p "$APP/schemas"
install -m 644 extension/schemas/*.xml "$APP/schemas/"
glib-compile-schemas --strict "$APP/schemas"

install_gnome() {
    echo "Installing the GNOME extension..."
    mkdir -p "$EXTENSION/schemas"
    install -m 644 extension/*.js extension/*.mjs extension/*.json extension/*.css "$EXTENSION/"
    install -m 644 extension/schemas/*.xml "$EXTENSION/schemas/"
    glib-compile-schemas --strict "$EXTENSION/schemas"

    mkdir -p "$HOME/.local/share/applications"
    cat >"$HOME/.local/share/applications/com.vasjan.Tuxera.Settings.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Tuxera Settings
Comment=Adjust camera effects and screen lighting
Icon=camera-web-symbolic
Exec=gjs -m "$EXTENSION/settings.js"
Categories=Settings;
Keywords=Camera;Center Stage;Portrait;Studio Light;Edge Light;
EOF

    # gnome-extensions refuses an extension the running shell has not seen yet.
    python3 - "$UUID" <<'PY'
import sys
from gi.repository import Gio
settings = Gio.Settings.new("org.gnome.shell")
enabled = settings.get_strv("enabled-extensions")
if sys.argv[1] not in enabled:
    settings.set_strv("enabled-extensions", [*enabled, sys.argv[1]])
Gio.Settings.sync()
PY
    echo "GNOME: log out and back in once. The Tuxera tile appears in Quick Settings."
}

install_kde() {
    echo "Installing the Plasma widget and Edge Light..."
    local work
    work=$(mktemp -d)
    cp -R kde/widget kde/edge-light "$work/"
    install -m 644 extension/pages.mjs "$work/edge-light/contents/ui/"
    local package
    for package in "Plasma/Applet $work/widget" "KWin/Script $work/edge-light"; do
        kpackagetool6 --type "${package%% *}" --upgrade "${package#* }" >/dev/null 2>&1 ||
            kpackagetool6 --type "${package%% *}" --install "${package#* }" >/dev/null
    done
    rm -r "$work"
    kwriteconfig6 --file kwinrc --group Plugins --key tuxera-edge-lightEnabled true
    gdbus call --session --dest org.kde.KWin --object-path /KWin \
        --method org.kde.KWin.reconfigure >/dev/null 2>&1 || true
    echo "KDE: log out and back in once. The Tuxera icon appears in the system tray."
}

if [[ $gnome == 1 ]]; then install_gnome; fi
if [[ $kde == 1 ]]; then install_kde; fi

systemctl --user daemon-reload
systemctl --user enable --quiet tuxera-camera.service
if [[ ${TUXERA_KEEP_RUNNING:-0} == 1 ]]; then
    systemctl --user start tuxera-camera.service
else
    systemctl --user restart tuxera-camera.service
fi

if [[ ! -e /dev/video42 ]]; then
    echo "PipeWire only. Run ./setup-camera.sh and reinstall for direct Linux camera access."
fi
