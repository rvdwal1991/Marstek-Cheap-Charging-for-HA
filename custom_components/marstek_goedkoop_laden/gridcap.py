"""De rastercap: het laden mag de fase waar de accu op zit niet voorbij de zekering duwen.

Het laden van de accu zit zelf in de meting van de fase. De ruimte voor het laden is dus
de zekering minus wat de rest van het huis op die fase trekt, en dat is de gemeten faseprijs
min wat de accu zelf op dat moment laadt. Zo blijft de uitkomst stabiel, ook als het laadvermogen
verandert. Zijn de metingen er niet (of oud), dan is er geen cap en laadt de accu zoals gepland.
"""
from __future__ import annotations

# Spanning waarmee de zekering in watt wordt omgerekend.
GRID_VOLTAGE = 230.0
# Het laadvermogen wordt naar beneden afgerond op deze stap.
GRID_CAP_STEP_W = 50
# Is er minder ruimte dan dit (of dan het gevraagde vermogen), dan pauzeert het laden.
GRID_CAP_MIN_W = 300
# Een gepauzeerd laden hervat pas als er zoveel ruimte is: zo schakelt het niet heen en weer.
GRID_CAP_RESUME_W = 500


def phase_room(limit_a: float, phase_w: float, battery_w: float, voltage: float = GRID_VOLTAGE) -> float:
    """Het vermogen (W) dat de accu op deze fase nog mag laden.

    limit_a   : de zekering of grens per fase in ampère.
    phase_w   : het gemeten vermogen op de fase (afname positief), met de accu erbij.
    battery_w : wat de accu nu laadt (positief) of ontlaadt (negatief).
    """
    others = phase_w - battery_w
    return limit_a * voltage - others


def limit_power(requested_w: float, room_w: float | None, paused: bool) -> tuple[int, bool]:
    """Het laadvermogen na de cap en of het laden pauzeert.

    Zonder ruimtemeting (None) verandert er niets. Is er te weinig ruimte, dan pauzeert het
    laden; het hervat pas bij GRID_CAP_RESUME_W, zodat het niet heen en weer schakelt.
    """
    requested = int(requested_w)
    if room_w is None:
        return requested, False
    needed = min(GRID_CAP_MIN_W, requested)
    if paused and room_w < min(GRID_CAP_RESUME_W, requested):
        return 0, True
    if room_w < needed:
        return 0, True
    capped = int(room_w // GRID_CAP_STEP_W * GRID_CAP_STEP_W)
    return min(requested, max(capped, needed)), False
