# Prayer times for Home Assistant

**Adhan**, **iqamah**, and **Jumuah** times from [MasjidBox](https://masjidbox.com/).

## Features

- Uses the official [MasjidBox Hub API](https://hub.masjidbox.com/docs) with **your own free API key**.
- One **device** per masjid with **timestamp** sensors: Fajr, sunrise, Dhuhr, Asr, Maghrib, Isha (adhan + iqamah where available), plus adhan and iqamah of the next Jumuah (first service) when the masjid sets them.
- Keeps showing the fetched week through short MasjidBox outages.

## Get an API key

1. Sign in at [hub.masjidbox.com](https://hub.masjidbox.com) and request a **personal project**. MasjidBox reviews each request by hand.
2. Once it is approved, create a key. It is shown only once.

A personal project is for you and your household only. See the [developer terms](https://hub.masjidbox.com/terms).

## Upgrading from 0.1.x

Versions up to 0.1.2 read the MasjidBox website, which MasjidBox no longer allows. After the update, Home Assistant asks for your API key and your masjid. Your sensors and their history are kept.

## Disclaimer

**Not** an official product. Use at your own risk and respect the MasjidBox terms.

## Installation

Copy [`custom_components/masjidbox/`](custom_components/masjidbox/) into your `config/custom_components/` directory, or add this repository in HACS.

Restart Home Assistant, then **Settings → Devices & services → Add integration** and select this integration.

## Configuration

| Setting | Description |
|--------|-------------|
| **MasjidBox API key** | Your own key, starting with `mbx_`. |
| **Masjid name** | Search by name, or paste the `msj_…` id, then pick the masjid. |
| **Update interval** | Minutes between refreshes (default 30, minimum 5). |

Requires Home Assistant 2025.12 or newer.

## Dashboard

The MasjidBox terms require the masjid's **Report an error** link next to the times wherever they show on a screen. Each sensor has it as the `report_link` attribute. Example Markdown card (replace `my_masjid` with your entity prefix):

```yaml
type: markdown
title: Prayer times
content: |-
  {% set p = 'sensor.my_masjid_' %}

  | | Adhan | Iqamah |
  |---|---|---|
  {% for n in ['fajr', 'dhuhr', 'asr', 'maghrib', 'isha', 'jumuah'] -%}
  | {{ n | capitalize }} | {{ (states(p ~ n ~ '_adhan') | as_datetime | as_local).strftime('%H:%M') if has_value(p ~ n ~ '_adhan') else '–' }} | {{ (states(p ~ n ~ '_iqamah') | as_datetime | as_local).strftime('%H:%M') if has_value(p ~ n ~ '_iqamah') else '–' }} |
  {% endfor %}

  Prayer times provided by [Masjidbox](https://masjidbox.com) ·
  [Report an error]({{ state_attr(p ~ 'fajr_adhan', 'report_link') }})
```

## Debugging

```yaml
logger:
  default: info
  logs:
    custom_components.masjidbox: debug
```

## License

MIT License — see [LICENSE](LICENSE).
