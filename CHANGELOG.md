# Changelog

All notable changes. Entries marked **Breaking** or **Behaviour change** can change what you
see or what the integration does after updating. No entity has been removed or renamed so far, and the
attribute names of the sensors and the `stroomschema` structure have only been extended.

## 2.0.1 (2026-12-28)
- **Notice in Repairs (Netherlands):** net metering ends on 1 January 2027. The notice shows the factor
  and deduction that will be used and asks you to check them. After confirming it does not come back.
  Nothing about the control changed.

## 2.0.0 (2026-12-28)
- **Behaviour change: end of net metering.** From 1 January 2027 (local time) the sell price uses the new
  options *Sell price from 1 Jan 2027: factor* and *deduction* (default 0.826 and €0.108, the bare
  market price at Zonneplan; check your contract) instead of *Sell price: factor and deduction*.
  The switch is per hour, so a plan that runs over New Year's Eve uses the right terms for each hour.
  Before that date nothing changes.

## 1.41.2 (2026-12-18)
- **Fix (display only):** the price chart tooltip no longer runs off the edge of the card on narrow screens.

## 1.41.1 (2026-12-18)
- **Display only:** the price chart tooltip now has a clearer look (thicker border, more padding, stronger shadow).

## 1.41.0 (2026-12-18)
- **Fix (display only): "No charging" now names the real reason.** The status card said "no charge moment in the published prices (price difference too small, or tomorrow is not known yet)", which was a guess between two causes. It now says which one it is, with the numbers from the same calculation as the plan: the best hour, how much too expensive it is, the price up to which charging pays off, and the average of the most expensive hours after it, the efficiency and the margin. When there are too few prices to compare (fewer than the required hours ahead), it says that instead. Translated in all languages. Nothing about the control changed.
- **Change (card): the price chart shows the hour under the mouse in a floating tooltip,** in the same style as other bar charts (date, price, plan and where the price is relative to the cost price and the sell threshold). On a touch screen touching or dragging still picks the hour. Hours without an action are coloured by price level; planned hours keep their own colour with an outline.

## 1.40.1 (2026-12-03)
- **Fix (display only): the status card and the price chart now show the sale that is actually running.** A sale that has started runs at least 15 minutes, even when the plan has already moved on to a later hour. During that time the story line said "Sells 1700 W" (the planned power for the later hour) while the battery sold 900 W, and the chart showed no sale in the current hour. The story line now uses the power the Marstek is really set to, and the current hour is marked as selling with that power. Nothing about the control changed.

## 1.40.0 (2026-12-03)
- **New (optional): grid capacity per phase.** The charging no longer pushes the phase the battery is on
  past its fuse. While charging, the room is *fuse per phase* (A) × 230 V minus what the rest of the
  house draws on that phase (phase power minus what the battery itself charges). The charge power is
  lowered to that room in steps of 50 W; below 300 W the charging pauses and resumes at 500 W, so it
  does not flip back and forth. It applies to planned charging and to charging at negative prices, not
  to selling. Off by default (fuse 0); needs a power sensor for the battery's phase (for example the P1
  phase power) and a battery power sensor. A missing or stale reading (older than 5 minutes) means no
  limit, so nothing changes when a sensor drops out. New options in the group *Grid capacity*, new
  attributes `rastercap` and `rastercap_ruimte_w` on the plan sensor, and a note in the history when
  the limit starts, ends or pauses the charging. Idea from a comparison with Wattson. Your own
  automations that lower the charge power keep working next to it.

## 1.39.0 (2026-12-03)
- **Behaviour change: the solar forecast learns the shape of the day.** Shade from a tree or building
  falls on the same hours every day, and the forecast does not know it. The integration now compares,
  per hour of the day, the real production with the forecast (corrected for the weather of that day) and
  shifts the forecast towards the hours that really give something. The total per day stays equal; the
  existing daily reliability factor is unchanged. It needs 3 complete days, uses the last 14 days and
  shrinks towards 1 where there is little production. On the author's own roof the hours after 15:00
  gave about 5 % of the day, where the forecast expected 20-23 %. The learned factors per hour are in
  the diagnostics (`vorm_per_uur`, `dagen_vorm`). Works with *Learn the reliability from the actual
  production*; with that off the forecast is used as it is. Idea and method from a comparison with
  Wattson, tested on the real data of both installations.

