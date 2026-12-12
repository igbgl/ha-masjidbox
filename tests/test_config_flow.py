"""Setup, reauth and options forms."""

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import HUB, MASJID, MASJID_ID, WEEKLY_URL, make_weekly
from .test_init import hub_entry, setup

INPUT = {"hub_api_key": " mbx_sk_live_new ", "masjid": "Test"}


@pytest.fixture(autouse=True)
def _now(freezer):
    freezer.move_to("2026-12-12 12:00:00+00:00")


def mock_hub(aioclient_mock):
    aioclient_mock.get(f"{HUB}/search?q=Test", json={"object": "list", "data": [MASJID]})
    aioclient_mock.get(f"{HUB}/{MASJID_ID}", json=MASJID)
    aioclient_mock.get(WEEKLY_URL, json=make_weekly())


async def start(hass):
    return await hass.config_entries.flow.async_init(
        "masjidbox", context={"source": "user"}
    )


async def test_new_install(hass, aioclient_mock):
    mock_hub(aioclient_mock)
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], INPUT)
    assert result["step_id"] == "pick"
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"masjid_id": MASJID_ID}
    )
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert result["data"]["hub_api_key"] == "mbx_sk_live_new"
    assert result["data"]["unique_id"] == MASJID_ID
    assert result["result"].state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    ("status", "body", "errors"),
    [
        (401, {"code": "INVALID_API_KEY"}, {"hub_api_key": "invalid_auth"}),
        (403, {"code": "INSUFFICIENT_SCOPE"}, {"base": "refused"}),
        (429, {"code": "RATE_LIMIT_EXCEEDED"}, {"base": "rate_limited"}),
        (500, {}, {"base": "cannot_connect"}),
        (200, {"object": "list", "data": []}, {"base": "masjid_not_found"}),
    ],
)
async def test_errors(hass, aioclient_mock, status, body, errors):
    aioclient_mock.get(f"{HUB}/search?q=Test", status=status, json=body)
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], INPUT)
    assert result["errors"] == errors


async def migrated(hass):
    entry = MockConfigEntry(
        domain="masjidbox",
        version=1,
        unique_id="islam-bgl",
        data={"unique_id": "islam-bgl", "api_key": "old"},
    )
    entry.add_to_hass(hass)
    old = er.async_get(hass).async_get_or_create(
        "sensor", "masjidbox", "masjidbox_islam-bgl_fajr_adhan", config_entry=entry
    )
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, old


async def test_upgrade_keeps_entities(hass, aioclient_mock):
    mock_hub(aioclient_mock)
    entry, old = await migrated(hass)
    flow_id = hass.config_entries.flow.async_progress()[0]["flow_id"]
    await hass.config_entries.flow.async_configure(flow_id, INPUT)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {"masjid_id": MASJID_ID}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.state is ConfigEntryState.LOADED
    assert entry.unique_id == MASJID_ID
    assert hass.states.get(old.entity_id).state == "2026-12-12T04:55:00+00:00"
    assert len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)) == 13


async def test_upgrade_rejects_duplicate(hass, aioclient_mock):
    mock_hub(aioclient_mock)
    entry, _ = await migrated(hass)
    hub_entry().add_to_hass(hass)
    flow_id = hass.config_entries.flow.async_progress()[0]["flow_id"]
    await hass.config_entries.flow.async_configure(flow_id, INPUT)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {"masjid_id": MASJID_ID}
    )
    assert result["reason"] == "already_configured"
    assert entry.unique_id == "islam-bgl"


async def test_replace_rejected_key(hass, aioclient_mock):
    mock_hub(aioclient_mock)
    entry = hub_entry()
    await setup(hass, entry)
    flow = await entry.start_reauth_flow(hass)
    assert flow["step_id"] == "reauth_key"
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"hub_api_key": "mbx_sk_live_new"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data["hub_api_key"] == "mbx_sk_live_new"


async def test_options(hass, aioclient_mock):
    mock_hub(aioclient_mock)
    entry = hub_entry()
    await setup(hass, entry)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        flow["flow_id"], {"poll_interval": 60}
    )
    await hass.async_block_till_done()
    assert entry.options["poll_interval"] == 60
    assert entry.state is ConfigEntryState.LOADED
