# DeskTelemetry

**Created for myself. Available to everyone.** · [Русский](README.ru.md)

**0.1.1-1 · Test build**

A compact Linux desktop dashboard built with Python and Conky. The default view shows the clock, CPU usage and temperature when available, RAM, disk usage, uptime and network traffic. Local metrics work offline.

## Compatibility

| Desktop | Observations from the test builds |
|---|---|
| Debian 13 GNOME | Original development environment. Packaged build pending verification. |
| Linux Mint Cinnamon | Settings, weather and login startup worked after restarting the VM. |
| Ubuntu GNOME | Update with APT. The meters have square ends. |
| Zorin OS 18 | Desktop Icons can block the gear. Open DeskTelemetry Settings from the application menu. |

SSH and Syncthing still need verification across these systems.

## Install the test build

Save the package and SHA256SUMS in the same directory. Run these commands there.

```bash
sha256sum -c SHA256SUMS
sudo apt install ./desktelemetry_0.1.1-1_all.deb
```

APT installs required dependencies including Conky. Launch **DeskTelemetry** from the application menu. Click the gear or open **DeskTelemetry Settings**. Both use the same profile. To switch from Russian, open **Система → Язык**, select English and click **Применить**.

## Choose what to display

- **System.** Pick metrics, disks, temperature units and a title. Under Logo, select Custom to use a PNG, JPEG or WebP image, including a portrait. Enable launch at login near the bottom of this page.
- **Weather.** Enable the module, expand a city, enter a name and decimal latitude and longitude, then enable that city. Up to five active locations send coordinates to [Open-Meteo](https://open-meteo.com/) every 15 minutes. Forecasts are rounded and displayed with icons. Data licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The free API is for [noncommercial use](https://open-meteo.com/en/terms).
- **Servers.** Install openssh-client and verify noninteractive SSH access and the host key first. Your Linux server needs Python 3. Add a name and SSH alias or address to monitor CPU, memory and root disk usage.
- **Syncthing.** Install and run Syncthing separately. Provide its config.xml path or the name of an environment variable holding the API key available to the panel. Add a folder label or ID. The peer field is optional.

Weather, servers, Syncthing and autostart are off by default. Disabled integrations make no requests. Apply saves changes. OK also closes Settings.

## Update or remove

Install the newer DEB using its filename. To uninstall, run `sudo apt remove desktelemetry`. Log out and back in to end an existing session. Updates and removal preserve the profile at ~/.config/desktelemetry/config.yaml under the standard XDG configuration directory.

## Build and test

Run `./packaging/build.sh` and then `./packaging/test.sh` with runtime dependencies and desktop-file-utils installed. Packages and checksums appear in dist/. Tests use a temporary profile.

## About

I built DeskTelemetry to keep an eye on my computer and servers. Over time, I wanted to share it with other Linux users. It is free of charge, with no advertising, subscriptions or paid features. Suggestions and bug reports are welcome. Please redact personal details from screenshots.

Anton Volkov · [justmade.su](https://justmade.su/)