## 1.38.2 (2026-12-03)
- **The remembered buy-back price expires.** The price remembered from the last charge window is
  confirmed each time a real window is known, and is no longer used after 72 hours without one. Before,
  it could stay in use for days when the price source stopped publishing. Without it there is no sale
  plan until a window is known again. Found by comparing with Wattson.
- **Docs fix:** `docs/parameters.md` said depreciation goes into the cost price when charging. It is
  deducted per discharged kWh (and added on top of the stock cost for the hold break-even).
- **Tests** for the data guard, restoring the Marstek when the integration is removed, the decision
  history (reasons, no repeats, kept after a restart) and the expiry of the remembered price.

## 1.38.1 (2026-12-03)
- **Fix: the real reason for a wait hour.** When the battery waits because the energy is worth more
  in a later hour (selling budget model), the status card said "Price rises above the cost price" and
  the price chart showed "€ x above the cost price · Above the sell threshold" for that hour, which
  read as a contradiction. The status card now says "The wait for a pricier hour is over" and the
  price chart says "Waiting for a pricier hour". New field `reden` (`kostprijs` or `wachten`) on the
  hold rows of `stroomschema.prijzen`. Display only.

## 1.38.0 (2026-12-03)
- **Behaviour change: minimum sale duration.** A sale that has just started now runs for at least
  15 minutes, also if the plan flips for a moment (for example when a price updates). The sale stops
  at once when the SoC reaches the reserve, the sale is switched off, the data is missing or something
  else takes over. Idea taken from Wattson.
- **Efficiency measured over a sliding window.** The *Efficiency* sensor has new attributes
  (`gemeten_14_dagen`, `venster_dagen`, `venster_geladen_kwh`, `venster_ontladen_kwh`,
  `venster_verschil_accu_kwh`) with the efficiency over the last 14 days, corrected for what stayed in
  the battery. Diagnosis only: the plan keeps using the efficiency from the total counters. When the
  measured value differs by 5 points or more, a note appears in the decision history.

## 1.37.0 (2026-12-03)
- **Story line on the status card.** One sentence with what the plan does now and why: "Waiting ·
  charging at 02:00 for € 0.290 (now € 0.440) · approx. € 0.45 cheaper than charging now", "Holding
  until 14:00 · reason", "Charging 1900 W · done at 05:00". New attribute `overzicht.verhaal` in
  `stroomschema`; turn it off with `show_story: false`. Idea taken from the Wattson plan card.
- **Price chart: day divider.** A dotted line with the weekday where a new day starts, so tomorrow's
  hours are easy to tell apart. Display only.

## 1.36.0 (2026-12-03)
- **Decision history.** The charge plan sensor has a new attribute `historie` with the last 50
  decisions, newest first, each with time and reason: charge or sale started, hold started (with
  why: price below cost price, or the energy is worth more later), hold released, data problems.
  It survives a restart and is not recorded in the database.
- **Behaviour change: minimal sale gain.** A sale plan that earns less than € 0.02 is no longer
  started, so the battery does not switch for a few cents. A sale that is already running continues.
- **Data guard.** When the SoC is missing, no prices are available or the prices do not cover the
  current hour, nothing new is sent to the Marstek. The reason shows in the new attribute
  `gegevens` and in the history.
- **The Marstek is restored when the integration is removed.** A blocked maximum discharge power
  returns to its previous value and a running force charge or sale is released back to anti-feed.
  Learned data is kept.
- **Docs:** [docs/parameters.md](docs/parameters.md) lists which values are measured, learned, set
  by you or fixed.

