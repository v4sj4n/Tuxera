# Tuxera: Mac camera effects on Arch Linux ARM

**Goal:** Center Stage and Edge Light first, then manual zoom, Portrait and Studio Light, all switched on and off from GNOME Quick Settings.

**Machine:** M5 MacBook Pro, Arch Linux ARM (`linux-aurora` 7.3), GNOME 51 on Wayland, built-in camera at `/dev/video0`.

## How it fits together

There are two parts, because Edge Light draws on the screen and everything else edits the camera image.

```
GNOME extension                          Camera service (Python)
  Quick Settings toggles  -- GSettings -->  /dev/video0, 1080p30
  Edge Light overlay                        -> find faces -> crop -> Studio Light -> Portrait
                                            -> virtual camera "Tuxera", 720p30
                                            -> Firefox / Brave / other apps
```

- Settings live in one GSettings schema that both parts read, so no custom protocol is needed.
- The service opens the real camera only while an app is using the virtual one. The camera is otherwise off.
- Edge Light works even if the camera service isn't running.

## Phase 1: Edge Light

- A GNOME extension draws a rounded, glowing frame over the whole screen with a shader. Clicks pass through it.
- The glow fades around the cursor so it never hides what you're pointing at.
- Quick Settings gets a toggle, plus brightness, width and warmth sliders.
- An optional "only while the camera is in use" mode uses GNOME's own camera monitor.
- GNOME 51 removed `Shell.GLSLEffect`, so this uses `Clutter.ShaderEffect`.

**Done when:** it covers the top bar and fullscreen windows, never blocks a click, survives lock/unlock and monitor changes, and leaves nothing behind when disabled.

## Phase 2: Virtual camera and Center Stage

1. **Pass-through:** real camera in, "Tuxera" camera out through PipeWire, visible in Firefox and Brave.
2. **Face tracking:** YuNet finds faces on a small copy of the frame about 10 times a second.
3. **Framing:** the crop targets your face at a natural height, and widens to fit everyone if there are several people.
4. **Smooth motion:** the crop eases towards its target and ignores small movements, so it doesn't twitch when you nod. If your face disappears, it waits briefly and then slowly returns to the wide shot.

**Done when:** walking side to side keeps you framed without jitter, a second person widens the shot, and the camera light goes off when the call ends.

## Phase 3: Manual zoom

- A zoom slider, plus left/right and up/down position. It reuses the Phase 2 crop.
- Manual zoom and Center Stage are alternatives: moving the slider turns Center Stage off.
- 1080p in and 720p out means zoom is lossless up to 1.5x. Beyond that it gets softer.

## Phase 4: Portrait and Studio Light

- Both use the same person mask (MediaPipe selfie segmentation), so using them together costs little more than one.
- **Portrait:** blurs everything outside the mask, with adjustable strength. The mask is smoothed over time to stop flickering edges.
- **Studio Light:** brightens you and dims the background, with adjustable strength.

**Done when:** hair and shoulder edges look clean and don't shimmer while you're still.

## Phase 5: Install

- `install.sh` and `uninstall.sh` for the extension and a systemd user service. No root needed.
- You need to log out and in once, because GNOME on Wayland only finds new extensions at login.

## Speed

Measured on this machine using the CPU, with synthetic frames. The budget at 30 fps is 33 ms per frame.

| Step | Median time |
|---|---|
| Crop 1080p to 720p | 0.5 ms |
| Face detection | 1.4 ms |
| Person mask (1 thread) | 3.4 ms |
| Portrait blur | 0.7 ms |
| Studio Light | 0.3 ms |
| **Everything on** | **about 6.3 ms** |

That leaves enough room to stay in Python on the CPU. These figures exclude camera capture and PipeWire output, which get measured in Phase 2.

## Arch Linux ARM notes

- The aarch64 builds of OpenCV, ONNX Runtime and NumPy install and run on the 16 KB page kernel.
- PipeWire is the default output because it needs no kernel module. Each browser needs one setting:
  - Firefox: `media.webrtc.camera.allow-pipewire` = `true` in `about:config`
  - Brave: enable "PipeWire Camera" in `brave://flags`
- Apps that only see `/dev/video*` devices need v4l2loopback. That takes root and must use the headers for your kernel, not the stock `linux-headers`:
  `sudo pacman -S linux-aurora-headers v4l2loopback-dkms`

## Risks

| Risk | Plan |
|---|---|
| 1080p may be a crop of the sensor, leaving less room to follow you | Compare it with the 1552x1552 and 1760x1328 modes early in Phase 2 and use the widest |
| Detecting whether an app is using the virtual camera may be unreliable | Watch PipeWire links. Fall back to a manual on/off toggle |
| A full-screen glow may cost battery at 5040x3272 and 120 Hz | Measure it. If needed, draw four edge strips instead of one full-screen layer |
| Edge Light will probably show up when you share your whole screen | Test it, and turn it off automatically during screen sharing if so |
| An extension bug can crash the GNOME session | Test in a separate headless GNOME session before installing |

## Not included

Background replacement, Reactions, Desk View, and other desktops.
