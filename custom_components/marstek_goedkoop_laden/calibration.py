"""Leert hoeveel van de zonneverwachting er in werkelijkheid wordt gehaald.

Voorspellingen van zonnepanelen zijn per dak en per seizoen anders (in de winter vaak veel te
rooskleurig). Daarom legt de integratie per dag vast wat er voor die dag was voorspeld en
vergelijkt dat na afloop met wat de panelen echt leverden. De mediaan van de laatste dagen is
dan de betrouwbaarheid waarmee gerekend wordt.

Naast die ene dagfactor leert de integratie de vorm van de dag: schaduw van een boom of
gebouw valt elke dag op dezelfde uren, en de verwachting kent die niet. Per uur van de dag
wordt de werkelijke opbrengst vergeleken met de verwachting (na correctie voor het weer van
die dag). Zo schuift de verwachting weg van uren die niets opleveren naar uren die meer geven,
terwijl de som van de dag gelijk blijft.
"""
from __future__ import annotations

from datetime import date, datetime
from statistics import median
from typing import Any

# Zoveel afgeronde dagen bewaren we, en zoveel zijn er minstens nodig.
KEEP_DAYS = 14
MIN_DAYS = 3
# Alleen dagen met een echte voorspelling tellen; op een dag met bijna niets verwacht zegt de
# verhouding niets.
MIN_FORECAST_KWH = 0.5
# Een dag begint pas "volledig" als de eerste meting van die dag voor zonsopkomst was.
FULL_DAY_BEFORE_HOUR = 5
MIN_FACTOR, MAX_FACTOR = 0.15, 1.0
# De uurvorm: minstens zoveel dagen, naar 1 gekrompen met ongeveer een uur typische opbrengst
# (kWh), en begrensd. Uren zonder voorspelde opbrengst houden de waarde 1.
SHAPE_MIN_DAYS = 3
SHAPE_SHRINK_KWH = 0.1
SHAPE_MIN, SHAPE_MAX = 0.02, 2.0


