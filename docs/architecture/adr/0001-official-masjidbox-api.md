# ADR-0001: Use the official MasjidBox API

Status: Accepted by the Architect (release conditions below)
Date: 2026-12-12

## Context
v0.1.2 scrapes masjidbox.com. The site now answers 403 and its terms forbid
scraping. MasjidBox offers a free, keyed API at https://hub.masjidbox.com.

## Options
1. Keep scraping: broken and forbidden.
2. Ship a shared key: exposes the key and shares one quota.
3. Each user enters their own key: chosen.
4. Masjid-owned key: possible later; schema not yet verified.

## Decision
- Remove the scraper. Call only the hub, with a Bearer key and a request timeout.
  Poll only the weekly endpoint (default 30 min, minimum 5). No new dependencies.
- Minimum Home Assistant version: 2025.12.
- Config entry v2. Migration keeps only the slug and poll_interval. The key is
  stored as `hub_api_key`.
- A missing key or a 401 starts reauth. Reauth sets entry.unique_id to the msj_
  id and rejects duplicates. Entity and device IDs keep the old slug; new
  installs use the msj_ id.
- "Today", Jumuah and all times use the masjid's IANA zone, recomputed at its
  midnight. Isha times past midnight belong to the next calendar day.
- 429 honours Retry-After. On 429, 5xx and network errors, serve the cached week
  while it covers today.
- MASJID_NOT_FOUND clears the cache and raises a repair issue.
- Sensors carry the attribution and links.report exactly as received. The
  device's configuration_url is the report link. The README has a dashboard card
  showing the link beside the times.

## Must not
- Send the old `api_key`, or ship, log or expose any key.
- Invent or alter times, including a Dhuhr fallback for Jumuah.
- Enumerate the masjid directory.

## Consequences
- Existing users must get a key and reauthenticate; entity history is kept.
- Users on Home Assistant older than 2025.12 must upgrade.
- Downgrading after the migration is not supported.

## Release conditions
- Offline tests pass.
- A live smoke test with a real key passes before merging to main, because main
  releases automatically.
- MasjidBox confirms in writing that per-household keys are allowed for this
  public integration.
