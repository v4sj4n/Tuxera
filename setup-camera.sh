#!/bin/bash
# Arch Linux ARM / Aurora. Configure the camera once per machine.
set -euo pipefail
if ((EUID != 0)); then
    exec sudo -- "$0" "$@"
fi
options=/etc/modprobe.d/tuxera.conf
autoload=/etc/modules-load.d/tuxera.conf
option_line='options v4l2loopback devices=1 video_nr=42 card_label=Tuxera exclusive_caps=1'
device=/sys/class/video4linux/video42/name
if [[ ${1:-} == --remove ]]; then
    if [[ -f $options && $(cat "$options") == "$option_line" ]]; then
        rm "$options"
        if [[ -f $autoload && $(cat "$autoload") == v4l2loopback ]]; then
            rm "$autoload"
        fi
    fi
    echo "Tuxera boot configuration removed. Reboot to release the device."
    exit
fi
if [[ -e /dev/video42 || -d /sys/module/v4l2loopback ]]; then
    [[ -r $device && $(cat "$device") == Tuxera ]] || {
        echo "Existing loopback setup or /dev/video42 in use. Refusing to replace it." >&2
        exit 1
    }
fi
if [[ ! -f $options ]] && modprobe -c | grep '^options v4l2loopback ' >/dev/null; then
    echo "Existing v4l2loopback options found. Refusing to replace them." >&2
    exit 1
fi
pacman -S --needed --noconfirm clang llvm lld linux-aurora-headers v4l2loopback-dkms
if ! modinfo v4l2loopback >/dev/null 2>&1; then
    dkms autoinstall -k "$(uname -r)"
fi
modinfo v4l2loopback >/dev/null
mkdir -p /etc/modprobe.d /etc/modules-load.d
printf '%s\n' "$option_line" >"$options"
printf '%s\n' v4l2loopback >"$autoload"
modprobe v4l2loopback
udevadm settle
[[ $(cat "$device") == Tuxera ]]
echo "Tuxera camera device ready. Run ./install.sh as your regular user."
