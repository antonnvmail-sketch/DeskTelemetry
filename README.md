# DeskTelemetry

**Created for myself. Available to everyone.** · [Русский](README.ru.md)

**DeskTelemetry 0.1.4**

A compact Linux desktop dashboard built with Python and Conky. The default view shows the clock, CPU usage and temperature when available, RAM, disk usage, uptime and network traffic. Local metrics work offline.

On first launch, DeskTelemetry automatically uses Russian if your system language is Russian and English otherwise. You can change the language in Settings. Updates keep your choice.

### Changes in 0.1.4

- The dashboard restarts the click handler if it exits, restoring access to settings through the gear icon.
- Before confirming sync with a selected device, the dashboard checks whether files are still queued. If Syncthing reports 100% with files pending, the dashboard shows “Syncing” without a percentage. If the queue cannot be checked, it shows “Checking”.
- The DEB package now includes the MIT license text.

### Changes in 0.1.3

During transfers, each folder shows Syncthing completion, for example “Syncing 67%”. With a peer selected, the lower of the two percentages is shown. Otherwise only local completion is shown. “Checking” indicates pending operations after all bytes have arrived.

Set a dashboard section name on each tab (up to 22 characters). Clear the field to restore its default. CPU Temp, Uptime, Download and Upload stay in English.

With a peer selected, the date records the last check when both sides reported full completion. It can advance without file transfers and remains visible offline after the first confirmation. Without a peer, the time comes from Syncthing’s last file statistics when available.

Enable **Sync** per folder to request a scan of an active folder. Scans preserve pause settings.

## Compatibility

| Desktop | Observations from the test builds |
|---|---|
| Debian 13.8 GNOME (Wayland) | Clean APT install of 0.1.1-2. Login startup after reboot, English first launch, Settings via the gear, weather, localhost SSH and local Syncthing status verified. |
| Linux Mint 22.3 Cinnamon (X11) | APT upgrade from 0.1.1-1 preserved settings. |
| Ubuntu 26.04.1 LTS GNOME (Wayland) | APT upgrade from 0.1.1-1 preserved settings. Meters have square ends. |
| Zorin OS 18.2 GNOME (Wayland) | The gear works with Desktop Icons enabled. A maximized browser covers the panel. |

On Zorin OS, Ubuntu and Linux Mint, 0.1.1-2 passed login startup, Settings, five-city weather, localhost SSH recovery and Syncthing folder tests. File transfers used temporary SSH tunnels. [Test report in Russian](docs/TESTING_2026-12-23.md)

## Installation

Save [the DEB package](https://github.com/antonnvmail-sketch/DeskTelemetry/releases/download/v0.1.4/desktelemetry_0.1.4_all.deb) and [SHA256SUMS](https://github.com/antonnvmail-sketch/DeskTelemetry/releases/download/v0.1.4/SHA256SUMS) in the same directory. Run these commands there.

```bash
sha256sum -c SHA256SUMS && sudo apt install ./desktelemetry_0.1.4_all.deb
```

APT installs required dependencies including Conky. Launch **DeskTelemetry** from the application menu. Click the gear or open **DeskTelemetry Settings**. Both use the same profile. To change the language, open **System → Display → Language** and click **Apply**.

## Choose what to display

- **System.** Pick metrics, disks, temperature units and a title. Under Logo, select Custom to use a PNG, JPEG or WebP image, including a portrait. Enable launch at login near the bottom of this page.
- **Weather.** Enable the module, expand a city, enter a name and decimal latitude and longitude, then enable that city. Up to five active locations send coordinates to [Open-Meteo](https://open-meteo.com/) every 15 minutes. Forecasts are rounded and displayed with icons. Data licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The free API is for [noncommercial use](https://open-meteo.com/en/terms).
- **Servers.** Install openssh-client and verify noninteractive SSH access and the host key first. Your Linux server needs Python 3. Add a name and SSH alias or address to monitor CPU, memory and root disk usage.
- **Syncthing.** Install and run Syncthing separately. Provide its config.xml path or the name of an environment variable holding the API key available to the panel. Add a folder label or ID. The peer field is optional.

Weather, servers, Syncthing and autostart are off by default. Disabled integrations make no requests. Apply saves changes. OK also closes Settings.

## Update or remove

Install the newer DEB using its filename. To uninstall, run `sudo apt remove desktelemetry`. Log out and back in to end an existing session. Updates and removal preserve the profile at ~/.config/desktelemetry/config.yaml under the standard XDG configuration directory.

## Build and test

Run `./packaging/build.sh` and then `./packaging/test.sh` with runtime dependencies and desktop-file-utils installed. Packages and checksums appear in dist/0.1.4/. Tests use a temporary profile.

## About

I built DeskTelemetry to keep an eye on my computer and servers. Over time, I wanted to share it with other Linux users. It is free of charge, with no advertising, subscriptions or paid features. Suggestions and bug reports are welcome. Please redact personal details from screenshots.

Anton Volkov · [justmade.su](https://justmade.su/) · [contact@justmade.su](mailto:contact@justmade.su)

## License

DeskTelemetry is free and open source under the [MIT License](LICENSE). You can use, modify and redistribute it, including commercially. Include the copyright and permission notices with copies or substantial portions of the software.
