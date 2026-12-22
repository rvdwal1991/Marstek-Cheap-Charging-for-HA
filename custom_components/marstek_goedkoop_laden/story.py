"""De verhaalregel: één zin met de conclusie van het plan. Zonder Home Assistant, zodat hij te testen is."""
from __future__ import annotations

from typing import Any


def story_line(f: dict[str, Any]) -> str:
    """Eén zin met de conclusie van het plan: wat gebeurt er nu, en als de accu wacht: waarom en tot wanneer.

    `f` bevat kant-en-klare feiten (zie build_flow); de zin staat in het Nederlands en wordt
    daarna net als de rest vertaald.
    """

    def euro(value: float, digits: int = 2) -> str:
        return f"{value:.{digits}f}".replace(".", ",")

    if f.get("negative"):
        return f"Laadt op vol vermogen · negatieve prijs € {euro(f['price_now'], 3)}" if f.get("price_now") is not None else "Laadt op vol vermogen · negatieve prijs"
    if f.get("selling"):
        power = f" {f['sell_power_w']} W" if f.get("sell_power_w") else ""
        return f"Verkoopt{power}" + (f" · € {euro(f['price_now'], 3)}" if f.get("price_now") is not None else "")
    if f.get("charging"):
        part = f"Laadt {f['charge_power_w']} W" if f.get("charge_power_w") else "Laadt"
        if f.get("price_now") is not None:
            part += f" · € {euro(f['price_now'], 3)}"
        if f.get("charge_end"):
            part += f" · klaar om {f['charge_end']}"
        return part
    if f.get("hold"):
        part = "Houdt vast"
        if f.get("hold_until"):
            part += f" tot {f['hold_until']}"
        if f.get("hold_reason"):
            part += f" · {f['hold_reason']}"
        return part
    if f.get("charge_start"):
        part = f"Wacht · laden om {f['charge_start']} voor € {euro(f['charge_avg'], 3)}"
        if f.get("price_now") is not None:
            part += f" (nu € {euro(f['price_now'], 3)})"
            saving = (f["price_now"] - f["charge_avg"]) * (f.get("charge_kwh") or 0.0)
            if saving >= 0.01:
                part += f" · ca. € {euro(saving)} goedkoper dan nu laden"
        return part
    if f.get("sell_start"):
        part = f"Wacht · verkopen om {f['sell_start']}"
        if f.get("sell_avg") is not None:
            part += f" voor gem. € {euro(f['sell_avg'], 3)}"
        return part
    return f.get("text") or ""
