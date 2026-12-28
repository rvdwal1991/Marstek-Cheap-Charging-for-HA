"""Melding in Reparaties: de salderingsregeling stopt op 1 januari 2027 (Nederland).

De gebruiker wordt gevraagd de factor en aftrek te controleren. Na bevestigen
komt de melding niet terug.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

from .const import (
    CONF_SELL_PRICE_FACTOR_AFTER,
    CONF_SELL_PRICE_OFFSET_AFTER,
    DEFAULT_SELL_PRICE_FACTOR_AFTER,
    DEFAULT_SELL_PRICE_OFFSET_AFTER,
    DOMAIN,
)

ISSUE_KEY = "saldering"


def issue_id(entry_id: str) -> str:
    return f"{ISSUE_KEY}_{entry_id}"


def _store(hass: HomeAssistant) -> Store:
    return Store(hass, 1, f"{DOMAIN}.meldingen")


async def async_update_notice(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Toon de melding in Nederland zolang hij niet is bevestigd."""
    confirmed = (await _store(hass).async_load() or {}).get(entry.entry_id)
    if confirmed or hass.config.country not in (None, "NL"):
        ir.async_delete_issue(hass, DOMAIN, issue_id(entry.entry_id))
        return
    conf = {**entry.data, **entry.options}
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id(entry.entry_id),
        data={"entry_id": entry.entry_id},
        is_fixable=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_KEY,
        translation_placeholders=placeholders(conf),
    )


def placeholders(conf: dict) -> dict[str, str]:
    return {
        "factor": f"{float(conf.get(CONF_SELL_PRICE_FACTOR_AFTER, DEFAULT_SELL_PRICE_FACTOR_AFTER)):.3f}",
        "offset": f"{float(conf.get(CONF_SELL_PRICE_OFFSET_AFTER, DEFAULT_SELL_PRICE_OFFSET_AFTER)):.3f}",
    }


async def async_confirm_notice(hass: HomeAssistant, entry_id: str) -> None:
    store = _store(hass)
    data = await store.async_load() or {}
    data[entry_id] = True
    await store.async_save(data)