## 1.35.3 (2026-12-03)
- **Fix: the battery now waits right away once charging is done.** 1.34.1 started the waiting after
  the last planned charge hour, but once charging is finished those hours are gone and the plan fell
  back to the end of the cheap window. With charging done at 05:52 and the window running until
  08:00, the battery still discharged at 07:00 for the house at a price lower than what the same
  energy fetches later. When charging is done and the window still runs, the waiting now starts at
  once.

## 1.35.2 (2026-12-03)
- **Fix: the gain line of the compact card is no longer cut off.** With *Expected today* added, the
  line was too long for a narrow card and ended in "…". It now wraps onto a second line and an
  amount is never split from its euro sign. Tile labels wrap too instead of being cut off ("Expected
  today"). Display only.

## 1.35.1 (2026-12-03)
- **Expected today also on the main and compact cards.** With *Show gain* on, the main card shows
  the *Expected today* tile next to *Today*, and the compact card shows it in brackets after today's
  gain. Display only; the value is the same as on the gain card.

## 1.35.0 (2026-12-03)
- **New tile *Expected today* on the gain card.** The expected gain of the plan only counted what
  was still to be bought and sold, so it dropped sharply once charging was done. The new tile adds
  what was earned today and what the energy already in the battery will still yield until the next
  charge (value of the hours it is used or sold in, minus its cost price including wear). It is on by
  default; the gain card's tile list can hide it. `resultaat` of the `stroomschema` has two new
  fields, `voorraad_winst` and `verwacht_vandaag`.

## 1.34.3 (2026-12-03)
- **Fix: 1.34.2 shipped with an empty `manifest.json`** and could not load. 1.34.3 is the same code
  with the manifest restored. Skip 1.34.2.

## 1.34.2 (2026-12-03)
- **Fix: the buy-back price no longer gets worse while the cheap window runs.** While the charge
  window was running, only its later and more expensive hours were left to look at, so the
  remembered buy-back price rose from € 0.40 to € 0.81 as the window ran out. The plan then sold
  less (a higher threshold) and showed a much lower expected gain until tomorrow's prices came in. The
  price remembered from before the window now stays, unless the rest of the window is cheaper.

## 1.34.1 (2026-12-02)
- **Behaviour change: the budget model starts waiting right after the last charge hour.** The period
  in which the battery waits for the evening peak started at the end of the cheap window, not at the
  end of the planned charge. With charging from 03:00 to 06:00 and a window until 08:00, the battery
  could still discharge at 07:00 for the house at a price lower than what the same energy fetches
  later. The period now starts when charging is done, so those hours are held as well.

## 1.34.0 (2026-12-02)
- **Card editor shows what a card does without settings.** The editor of all cards now has its own
  form: switches that are on by default (*Timeline*, *Show SoC*, *Note* and the like) show as on,
  and lists show their default as ticked (switches card: *Charge*; stock card: *Stock* and *Cost
  price*; gain card: all tiles); number fields show their default (hours back 2, height 150). Only
  what you change ends up in the card configuration. Display of the editor only; the cards behave as before.

## 1.33.1 (2026-12-02)
- **Fix: *Show prices at the bars*** showed nothing when the chart has many bars on a narrow card. The
  prices now always appear: rotated above the bars, and on every second (or third, ...) bar when
  the bars are narrower than a rotated number.

## 1.33.0 (2026-12-02)
- **Behaviour change: switches and stock card.** Without a selection the switches card now shows only
  *Charge* (before: all five) and the stock card only *Stock* and *Cost price* (before: all five tiles).
  The editor labels say what an empty choice means. Cards that list their `lanes` or `tiles`
  explicitly are not affected.

## 1.32.0 (2026-12-02)
- **Behaviour change: flow and compact card.** Without a selection under *Parts* the card now shows
  only the timeline of today (before: all five parts). The switches card still shows all parts. In
  the editor the switches now show the real state (*Timeline*, *Show SoC* and the like were shown
  as off while the part was visible). The compact card no longer shows the gain line unless
  `opbrengst: true`. Cards that list their `lanes` explicitly are not affected.

## 1.31.1 (2026-12-02)
- **Fix: price chart settings.** *Hours back* did nothing, because the price source only provides the
  current hour and later. The integration now remembers the prices of the last 24 hours (also across a
  restart), so the chart can show up to 12 hours back (hours already past show only their price).
  *Show prices at the bars* did nothing on a narrow chart (many bars); the prices now stand rotated
  above the bars when there is not enough room for horizontal text.

## 1.31.0 (2026-12-02)
- **Price chart shows the power per hour**: in every hour with charging, selling or a negative-price
  charge the bar shows the planned power (W or kW), and the details of a touched hour show it next
  to the kind. The `prijzen` rows of the `stroomschema` have a new field `vermogen_w`. Display only.

## 1.30.0 (2026-12-02)
- **Behaviour change: selling budget model** (setting *Selling: budget model*, on by default; off gives
  the old behaviour). The sell plan now looks at the hours until the next charge moment, also after
  the charge window (it assumes the next charge falls at the same time of day as the last one, which
  is remembered). Own consumption and selling compete per hour on price: own consumption gets the
  energy first (most expensive hours first), then it sells where the sell price is at least the sell
  margin above what that costs in own consumption, or above the refill cost for leftover energy.
  The expected sun counts as consumption it covers directly and as a share of the refill, valued at
  the sell price of those hours (not free). The calculation uses the learned house profile per hour.
- **Behaviour change: waiting before a sale.** In the hours before a planned sale the battery no
  longer discharges (the existing *Hold* mechanism, max discharge power 0), because the energy is
  worth more at the peak. It needs *Hold* and *Selling* on, and ends as soon as the selling hour
  starts or the plan changes. The price chart shows these hours as hold.
- The house power profile is tied to its sensor: choosing another sensor starts the learning over,
  so a profile that included the car charger does not linger. Use a sensor without the car charger.
- New attributes on the sell plan sensor: `wachturen`, `eigen_verbruik_kwh`, `zonaandeel`.

## 1.29.0 (2026-12-02)
- **Price chart, expected holding**: after a planned charge the chart now already shows the hours
  where discharging will be held (purple): from the end of the charge until the price rises above
  the expected cost price. The dashed cost price line then reads "Expected cost price" (average
  charge price divided by the efficiency, plus wear, weighted with any stock already in the battery).
- **Price chart, selling threshold while the charge window runs**: the line is now also shown while
  the cheap window is running, based on the cheapest remaining hours of that window.
- The charge plan sensor's `stroomschema.grenzen` has the extra field `kostprijs_verwacht`. Display
  only; the selling and holding decisions are unchanged.

## 1.28.2 (2026-12-02)
- Fixes a broken `manifest.json` in 1.28.1 (the file was empty). Use 1.28.2 instead of 1.28.1.

## 1.28.1 (2026-12-02)
- Price chart legend: the cost price and selling threshold show a dashed line instead of a block.

## 1.28.0 (2026-12-02)
- **Price chart shows more**: hours where discharging is held (price below the cost price of the
  charged stock) are now coloured purple, next to charging, selling and negative price. Dashed lines
  mark the cost price and the selling threshold, and the details of a touched hour say how far its
  price is below or above them.
- The charge plan sensor's `stroomschema` has a new `grenzen` part (`kostprijs`, `verkoop`) and the
  `prijzen` rows can have the kind `vasthouden`. Display only; no change in behaviour.

## 1.27.0 (2026-12-01)
- **New card: `marstek-goedkoop-laden-berekening-card`** shows the calculation behind the charge
  decision for one hour: the average of the most expensive hours after it (with those hours), the
  value after efficiency, minus wear and margin, gives the threshold; the price of the hour is
  compared with it. Pick an hour with the buttons; by default the best hour in the published prices
  is shown. It answers "why is there no charging at this price?".
- The charge plan sensor's `stroomschema` has a new `berekening` part with these numbers. The
  threshold comes from the same function as the decision itself. No change in behaviour.

## 1.26.1 (2026-11-26)
- **Docs:** a *Key points* list under the mode table in all eight READMEs: dynamic prices, negative
  prices, solar forecast with learning, depreciation, cost price, connections, cards and languages.
- **Fix (Swedish):** the card names in the card picker and the README title were still Dutch
  ("Goedkoop Laden"); they now read "Billig Laddning".
- No change in behaviour.

## 1.26.0 (2026-11-26)
- **New: the solar forecast reliability is learned.** Forecasts are often too rosy, especially in winter
  (on one roof the panels delivered about 40 % of the forecast). The integration now compares each
  day's forecast with what the panels really produced (the production counter of the solar source in
  the Energy dashboard) and uses the median of the last days as the reliability, from 3 completed days
  on. Until then, and when you turn *Learn the reliability from the actual production* off, the
  *Solar forecast reliability* setting applies. It needs Home Assistant to run through midnight, so a
  day with a restart in the early morning does not count. The result is in the diagnostics under
  `zonneverwachting`.
