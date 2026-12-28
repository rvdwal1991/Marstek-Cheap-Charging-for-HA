"""Reparaties-stap: bevestigen dat factor en aftrek zijn gecontroleerd."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant

from .notice import async_confirm_notice, placeholders


class SalderingFlow(RepairsFlow):
    """Eén bevestigingsscherm met de ingestelde waarden."""

    def __init__(self, entry_id: str) -> None:
        self._entry_id = entry_id

    async def async_step_init(self, user_input: dict[str, str] | None = None) -> data_entry_flow.FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, str] | None = None) -> data_entry_flow.FlowResult:
        if user_input is not None:
            await async_confirm_notice(self.hass, self._entry_id)
            return self.async_create_entry(data={})
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        conf = {**entry.data, **entry.options} if entry else {}
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders=placeholders(conf),
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str] | None
) -> RepairsFlow:
    return SalderingFlow(str((data or {}).get("entry_id", "")))
