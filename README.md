# Prayer times for Home Assistant

**Adhan**, **iqamah**, and **Jumuah** times from [MasjidBox](https://masjidbox.com/). Enter the masjid **unique ID** (URL slug), e.g. `islam-bgl` from `https://masjidbox.com/prayer-times/islam-bgl`.

## Features

- Reads the 7-day timetable embedded in the public prayer-times page (no API key needed).
- One **device** per masjid with **timestamp** sensors: Fajr, sunrise, Dhuhr, Asr, Maghrib, Isha (adhan + iqamah where available), plus Jumuah adhan and iqamah when present in the timetable.

## Disclaimer

**Not** an official product. It relies on public pages and patterns that may change. Use at your own risk. Respect [MasjidBox](https://masjidbox.com/) terms of use.

## Installation

Copy [`custom_components/masjidbox/`](custom_components/masjidbox/) into your `config/custom_components/` directory, or add this repository in HACS.

Restart Home Assistant, then **Settings → Devices & services → Add integration** and select this integration.

## Configuration

| Setting | Description |
|--------|-------------|
| **Masjid unique ID** | Slug from the prayer-times URL (required). |
| **Update interval** | Minutes between refreshes (default 30). |
| **Include raw page payload** | Adds the full payload to the **Fajr adhan** sensor attributes (debug). |

## Debugging

```yaml
logger:
  default: info
  logs:
    custom_components.masjidbox: debug
```

## License

MIT License — see [LICENSE](LICENSE).