- **Behaviour change** (only with a solar forecast in the Energy dashboard): the night charge can
  differ from before once enough days are learned, usually charging more because the learned
  reliability is lower than the 70 % default.

## 1.25.1 (2026-11-26)
- **Prices card for phones and touch:** tap or drag over the chart to pick an hour, the price, the time
  and what happens in that hour appear above the chart (it shows the current hour by default). The
  whole column is touchable, the chart is drawn at the real card width so the text stays readable, and
  price labels on the bars switch off by themselves when the bars get too narrow.

## 1.25.0 (2026-11-26)
- **Cleanup, no change in behaviour:** the flow chart and the solar forecast moved out of
  `coordinator.py` into `flow.py` and `solar.py`, the long update routine is split into steps, and
  unused code is gone.
- **Options screen in groups** (Battery, Charging, Negative price, Solar, Selling, and the entities in
  a collapsed group). Every setting is still there and keeps its value; only the layout changed.
- **README rewritten** in all languages: shorter, with a quick start and an overview of the modes at
  the top, compatibility and settings grouped, and the technical details at the bottom.

## 1.24.1 (2026-11-26)
- **Fix:** the manifest now lists `energy` under `after_dependencies`, because the solar forecast is read
  from the Energy dashboard. This also fixes the hassfest check on GitHub. Nothing else changes.

