"""Het rendement over een schuivend venster, gemeten uit de energietellers van de omvormer.

Gebruikt niets van Home Assistant, zodat het los te testen is.

Het rendement waarmee de planner rekent is totaal ontladen / totaal geladen. Dat telt alles
sinds de eerste meting en houdt geen rekening met wat er nu nog in de accu zit. Hier wordt het
over de laatste dagen gemeten en gecorrigeerd voor de verandering van de laadtoestand.

Met x = wortel van het rendement (laden en ontladen elk x) geldt over het venster:
    geladen * x  -  ontladen / x  =  verandering in de accu (kWh)
oftewel  geladen * x^2 - verandering * x - ontladen = 0.
Dit is alleen een diagnose: de planner gebruikt het niet.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from math import sqrt

SAMPLE_EVERY_S = 6 * 3600
KEEP_S = 40 * 86400
MIN_CHARGED_KWH = 5.0
# Boven of onder deze waarden klopt de meting niet (bijvoorbeeld door een teller die oversloeg).
VALID_RANGE = (0.5, 1.0)


@dataclass
class EfficiencyResult:
    efficiency: float
    days: float
    charged_kwh: float
    discharged_kwh: float
    stored_change_kwh: float


@dataclass
class EfficiencyLog:
    """Metingen [tijd (s), geladen, ontladen, SoC %, capaciteit kWh], om de 6 uur."""

    samples: list[list[float]] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: list | None) -> EfficiencyLog:
        samples = []
        for row in data or []:
            try:
                samples.append([float(v) for v in row][:5])
            except (TypeError, ValueError):
                continue
        return cls([s for s in samples if len(s) == 5])

    def to_dict(self) -> list:
        return [list(s) for s in self.samples]

    def record(
        self, now: datetime, charged: float | None, discharged: float | None, soc: float | None,
        capacity: float | None,
    ) -> bool:
        """Bewaar een meting als het tijd is. Geeft True als er iets veranderd is."""
        if None in (charged, discharged, soc, capacity):
            return False
        t = now.timestamp()
        changed = False
        if self.samples and (charged < self.samples[-1][1] - 1e-6 or discharged < self.samples[-1][2] - 1e-6):
            # De teller is teruggezet: oudere metingen zijn niet meer te vergelijken.
            self.samples.clear()
            changed = True
        if not self.samples or t - self.samples[-1][0] >= SAMPLE_EVERY_S:
            self.samples.append([t, float(charged), float(discharged), float(soc), float(capacity)])
            changed = True
        old = [s for s in self.samples if t - s[0] > KEEP_S]
        if old:
            self.samples = [s for s in self.samples if t - s[0] <= KEEP_S]
            changed = True
        return changed

    def window(self, now: datetime, days: float = 14.0) -> EfficiencyResult | None:
        """Het rendement over de laatste `days` dagen, of None als er te weinig gemeten is."""
        t = now.timestamp()
        recent = [s for s in self.samples if t - s[0] <= days * 86400]
        if len(recent) < 2:
            return None
        first, last = recent[0], recent[-1]
        charged = last[1] - first[1]
        discharged = last[2] - first[2]
        if charged < MIN_CHARGED_KWH or discharged < 0:
            return None
        stored = (last[3] - first[3]) / 100.0 * last[4]
        x = (stored + sqrt(stored * stored + 4.0 * charged * discharged)) / (2.0 * charged)
        efficiency = x * x
        if not VALID_RANGE[0] <= efficiency <= VALID_RANGE[1]:
            return None
        return EfficiencyResult(
            efficiency=efficiency,
            days=(last[0] - first[0]) / 86400.0,
            charged_kwh=charged,
            discharged_kwh=discharged,
            stored_change_kwh=stored,
        )
