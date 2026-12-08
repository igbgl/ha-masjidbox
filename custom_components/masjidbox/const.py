"""Constants for the MasjidBox integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "masjidbox"

API_BASE: Final = "https://hub.masjidbox.com/v1"

# Config / options
# Identifies the device and its entities. It is the page slug on entries created
# before the API, and the masjid id (msj_…) on new ones.
CONF_UNIQUE_ID: Final = "unique_id"
CONF_MASJID_ID: Final = "masjid_id"
CONF_QUERY: Final = "query"
CONF_NAME: Final = "name"
CONF_ADDRESS: Final = "address"
CONF_POLL_INTERVAL: Final = "poll_interval"
CONF_INCLUDE_RAW: Final = "include_raw"

# Options store poll interval in minutes; coordinator converts to seconds.
DEFAULT_POLL_INTERVAL_MINUTES: Final = 30
DEFAULT_INCLUDE_RAW: Final = False

MANUFACTURER: Final = "MasjidBox"
MODEL: Final = "Prayer times"

ATTRIBUTION: Final = "Prayer times provided by Masjidbox"

TIME_SENSOR_KEYS: Final = (
    "fajr_adhan",
    "fajr_iqamah",
    "sunrise",
    "dhuhr_adhan",
    "dhuhr_iqamah",
    "asr_adhan",
    "asr_iqamah",
    "maghrib_adhan",
    "maghrib_iqamah",
    "isha_adhan",
    "isha_iqamah",
    "jumuah_adhan",
    "jumuah_iqamah",
)