## 1.24.0 (2026-11-26)
- **New: house power sensor** (optional). Choose a sensor with the power the whole house uses (W or kW,
  without the battery) and the integration learns your average consumption per hour of the day, for
  weekdays and weekends separately. The solar surplus is then the forecast minus that learned
  consumption per hour, so a midday that the house eats up itself leaves no surplus and the battery is
  charged full as before. Without the sensor the fixed *Selling: average own consumption* is used, as
  before. A car charger skews the average (one reading is capped at 3500 W), so leave it out if you can.
- Acknowledgements section in the READMEs: the Tweakers forum thread and the authors of the
  configurations and the integration this one builds on.

## 1.23.1 (2026-11-26)
- **Fix:** right after a restart the solar forecast could still be empty and then stayed empty for 30
  minutes. An empty forecast is now retried after 5 minutes.

## 1.23.0 (2026-11-26)
- **New: solar forecast.** The integration reads the expected solar yield from the Home Assistant Energy
  dashboard (Forecast.Solar, Solcast, Open-Meteo and others; nothing extra to set up) and charges less
  from the grid at night when the sun will fill the battery during the day, so the solar surplus is not
  lost to the grid. The plan text and flow chart show the expected surplus. With no forecast in the
  Energy dashboard nothing changes.
- **Behaviour change** (only with a solar forecast in the Energy dashboard): the night charge can be
  lower than a full battery, or skipped. Turn it off with *Use the solar forecast*, or set the
  reliability (default 70 %) lower to be more careful. The own consumption of *Selling: average own
  consumption* is used for the daytime load. Not tested on a real forecast yet, only with simulated data.

