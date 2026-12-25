#!/bin/bash
# Removes Tuxera and its settings for the current user.
set -uo pipefail
UUID=tuxera@vasjan.com
UNITS=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user

systemctl --user disable --now tuxera-camera.service 2>/dev/null
rm -f "$UNITS/tuxera-camera.service"
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/wireplumber/wireplumber.conf.d/90-tuxera.conf"
systemctl --user daemon-reload
command -v aurora-camera-denoise >/dev/null && aurora-camera-denoise --ctl framing=off 2>/dev/null

if command -v kpackagetool6 >/dev/null; then
    kpackagetool6 --type Plasma/Applet --remove com.vasjan.tuxera >/dev/null 2>&1
    kpackagetool6 --type KWin/Script --remove tuxera-edge-light >/dev/null 2>&1
    kwriteconfig6 --file kwinrc --group Plugins --key tuxera-edge-lightEnabled --delete
    gdbus call --session --dest org.kde.KWin --object-path /Scripting \
        --method org.kde.kwin.Scripting.unloadScript tuxera-edge-light >/dev/null 2>&1
fi

command -v gnome-extensions >/dev/null && gnome-extensions disable "$UUID" 2>/dev/null
python3 - "$UUID" <<'PY'
import sys
from gi.repository import Gio
if Gio.SettingsSchemaSource.get_default().lookup("org.gnome.shell", True) is None:
    sys.exit()
settings = Gio.Settings.new("org.gnome.shell")
settings.set_strv("enabled-extensions", [u for u in settings.get_strv("enabled-extensions") if u != sys.argv[1]])
Gio.Settings.sync()
PY
dconf reset -f /org/gnome/shell/extensions/tuxera/ 2>/dev/null
rm -rf "$HOME/.local/share/gnome-shell/extensions/$UUID" "$HOME/.local/share/tuxera"
rm -f "$HOME/.local/share/applications/com.vasjan.Tuxera.Settings.desktop"
echo "Tuxera is removed for this user."
if [[ -f /etc/modules-load.d/tuxera.conf ]]; then
    echo "To remove the system camera configuration too, run ./setup-camera.sh --remove."
fi
