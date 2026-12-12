# Prayer times for Home Assistant

**Adhan**, **iqamah**, and **Jumuah** times from [MasjidBox](https://masjidbox.com/).

## Features

- Uses the official [MasjidBox Hub API](https://hub.masjidbox.com/docs) with **your own API key**: your masjid's key or a personal one.
- One **device** per masjid with **timestamp** sensors: Fajr, sunrise, Dhuhr, Asr, Maghrib, Isha (adhan + iqamah where available), plus adhan and iqamah of the next Jumuah (first service) when the masjid sets them.
- Keeps showing the fetched week through short MasjidBox outages.

## Get an API key

There are two kinds. Choose the one that fits you when you add the integration.

### Masjid key: you manage your masjid's MasjidBox dashboard

1. In the [MasjidBox dashboard](https://dashboard.masjidbox.com/a/api/keys/new), open **API → Keys → New key**. You need the **API** permission.
2. Choose **Publishable key**. The integration refuses secret keys here, because they can also change your masjid's times.
3. Set **Masjid profile** and **Prayer times** to **Read** and leave the rest at **None**.
4. Create the key and copy it. It is shown only once.

The masjid is detected from the key. Don't hand this key out to the congregation: all the masjid's keys share one limit, and revoking the key cuts off everyone who uses it.

### Personal key: everyone else

1. Sign in at [hub.masjidbox.com](https://hub.masjidbox.com) and request a **personal project**. MasjidBox reviews each request by hand.
2. Once it is approved, create a key. It is shown only once.

A personal project is for you and your household only. See the [developer terms](https://hub.masjidbox.com/terms).

## Upgrading from 0.1.x

Versions up to 0.1.2 read the MasjidBox website, which MasjidBox no longer allows. After the update, Home Assistant asks which kind of key you have and which masjid to show. Your sensors and their history are kept.

## Disclaimer

**Not** an official product. Use at your own risk and respect the MasjidBox terms.

## Installation

Copy [`custom_components/masjidbox/`](custom_components/masjidbox/) into your `config/custom_components/` directory, or add this repository in HACS.

Restart Home Assistant, then **Settings → Devices & services → Add integration** and select this integration.

## Configuration

| Setting | Description |
|--------|-------------|
| **Kind of key** | Your masjid's own key or a personal project key. |
| **MasjidBox API key** | Your own key, starting with `mbx_`. |
| **Masjid name** | Personal key only. Search by name, or paste the `msj_…` id, then pick the masjid. |
| **Update interval** | Minutes between refreshes (default 30, minimum 5). |

To switch between the two kinds of key later, remove the integration and add it again. If you upgraded from 0.1.x, this creates new sensors without the old history.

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
