"""Setup, migration, polling and failures."""

from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.template import Template
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from .conftest import MASJID_ID, OWN_WEEKLY_URL, REPORT, WEEKLY_URL, make_weekly

KEY = "mbx_sk_live_secret"
NOW = "2026-12-12 12:00:00+00:00"


def hub_entry(**data):
    return MockConfigEntry(
        domain="masjidbox",
        version=2,
        unique_id=MASJID_ID,
        data={
            "unique_id": "islam-bgl",
            "hub_api_key": KEY,
            "masjid_id": MASJID_ID,
            "masjid_name": "Test Masjid",
            "address": "Street 1, Town",
            **data,
        },
        options={"poll_interval": 30},
    )


async def setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def state(hass, key):
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", "masjidbox", f"masjidbox_islam-bgl_{key}"
    )
    return hass.states.get(entity_id)


async def poll(hass, freezer, aioclient_mock, minutes=31, url=WEEKLY_URL, **response):
    aioclient_mock.clear_requests()
    aioclient_mock.get(url, **response)
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    # Scheduled refreshes run as background tasks.
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_setup_uses_masjid_timezone(hass, freezer, aioclient_mock):
    """The test instance runs in US/Pacific, the masjid in Berlin."""
    freezer.move_to("2026-12-12 23:30:00+00:00")  # 13 December in Berlin
    aioclient_mock.get(WEEKLY_URL, json=make_weekly("2026-12-13"))
    await setup(hass, hub_entry())
    fajr = state(hass, "fajr_adhan")
    assert fajr.state == "2026-12-13T04:55:00+00:00"
    assert fajr.attributes["attribution"] == "Prayer times provided by Masjidbox"
    assert fajr.attributes["report_link"] == REPORT
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == f"Bearer {KEY}"
    device = dr.async_get(hass).async_get_device({("masjidbox", "islam-bgl")})
    assert device.configuration_url == REPORT


async def test_migration_drops_old_key_and_asks_for_new(hass, aioclient_mock):
    entry = MockConfigEntry(
        domain="masjidbox",
        version=1,
        unique_id="islam-bgl",
        data={
            "unique_id": "islam-bgl",
            "api_base": "https://old",
            "api_key": "old-website-key",
            "bundle_url": "https://old/app.js",
        },
        options={"poll_interval": 1, "days": 7, "include_raw": True},
    )
    await setup(hass, entry)
    assert entry.version == 2
    assert dict(entry.data) == {"unique_id": "islam-bgl"}
    assert dict(entry.options) == {"poll_interval": 5}
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [f["step_id"] for f in flows] == ["reauth_setup"]
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize(
    "response",
    [
        {"status": 500, "json": {"code": "SERVER_ERROR"}},
        {"status": 429, "json": {"code": "PROJECT_QUOTA_EXCEEDED"}},
        {"exc": TimeoutError()},
        {"status": 200, "text": "not json"},
    ],
)
async def test_outage_uses_cached_week(hass, freezer, aioclient_mock, response):
    freezer.move_to(NOW)
    aioclient_mock.get(WEEKLY_URL, json=make_weekly())
    await setup(hass, hub_entry())
    await poll(hass, freezer, aioclient_mock, **response)
    assert aioclient_mock.call_count == 1
    assert state(hass, "fajr_adhan").state == "2026-12-12T04:55:00+00:00"
    # Next day still works, the day after the week ends does not.
    await poll(hass, freezer, aioclient_mock, 24 * 60, **response)
    assert state(hass, "fajr_adhan").state == "2026-12-13T04:55:00+00:00"
    await poll(hass, freezer, aioclient_mock, 7 * 24 * 60, **response)
    assert state(hass, "fajr_adhan").state == "unavailable"


async def test_retry_after_is_respected(hass, freezer, aioclient_mock):
    freezer.move_to(NOW)
    aioclient_mock.get(WEEKLY_URL, json=make_weekly())
    await setup(hass, hub_entry())
    limited = {"status": 429, "headers": {"Retry-After": "7200"}, "json": {}}
    await poll(hass, freezer, aioclient_mock, **limited)
    assert aioclient_mock.call_count == 1
    await poll(hass, freezer, aioclient_mock, json=make_weekly())
    assert aioclient_mock.call_count == 0
    await poll(hass, freezer, aioclient_mock, 100, json=make_weekly())
    assert aioclient_mock.call_count == 1


async def test_midnight_changes_day_without_request(hass, freezer, aioclient_mock):
    freezer.move_to("2026-12-12 22:50:00+00:00")
    aioclient_mock.get(WEEKLY_URL, json=make_weekly())
    await setup(hass, hub_entry())
    assert state(hass, "fajr_adhan").state == "2026-12-12T04:55:00+00:00"
    await poll(hass, freezer, aioclient_mock, 11, json=make_weekly())
    assert aioclient_mock.call_count == 0
    assert state(hass, "fajr_adhan").state == "2026-12-13T04:55:00+00:00"


