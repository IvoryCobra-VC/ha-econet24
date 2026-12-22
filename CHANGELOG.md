# Changelog

## 0.2.2 (2026-12-22)
- Card 1.2.1: each update changes only what is different instead of rebuilding the whole card. This
  should stop the page jumping back to the top while you scroll (#4). Text typed in the hot water
  schedule is also kept until you save it.

## 0.2.1 (2026-12-22)
- Card 1.2.0: the Control tab shows the installer settings when a service password is set. Modes and
  yes/no settings need a second tap, and numbers are only sent when you tap Set. Hide the section
  with `show_installer: false`.
- Card: heating curve and curve shift for circuit 1 on the Control tab.

## 0.2.0 (2026-12-22)
- Installer settings, off by default: type the controller's service password in the options to get
  regulation method (fixed or weather), thermostat pump blockade, hot water and circuit temperature
  corrections, night flow reduction, room temperature correction, summer and winter activation
  temperatures, and heating off during hot water. Circuit 2 gets its own where it applies.

## 0.1.6 (2026-12-22)
- Energy, heat and compressor counters are saved every 5 minutes. They were only saved on a clean
  shutdown or reload, so a crash or power cut lost everything since the last one.
- A temporary econet24 fault during sign-in (HTTP 403, 429 or similar) is retried. It was
  reported as a wrong password, which stopped polling until you signed in again.
- Energy is counted at every polling interval. At 300 s or slower it stayed at 0 kWh.
- One or two failed polls keep the last values instead of making every entity unavailable.
- A poll without a compressor reading no longer counts as a stop, a start or a short run.
- Automated tests.
- A setting change that econet24 doesn't accept now shows an error in Home Assistant. It used to
  look successful and then revert. **Setting actions now wait until econet24 has accepted the
  change:** about 5 seconds, or up to 30 when another change was just sent. In an automation, a
  failed change stops the run unless the step has `continue_on_error: true`.
- If the econet24 session has expired, a change signs in again and is retried once.
- Controls appear and become unavailable as the heating mode changes, for example fixed flow
  temperature and heating curve, without reloading the integration.
- Settings and readings the controller leaves empty get no entity. Season mode is one of these on
  the controllers seen so far. A leftover `Season mode` entity can be deleted in Home Assistant.
- Changing a setting twice in a row no longer shows the older value for a moment.
- The weather curve recommender only gives figures within 3 °C of outdoor temperatures it has seen,
  and never above 75 °C.
- Card 1.1.3: flow and return show on controllers without the 0.1 °C readings, controls that don't
  apply are hidden, and the weather curve shows only the points that have data.

## 0.1.5 (2026-12-21)
- Card 1.1.2: the bar charts (Daily COP, Cost per day) fit a phone screen. Bars and gaps shrink
  to fit, and money labels are shortened (58p, £8.24, £10), so the last days no longer run off the edge.

## 0.1.4 (2026-12-14)
- Card 1.1.1: a tariff band `color` from the card config is only used if it is a valid CSS colour,
  and is escaped (it could otherwise inject markup into the dashboard).
- The weather curve recommender now resamples and fits the 14 days of history in the
  executor, not on the event loop.
- Request timeouts to econet24 are handled like other connection errors: setup retries,
  the config flow shows "cannot connect", and a timed-out write is reported as failed.

## 0.1.3 (2026-12-14)
- Circuit 2 (second heating circuit, e.g. underfloor): mode, day/night/fixed flow temperatures,
  hysteresis, heating curve and shift, plus its temperature, preset and calculated flow
  temperature, pump and mixer valve. Only created when the controller has circuit 2 set up
  (thanks @plawrence14, #3).
- Heating curve and curve shift for circuit 1, and circuit 1 calculated flow temperature.
- Card 1.1.0: compare running costs against a second tariff, and a Cost per day chart.
- The card URL is versioned by its content hash, so browsers pick up card updates without a cache clear.

## 0.1.2 (2026-12-06)
- Brand icon (`brand/icon.png`) for the Marketplace and the integrations page.
- Manifest categories (heat pumps, water heaters, energy monitoring) and `cloud` connectivity.
- Removed `strings.json`; translations ship in `translations/en.json` only.
- Full README: install, entities, card, weather curve recommender, services, FAQ.
- Validation workflow: pinned actions, manual runs, Dependabot.

## 0.1.1 (2026-12-06)
- `econet24_cloud.set_counters` service to carry on from counters kept by an older setup.

## 0.1.0 (2026-12-06)
- First release: live values, controls, worked-out electricity/heat/COP/SCOP, cycling stats,
  daily weather curve recommender and the `econet24-heat-pump-card` dashboard card.
