# Glance for Android

An always-on dashboard for a spare phone on a stand, in portrait or landscape. Native Kotlin and Jetpack
Compose, Android 9 or newer. It fetches its own data, so it doesn't need the Pi.

- **Mosaic**: clock, scores, next games, weather, markets and headlines as colour tiles. Each tile takes turns
  through its items, and the landscape layout changes when a game is on.
- **Poster**: while a team you follow is playing, the score fills the screen in the two teams' colours.
- **Night**: a dim red clock between the hours you choose.
- **OLED care**: the mosaic and the night clock drift by a few pixels, and the night clock is dim on black.
- **Always on while charging**. On battery, the phone's normal screen timeout applies.

Tap to move on (or to switch between score and mosaic during a game). Hold for five seconds to open Settings.

## Install

You need a JDK (17 to 25), the Android SDK, and USB debugging allowed on the phone.

```bash
cd android
cp app/src/main/assets/config.example.toml config.toml   # your teams, cities, stocks and news; git-ignored
./deploy.sh                                              # build, install, push config.toml, start
```

On Windows, run these from Git Bash. The settings are explained in
[`config.example.toml`](app/src/main/assets/config.example.toml). The clock uses the first city's time zone.

## Kiosk mode

Kiosk mode makes Glance the home screen, starts it after every boot and keeps the phone locked to it. It uses
Android's device owner feature, so no root is needed, but the phone must have no accounts signed in.

```bash
./deploy.sh --kiosk on
./deploy.sh --kiosk off   # undo
```

## Code

- `Sources.kt`: fetching and parsing, see [`shared/data-sources.md`](../shared/data-sources.md). `Engine.kt`: refresh timing.
- `Mosaic.kt`, `Poster.kt`, `Night.kt`: the screens. `Ui.kt`: text, dates, weather icons and sparklines.
- `Kiosk.kt`: kiosk mode. `Config.kt`: `config.toml`.
- Tests run against the saved API responses in [`shared/samples`](../shared/samples).

To check one screen: `adb shell am start -n io.github.vishnugops.glance/.MainActivity --es show poster`
(or `mosaic`, `quiet`, `night`).

The Onest, Sofia Sans Extra Condensed and Schibsted Grotesk fonts are under the SIL Open Font License, see
[`licenses/`](licenses).