async def test_revoked_key_starts_reauth(hass, freezer, aioclient_mock, caplog):
    freezer.move_to(NOW)
    aioclient_mock.get(WEEKLY_URL, json=make_weekly())
    await setup(hass, hub_entry())
    await poll(
        hass, freezer, aioclient_mock, status=401, json={"code": "INVALID_API_KEY"}
    )
    flows = hass.config_entries.flow.async_progress()
    assert [f["step_id"] for f in flows] == ["reauth_personal_key"]
    assert KEY not in caplog.text


async def test_masjid_gone_drops_cache_and_raises_issue(hass, freezer, aioclient_mock):
    freezer.move_to(NOW)
    aioclient_mock.get(WEEKLY_URL, json=make_weekly())
    entry = hub_entry()
    await setup(hass, entry)
    issue_id = f"masjid_not_found_{entry.entry_id}"
    gone = {"status": 404, "json": {"code": "MASJID_NOT_FOUND"}}
    await poll(hass, freezer, aioclient_mock, **gone)
    assert state(hass, "fajr_adhan").state == "unavailable"
    assert ir.async_get(hass).async_get_issue("masjidbox", issue_id)
    await poll(hass, freezer, aioclient_mock, status=500)
    assert state(hass, "fajr_adhan").state == "unavailable"
    await poll(hass, freezer, aioclient_mock, json=make_weekly())
    assert state(hass, "fajr_adhan").state != "unavailable"
    assert not ir.async_get(hass).async_get_issue("masjidbox", issue_id)


async def own_key_setup(hass, freezer, aioclient_mock):
    freezer.move_to(NOW)
    aioclient_mock.get(OWN_WEEKLY_URL, json=make_weekly())
    entry = hub_entry(key_type="masjid", hub_api_key="mbx_pk_live_own")
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert state(hass, "fajr_adhan").state == "2026-12-12T04:55:00+00:00"
    assert [str(call[1]) for call in aioclient_mock.mock_calls] == [OWN_WEEKLY_URL]
    return entry


async def test_masjid_key_for_another_masjid(hass, freezer, aioclient_mock):
    entry = await own_key_setup(hass, freezer, aioclient_mock)
    other = make_weekly() | {"masjid": "msj_other"}
    await poll(hass, freezer, aioclient_mock, url=OWN_WEEKLY_URL, json=other)
    assert state(hass, "fajr_adhan").state == "unavailable"
    assert ir.async_get(hass).async_get_issue(
        "masjidbox", f"masjid_not_found_{entry.entry_id}"
    )


async def test_masjid_key_loses_right(hass, freezer, aioclient_mock):
    await own_key_setup(hass, freezer, aioclient_mock)
    refused = {"status": 403, "json": {"code": "INSUFFICIENT_SCOPE"}}
    await poll(hass, freezer, aioclient_mock, url=OWN_WEEKLY_URL, **refused)
    flows = hass.config_entries.flow.async_progress()
    assert [f["step_id"] for f in flows] == ["reauth_masjid_key"]


async def test_unknown_key_type_fails_setup(hass, aioclient_mock):
    entry = hub_entry(key_type="other")
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert aioclient_mock.call_count == 0


async def test_malformed_schedule_retries_setup(hass, freezer, aioclient_mock):
    freezer.move_to(NOW)
    week = make_weekly()
    del week["data"][0]["prayers"]["asr"]
    aioclient_mock.get(WEEKLY_URL, json=week)
    entry = hub_entry()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(hass, freezer, aioclient_mock):
    freezer.move_to(NOW)
    aioclient_mock.get(WEEKLY_URL, json=make_weekly())
    entry = hub_entry()
    await setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "masjidbox" not in hass.data


async def test_readme_card_renders(hass, freezer, aioclient_mock):
    """The card shown in the README works with the real entities."""
    freezer.move_to(NOW)
    await hass.config.async_set_time_zone("Europe/Berlin")
    aioclient_mock.get(WEEKLY_URL, json=make_weekly())
    await setup(hass, hub_entry())
    readme = (Path(__file__).parent.parent / "README.md").read_text()
    block = next(b for b in readme.split("```yaml\n") if b.startswith("type: markdown"))
    card = yaml.safe_load(block.split("```")[0])
    text = Template(card["content"].replace("my_masjid", "test_masjid"), hass)
    lines = [line.strip() for line in text.async_render().splitlines()]
    start = lines.index("| | Adhan | Iqamah |")
    assert lines[start + 2] == "| Fajr | 05:55 | 06:10 |"
    assert lines[start + 7] == "| Jumuah | – | – |"
    assert f"[Report an error]({REPORT})" in lines[-1]
