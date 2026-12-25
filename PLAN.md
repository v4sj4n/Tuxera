# Tuxera design and verification

Tuxera runs on a MacBook Pro M5 with Arch Linux ARM and Wayland, on GNOME 51 or KDE Plasma 6. On GNOME, one Quick Settings tile contains the preview, framing and all the effects, and its gear opens the same preferences as the Tuxera Settings launcher. On Plasma, a system tray widget holds the same controls.

## Behavior

The reference is Apple's [Video menu](https://support.apple.com/en-us/105117), [Center Stage](https://support.apple.com/en-us/111102) and [Edge Light](https://support.apple.com/en-us/125934). The implementation uses the camera, ambient light sensor and software available on Linux.

- One master switch, `enabled`, covers everything. When it is off the service passes the plain picture on, uncropped, and Edge Light stays hidden. The individual settings are kept.
- Center Stage uses a fixed zoom and follows the primary face. Keep the face centered horizontally and vertically as far as the crop permits. The first face is selected by size. Subsequent detections use position, direction and apparent face size. Hold the existing crop during dropouts. After about three seconds, allow a distant face to take over. This does not identify people.
- Manual framing has its own zoom and pan. The preview is mirrored. Recenter runs the detector once, while Reset restores the full frame.
- Edge Light shows only while the page or window that uses the camera is in front. Brightness changes the border width, and warmth adjusts its color. Sample ambient light every five seconds while camera clients are present. Dim-only mode starts below 60 lux, then switches off above 95 lux and back on below 45 lux. Adaptive light uses the filtered reading to adjust warmth and brightness.
- Portrait blurs the background while excluding the person from the blur. Studio Light raises the subject's midtones and dims the background. Both share an edge-aware segmentation mask. Close small gaps, protect moving edges and use local color similarity to the detected face near the silhouette. Fast limbs or objects far from the predicted person can still be misclassified.

## Camera path

Aurora supplies denoised NV12. Its automatic cropping is disabled to avoid applying two crops. Tuxera uses Aurora's installed YuNet model on a 320×180 image every third frame during motion and less often when steady. Pan speed depends on distance from the target. A 1.5× crop at 1080p uses native 720p pixels. Unzoomed manual video normally starts at 720p. Full HD forces 1080p and Battery Saver forces 720p. After switching to 1080p the input stays at that resolution until capture stops, avoiding repeated camera restarts.

A single user service feeds both PipeWire and V4L2 on demand. PipeWire uses packed YUY2 so WebRTC gets a complete frame in one block. The Linux video device receives contiguous NV12. The service republishes both outputs together when idle if the output size changes. A watchdog reopens the source after missing frames or end of stream. Portrait and Studio Light load the mask model on first use and briefly reuse masks for static scenes.

## Desktop integration

The service tracks active PipeWire links and V4L2 stream events. It reports camera client process IDs, including the parent browser process, over the session bus. All frontends share one GSettings schema stored in dconf.

**Edge Light and tabs.** PipeWire reports processes, not windows or tabs. The desktop side remembers the first focused window of each camera client together with its title, and shows the light while that window is focused with a matching title. `extension/pages.mjs` compares titles for both desktops: it splits them into parts and ignores counters and the app's own name, so a call that renames itself still matches. Two tabs with the same title cannot be told apart. Titles are compared inside the shell and never stored or sent to the service. Turning Edge Light off and on picks the page again.

**GNOME.** The Shell extension draws Edge Light and suspends it and the preview on screen sharing and recording signals. The separate Settings window connects through PipeWire on explicit request or when a stream is already active. It shares a single reader across tabs and drops it on close.

**KDE.** `kde/edge-light` is a declarative KWin script. It draws the light in a click-through window with `excludeFromCapture`, so captures never contain it. `kde/widget` is a Plasma widget. Plasma's D-Bus module cannot decode nested types, so the service also publishes its state as one JSON string and accepts validated changes through `Set(key, json)`. The preview is a JPEG data URL. KWin caches scripts until the next login.

Only the bus owners of GNOME Shell and Plasma Shell can request preview frames or Recenter. The preview is sampled on demand from the processed stream. Opening the controls never starts a camera.

## Verification

Run the offline tests with the installed Python environment from the project directory.

```sh
PYTHONPATH=service ~/.local/share/tuxera/venv/bin/python -m unittest discover -s tests
gjs -m tests/pages.mjs
./tests/pipewire.sh
```

- Checked capture in local Brave and Firefox test pages, plus concurrent PipeWire and Linux video consumers.
- Checked the single tile, mirrored preview, drag gesture, Recenter request and focus changes in isolated GNOME Shell sessions.
- Measured face centering using a sample portrait at different sizes and positions. The crop is limited at the edges of the sensor.
- Checked 720p and 1080p with a synthetic source in a private PipeWire session. Checked simultaneous Settings and video readers, scrolling and same-process window focus in an isolated GNOME session.
- Checked the master switch, and Edge Light on a call, in another tab and in another window, in isolated GNOME Shell 51 and Plasma 6.8 sessions with a synthetic source.
- Checked pointer clicks, preview dragging, fullscreen windows and capture exclusion in the isolated Plasma session.
- Checked installing, updating and removing the KDE parts in a sandbox.
- Verify real browser calls on Plasma, live hand movement, tracking under occlusion and long-call battery use on the actual desktop.