## 1.22.0 (2026-11-26)
- **New: six more languages** besides Dutch and English: Frysk, Deutsch, Français, Español, Svenska and
  Norsk (Bokmål). They cover the plan text, the flow chart, the cards, the Home Assistant screens and
  entity names, and there is a README per language. The *Language* option lists them. The translations
  were made with AI and have not been checked by native speakers: corrections are welcome.
- **Behaviour change:** with *Language* on Automatic, Home Assistant in one of these languages now gets
  texts in that language (before, anything but Dutch showed English). Other languages still get English.
- **Cards:** three new optional cards, *status* (what is happening now, SoC, price, next step), *prices*
  (price chart with the charge, sell and negative hours, no apexcharts needed) and *stock* (charged
  stock, cost price, efficiency, depreciation). All seven cards can be set up in the card editor, find the
  charge plan sensor themselves when `entity` is left out, and have options such as `lanes` and
  `show_timeline`. The `stroomschema` attribute got `id` per part plus `overzicht` and `prijzen`; nothing
  was removed.

## 1.21.0 (2026-11-26)
- New option *Negative price: how to divide the energy*: *Spread by value* (default, unchanged) or
  *Maximum gain*, which fills the best negative hours first at full power. Nothing changes unless you
  switch the option.

## 1.20.0 (2026-11-26)
- **Behaviour change:** the energy in a negative-price window is now divided over the hours **by their
  value** (more in the more negative hours, up to what an hour can take) instead of evenly over the
  cheapest hours. Hours that would stay below the minimum charge power drop out and their share goes to
  the others. The flow chart shows the kWh per hour. For the example −0.03 / −0.20 / −0.12 with 3 kWh to
  charge, the expected gain goes from about €0.49 to €0.52.

## 1.19.0 (2026-11-26)
- **Behaviour change:** *Charging at a negative price* now looks at the whole window of consecutive
  negative hours. It picks the hours with the lowest price (as few as needed to fill the battery),
  skips hours that earn less, and spreads the energy evenly over the chosen hours instead of always
  charging at full power. Plan text and flow chart show the window, chosen hours, power and expected
  gain. With a single negative hour and a battery that needs more than that hour can give, it still
  charges at full power, as before.

