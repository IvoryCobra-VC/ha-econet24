# Changelog

## Unreleased
- Read-only, experimental support for other Plum ecoMAX controllers (e.g. wood-gasification
  boilers). Setup no longer refuses them: after a confirmation step, every value econet24
  reports becomes a sensor, named and scaled from econet24's own `get_defs` and translation
  files. Unnamed values are added disabled. Nothing is written to these controllers.
  Thanks to @beckavac for the ecoMAX860D3-HB data and notes in #1.

## 0.1.2 (2026-12-06)
- Brand icon (`brand/icon.png`) for the Home Assistant Marketplace and the integrations page.
- Manifest categories (heat pumps, water heaters, energy monitoring) and `cloud` connectivity.
- Removed `strings.json`; translations ship in `translations/en.json` only.
- Full README: install, entities, card, weather curve recommender, services, FAQ.
- Validation workflow: pinned actions, manual runs, Dependabot.

## 0.1.1 (2026-12-06)
- `econet24_cloud.set_counters` service to carry on from counters kept by an older setup.

## 0.1.0 (2026-12-06)
- First release: live values, controls, worked-out electricity/heat/COP/SCOP, cycling stats,
  daily weather curve recommender and the `econet24-heat-pump-card` dashboard card.
