# Glance

**Glanceable, always-on desk dashboards.** Your teams' fixtures and live scores, weather, stocks and headlines
on a small screen that's always there. Every data source is free and keyless.

![Glance on the Raspberry Pi](pi/docs/images/hero.png)

| App | Runs on | Status |
|---|---|---|
| [**Glance for Raspberry Pi**](pi/README.md) | A Pi with a 3.5" SPI touchscreen | Working |
| [**Glance for Android**](android/README.md) | A spare phone on a stand, portrait or landscape | In development |

The apps are independent, each with its own look. What they have in common, the data sources and how to read
them, is written down in [`shared/`](shared/data-sources.md).

The Pi app can also run as a [**surveillance panel**](pi/README.md#surveillance-panel): a clock, the weather and the
status of an [EYEz](https://github.com/vishnuGops/surveillance_cam) camera recorder.

![Surveillance panel: clock, weather, recording, camera down, and the night colours](pi/docs/images/panel.png)

## Updating an older Pi install

The Pi app used to live at the top of this repo and now lives in `pi/`. If you cloned Glance onto your Pi
before the move, bring your settings along and re-run the installer once:

```bash
cd ~/glance
git pull
mv config.toml pi/
mv photos/* pi/photos/ 2>/dev/null
./pi/install.sh
```

If you use the Windows heartbeat, run `pi\heartbeat\install.ps1` again as well, so the scheduled task finds
the script at its new path.

## License

[MIT](LICENSE)
