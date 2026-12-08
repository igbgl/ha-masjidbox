# Prayer times for Home Assistant

**Adhan**, **iqamah**, and **Jumuah** times from [MasjidBox](https://masjidbox.com/), through the [Masjidbox API](https://hub.masjidbox.com/docs).

## Features

- Reads a 7-day timetable from the Masjidbox API.
- One **device** per masjid with **timestamp** sensors: Fajr, sunrise, Dhuhr, Asr, Maghrib, Isha (adhan + iqamah where available), plus Jumuah adhan.

## Get an API key

The API is free. Each household uses its own key:

1. Sign in at [hub.masjidbox.com/console](https://hub.masjidbox.com/console) and request a project.
2. Choose **personal use** and name the masjids you follow (1 to 3). A link and screenshots are optional.
3. A person reviews the request. Once it is approved, create a **secret key** (`mbx_sk_live_…`).

A personal project reads 3 masjids a day and 300 requests an hour, and is for you and your household: see the [developer terms, §8](https://hub.masjidbox.com/terms).

## Show the report link

Where the times show on a screen, put the masjid's **Report an error** link next to them. Every sensor carries it in its `report_url` attribute. For example, as a Markdown card under your prayer times (replace the entity id with yours):

```yaml
type: markdown
content: >
  Prayer times provided by Masjidbox ·
  [Report an error]({{ state_attr('sensor.your_masjid_fajr_adhan', 'report_url') }})
```

## Disclaimer

This integration is a community project, **not** an official Masjidbox product. Use at your own risk.

## Installation

Copy [`custom_components/masjidbox/`](custom_components/masjidbox/) into your `config/custom_components/` directory, or add this repository in HACS.

Restart Home Assistant, then **Settings → Devices & services → Add integration** and select this integration.

## Configuration

| Setting | Description |
|--------|-------------|
| **API key** | Your Masjidbox secret key (required). |
| **Masjid name** | Search, then pick your masjid. |
| **Update interval** | Minutes between refreshes (default 30). |
| **Include raw API response** | Adds the API response to the **Fajr adhan** sensor attributes (debug). |

## Upgrading from 0.1.x

Home Assistant asks you to reconfigure the integration: enter your API key and pick your masjid once more. Entity ids stay the same. The API publishes one time per Jumuah, so the **Jumuah iqamah** sensor stays unknown.

## Debugging

```yaml
logger:
  default: info
  logs:
    custom_components.masjidbox: debug
```

## License

MIT License — see [LICENSE](LICENSE).