## 1.18.0 (2026-11-26)
- **New:** Marstek Venus E v3 over Modbus TCP. Two ways: the *Modbus in Home Assistant* option now also
  accepts the register sensors of
  [MarstekVenusV3-modbus-TCP-IP](https://github.com/fonske/MarstekVenusV3-modbus-TCP-IP) (state of
  charge lives in register 34002), and a new option *Marstek Venus Modbus integration* uses the entities
  of [ViperRNMC/marstek_venus_modbus](https://github.com/ViperRNMC/marstek_venus_modbus).
- Modbus option: optional sensors for maximum charge power (44002), maximum discharge power (44003, also
  written for *Hold* and *No loss*), battery capacity and the energy counters.
- Not tested on real hardware, only with simulated calls. The charge and discharge cut-off is not
  available on the Venus E v3, the fixed value from the options is used.

## 1.17.0 (2026-11-26)
- **New:** support for a Marstek connected through a **Modbus hub in Home Assistant**, for example an
  Elfin EW11 with [MarstekVenus-ElfinEW11](https://github.com/Superduper1969/MarstekVenus-ElfinEW11).
  Setup now first asks how the Marstek is connected (*LilyGO RS485 with ESPHome* or *Modbus in Home
  Assistant*). The Modbus variant reads the raw register sensors and writes registers 42000, 42010,
  42020 and 42021 through `modbus.write_register`.
- Not available with Modbus: maximum charge and discharge power, the discharge cut-off and the battery
  capacity entity (those registers are not part of that setup), so *Hold* and *No loss* are not
  available there. The fixed capacity and cut-off from the options are used instead.
- Existing installations keep working unchanged (they stay on the ESPHome variant). Tested with
  simulated Modbus calls only, not yet on a real Elfin EW11.

## 1.16.1 (2026-11-26)
- **Fix:** a charge was marked `klaar` (done) after its first hour when the planned charge hours were
  not consecutive (for example 22:00, 01:00, 02:00). The remaining hours were skipped. It now carries
  on after a gap.

## 1.16.0 (2026-11-25)
- Gain card: new tile *This year*, and the card is configurable with `tiles`, `expected_details` and
  `notes` (YAML or card editor).

## 1.15.0 (2026-11-25)
- New sensor *Gain this year* (`*_gain_this_year`).

## 1.14.0 (2026-11-25)
- New options *Battery purchase price* and *Battery lifetime (cycles)*. The resulting depreciation per
  kWh is subtracted from the realized and expected gain.
- **Behaviour change (only if the purchase price is above 0, default 0):** depreciation is also used in
  the decisions. An hour must still beat the wear to count for charging, selling needs the wear on top
  of the sell margin, and *Hold* and *No loss* use cost price plus wear as break-even price.

## 1.13.0 (2026-11-23)
- New sensors *Gain last week* and *Gain this month*, and tiles for them on the gain card.
- Note: entity IDs of new sensors follow the language Home Assistant had when they were created
  (for example `*_gain_last_week` on an English system).

## 1.12.0 (2026-11-22)
- **Behaviour change:** hours that are less than half a cent above the charging limit still count. On
  nearly flat nights more hours now qualify than before.

## 1.11.1 (2026-11-16)
- The *Selling* lane of the flow card says when selling becomes possible instead of only showing a stop.

## 1.11.0 (2026-11-15)
- New option *Language* (Automatic, Nederlands, English) for plan text, flow chart and cards.
- New Marstek icon.

## 1.10.0 (2026-11-15)
- **Breaking:** plan text, flow chart and cards now follow the language of Home Assistant (Dutch for
  Dutch, English for any other language). Anything that matches on the Dutch text of the `tekst`
  attribute or of the flow steps needs adapting. State values (`laden`, `gepland`, …) and attribute names
  are unchanged. In 1.11.0 this became selectable.
- English README (default); the Dutch one is `README.nl.md`.

## 1.9.1 (2026-11-15)
- **Behaviour change:** the charge window no longer breaks on one hour just above the limit (a gap of up
  to two hours is allowed), and the planned energy is capped by what the chosen hours can deliver.
  Plans can look different from before.

## 1.9.0 (2026-11-13)
- New switch *No loss*, off by default.

## 1.8.0 (2026-11-13)
- Efficiency measured from the energy counters, with its own sensor. The one-way efficiency is the
  square root of it (before: a fixed 0.88).

## 1.7.1 (2026-11-13)
- New switch *Hold below cost price*, on by default. It sets the maximum discharge power to 0 while the
  price is below the cost price of the charged stock.

## 1.6.0 (2026-11-13)
- Compact card with the switches of all modes.

## 1.5.0 (2026-11-13)
- Realized gain (today, this week) and three cards.

## 1.4.0 (2026-11-13)
- Expected gain of the plan.

## 1.3.0 (2026-11-13)
- Flow chart card for the dashboard.

## 1.2.0 (2026-11-13)
- Charge at full power at a negative price, with its own switch (on by default).

## 1.1.2 (2026-11-11)
- Lessons from the first charge night: the forcible discharge power is only restored after a sale.

## 1.1.1 (2026-11-10)
- Selling surplus as a separate option (off by default).

## 1.0.1 (2026-11-10)
- No longer trusts the lagging state of the Marstek after a command.

## 1.0.0 (2026-11-10)
- First version: charging in the cheapest published hours, spread over those hours.
