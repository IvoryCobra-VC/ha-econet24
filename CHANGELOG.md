# Changelog

## Unreleased
- Energy, heat and compressor counters are saved every 5 minutes. They were only saved on a clean
  shutdown or reload, so a crash or power cut lost everything since the last one.
- A temporary econet24 fault during sign-in (HTTP 403, 429 or similar) is retried. It was
  reported as a wrong password, which stopped polling until you signed in again.
- Energy is counted at every polling interval. At 300 s or slower it stayed at 0 kWh.
- One or two failed polls keep the last values instead of making every entity unavailable.
- A poll without a compressor reading no longer counts as a stop, a start or a short run.
- Automated tests.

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
