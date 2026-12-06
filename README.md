# econet24 Cloud for Home Assistant

Monitor and control a **Plum ecoMAX360i** heat pump controller (as used in the **Grant Aerona 290**) through **econet24.com**, the same service the econet24 app uses. It includes a dashboard card.

## Why this exists
ecoNET300 Wi-Fi modules on firmware **3.23.x** (many ship with it, and Plum has pushed it remotely) removed the local API. Local integrations such as `econet300` therefore stop working. The econet24 website still talks to the controller through its own web API, and this integration uses that.

If you'd rather stay fully local, look at [econext-gateway](https://github.com/LeeNuss/econext-gateway): a Raspberry Pi on the controller's RS485 bus.

> **Unofficial.** This isn't made or endorsed by Plum or Grant. It uses the website's private API, which can change without notice. Settings you change here go to your heating system, so change one thing at a time and know what each setting does.

## What you get
- **Live values:** outdoor, flow and return temperatures (0.1 °C), cylinder, compressor Hz, fan, electrical power, flow rate, pressure, 3-way valve, pumps, work state, firmware.
- **Controls:**
  - heat pump, season, circuit 1 and hot water modes
  - day and night room temperatures
  - fixed flow temperature
  - hysteresis settings
  - cylinder target
  - hot water schedule, as text like `02:00-05:00`
  - hot water boost
- **Numbers worked out by Home Assistant,** because the onboard ones aren't trustworthy:
  - `Electricity used`: power × time. The controller's own counter only advances above ~30 Hz, so it misses most low-speed running. Use this one in the Energy dashboard.
  - `Heat output` / `Heat delivered`: flow rate × (flow − return) × 4.18, which assumes plain water with no glycol. The onboard heat meter reads 10–15 % high.
  - `COP (measured)`, `COP today`, `SCOP (measured)`.
  - `Compressor starts today / last hour`, `Short runs today` (under 10 min), for spotting short-cycling.
- **Weather curve recommender:** a daily analysis at 06:15 of the last 14 days. It looks at the hours when the house was heated steadily and works out the flow temperature needed at each outdoor temperature to hold your room target. Pick your room sensors in the integration options. It needs 24 usable heating hours to start, and a cold snap to firm up.
- **Dashboard card** `custom:econet24-heat-pump-card`. It loads automatically, so there's no resource to add. See [docs/card.md](docs/card.md).

## Install
1. In HACS go to ⋮ → **Custom repositories**, add `https://github.com/IvoryCobra-VC/ha-econet24` as an **Integration**, then install **econet24 Cloud**.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → econet24 Cloud** and sign in with your econet24 email and password. The heat pump is found automatically.
4. Optional: open **Configure** to pick room temperature sensors and a room target for the curve recommender.
5. Add the card to a dashboard:
   ```yaml
   type: custom:econet24-heat-pump-card
   ```

## Supported devices
Tested on a Grant Aerona 290 (HPR29012) with an ecoMAX360i controller, ecoTOUCH S024.24 and ecoNET300 3.23.5108. Other ecoMAX360i-based heat pumps probably work: entities are only created for parameters the controller reports.

Other Plum controllers (ecoMAX pellet boilers and so on) use different parameter numbers, so setup refuses them for now. To help add one, open an issue and attach **Download diagnostics** from a working install, or the raw `getParm` output. Credentials, device ID and address are redacted.

## Notes
- Polls every 60 s by default (adjustable in options). Setting changes are sent after a 4 s pause, so repeated presses go as one, and the controller applies them in about 20 s.
- The module-update endpoints are never called.
- Hot water stall on the Aerona 290: if the cylinder target is close to what the heat pump flow can reach, the compressor stops just short of the target and the 3-way valve stays on hot water, so the house goes unheated. If you see the cylinder stall 1–2 °C below the target, lower the target or ask your installer to raise the hot water flow offset.

MIT licence.

## Migrating from another setup
To carry on from counters you already have, such as an integration helper or a bridge, call `econet24_cloud.set_counters` once with your current totals: `electricity_total`, `heat_total`, `electricity_today`, `heat_today`, `starts_today` and `short_runs_today`, each optional.
