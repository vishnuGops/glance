# Glance for Android

An always-on dashboard for a spare phone on a stand, in portrait or landscape. Native Kotlin and Jetpack
Compose, Android 9 or newer. It fetches its own data, so it doesn't need the Pi.

- **One thing per screen**, in text you can read from across the room. The screens take turns every 10 seconds: clock,
  weather now, the next 3 days, stocks, coming up, results of the last 2 days and news.
- **Cards**: every game, stock and headline has its own card. A page holds at most 5 games or stocks, or 3 news topics.
  Longer lists are split evenly over as few pages as possible, and the cards grow to fill the page.
- **Live games** fill the screen in the team's colours, or share it in pairs, and come back every few screens.
- **Breaking news**: a headline under 15 minutes old from the topics you choose cuts in on a red screen.
- **Screensaver**: dim colours on black, without animation, once your computer has been idle for 10 minutes. See below.
- **Night**: a dim red clock between the hours you choose.
- **OLED care**: every screen drifts by a few pixels.
- **Always on while charging**. On battery, the phone's normal screen timeout applies.

Tap for the next screen, or to wake the screensaver or the night clock. Hold for five seconds to open Settings.

## Install

You need a JDK (17 to 25), the Android SDK, and USB debugging allowed on the phone.

```bash
cd android
cp app/src/main/assets/config.example.toml config.toml   # your teams, cities, stocks and news; git-ignored
./deploy.sh                                              # build, install, push config.toml, start
```

On Windows, run these from Git Bash. The settings are explained in
[`config.example.toml`](app/src/main/assets/config.example.toml). The clock uses the first city's time zone.

## Screensaver

Glance listens for a heartbeat from your computer: a UDP broadcast on port 45823 saying `glance idle=SECONDS`, sent
every minute while it is unlocked. When the computer has been idle, locked, asleep or off for `[away] minutes`, the
screensaver starts. The phone and the computer must be on the same network. Without an `[away]` section there is no
screensaver.

On Windows, [`pi/heartbeat`](../pi/heartbeat) has the scheduled task. It also serves the Pi; leave out `-PiHost` if you
don't have one:

```powershell
.\pi\heartbeat\install.ps1
```

## Kiosk mode

Kiosk mode makes Glance the home screen, starts it after every boot and keeps the phone locked to it. It uses
Android's device owner feature, so no root is needed, but the phone must have no accounts signed in.

```bash
./deploy.sh --kiosk on
./deploy.sh --kiosk off   # undo
```

## Code

- `Sources.kt`: fetching and parsing, see [`shared/data-sources.md`](../shared/data-sources.md). `Engine.kt`: refresh timing.
- `Loop.kt`: which screens there are and in what order. `Screens.kt`, `Night.kt`: the screens. `Ui.kt`: text, dates,
  weather icons and sparklines.
- `Presence.kt`: the heartbeat.
- `Kiosk.kt`: kiosk mode. `Config.kt`: `config.toml`.
- Tests run against the saved API responses in [`shared/samples`](../shared/samples).

To hold one screen still: `adb shell am start -n io.github.vishnugops.glance/.MainActivity --es show markets`
(or `clock`, `weather`, `forecast`, `live`, `next`, `results`, `breaking`, `news`, `night`). Add `--ei page 1` for the
next page, `--ez saver true` for the screensaver and `--ez portrait true` or `false` to fix the orientation. Start it
without extras to go back to the loop.

The Sofia Sans Extra Condensed font is under the SIL Open Font License, see [`licenses/`](licenses).
