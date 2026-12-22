"""Rekenregel voor het laadplan.

Dit bestand gebruikt bewust niets van Home Assistant, zodat de rekenregel los
te testen is (zie tests/test_planner.py).

Uitgangspunt: de batterij draait zelf anti-feed (zelfvoorzienend). Het plan
bepaalt alleen wanneer er uit het net wordt BIJgeladen, zodat de accu vol is
voordat de stroom duur wordt. Er wordt nooit geforceerd ontladen en na het
bijladen wordt de accu niet vastgehouden.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
import math

STATUS_CHARGING = "laden"
STATUS_PLANNED = "gepland"
STATUS_DONE = "klaar"
STATUS_FULL = "vol"
STATUS_NONE = "geen"
STATUS_UNKNOWN = "onbekend"
STATUSES = [
    STATUS_CHARGING,
    STATUS_PLANNED,
    STATUS_DONE,
    STATUS_FULL,
    STATUS_NONE,
    STATUS_UNKNOWN,
]

# Vanaf deze SoC geldt de accu als vol.
FULL_SOC = 99.0
def one_way_efficiency(efficiency: float) -> float:
    """Rendement van alleen laden of alleen ontladen.

    Het gemeten rendement is laden en weer ontladen samen. Het verlies wordt
    gelijk over beide kanten verdeeld: de wortel van het totaal (77 % -> 88 %).
    """
    return math.sqrt(efficiency)

# Het aantal laaduren rekent met 90 % van het maximale vermogen, omdat de
# Marstek bij hoge SoC terugregelt.
POWER_DERATE = 0.9
# Het uitgesmeerde vermogen mikt op klaar zijn na 85 % van de resterende tijd,
# zodat de accu ook echt vol is aan het eind van het laatste laaduur.
TIME_DERATE = 0.85
# Ondergrens voor de resterende tijd, zodat het vermogen aan het eind van het
# laatste laaduur niet omhoog schiet.
MIN_REMAINING_HOURS = 0.25
POWER_STEP_W = 100


@dataclass(frozen=True)
class PriceSlot:
    """Eén prijsvak (bij Zonneplan: een uur)."""

    start: datetime
    price: float
    seconds: float = 3600.0

    @property
    def end(self) -> datetime:
        return self.start + timedelta(seconds=self.seconds)


@dataclass(frozen=True)
class PlanParams:
    """Instellingen van de rekenregel."""

    top_hours: int = 6
    lookahead_hours: int = 18
    min_lookahead_hours: int = 8
    margin: float = 0.02
    min_power_w: int = 400
    depreciation: float = 0.0  # afschrijving in euro per bruikbare kWh
    # Verwachte zonne-opbrengst: (begin van het uur, Wh in dat uur). Leeg = niet gebruiken.
    solar: tuple[tuple[datetime, float], ...] = ()
    solar_factor: float = 0.7  # hoeveel van de verwachting we vertrouwen
    house_power_w: float = 400.0  # gemiddeld eigen verbruik overdag
    # Geleerd verbruik per uur (48 waarden in W: werkdag 0-23, weekend 0-23); 0 = onbekend,
    # dan geldt `house_power_w`. Leeg = overal `house_power_w`.
    house_profile: tuple[float, ...] = ()


@dataclass(frozen=True)
class PlanMemory:
    """Wat het vorige plan was; nodig om een lopende laadbeurt af te maken."""

    status: str = STATUS_UNKNOWN
    charge_hours: tuple[datetime, ...] = ()
    window_end: datetime | None = None
    done_until: datetime | None = None


@dataclass(frozen=True)
class Plan:
    """Het laadplan op dit moment."""

    status: str = STATUS_UNKNOWN
    charge_hours: tuple[datetime, ...] = ()
    window: tuple[datetime, ...] = ()
    window_end: datetime | None = None
    hours_needed: int = 0
    power_w: int | None = None
    energy_kwh: float = 0.0
    average_price: float | None = None
    charge_end: datetime | None = None
    done_until: datetime | None = None
    text: str = "Geen prijzen of SoC beschikbaar"
    prices: tuple[PriceSlot, ...] = field(default=(), repr=False)
    # De controles die tot dit plan leidden, voor het stroomschema op het dashboard.
    steps: tuple[dict, ...] = ()
    # Schatting in euro: wat het bijladen kost, wat die stroom later waard is
    # (rendement x de dure uren waarmee is vergeleken) en het verschil.
    cost_eur: float | None = None
    value_eur: float | None = None
    gain_eur: float | None = None
    # Verwacht zonne-overschot (kWh) waarmee het bijladen is verlaagd; 0 = niet gebruikt.
    solar_kwh: float = 0.0

    @property
    def charge_start(self) -> datetime | None:
        return self.charge_hours[0] if self.charge_hours else None

    def memory(self) -> PlanMemory:
        return PlanMemory(self.status, self.charge_hours, self.window_end, self.done_until)


def clamp_efficiency(charged_kwh: float | None, discharged_kwh: float | None, default: float) -> float:
    """Rendement laden->ontladen uit de energietellers, begrensd op 0,70-0,95."""
    if charged_kwh and discharged_kwh and charged_kwh > 0:
        eta = discharged_kwh / charged_kwh
    else:
        eta = default
    return min(max(eta, 0.70), 0.95)


def _use_prices(prices: list[PriceSlot], params: PlanParams) -> list[float | None]:
    """Per vak: de gemiddelde prijs van de duurste vakken erna (None = te weinig bekend).

    Dat is de prijs waartegen bijgeladen stroom naar verwachting wordt gebruikt.
    """
    result: list[float | None] = []
    for index in range(len(prices)):
        ahead = sorted(
            (s.price for s in prices[index + 1 : index + 1 + params.lookahead_hours]),
            reverse=True,
        )
        if len(ahead) < params.min_lookahead_hours:
            result.append(None)
            continue
        top = ahead[: params.top_hours]
        result.append(sum(top) / len(top))
    return result


# Uren die minder dan een halve cent boven de drempel liggen tellen ook mee. Zonder
# deze speling valt bij een bijna vlakke nacht een uur af om een fractie van een cent.
WORTH_TOLERANCE = 0.005


def _threshold(use: float, efficiency: float, params: PlanParams) -> float:
    """De hoogste prijs waarvoor bijladen loont, gegeven de prijs waartegen de stroom wordt gebruikt."""
    return efficiency * (use - params.depreciation) - params.margin + WORTH_TOLERANCE


def _worth_charging(prices: list[PriceSlot], efficiency: float, params: PlanParams) -> list[bool]:
    """Per vak: is de prijs laag genoeg tegenover de dure vakken erna?"""
    return [
        use is not None and slot.price <= _threshold(use, efficiency, params)
        for slot, use in zip(prices, _use_prices(prices, params))
    ]


def worth_table(prices: list[PriceSlot], efficiency: float, params: PlanParams, now: datetime) -> dict:
    """De rekensom achter `_worth_charging`, per vak vanaf nu, voor de kaart.

    Alleen getallen en tijden; de kaart zet de tekst eromheen. De drempel komt uit dezelfde
    functie als de beslissing zelf, zodat de kaart nooit iets anders zegt dan het plan.
    """
    uses = _use_prices(prices, params)
    slots = []
    for index, (slot, use) in enumerate(zip(prices, uses)):
        if use is None or slot.end <= now:
            continue
        ahead = sorted(prices[index + 1 : index + 1 + params.lookahead_hours], key=lambda s: -s.price)
        top = ahead[: params.top_hours]
        threshold = _threshold(use, efficiency, params)
        slots.append(
            {
                "start": slot.start.isoformat(),
                "prijs": round(slot.price, 4),
                "gemiddeld": round(use, 4),
                "drempel": round(threshold, 4),
                "loont": slot.price <= threshold,
                "duurste": [[s.start.isoformat(), round(s.price, 4)] for s in sorted(top, key=lambda s: s.start)],
            }
        )
    return {
        "rendement": round(efficiency, 3),
        "afschrijving": round(params.depreciation, 4),
        "marge": params.margin,
        "speling": WORTH_TOLERANCE,
        "top_uren": params.top_hours,
        "uren_vooruit": params.lookahead_hours,
        "uren": slots,
    }


# Een of twee uren die net niet goedkoop genoeg zijn, onderbreken het laadvenster niet.
MAX_GAP_HOURS = 2


def _worth_run(flags: list[bool], max_gap: int = MAX_GAP_HOURS) -> list[int]:
    """De laadwaardige vakken van het eerste goedkope venster.

    Het venster begint bij het eerste laadwaardige vak en loopt door zolang het
    volgende laadwaardige vak binnen `max_gap` vakken ligt. Zo knipt één vak dat
    op de grens zit (bijvoorbeeld € 0,29 tussen vakken van € 0,28 en € 0,27) het
    venster niet in tweeën.
    """
    run: list[int] = []
    gap = 0
    for index, flag in enumerate(flags):
        if flag:
            run.append(index)
            gap = 0
        elif run:
            gap += 1
            if gap > max_gap:
                break
    return run


def _euro(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def step(title: str, detail: str, kind: str) -> dict:
    """Eén stap in het stroomschema. kind: ok, stop, actie of eind."""
    return {"titel": title, "detail": detail, "soort": kind}


# Onder deze hoeveelheid (kWh) is bijladen op basis van de zonneverwachting niet de moeite.
MIN_SOLAR_CHARGE_KWH = 0.2


def _house_kw(params: PlanParams, moment: datetime, tz: tzinfo | None) -> float:
    """Het verwachte verbruik van het huis (kW) in het uur van dit moment."""
    if len(params.house_profile) == 48:
        local = moment.astimezone(tz) if tz else moment
        watts = params.house_profile[(24 if local.weekday() >= 5 else 0) + local.hour]
        if watts > 0:
            return watts / 1000.0
    return params.house_power_w / 1000.0


def _solar_energy(
    params: PlanParams,
    soc: float,
    capacity_kwh: float,
    efficiency: float,
    window_end: datetime,
    energy: float,
    tz: tzinfo | None = None,
) -> tuple[float, float | None, float]:
    """Hoeveel er nog uit het net moet worden bijgeladen als de zon de rest bijvult.

    Laadt de accu 's nachts vol, dan past het zonne-overschot van overdag er niet
    meer in en gaat het (bijna gratis) naar het net. Daarom wordt er alleen zoveel
    bijgeladen dat er bij het begin van het zonne-overschot genoeg ruimte is: de
    ruimte die het eigen verbruik tot dan al maakt plus wat er nog bij moet.

    Geeft (verwacht overschot in kWh, doel-SoC in %, energie uit het net in kWh).
    Is er geen bruikbare verwachting, dan (0, None, energie).
    """
    eta = one_way_efficiency(efficiency)
    horizon = window_end + timedelta(hours=params.lookahead_hours)
    hours = sorted(
        (start, wh * params.solar_factor / 1000.0)
        for start, wh in params.solar
        if window_end <= start < horizon
    )
    # Per uur: wat de zon levert min wat het huis zelf verbruikt.
    surplus = sum(max(0.0, kwh - _house_kw(params, start, tz)) for start, kwh in hours)
    first = next((start for start, kwh in hours if kwh > _house_kw(params, start, tz)), None)
    if first is None or surplus < 0.2:
        return 0.0, None, energy
    # Het verbruik tot de zon opkomt maakt ruimte in de accu, uur voor uur geteld.
    drain, moment = 0.0, window_end
    while moment < first:
        step_end = min(first, moment.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
        drain += _house_kw(params, moment, tz) * (step_end - moment).total_seconds() / 3600.0
        moment = step_end
    drain /= eta
    room_needed = min(capacity_kwh, surplus * eta)
    target = min(capacity_kwh, max(drain, capacity_kwh - room_needed + drain))
    now_kwh = soc / 100.0 * capacity_kwh
    from_grid = max(0.0, target - now_kwh) / eta
    if from_grid >= energy:
        return 0.0, None, energy
    return surplus, target / capacity_kwh * 100.0, from_grid


def compute_plan(
    *,
    prices: list[PriceSlot],
    now: datetime,
    soc: float | None,
    capacity_kwh: float,
    max_power_w: float,
    efficiency: float,
    charging: bool,
    active: bool,
    memory: PlanMemory | None = None,
    params: PlanParams | None = None,
    tz: tzinfo | None = None,
) -> Plan:
    """Bereken het laadplan.

    prices   : gepubliceerde prijsvakken, oplopend; voorbije vakken mogen erin staan.
    charging : de Marstek is nu geforceerd aan het laden.
    active   : de prijssturing staat aan (alleen dan kan een laadbeurt 'klaar' raken).
    """
    params = params or PlanParams()
    memory = memory or PlanMemory()
    prices = [slot for slot in sorted(prices, key=lambda s: s.start) if slot.end > now]

    if soc is None or not prices:
        return Plan(
            done_until=memory.done_until,
            prices=tuple(prices),
            steps=(
                step("Prijzen en SoC bekend", "Geen prijzen of SoC beschikbaar", "stop"),
                step("Geen bijladen", "Wacht op gegevens", "eind"),
            ),
        )

    def local(moment: datetime) -> datetime:
        return moment.astimezone(tz) if tz else moment

    def clock(moment: datetime) -> str:
        return local(moment).strftime("%H:%M")

    worth = _worth_charging(prices, efficiency, params)
    run = _worth_run(worth)
    # Het venster loopt aaneen van het eerste tot het laatste laadwaardige vak; geladen
    # wordt alleen in de laadwaardige vakken zelf (`run`).
    window = tuple(prices[i].start for i in range(run[0], run[-1] + 1)) if run else ()
    window_end = prices[run[-1]].end if run else None

    energy = (
        0.0
        if soc >= FULL_SOC
        else (100.0 - soc) / 100.0 * capacity_kwh / one_way_efficiency(efficiency)
    )
    solar_kwh, solar_target = 0.0, None
    solar_full = False
    if energy > 0 and window_end is not None and params.solar:
        solar_kwh, solar_target, energy_solar = _solar_energy(
            params, soc, capacity_kwh, efficiency, window_end, energy, tz
        )
        if solar_kwh > 0:
            solar_full = energy_solar < MIN_SOLAR_CHARGE_KWH
            energy = 0.0 if solar_full else energy_solar
    needed = 0 if energy == 0 else max(1, math.ceil(energy / (max_power_w / 1000.0 * POWER_DERATE)))

    previous = set(memory.charge_hours)
    kept = [i for i in run if prices[i].start in previous]
    if needed > 0 and charging and 0 in kept:
        # Eenmaal aan het laden blijven de geplande vakken staan; anders wordt
        # het plan steeds korter en het vermogen steeds hoger.
        chosen = kept
    else:
        chosen = sorted(sorted(run, key=lambda i: (prices[i].price, i))[:needed])

    remaining = sum(
        (prices[i].end - max(now, prices[i].start)).total_seconds() / 3600.0 for i in chosen
    )
    # Er past niet meer in dan de gekozen uren aankunnen: is er te weinig goedkoop
    # venster, dan wordt er minder geladen dan er nodig is.
    if chosen:
        energy_plan = min(energy, remaining * max_power_w / 1000.0 * POWER_DERATE)
    else:
        energy_plan = 0.0
    partial = bool(chosen) and energy_plan < energy - 0.05
    power: int | None = None
    if chosen:
        raw = energy_plan / max(remaining * TIME_DERATE, MIN_REMAINING_HOURS) * 1000.0
        power = int(math.ceil(raw / POWER_STEP_W) * POWER_STEP_W)
        power = int(min(max(power, params.min_power_w), max_power_w))

    # Klaar voor dit venster: niet opnieuw starten en niet vasthouden.
    done_until = None
    if memory.done_until is not None and now < memory.done_until:
        done_until = memory.done_until
    elif (
        active
        and memory.status == STATUS_CHARGING
        and (0 not in chosen or prices[0].start not in previous)
        # Staan er in het vorige plan nog laaduren te wachten (na een gat tussen de
        # uren), dan is de laadbeurt niet klaar.
        and not any(hour > now for hour in previous)
    ):
        if memory.window_end is not None and memory.window_end > now:
            done_until = memory.window_end
        else:
            done_until = now + timedelta(hours=1)

    common = dict(window=window, window_end=window_end, hours_needed=needed, prices=tuple(prices))

    if run:
        window_step = step(
            "Goedkoop venster", f"{clock(prices[run[0]].start)} – {clock(window_end)}", "ok"
        )
    else:
        window_step = step("Geen goedkoop venster", "Niet in de gepubliceerde prijzen", "stop")
    if needed > 0:
        need_step = step("Accu niet vol", f"Nog {_euro(energy, 1)} kWh nodig", "ok")
    else:
        need_step = step("Accu is vol", "Bijladen is niet nodig", "stop")
    solar_step = (
        step(
            "Zon verwacht",
            f"{_euro(solar_kwh, 1)} kWh zonne-overschot verwacht · bijladen tot {solar_target:.0f} %",
            "ok",
        )
        if solar_kwh > 0 and solar_target is not None
        else None
    )

    if done_until is not None:
        return Plan(
            status=STATUS_DONE,
            done_until=done_until,
            text="Bijladen is klaar · de Marstek regelt weer zelf (anti-feed)",
            steps=(
                step("Laadbeurt gedaan", "In dit goedkope venster", "ok"),
                step("Klaar", f"Geen nieuwe start tot {clock(done_until)}", "eind"),
            ),
            **common,
        )

    if chosen:
        hours = tuple(prices[i].start for i in chosen)
        average = sum(prices[i].price for i in chosen) / len(chosen)
        charge_end = prices[chosen[-1]].end
        use = _use_prices(prices, params)
        share = energy_plan / len(chosen)
        cost = energy_plan * average
        value = sum(
            share * efficiency * ((use[i] if use[i] is not None else prices[i].price / efficiency) - params.depreciation)
            for i in chosen
        )
        day = "morgen " if local(hours[0]).date() != local(now).date() else ""
        times = ", ".join(local(h).strftime("%H:%M") for h in hours)
        amount = (
            f"{_euro(energy_plan, 1)} van {_euro(energy, 1)} kWh"
            if partial
            else f"{_euro(energy_plan, 1)} kWh"
        )
        text = (
            f"Laden {day}om {times} op ca. {power} W "
            f"({amount}, gem. € {_euro(average)}) · "
            f"klaar om {local(charge_end).strftime('%H:%M')}"
        )
        if partial:
            text += " · het goedkope venster is te kort om vol te komen"
        if solar_kwh > 0:
            text += " · de zon vult de rest bij"
        return Plan(
            status=STATUS_CHARGING if 0 in chosen else STATUS_PLANNED,
            charge_hours=hours,
            power_w=power,
            energy_kwh=round(energy_plan, 2),
            average_price=round(average, 4),
            charge_end=charge_end,
            text=text,
            cost_eur=round(cost, 2),
            value_eur=round(value, 2),
            # Afgerond zo dat de getoonde bedragen op elkaar aansluiten.
            gain_eur=round(round(value, 2) - round(cost, 2), 2),
            solar_kwh=round(solar_kwh, 2),
            steps=(
                window_step,
                need_step,
                *((solar_step,) if solar_step else ()),
                step(
                    f"Laden, {len(chosen)} uur",
                    f"Ca. {power} W, gemiddeld € {_euro(average)}"
                    + (f" · {_euro(energy_plan, 1)} van {_euro(energy, 1)} kWh" if partial else ""),
                    "actie",
                ),
            ),
            **common,
        )

    if run and solar_full and solar_step:
        return Plan(
            status=STATUS_FULL,
            text="De zon vult de accu bij · bijladen is niet nodig",
            solar_kwh=round(solar_kwh, 2),
            steps=(window_step, solar_step, step("Geen bijladen", "Stopt bij deze stap", "eind")),
            **common,
        )

    if run:
        return Plan(
            status=STATUS_FULL,
            text="Accu is vol · bijladen is niet nodig",
            steps=(window_step, need_step, step("Geen bijladen", "Stopt bij deze stap", "eind")),
            **common,
        )

    # Geen enkel uur loont: zeg waarom, met de getallen uit dezelfde berekening als het plan.
    uses = _use_prices(prices, params)
    judged = [
        (slot.price - _threshold(use, efficiency, params), index, use)
        for index, (slot, use) in enumerate(zip(prices, uses))
        if use is not None
    ]
    if not judged:
        reason = (
            f"er zijn nog maar {len(prices)} uur aan prijzen bekend en er zijn er minimaal "
            f"{params.min_lookahead_hours} vooruit nodig om te kunnen vergelijken (morgen is nog niet gepubliceerd)"
        )
        short = f"Nog maar {len(prices)} uur aan prijzen bekend"
    else:
        gap, index, use = min(judged)
        slot = prices[index]
        limit = _threshold(use, efficiency, params)
        day = "morgen " if local(slot.start).date() != local(now).date() else ""
        reason = (
            f"het beste uur ({day}{clock(slot.start)}, € {_euro(slot.price, 3)}) is € {_euro(gap, 3)} te duur: "
            f"bijladen loont pas tot € {_euro(limit, 3)} "
            f"(de duurste uren erna kosten gemiddeld € {_euro(use, 3)}; "
            f"rendement {_euro(efficiency * 100, 0)} % en marge € {_euro(params.margin, 2)})"
        )
        short = f"Beste uur € {_euro(gap, 3)} te duur"
    return Plan(
        status=STATUS_NONE,
        text=f"Geen bijladen: {reason}",
        steps=(window_step, step("Geen bijladen", short, "eind")),
        **common,
    )


# --------------------------------------------------------------------- verkoop

SELL_SELLING = "verkopen"
SELL_PLANNED = "gepland"
SELL_NONE = "geen"
SELL_UNKNOWN = "onbekend"
SELL_STATUSES = [SELL_SELLING, SELL_PLANNED, SELL_NONE, SELL_UNKNOWN]

# Extra SoC boven de ontlaadgrens van de Marstek die altijd blijft staan.
MIN_SOC_BUFFER = 3.0
# Aantal goedkoopste uren van het laadvenster waarmee de terugkoopprijs wordt bepaald.
REFILL_HOURS = 3


@dataclass(frozen=True)
class SellParams:
    """Instellingen voor verkopen."""

    margin: float = 0.10
    house_power_w: float = 400.0
    reserve_min_soc: float = 20.0
    price_factor: float = 1.0
    price_offset: float = 0.0
    # Vanaf `terms_from` (einde salderingsregeling) gelden deze voorwaarden; None = ongewijzigd.
    terms_from: date | None = None
    price_factor_after: float = 1.0
    price_offset_after: float = 0.0
    min_power_w: int = 400
    min_surplus_kwh: float = 0.3
    depreciation: float = 0.0  # afschrijving in euro per verkochte kWh
    # Budgetmodel: reken met het verwachte huisverbruik en de zon tot het volgende laadmoment.
    budget: bool = False
    house_profile: tuple[float, ...] = ()  # 48 waarden in watt (werkdag/weekend per uur), 0 = onbekend
    solar: tuple[tuple[datetime, float], ...] = ()  # (begin van het uur, verwachte Wh)
    solar_factor: float = 1.0
    # Een verkoop die minder dan dit oplevert (euro) wordt niet gestart; een lopende verkoop gaat door.
    min_gain: float = 0.0

    def export_price(self, price: float, local_moment: datetime) -> float:
        """Wat een kWh opbrengt op dit (lokale) moment: voor of na het einde van de saldering."""
        if self.terms_from is not None and local_moment.date() >= self.terms_from:
            return price * self.price_factor_after - self.price_offset_after
        return price * self.price_factor - self.price_offset


@dataclass(frozen=True)
class SellPlan:
    """Het verkoopplan op dit moment."""

    status: str = SELL_UNKNOWN
    sell_hours: tuple[datetime, ...] = ()
    power_w: int | None = None
    energy_kwh: float = 0.0
    reserve_soc: float | None = None
    average_price: float | None = None
    threshold: float | None = None
    refill_price: float | None = None
    text: str = "Geen prijzen of SoC beschikbaar"
    steps: tuple[dict, ...] = ()
    # Schatting in euro: opbrengst van de verkoop, wat terugladen kost en het verschil.
    revenue_eur: float | None = None
    refill_cost_eur: float | None = None
    gain_eur: float | None = None
    # Alleen voor de grafiek: de verkoopdrempel zolang het laadvenster loopt en er nog niet
    # verkocht wordt. Verandert niets aan de beslissing.
    preview_threshold: float | None = None
    # Budgetmodel: het uur van de dag en de prijs van het laatst bekende laadvenster, om later
    # met te rekenen als er (nog) geen venster bekend is.
    refill_memory: tuple[int, float] | None = None
    # True als de terugkoopprijs uit dat geheugen komt en niet uit een bekend laadvenster.
    refill_remembered: bool = False
    # Budgetmodel: kWh die het huis tot het terugladen netto uit de accu nodig heeft, en het
    # aandeel van de terugvulling dat de zon levert (0-1).
    own_use_kwh: float | None = None
    solar_share: float | None = None
    # Budgetmodel: uren waarin de accu beter niet ontlaadt (de energie is later meer waard).
    hold_hours: tuple[datetime, ...] = ()
    # Wat de energie in de accu tot het volgende laadmoment oplevert (euro) en hoeveel energie dat is (kWh).
    stock_value_eur: float | None = None
    stock_energy_kwh: float | None = None


def _leg_hours(
    params: SellParams,
    start: datetime,
    end: datetime,
    prices: list[PriceSlot],
    tz: tzinfo | None,
    max_power_kw: float,
    export,
) -> list[dict]:
    """De uren tussen start en end met wat het huis nodig heeft en de zon overlaat (kWh, wisselstroom).

    Per uur: `start`, `price`, `export`, `deficit` (het verbruik dat de zon niet dekt), `surplus`
    (wat de zon overlaat) en `cap` (hoeveel de accu in dat uur maximaal kan leveren). De zon telt
    met de betrouwbaarheid mee. Uren zonder bekende prijs worden overgeslagen.
    """
    sun = {slot_start: wh for slot_start, wh in params.solar}
    price_of = {slot.start: slot.price for slot in prices}
    hours: list[dict] = []
    moment = start
    while moment < end:
        local = moment.astimezone(tz) if tz else moment
        hour_start = local.replace(minute=0, second=0, microsecond=0)
        step_end = min(end, hour_start + timedelta(hours=1))
        fraction = (step_end - moment).total_seconds() / 3600.0
        price = price_of.get(hour_start)
        if price is not None:
            watts = 0.0
            if len(params.house_profile) == 48:
                watts = params.house_profile[(24 if local.weekday() >= 5 else 0) + local.hour]
            house = (watts if watts > 0 else params.house_power_w) / 1000.0
            solar = sun.get(hour_start, 0.0) * params.solar_factor / 1000.0
            hours.append(
                {
                    "start": hour_start,
                    "price": price,
                    "export": export(price, hour_start),
                    "deficit": max(0.0, house - solar) * fraction,
                    "surplus": max(0.0, solar - house) * fraction,
                    "cap": max_power_kw * POWER_DERATE * fraction,
                }
            )
        moment = step_end
    return hours


def _allocate(
    hours: list[dict], usable: float, sale_limit: float, leftover_value: float, margin: float
) -> dict:
    """Verdeel de energie in de accu over de uren tot het volgende laadmoment.

    Elke kWh die de accu levert is hetzelfde waard als wat hij in een uur oplevert: het eigen
    verbruik bespaart de inkoopprijs, verkopen levert de exportprijs op. Het eigen verbruik krijgt
    eerst de energie, de duurste uren eerst. Daarna wordt per uur (duurste exportprijs eerst)
    verkocht zolang de exportprijs minstens `margin` hoger ligt dan wat er voor het eigen verbruik
    van het goedkoopste nog gedekte uur verloren gaat. Blijft er energie over, dan is die
    `leftover_value` waard (wat het kost haar later terug te laden).

    Geeft de verkoop per uur, de uren waarin de accu beter kan wachten, en de drempel.
    """
    served = {h["start"]: 0.0 for h in hours}
    left = max(usable, 0.0)
    for hour in sorted(hours, key=lambda h: -h["price"]):
        take = min(hour["deficit"], left)
        served[hour["start"]] = take
        left -= take
    by_start = {h["start"]: h for h in hours}

    def base() -> float:
        # Wat de volgende verkochte kWh kost: de restenergie, of het goedkoopste gedekte eigen uur.
        if left > 1e-6:
            return leftover_value
        used = [by_start[start]["price"] for start, kwh in served.items() if kwh > 1e-6]
        return min(used) if used else leftover_value

    threshold = base() + margin
    sale: dict[datetime, float] = {}
    sold = 0.0
    gain = 0.0
    chunk = 0.05
    for hour in sorted(hours, key=lambda h: (-h["export"], h["start"])):
        start = hour["start"]
        while sold + chunk <= sale_limit + 1e-9 and sale.get(start, 0.0) + served[start] + chunk <= hour["cap"] + 1e-9:
            value = base()
            if hour["export"] - value < margin:
                break
            gain += (hour["export"] - value) * chunk
            if left > 1e-6:
                left -= chunk
            else:
                cheapest = min(
                    (st for st, kwh in served.items() if kwh > 1e-6),
                    key=lambda st: by_start[st]["price"],
                    default=None,
                )
                if cheapest is None:
                    break
                served[cheapest] -= chunk
            sale[start] = sale.get(start, 0.0) + chunk
            sold += chunk
        else:
            continue
        break
    wait = ()
    if sale:
        last = max(sale)
        wait = tuple(
            sorted(
                h["start"]
                for h in hours
                if h["start"] < last and h["deficit"] > 0 and served[h["start"]] < 0.5 * h["deficit"]
            )
        )
    # Wat de energie in de accu in totaal oplevert: eigen verbruik tegen de inkoopprijs van dat uur,
    # verkoop tegen de exportprijs en wat overblijft tegen wat het kost haar terug te laden.
    value = sum(by_start[start]["price"] * kwh for start, kwh in served.items() if kwh > 1e-6)
    value += sum(by_start[start]["export"] * kwh for start, kwh in sale.items())
    value += max(left, 0.0) * leftover_value
    energy = sum(kwh for kwh in served.values() if kwh > 1e-6) + sold + max(left, 0.0)
    return {"sale": sale, "wait": wait, "threshold": threshold, "gain": gain, "value": value, "energy": energy}


def compute_sell_plan(
    *,
    charge_plan: Plan,
    now: datetime,
    soc: float | None,
    capacity_kwh: float,
    max_power_w: float,
    efficiency: float,
    min_soc: float,
    selling: bool,
    previous_hours: tuple[datetime, ...] = (),
    params: SellParams | None = None,
    tz: tzinfo | None = None,
    previous_refill: tuple[int, float] | None = None,
) -> SellPlan:
    """Bepaal of en wanneer er overschot aan het net wordt verkocht.

    Verkopen gebeurt alleen als alles hieronder geldt:
    1. er ligt een goedkoop laadvenster met gepubliceerde prijzen in het verschiet;
    2. de verkoopprijs is hoger dan terugladen kost (laadprijs / rendement) plus de marge;
    3. er is overschot boven de reserve: de ondergrens plus het verwachte eigen
       verbruik tot het terugladen;
    4. het uur hoort bij de duurste uren tot dat laadvenster.

    selling        : de integratie is nu zelf aan het verkopen.
    previous_hours : de verkoopuren van het vorige plan (om een lopende verkoop af te maken).
    """
    params = params or SellParams()
    prices = list(charge_plan.prices)
    none_step = step("Geen verkoop", "Stopt bij deze stap", "eind")

    def later(detail: str) -> dict:
        return step("Geen verkoop gepland", detail, "eind")
    if soc is None or not prices:
        return SellPlan(
            steps=(step("Prijzen en SoC bekend", "Geen prijzen of SoC beschikbaar", "stop"), none_step)
        )

    def local(moment: datetime) -> datetime:
        return moment.astimezone(tz) if tz else moment

    def export(price: float, moment: datetime) -> float:
        return params.export_price(price, local(moment))

    window = set(charge_plan.window)
    window_slots = [slot for slot in prices if slot.start in window]
    running = bool(window_slots) and min(slot.start for slot in window_slots) <= now
    discharge_efficiency = one_way_efficiency(efficiency)

    def no_window() -> SellPlan:
        return SellPlan(
            status=SELL_NONE,
            text="Geen verkoop: er is nog geen goedkoop laadvenster bekend",
            steps=(
                step("Wacht op laadvenster", "Nog geen goedkoop laadvenster bekend", "wacht"),
                later("Zodra de prijzen van morgen bekend zijn"),
            ),
        )

    def cheapest_of(slots: list[PriceSlot]) -> tuple[float, datetime] | None:
        ranked = sorted(slots, key=lambda s: (s.price, s.start))
        if not ranked:
            return None
        picked = ranked[: min(REFILL_HOURS, len(ranked))]
        return sum(s.price for s in picked) / len(picked), ranked[0].start

    leg_start, soc_ref = now, soc
    remembered = False
    if params.budget and (running or not window_slots):
        # Het budgetmodel kijkt ook na het laadvenster, of als er geen venster bekend is, naar het
        # volgende laadmoment: de aanname is dat het op hetzelfde uur van de dag valt als het laatste.
        known = cheapest_of([s for s in window_slots if s.end > now])
        # Zolang het venster loopt blijven alleen de latere, duurdere uren over. Dan blijft de
        # onthouden terugkoopprijs van voor het venster gelden, tenzij de rest goedkoper is.
        if known is not None and (previous_refill is None or known[0] < previous_refill[1]):
            refill_price, ref_hour = known[0], local(known[1]).hour
        elif previous_refill is not None:
            ref_hour, refill_price = previous_refill
            remembered = True
        else:
            return no_window()
        if running and charge_plan.window_end is not None:
            leg_start = max(now, charge_plan.window_end)
            if not charge_plan.charge_hours:
                # Er wordt niet (meer) geladen, bijvoorbeeld omdat de accu vol is of het laden klaar is:
                # de accu levert nu al, ook al loopt het goedkope venster nog door.
                leg_start = now
            if charge_plan.charge_hours:
                # Het laden is klaar na het laatste laaduur, ook als het goedkope venster langer duurt:
                # vanaf dat moment levert de accu weer en telt het budgetmodel mee.
                done = charge_plan.charge_end or max(charge_plan.charge_hours) + timedelta(hours=1)
                leg_start = max(now, min(leg_start, done))
                added = charge_plan.energy_kwh * discharge_efficiency / capacity_kwh * 100.0
                soc_ref = min(100.0, soc + added)
        refill_at = local(leg_start).replace(hour=ref_hour, minute=0, second=0, microsecond=0)
        if refill_at <= local(leg_start):
            refill_at += timedelta(days=1)
    else:
        if not window_slots:
            return no_window()
        if running:
            upcoming = sorted((s for s in window_slots if s.end > now), key=lambda s: (s.price, s.start))[:REFILL_HOURS]
            preview = (
                sum(s.price for s in upcoming) / len(upcoming) / efficiency + params.margin + params.depreciation
                if upcoming
                else None
            )
            return SellPlan(
                status=SELL_NONE,
                preview_threshold=None if preview is None else round(preview, 4),
                text="Geen verkoop: het goedkope laadvenster loopt",
                steps=(
                    step("Laadvenster loopt nu", "Stroom is nu goedkoop", "wacht"),
                    later("Na het laadvenster, als er overschot is"),
                ),
            )
        refill_price, refill_at = cheapest_of(window_slots)
        ref_hour = local(refill_at).hour

    # Wat de terugvulling kost: het net in het laadvenster, en zon tegen de exportprijs van die uren.
    refill_value = refill_price
    floor_soc = max(min_soc + MIN_SOC_BUFFER, params.reserve_min_soc)
    plan_hours: list[dict] = []
    solar_share: float | None = None
    own_use_kwh: float | None = None
    allocation: dict | None = None
    if params.budget:
        plan_hours = _leg_hours(params, leg_start, refill_at, prices, tz, max_power_w / 1000.0, export)
        sun_surplus = sum(h["surplus"] for h in plan_hours)
        sun_price = (
            sum(h["surplus"] * h["export"] for h in plan_hours) / sun_surplus if sun_surplus > 0 else None
        )
        usable_stored = max((soc_ref - min_soc) / 100.0 * capacity_kwh, 0.1)
        solar_share = 0.0
        if sun_price is not None:
            solar_share = min(1.0, sun_surplus * discharge_efficiency / usable_stored)
            refill_value = (1.0 - solar_share) * refill_price + solar_share * sun_price
        own_use_kwh = sum(h["deficit"] for h in plan_hours) / discharge_efficiency
        usable = max(0.0, soc_ref - min_soc - MIN_SOC_BUFFER) / 100.0 * capacity_kwh * discharge_efficiency
        sale_limit = max(0.0, soc_ref - floor_soc) / 100.0 * capacity_kwh * discharge_efficiency
        allocation = _allocate(
            plan_hours,
            usable,
            sale_limit if soc_ref - floor_soc > 0 else 0.0,
            refill_value / efficiency + params.depreciation,
            params.margin,
        )
        threshold = allocation["threshold"]
        surplus = sum(allocation["sale"].values())
        reserve_soc = min(100.0, max(floor_soc, soc_ref - surplus / discharge_efficiency / capacity_kwh * 100.0))
        # Zonder verkoop: is er ruimte boven de reserve, dan ligt het aan de prijzen, anders aan het budget.
        no_room = sale_limit <= params.min_surplus_kwh
    else:
        hours_until = max((refill_at - now).total_seconds() / 3600.0, 0.0)
        own_use_kwh_plain = params.house_power_w / 1000.0 * hours_until / discharge_efficiency
        threshold = refill_value / efficiency + params.margin + params.depreciation
        reserve_soc = min(
            100.0,
            max(
                min_soc + MIN_SOC_BUFFER,
                params.reserve_min_soc,
                min_soc + own_use_kwh_plain / capacity_kwh * 100.0,
            ),
        )
        surplus = (soc_ref - reserve_soc) / 100.0 * capacity_kwh * discharge_efficiency
        no_room = False
    common = dict(
        reserve_soc=round(reserve_soc, 1),
        threshold=round(threshold, 4),
        refill_price=round(refill_price, 4),
        refill_memory=(ref_hour, round(refill_price, 4)),
        refill_remembered=remembered,
        own_use_kwh=None if own_use_kwh is None else round(own_use_kwh, 2),
        solar_share=None if solar_share is None else round(solar_share, 2),
    )

    if allocation is not None and not no_room:
        # Budgetmodel: alleen de uren waarin de toewijzing verkoopt.
        candidates = [slot for slot in prices if slot.start in allocation["sale"]]
    else:
        candidates = [
            slot
            for slot in prices
            if leg_start < slot.end and slot.start < refill_at and slot.start not in window and export(slot.price, slot.start) >= threshold
        ]
    refill_step = step(
        "Laadbeurt komt eraan",
        f"Terugladen vanaf {local(refill_at).strftime('%H:%M')} voor ca. € {_euro(refill_price)}",
        "ok",
    )
    best = max((export(s.price, s.start) for s in prices if leg_start < s.end and s.start < refill_at), default=None)
    if not candidates:
        detail = f" (hoogste € {_euro(best)}, nodig € {_euro(threshold)})" if best is not None else ""
        short = f"€ {_euro(best)}, nodig € {_euro(threshold)}" if best is not None else "Geen uren"
        return SellPlan(
            status=SELL_NONE,
            text=f"Geen verkoop: de opbrengst is te laag{detail}",
            steps=(
                refill_step,
                step("Opbrengst te laag", short, "stop"),
                later(f"Verkoopt vanaf € {_euro(threshold)}, vóór {local(refill_at).strftime('%H:%M')}"),
            ),
            **common,
        )
    price_step = step(
        "Opbrengst hoog genoeg", f"€ {_euro(best)}, nodig € {_euro(threshold)}", "ok"
    )

    if surplus <= (0.0 if selling else params.min_surplus_kwh):
        return SellPlan(
            status=SELL_NONE,
            text=f"Geen verkoop: geen overschot boven de reserve van {round(reserve_soc)} %",
            steps=(
                refill_step,
                price_step,
                step("Geen overschot", f"Reserve is {round(reserve_soc)} %", "stop"),
                later(f"Verkoopt zodra de SoC boven {round(reserve_soc)} % komt"),
            ),
            **common,
        )

    needed = max(1, math.ceil(surplus / (max_power_w / 1000.0 * POWER_DERATE)))
    previous = set(previous_hours)
    kept = [slot for slot in candidates if slot.start in previous]
    if selling and kept and kept[0].start <= now:
        chosen = kept
    elif allocation is not None:
        chosen = sorted(candidates, key=lambda s: s.start)
    else:
        ranked = sorted(candidates, key=lambda s: (-export(s.price, s.start), s.start))[:needed]
        chosen = sorted(ranked, key=lambda s: s.start)

    remaining = sum((s.end - max(now, s.start)).total_seconds() / 3600.0 for s in chosen)
    # Niet meer verkopen dan de gekozen uren aankunnen.
    sold = min(surplus, remaining * max_power_w / 1000.0 * POWER_DERATE)
    raw = sold / max(remaining * TIME_DERATE, MIN_REMAINING_HOURS) * 1000.0
    power = int(math.ceil(raw / POWER_STEP_W) * POWER_STEP_W)
    power = int(min(max(power, params.min_power_w), max_power_w))

    average = sum(export(s.price, s.start) for s in chosen) / len(chosen)
    gain = (
        allocation["gain"] * (sold / surplus if surplus > 0 else 0.0)
        if allocation is not None
        else sold * (average - refill_value / efficiency - params.depreciation)
    )
    if allocation is not None and not selling and gain < params.min_gain:
        return SellPlan(
            status=SELL_NONE,
            text=f"Geen verkoop: de verkoop levert te weinig op (€ {_euro(max(gain, 0.0))}, minimaal € {_euro(params.min_gain)})",
            steps=(
                refill_step,
                price_step,
                step("Opbrengst te klein", f"€ {_euro(max(gain, 0.0))}, minimaal € {_euro(params.min_gain)}", "stop"),
                later(f"Verkoopt als het meer dan € {_euro(params.min_gain)} oplevert"),
            ),
            **common,
        )
    day = "morgen " if local(chosen[0].start).date() != local(now).date() else ""
    times = ", ".join(local(s.start).strftime("%H:%M") for s in chosen)
    text = (
        f"Verkopen {day}om {times} op ca. {power} W "
        f"({_euro(sold, 1)} kWh boven reserve {round(reserve_soc)} %, gem. € {_euro(average)}) · "
        f"terugladen vanaf {local(refill_at).strftime('%H:%M')} voor ca. € {_euro(refill_price)}"
    )
    return SellPlan(
        status=SELL_SELLING if chosen[0].start <= now else SELL_PLANNED,
        sell_hours=tuple(s.start for s in chosen),
        power_w=power,
        energy_kwh=round(sold, 2),
        average_price=round(average, 4),
        text=text,
        revenue_eur=round(sold * average, 2),
        refill_cost_eur=round(sold * average - gain, 2),
        gain_eur=round(gain, 2),
        hold_hours=allocation["wait"] if allocation is not None else (),
        stock_value_eur=round(allocation["value"], 4) if allocation is not None else None,
        stock_energy_kwh=round(allocation["energy"], 4) if allocation is not None else None,
        steps=(
            refill_step,
            price_step,
            step(
                "Overschot boven reserve",
                f"{_euro(sold, 1)} kWh boven {round(reserve_soc)} %",
                "ok",
            ),
            step(
                f"Verkopen, {len(chosen)} uur",
                f"Ca. {power} W, gemiddeld € {_euro(average)}",
                "actie",
            ),
        ),
        **common,
    )


# ------------------------------------------------------------- negatieve prijs


def negative_price_slot(prices: list[PriceSlot] | tuple[PriceSlot, ...], now: datetime, limit: float = 0.0) -> PriceSlot | None:
    """Het lopende prijsvak als de prijs daarvan onder de grens ligt, anders None."""
    for slot in prices:
        if slot.start <= now < slot.end:
            return slot if slot.price < limit else None
    return None



# Bij een kleine prijsafstand houdt een eerder gekozen uur de voorkeur, zodat de
# keuze niet elke minuut wisselt (euro per kWh).
NEGATIVE_STICKY = 0.002
NEGATIVE_CHARGING = "laden"
NEGATIVE_WAITING = "wachten"
NEGATIVE_FULL = "vol"


@dataclass(frozen=True)
class NegativePlan:
    """Wat er in een venster met negatieve prijzen geladen wordt."""

    status: str
    window: tuple[PriceSlot, ...] = ()  # het hele negatieve venster
    hours: tuple[datetime, ...] = ()  # de uren waarin geladen wordt
    power_w: int | None = None
    energy_kwh: float = 0.0
    gain: float = 0.0  # verdiend doordat er voor het laden betaald wordt
    text: str = ""
    allocation: dict | None = None  # kWh per gekozen uur (start -> kWh)


def plan_negative(
    prices: list[PriceSlot] | tuple[PriceSlot, ...],
    now: datetime,
    soc: float | None,
    capacity_kwh: float,
    max_power_w: float,
    min_power_w: float = 0.0,
    limit: float = 0.0,
    previous: tuple[datetime, ...] = (),
    max_gain: bool = False,
) -> NegativePlan | None:
    """Verdeel het laden over het negatieve venster waar we nu in zitten.

    Het venster is de aaneengesloten reeks uren met een prijs onder de grens.
    De energie die de accu nog kan opnemen wordt over de uren verdeeld naar hun
    waarde: hoe negatiever de prijs, hoe meer er in dat uur geladen wordt, begrensd
    door wat een uur aankan. Een uur dat te weinig oplevert voor het minimale
    vermogen valt af. None als het huidige uur niet negatief is.
    """
    ordered = sorted(prices, key=lambda slot: slot.start)
    index = next((i for i, slot in enumerate(ordered) if slot.start <= now < slot.end), None)
    if index is None or not ordered[index].price < limit:
        return None
    first = last = index
    while first > 0 and ordered[first - 1].price < limit and ordered[first - 1].end == ordered[first].start:
        first -= 1
    while (
        last + 1 < len(ordered)
        and ordered[last + 1].price < limit
        and ordered[last + 1].start == ordered[last].end
    ):
        last += 1
    window = tuple(ordered[first : last + 1])
    ahead = ordered[index : last + 1]

    if soc is None:
        return None
    need = max(0.0, 100.0 - soc) / 100.0 * capacity_kwh
    if soc >= FULL_SOC or need < 0.05:
        return NegativePlan(status=NEGATIVE_FULL, window=window)

    def duration(slot: PriceSlot) -> float:
        return max((slot.end - max(slot.start, now)).total_seconds() / 3600.0, 0.0)

    def room(slot: PriceSlot) -> float:
        return max_power_w * POWER_DERATE / 1000.0 * duration(slot)

    def value(slot: PriceSlot) -> float:
        # Wat een uur waard is: hoe negatiever, hoe meer er betaald wordt om te laden.
        return max(limit - slot.price, 1e-6)

    def spread(candidates: list[PriceSlot]) -> dict[datetime, float]:
        """Verdeel de energie naar de waarde van de uren, begrensd door wat een uur aankan."""
        alloc: dict[datetime, float] = {}
        open_slots = list(candidates)
        left = need
        while open_slots and left > 1e-9:
            total = sum(value(slot) for slot in open_slots)
            capped = [slot for slot in open_slots if left * value(slot) / total > room(slot)]
            if not capped:
                for slot in open_slots:
                    alloc[slot.start] = left * value(slot) / total
                left = 0.0
                break
            for slot in capped:
                alloc[slot.start] = room(slot)
                left -= room(slot)
                open_slots.remove(slot)
        return alloc

    candidates = [slot for slot in ahead if duration(slot) > 0]
    if max_gain:
        # Hoogste opbrengst: de beste uren eerst helemaal vol, de rest naar het volgende.
        alloc = {}
        left = need
        for slot in sorted(candidates, key=lambda slot: slot.price - (NEGATIVE_STICKY if slot.start in previous else 0.0)):
            if left <= 1e-9:
                break
            alloc[slot.start] = min(room(slot), left)
            left -= alloc[slot.start]
        candidates = [slot for slot in candidates if slot.start in alloc]
        weak = []
    else:
        alloc = spread(candidates)
    # Uren die te weinig opleveren om op het minimale vermogen te laden, vallen af; hun
    # deel gaat naar de andere uren. Een eerder gekozen uur krijgt iets meer speling.
    while not max_gain:
        weak = [
            slot for slot in candidates
            if alloc.get(slot.start, 0.0) / duration(slot) * 1000.0
            < min_power_w * (0.8 if slot.start in previous else 1.0)
        ]
        if not weak or len(weak) == len(candidates):
            break
        candidates = [slot for slot in candidates if slot not in weak]
        alloc = spread(candidates)
    if not max_gain and len(weak) == len(candidates):  # alles te klein: alleen het beste uur houden
        best = max(candidates, key=value)
        candidates = [best]
        alloc = spread(candidates)

    chosen = sorted((slot for slot in candidates if alloc.get(slot.start, 0.0) > 1e-9), key=lambda slot: slot.start)
    hours = tuple(slot.start for slot in chosen)
    energy = sum(alloc[slot.start] for slot in chosen)
    gain = sum(-slot.price * alloc[slot.start] for slot in chosen)

    current = ordered[index]
    if current.start not in hours:
        return NegativePlan(
            status=NEGATIVE_WAITING, window=window, hours=hours, energy_kwh=energy, gain=gain,
            text=f"Negatieve prijs (€ {current.price:.2f}): dit uur wordt overgeslagen, andere uren leveren meer op".replace(".", ","),
        )
    if alloc[current.start] >= room(current) - 1e-6:
        power = int(max_power_w)  # het uur is vol: op vol vermogen
    else:
        power = int(math.ceil(alloc[current.start] / duration(current) * 1000.0 / POWER_STEP_W) * POWER_STEP_W)
        power = int(min(max(power, min_power_w), max_power_w))
    text = (
        f"Negatieve prijs (€ {current.price:.2f}): laden op {power} W · "
        f"{energy:.1f} kWh in {len(chosen)} van {len(ahead)} negatieve uren · "
        f"verwacht € {gain:.2f}"
    ).replace(".", ",")
    allocation = {slot.start: round(alloc[slot.start], 3) for slot in chosen}
    return NegativePlan(
        status=NEGATIVE_CHARGING, window=window, hours=hours, power_w=power,
        energy_kwh=energy, gain=gain, text=text, allocation=allocation,
    )
