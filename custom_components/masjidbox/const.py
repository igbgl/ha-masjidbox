"""Constants for the MasjidBox integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "masjidbox"

HUB_URL: Final = "https://hub.masjidbox.com"
DASHBOARD_KEYS_URL: Final = "https://dashboard.masjidbox.com/a/api/keys/new"

# Config entry data. CONF_UNIQUE_ID is the legacy URL slug on migrated entries and
# the masjid id on new ones; entity and device ids are built from it.
CONF_UNIQUE_ID: Final = "unique_id"
CONF_HUB_API_KEY: Final = "hub_api_key"
CONF_MASJID_ID: Final = "masjid_id"
CONF_MASJID_NAME: Final = "masjid_name"
CONF_ADDRESS: Final = "address"
CONF_KEY_TYPE: Final = "key_type"

# A masjid's own key (dashboard) or a personal project key (developer console).
# The API serves each from its own endpoints. Absent means project.
KEY_TYPE_MASJID: Final = "masjid"
KEY_TYPE_PROJECT: Final = "project"

# Form field only, never stored.
CONF_MASJID: Final = "masjid"

# Options
CONF_POLL_INTERVAL: Final = "poll_interval"
DEFAULT_POLL_INTERVAL_MINUTES: Final = 30
MIN_POLL_INTERVAL_MINUTES: Final = 5
MAX_POLL_INTERVAL_MINUTES: Final = 24 * 60

MANUFACTURER: Final = "MasjidBox"
MODEL: Final = "Prayer times"

# Wording required by https://hub.masjidbox.com/docs/attribution
ATTRIBUTION: Final = "Prayer times provided by Masjidbox"

ISSUE_MASJID_NOT_FOUND: Final = "masjid_not_found"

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