class SolarCalibration:
    """De voorspelde en werkelijke opbrengst per dag, en de betrouwbaarheid die daaruit volgt."""

    def __init__(self) -> None:
        self.forecast: dict[str, float] = {}  # datum -> voorspelde kWh
        self.ratios: list[float] = []  # werkelijk / voorspeld, oud naar nieuw
        self.hour_forecast: dict[str, dict[str, float]] = {}  # datum -> uur -> voorspelde kWh
        self.shape_days: list[dict[str, Any]] = []  # per dag: verhouding r en kWh per uur (voorspeld/werkelijk)
        self._marks: dict[str, float] = {}  # uur -> laatste tellerstand in dat uur, van vandaag
        self._day: str | None = None
        self._start: float | None = None
        self._last: float | None = None
        self._complete = False

    # ---------------------------------------------------------------- voorspelling

    def record_forecast(self, today: date, hours: tuple[tuple[datetime, float], ...], local) -> bool:
        """Onthoud per dag de voorspelde kWh. Een dag die begonnen is, wordt niet meer aangepast."""
        totals: dict[str, float] = {}
        per_hour: dict[str, dict[str, float]] = {}
        for start, wh in hours:
            moment = local(start)
            day = moment.date().isoformat()
            totals[day] = totals.get(day, 0.0) + wh / 1000.0
            slot = per_hour.setdefault(day, {})
            slot[str(moment.hour)] = round(slot.get(str(moment.hour), 0.0) + wh / 1000.0, 4)
        changed = False
        for day, slot in per_hour.items():
            if date.fromisoformat(day) > today or day not in self.hour_forecast:
                if self.hour_forecast.get(day) != slot:
                    self.hour_forecast[day] = slot
                    changed = True
        for day, kwh in totals.items():
            if date.fromisoformat(day) > today or day not in self.forecast:
                if self.forecast.get(day) != round(kwh, 3):
                    self.forecast[day] = round(kwh, 3)
                    changed = True
        # Oude dagen opruimen.
        for day in [d for d in self.forecast if date.fromisoformat(d) < today.fromordinal(today.toordinal() - 3)]:
            del self.forecast[day]
            changed = True
        for day in [d for d in self.hour_forecast if date.fromisoformat(d) < today.fromordinal(today.toordinal() - 3)]:
            del self.hour_forecast[day]
            changed = True
        return changed

    # ------------------------------------------------------------------ productie

    def record_production(self, now: datetime, total_kwh: float | None) -> bool:
        """Geef de teller (kWh, oplopend) van de zonnepanelen; sluit de vorige dag af bij een nieuwe dag."""
        if total_kwh is None:
            return False
        day = now.date().isoformat()
        changed = False
        if self._day != day:
            changed = self._finish_day()
            self._day, self._start, self._last = day, total_kwh, total_kwh
            self._complete = now.hour < FULL_DAY_BEFORE_HOUR
            self._marks = {str(now.hour): total_kwh}
            return True
        if self._last is None or total_kwh >= self._last:
            self._last = total_kwh
            # De laatste stand van elk uur: het verschil met het vorige uur is de opbrengst van dat uur.
            hour = str(now.hour)
            if self._marks.get(hour) != total_kwh:
                new_hour = hour not in self._marks
                self._marks[hour] = total_kwh
                changed = changed or new_hour
        return changed

    def _hourly_actual(self) -> dict[str, float]:
        """De opbrengst per uur van de afgelopen dag (kWh); uren met een gat in de metingen ontbreken."""
        marks = {int(h): v for h, v in self._marks.items()}
        actual: dict[str, float] = {}
        for hour in sorted(marks):
            if hour - 1 in marks:
                before = marks[hour - 1]
            elif hour == min(marks) and self._start is not None:
                before = self._start
            else:
                continue
            if marks[hour] >= before:
                actual[str(hour)] = round(marks[hour] - before, 4)
        return actual

    def _finish_day(self) -> bool:
        if not (self._day and self._complete and self._start is not None and self._last is not None):
            return False
        actual = self._last - self._start
        predicted = self.forecast.get(self._day)
        if actual < 0 or predicted is None or predicted < MIN_FORECAST_KWH:
            return False
        self.ratios.append(round(min(max(actual / predicted, 0.05), 1.5), 3))
        del self.ratios[:-KEEP_DAYS]
        slot = self.hour_forecast.get(self._day)
        if slot and actual > 0:
            self.shape_days.append({"r": round(actual / predicted, 4), "f": dict(slot), "a": self._hourly_actual()})
            del self.shape_days[:-KEEP_DAYS]
        return True

    # ----------------------------------------------------------------------- uitkomst

    def factor(self) -> float | None:
        """De geleerde betrouwbaarheid (0,15 - 1), of None als er nog te weinig dagen zijn."""
        if len(self.ratios) < MIN_DAYS:
            return None
        return round(min(max(median(self.ratios[-7:]), MIN_FACTOR), MAX_FACTOR), 3)

    def shape(self) -> dict[int, float]:
        """De geleerde vorm van de dag: per uur het aandeel dat de verwachting werkelijk haalt, ten
        opzichte van de dag zelf (1 = zoals verwacht). Leeg zolang er te weinig dagen zijn.

        Per uur: som van de werkelijke opbrengst gedeeld door de som van de verwachting maal de
        verhouding van die dag, gekrompen naar 1 bij weinig opbrengst. Zo telt een uur met weinig
        zon vanzelf licht en ontspoort een randuur niet.
        """
        days = self.shape_days[-KEEP_DAYS:]
        if len(days) < SHAPE_MIN_DAYS:
            return {}
        result: dict[int, float] = {}
        for hour in range(24):
            key = str(hour)
            actual = expected = 0.0
            for day in days:
                if key in day["a"] and key in day["f"]:
                    actual += day["a"][key]
                    expected += day["f"][key] * day["r"]
            factor = (actual + SHAPE_SHRINK_KWH) / (expected + SHAPE_SHRINK_KWH)
            result[hour] = round(min(max(factor, SHAPE_MIN), SHAPE_MAX), 3)
        return result

    def apply_shape(self, hours, local):
        """Verdeel de verwachting met de geleerde vorm; de som per dag blijft gelijk."""
        shape = self.shape()
        if not shape:
            return hours
        shaped = [(start, wh * shape.get(local(start).hour, 1.0)) for start, wh in hours]
        before: dict[Any, float] = {}
        after: dict[Any, float] = {}
        for (start, wh), (_, new) in zip(hours, shaped):
            day = local(start).date()
            before[day] = before.get(day, 0.0) + wh
            after[day] = after.get(day, 0.0) + new
        return tuple(
            (start, wh * (before[local(start).date()] / after[local(start).date()] if after[local(start).date()] > 0 else 1.0))
            for start, wh in shaped
        )

    # ------------------------------------------------------------------ bewaren

    def to_dict(self) -> dict[str, Any]:
        return {
            "forecast": self.forecast,
            "ratios": self.ratios,
            "hour_forecast": self.hour_forecast,
            "shape_days": self.shape_days,
            "marks": self._marks,
            "day": self._day,
            "start": self._start,
            "last": self._last,
            "complete": self._complete,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "SolarCalibration":
        calibration = cls()
        data = data or {}
        forecast = data.get("forecast")
        if isinstance(forecast, dict):
            calibration.forecast = {str(k): float(v) for k, v in forecast.items() if isinstance(v, (int, float))}
        ratios = data.get("ratios")
        if isinstance(ratios, list):
            calibration.ratios = [float(r) for r in ratios if isinstance(r, (int, float))][-KEEP_DAYS:]
        hour_forecast = data.get("hour_forecast")
        if isinstance(hour_forecast, dict):
            calibration.hour_forecast = {
                str(day): {str(h): float(v) for h, v in slot.items() if isinstance(v, (int, float))}
                for day, slot in hour_forecast.items()
                if isinstance(slot, dict)
            }
        shape_days = data.get("shape_days")
        if isinstance(shape_days, list):
            for entry in shape_days:
                if (
                    isinstance(entry, dict)
                    and isinstance(entry.get("r"), (int, float))
                    and isinstance(entry.get("f"), dict)
                    and isinstance(entry.get("a"), dict)
                ):
                    calibration.shape_days.append(
                        {
                            "r": float(entry["r"]),
                            "f": {str(h): float(v) for h, v in entry["f"].items() if isinstance(v, (int, float))},
                            "a": {str(h): float(v) for h, v in entry["a"].items() if isinstance(v, (int, float))},
                        }
                    )
            calibration.shape_days = calibration.shape_days[-KEEP_DAYS:]
        marks = data.get("marks")
        if isinstance(marks, dict):
            calibration._marks = {str(h): float(v) for h, v in marks.items() if isinstance(v, (int, float))}
        calibration._day = data.get("day") if isinstance(data.get("day"), str) else None
        calibration._start = data.get("start") if isinstance(data.get("start"), (int, float)) else None
        calibration._last = data.get("last") if isinstance(data.get("last"), (int, float)) else None
        calibration._complete = bool(data.get("complete"))
        return calibration
