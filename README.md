# Tuxera

Mac-style camera effects for Linux, controlled from GNOME Quick Settings. The name is short for TuxCamera.

> **Status:** planning. There is nothing to install yet. See [PLAN.md](PLAN.md) for the design and build order.

## Planned features

In build order:

1. **Edge Light:** a soft glowing frame around the screen that lights your face, with adjustable brightness, width and warmth.
2. **Center Stage:** keeps you framed as you move, and widens the shot when others join.
3. **Manual zoom:** choose how tight the shot is and where it's centred.
4. **Portrait:** blurs the background.
5. **Studio Light:** brightens you and dims the background.

## How it will work

- A **GNOME Shell extension** draws Edge Light and provides the controls.
- A **camera service** applies the other effects and offers the result to apps as a virtual camera through PipeWire. It opens the real camera only while an app is using the virtual one.

All processing happens on your machine.

## Target system

The first version is being designed for one setup: a MacBook Pro (M5) running Arch Linux ARM with GNOME 51 on Wayland. Other systems may work but aren't a goal yet.

## Disclaimer

This is a personal project. It is not affiliated with Tuxera Inc. or Apple Inc.
