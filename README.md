# Tuxera

Mac-style camera effects for Linux, on **GNOME** and **KDE Plasma**. The name is short for TuxCamera.

Pick **Tuxera** as the camera in any app and control the picture from Quick Settings (GNOME) or the system tray (KDE). All processing happens on your machine.

| GNOME | KDE Plasma |
| --- | --- |
| [![Tuxera on GNOME](docs/images/gnome.jpg)](docs/images/gnome.jpg) | [![Tuxera on KDE Plasma](docs/images/kde.jpg)](docs/images/kde.jpg) |

*In each picture: Edge Light on during a call, gone in another tab, the controls, and everything switched off.*

**Install:** [GNOME](#gnome) · [KDE Plasma](#kde-plasma)

## What it does

### Center Stage

Keeps your face centered at a steady zoom while you move. If you look away it holds the last framing, and it waits about three seconds before following someone else.

![Center Stage following a face across the picture](docs/images/center-stage.webp)

With Center Stage off you can zoom up to 3× by hand and drag the preview to pan.

### Edge Light

A soft glowing frame around the screen that lights your face. You choose its brightness, width and warmth.

- It shows only while the page or window with your camera is in front. Switch to another tab or app and it goes away. Come back and it returns.
- It makes way for the pointer, and clicks go through it.
- People watching your shared or recorded screen don't see it.
- It can turn on only in a dark room, and adapt to the room's light, if your computer has a light sensor.

### Studio Light

Lifts the light on your face and dims the background.

![Studio Light off and on](docs/images/studio-light.jpg)

### Sharpness

Brings back detail in a soft camera picture.

![Sharpness off and on](docs/images/sharpness.jpg)

### Also included

- **Portrait** softens the background.
- **Low Light** lifts shadows, and **Auto White Balance** corrects color casts.
- **Full HD** switches the output from 720p to 1080p. **Battery Saver** keeps it at 720p.

### One switch for everything

The main Tuxera switch turns all of it off at once: no effects, no crop, no Edge Light. Apps keep working and get the plain camera. Your choices come back when you turn it on again.

## Requirements

Built for a MacBook Pro (M5) running Arch Linux ARM with the Aurora kernel.

| | |
| --- | --- |
| **Both** | a C compiler, Python 3 with `python-gobject`, `fuser` (`psmisc`), `dconf`, PipeWire, GStreamer with `gst-plugin-pipewire`, `gst-plugins-base` and `gst-plugins-good` |
| **GNOME** | GNOME Shell 51 on Wayland, GJS, libadwaita |
| **KDE** | Plasma 6 on Wayland (tested with 6.8) |
| **Camera** | [`aurora-camera-denoise`](https://github.com/aurora-silicon/camera-denoise) for the picture and `aurora-camera-denoise-framing` for face detection |

The camera effects read their picture from `aurora-camera-denoise`, so they don't work on other computers yet.

## GNOME

### Install

```sh
git clone https://github.com/v4sj4n/Tuxera.git
cd Tuxera
./setup-camera.sh
./install.sh --gnome
```

Log out and back in once.

`setup-camera.sh` asks for your password. It installs v4l2loopback and reserves `/dev/video42`, so browsers see Tuxera as a normal camera without special flags. Skip it if your apps use PipeWire cameras.

### Use

1. Choose **Tuxera** as the camera in your app. If the list was already open, reload the page.
2. Open Quick Settings. Click the **Tuxera** tile to turn everything on or off.
3. Click the tile's arrow for the preview and the effects. The gear opens **Tuxera Settings**, which is also in Activities.

### Update

```sh
git pull
./install.sh --gnome
```

Then log out and back in.

## KDE Plasma

### Install

```sh
git clone https://github.com/v4sj4n/Tuxera.git
cd Tuxera
./setup-camera.sh
./install.sh --kde
```

Log out and back in once.

`setup-camera.sh` asks for your password. It installs v4l2loopback and reserves `/dev/video42`, so browsers see Tuxera as a normal camera without special flags. Skip it if your apps use PipeWire cameras.

### Use

1. Choose **Tuxera** as the camera in your app. If the list was already open, reload the page.
2. Click the **Tuxera** icon in the system tray. If you don't see it, look behind the tray's arrow.
3. The switch at the top turns everything on or off. The effects are under **Camera** and **Picture**.

Edge Light is a KWin script. You can find it as *Tuxera Edge Light* in System Settings → Window Management → KWin Scripts.

### Update

```sh
git pull
./install.sh --kde
```

Then log out and back in, because KWin keeps the old Edge Light until then.

## Both desktops

Run `./install.sh` without options to set up every desktop it finds. They share the same settings.

## Remove

```sh
./uninstall.sh
```

This removes Tuxera and its settings from both desktops. To release the video device too, run `./setup-camera.sh --remove` and reboot. The packages stay installed.

## Good to know

- Edge Light recognizes the camera's page by its window title. The first page of an app you look at after its camera starts counts as the call. Two tabs with the same title look the same to it. If it picked the wrong page, open the right one and turn Edge Light off and on.
- Opening the controls never starts the camera. The preview appears while an app is using Tuxera.
- A new resolution applies once every app has closed the camera.
- To see what the camera service is doing: `journalctl --user -u tuxera-camera`

## Development

A user service, `tuxera-camera`, takes the picture, adds the effects and publishes the result to PipeWire and the video device. The GNOME extension and the Plasma widget only change settings and draw Edge Light. [PLAN.md](PLAN.md) has the design.

```sh
# Tests
PYTHONPATH=service ~/.local/share/tuxera/venv/bin/python -m unittest discover -s tests
gjs -m tests/pages.mjs
./tests/pipewire.sh

# Format and lint
ruff format . && ruff check .
shfmt -i 4 -ci -w *.sh tests/*.sh && shellcheck *.sh tests/*.sh
npm install --no-save eslint @eslint/js && npx eslint extension tests
```

None of the tests use your real camera.

## Credits

- [aurora-silicon/camera-denoise](https://github.com/aurora-silicon/camera-denoise): denoising and the packaged YuNet face detector
- [MediaPipe Selfie Segmentation](https://huggingface.co/onnx-community/mediapipe_selfie_segmentation_landscape) (Apache 2.0): the person mask
- The caller in the pictures is a collage of two public domain paintings from Wikimedia Commons: the [portrait believed to show Antonio Vivaldi](https://commons.wikimedia.org/wiki/File:VivaldiFXD.jpg) (1723, artist unknown) in front of Canaletto's *Campo di Rialto*. The call window is a demo app.

## Disclaimer

This is a personal project. It is not affiliated with Tuxera Inc. or Apple Inc.
