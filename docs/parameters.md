# Parameters and where they come from

Every number the planner uses is either **measured** (read from your system), **learned**
(derived from history), a **setting** (yours to change) or a **fixed assumption** (built in).
This page lists which is which, so you can judge how far to trust a plan.

## Measured

| Value | Source | Notes |
|---|---|---|
| State of charge | SoC sensor | Missing SoC means no commands are sent (see *Data guard*). |
| Capacity | Capacity sensor, else the *Battery capacity* setting | |
| Round-trip efficiency | Marstek counters: total discharged ÷ total charged | Clamped to 70–95 %. Falls back to *Efficiency when the counters are missing* (0.77). One-way efficiency is its square root. |
| Maximum charge / discharge power | Marstek number entities | Default 2500 W when the entity is missing. |
| Prices | Price sensor attribute (`forecast` by default) | Quarter-hour prices are averaged to one hourly price. Prices already published do not change. |

## Learned

| Value | How | Notes |
|---|---|---|
| Solar reliability | Median of the last 7 days of *actual production ÷ forecast* | Used from 3 days on. Before that the *Solar forecast reliability* setting (70 %) applies. |
| Solar shape per hour | Per hour of the day: sum of the actual production ÷ sum of (forecast × that day's ratio), over the last 14 days, shrunk towards 1 with 0.1 kWh, limited to 0.02–2 | From 3 days on. Shifts the forecast away from hours that give little (shade) towards hours that give more; the total per day stays equal. Shown under diagnostics as `vorm_per_uur`. |
| Grid capacity (optional) | Room for charging on the battery's phase = fuse (A) × 230 V − (phase power − battery power) | Needs *Fuse per phase*, the phase power sensor and the battery power sensor. The charge power is lowered to the room (in steps of 50 W); below 300 W the charging pauses and resumes at 500 W. A missing or stale (> 5 min) reading means no limit. Applies to planned and negative-price charging, not to selling. |
| Hourly house profile | Average house power per hour of the day, weekday and weekend separately (48 slots) | Needs the optional house power sensor. Without it the fixed *own consumption* setting is used. |
| Stock cost (€/kWh) | Ledger of energy charged and discharged | Charged energy enters the stock at the price paid divided by the efficiency (cost per usable kWh); discharged energy leaves at the average cost. Depreciation is not part of the stock: it is deducted from the gain per discharged kWh, and added on top of the stock cost for the break-even of *Hold below cost price*. |
| Refill price | Remembered from the last known charge window | Does not get more expensive while the window runs, so the expected gain does not drift. It is confirmed every time a real window is known, and is dropped after 72 hours without one (then there is no sale plan until prices for a window are known again). |

### Diagnosis only

| Value | How | Notes |
|---|---|---|
| Efficiency over 14 days | Counters sampled every 6 hours, corrected for the change in state of charge: with x the square root of the efficiency, charged × x² − change × x − discharged = 0 | Shown on the *Efficiency* sensor (`gemeten_14_dagen`). Needs at least 5 kWh charged in the window. The planner does not use it; a note appears in the decision history when it differs by 5 points or more from the value in use. |

## Settings

See the *Options* table in the [README](../README.md#options) for every setting and its default.

## Fixed assumptions

| Value | Built-in | Why |
|---|---|---|
| Minimum gain to start selling | € 0.02 per sale plan | Damps marginal switches: a sale plan that earns less is not started. Quarter-hour planning would add roughly € 0.02 per day at most, so it is not used. |
| Decisions kept in history | 50 | The `historie` attribute of the charge plan sensor. |
| Efficiency clamp | 70–95 % | Guards against an odd counter reading in the first days. |
| Minimum sale duration | 15 minutes | A sale that has just started continues for at least this long, unless the SoC reaches the reserve, the sale is switched off or the data is missing. Stops the battery switching back and forth when the plan flips for a moment. |
| One price slot | 1 hour | The planner counts hours. |
| Hold rule 1 | Hold while the hourly price is below the stock cost | |
| Hold rule 2 | Hold in hours before the last planned sale when less than half of the deficit is served | The energy is worth more later. |

## Data guard

When the SoC is missing, no prices are available, or the prices do not cover the current hour,
nothing new is sent to the Marstek. The reason shows in the `gegevens` attribute and in the
decision history. A hold or charge that is already running is left to the normal rules
(missing SoC or prices release the Marstek).

## Decision history

The `historie` attribute of the charge plan sensor lists the last 50 decisions with time and
reason, newest first: charge or sell started, hold started with its reason, hold released,
data problems. It survives a restart and is not stored in the recorder.

## Removing the integration

Removing the integration restores the Marstek: a blocked maximum discharge power returns to its
previous value, and a running force charge or sale is released back to anti-feed.
The learned data (house profile, solar reliability, ledger) is kept, so adding the integration
again starts where it left off.
