<div align="center">

# econet24 Cloud for Home Assistant

<p align="center">
  <a href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=IvoryCobra-VC&repository=ha-econet24&category=integration"><img src="https://img.shields.io/badge/Marketplace-default-41BDF5.svg" alt="In the Home Assistant Marketplace"></a>
  <img src="https://img.shields.io/github/v/release/IvoryCobra-VC/ha-econet24?label=version" alt="Latest release">
  <img src="https://img.shields.io/badge/Home%20Assistant-2025.1%2B-03a9f4?logo=homeassistant&logoColor=white" alt="Home Assistant 2025.1+">
  <img src="https://img.shields.io/badge/IoT%20class-cloud%20polling-orange" alt="Cloud polling">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT licence"></a>
</p>

<p align="center">
  <em>Monitor and control Plum ecoMAX360i heat pumps, including the Grant Aerona 290, from Home Assistant through econet24.com. Works on ecoNET300 firmware 3.23, which removed the local API. Includes a full dashboard card.</em>
</p>

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/card-overview-dark.png">
    <img src="docs/img/card-overview-light.png" alt="The econet24 heat pump card: live flow and return, hot water, measured COP, rooms, tariff bands and 24-hour graphs" width="900">
  </picture>
</p>

---

## 📑 Contents

- [Why this exists](#-why-this-exists)
- [Get started](#-get-started)
- [What you can do with it](#-what-you-can-do-with-it)
- [Features](#-features)
- [Entities](#-entities)
- [Dashboard card](#-dashboard-card)
- [Weather curve recommender](#-weather-curve-recommender)
- [Where the numbers come from](#-where-the-numbers-come-from)
- [Services](#-services)
- [Options](#%EF%B8%8F-options)
- [Supported devices](#-supported-devices)
- [How it compares](#-how-it-compares)
- [Troubleshooting & FAQ](#-troubleshooting--faq)
- [Privacy & safety](#-privacy--safety)
- [Contributing](#-contributing)
- [Licence](#-licence) · [Acknowledgments](#-acknowledgments)

---

## ❓ Why this exists

ecoNET300 Wi-Fi modules on firmware **3.23.x** have no local API. Many modules ship with 3.23, and Plum has pushed it to others remotely. Local integrations such as `econet300` stop working on it ([background](https://github.com/jontofront/ecoNET-300-Home-Assistant-Integration/issues/269)).

The econet24 website and app still reach the controller through Plum's cloud, using their own web API. This integration signs in to that same API with your econet24 account. You get your heat pump's live values and settings in Home Assistant, plus the figures the controller gets wrong, worked out properly.

> [!WARNING]
> **Unofficial.** This isn't made or endorsed by Plum or Grant. It uses the website's private API, which can change without notice. Settings you change here go to your heating system, so change one thing at a time and know what each setting does.

---

## 🚀 Get started

### Requirements

- Home Assistant **2025.1** or newer
- An **econet24.com** account that can see your heat pump: the account you use in the econet24 app
- A Plum **ecoMAX360i** controller with an ecoNET300 module online

### Install from the Marketplace (recommended)

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=IvoryCobra-VC&repository=ha-econet24&category=integration)

1. In Home Assistant go to **Settings → Marketplace**, search for **econet24 Cloud** and click **Download**. The button above opens it for you.
2. **Restart Home Assistant.**

On Home Assistant older than 2026.11, do the same in **HACS**: search for **econet24 Cloud** and click **Download**.

### Manual install

1. Copy `custom_components/econet24_cloud/` from this repository into your Home Assistant `config/custom_components/` folder.
2. **Restart Home Assistant.**

To update, copy the folder again, delete `custom_components/econet24_cloud/__pycache__`, then restart.

### Set it up

[![Open your Home Assistant instance and start setting up econet24 Cloud.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=econet24_cloud)

1. Go to **Settings → Devices & services → Add integration**, then choose **econet24 Cloud**. The button above opens this screen.
2. Sign in with your econet24 email and password. If the account has one heat pump, it is picked automatically. If it has more than one, choose the heat pump you want.
3. Optional: open **Configure** on the integration and pick your room temperature sensors and a room target. The [weather curve recommender](#-weather-curve-recommender) needs them.
4. Add the card to a dashboard:

   ```yaml
   type: custom:econet24-heat-pump-card
   ```

You don't need to add a dashboard resource: the integration loads the card itself.

---

## 💬 What you can do with it

| You want to… | How |
|---|---|
| See what the heat pump is doing right now | Live flow/return (0.1 °C), compressor Hz, power, flow rate, 3-way valve and pumps, all on the card's **Overview** tab |
| Know your real COP | `COP (measured)`, `COP today` and `SCOP (measured)`, worked out from flow × ΔT and electrical power rather than the controller's optimistic figures |
| Track heat pump electricity and cost | Add `Electricity used` to the **Energy dashboard** as a device, or feed it into `utility_meter` helpers for time-of-use tariffs |
| Heat hot water in the cheap slot | Set the `Hot water schedule (every day)` text to e.g. `02:00-05:00` from an automation when your tariff changes |
| Spot short-cycling | `Compressor starts last hour` and `Short runs today` (runs under 10 minutes) |
| Tune the weather curve | Read `Weather curve recommendation` each morning: it says the flow temperatures your house actually needed, at outdoor temperatures it has seen |
| Boost hot water before guests arrive | Press `Hot water boost`, or call `button.press` from an automation |
| Drop to night temperature when everyone's away | Set `Circuit 1 mode` to `night` from a presence automation |

<details>
<summary><b>Example automation: move the hot water window when the tariff changes</b></summary>

```yaml
alias: Hot water in the cheapest slot
triggers:
  - trigger: state
    entity_id: input_select.electricity_tariff
actions:
  - action: text.set_value
    target:
      entity_id: text.heat_pump_hot_water_schedule_every_day
    data:
      value: >
        {{ '02:00-05:00' if is_state('input_select.electricity_tariff', 'Smart Saver')
           else '04:00-07:00' }}
```

</details>

<details>
<summary><b>Example automation: tell me when the compressor is short-cycling</b></summary>

```yaml
alias: Heat pump short-cycling
triggers:
  - trigger: numeric_state
    entity_id: sensor.heat_pump_compressor_starts_last_hour
    above: 3
actions:
  - action: notify.notify
    data:
      message: >
        The heat pump compressor started
        {{ states('sensor.heat_pump_compressor_starts_last_hour') }} times in the last hour.
```

</details>

---

## ✨ Features

| Category | What you get |
|---|---|
| **🌡️ Live values** | Outdoor, flow and return temperatures (0.1 °C), cylinder, compressor Hz, fan, electrical power, flow rate, pressure, 3-way valve, pumps, demand, work state, firmware |
| **🎛️ Controls** | Heat pump, season, circuit 1, circuit 2 and hot water modes; day and night room temperatures; fixed flow temperature; heating curve and shift; hysteresis settings; cylinder target; daily hot water schedule; hot water boost |
| **📊 Measured efficiency** | Electricity used (from power × time), heat output and heat delivered (from flow × ΔT), live COP, COP today, SCOP |
| **🔁 Cycling stats** | Compressor starts today and in the last hour, short runs today, compressor-running binary sensor |
| **📈 Weather curve recommender** | Daily analysis of 14 days of history, telling you the flow temperatures your house needs |
| **🖥️ Dashboard card** | Three-tab card (Overview, Control, Detail) with graphs, room tiles, tariff bands and costs. It loads automatically |
| **⚡ Energy dashboard ready** | Energy sensors are `total_increasing` with long-term statistics, so they work in the Energy dashboard and with utility meters |
| **🛡️ Safe writes** | Rapid changes are debounced into one write. The integration never calls the module-update endpoints |
| **🩺 Diagnostics** | **Download diagnostics** dumps the raw parameters with your credentials, device ID and address redacted |
| **🔐 Re-authentication** | If your econet24 password changes, Home Assistant asks you to sign in again. You don't need to remove the integration |

---

## 🧾 Entities

Entities belong to one device. With the device named **Heat pump**, entity IDs look like `sensor.heat_pump_flow_temperature`. Entities are only created for values your controller reports.

<details>
<summary><b>Sensors: live values</b></summary>

| Entity | Unit | Notes |
|---|---|---|
| Outdoor temperature | °C | |
| Flow temperature / Return temperature | °C | Whole degrees |
| Flow temperature precise / Return temperature precise | °C | 0.1 °C, used for COP |
| Heat pump actual temperature / target temperature | °C | |
| Set temperature | °C | |
| Hot water temperature / Hot water setpoint | °C | |
| Compressor frequency | Hz | |
| Fan speed | rpm | |
| Electrical power | kW | |
| Heating power (onboard) | kW | Controller's own figure, reads high |
| Flow rate | L/min | |
| Water pressure | bar | |
| COP (onboard) / SCOP (onboard) | | Controller's own figures, read high |
| Work time | h | |
| Work state | | `schedule` / `on` / `off` |
| 3-way valve | | `heating` / `hot_water` |
| Demand | | `heating` / `cooling` / `none` |
| Main circulation pump / Pump | | `on` / `off` |
| Thermostat signal | | `heat` / `no_heat` |
| Hydraulic scheme | | Diagnostic: `direct` / `buffer` / `low_loss_header` |
| Controller firmware / ecoTOUCH firmware | | Diagnostic |
| Controller room temperature | °C | Disabled by default; probably the panel's own sensor |
| Preset temperature | °C | Disabled by default |
| Electricity used (onboard, undercounts) | kWh | Disabled by default; see [why](#-where-the-numbers-come-from) |
| Electricity used periodic (onboard, undercounts) | kWh | Disabled by default |

</details>

<details>
<summary><b>Sensors: worked out by the integration</b></summary>

| Entity | Unit | How |
|---|---|---|
| Electricity used | kWh | Electrical power × time. **Use this one in the Energy dashboard** |
| Heat output | kW | Flow rate × (flow − return) × 4.18 |
| Heat delivered | kWh | Heat output × time |
| COP (measured) | | Heat output ÷ electrical power, now |
| Electricity today / Heat today | kWh | Reset at midnight |
| COP today | | Heat today ÷ electricity today |
| SCOP (measured) | | Heat delivered ÷ electricity used, since install |
| Compressor starts today / last hour | | |
| Short runs today | | Compressor runs under 10 minutes |
| Weather curve recommendation | | See [below](#-weather-curve-recommender) |
| Last settings change | | Time of the last write sent to econet24 |

Their totals are saved every 5 minutes and at shutdown, so they continue across restarts.

</details>

<details>
<summary><b>Controls</b></summary>

| Entity | Type | Range / options |
|---|---|---|
| Heat pump mode | select | `off` / `on` / `schedule` |
| Season mode | select | `winter` / `auto` / `summer`. Only if your controller reports it |
| Circuit 1 mode | select | `schedule` / `off` / `day` / `night` |
| Hot water mode | select | `off` / `on` / `schedule` |
| Circuit 1 day temperature | number | 10–35 °C, step 0.1 |
| Circuit 1 night temperature | number | 10–35 °C, step 0.1 |
| Fixed flow temperature | number | 24–75 °C, step 1 |
| Circuit 1 hysteresis | number | 0–5 °C, step 0.1 |
| Circuit 1 heating curve | number | 0–4, step 0.1 |
| Circuit 1 curve shift | number | −20 to +20 °C, step 1 |
| Hot water target | number | 35–65 °C, step 1 |
| Hot water hysteresis | number | 5–18 °C, step 1 |
| Hot water schedule (every day) | text | e.g. `02:00-05:00` or `02:00-05:00,13:00-15:00` |
| Hot water boost | button | |
| Compressor running | binary sensor | |
| Hot water boost active | binary sensor | |

**Circuit 2.** If your controller has a second heating circuit (for example underfloor heating downstairs), you also get `Circuit 2 mode`, day, night and fixed flow temperatures, hysteresis, heating curve and curve shift, plus the sensors `Circuit 2 temperature`, `Circuit 2 preset temperature`, `Circuit 2 calculated flow temperature`, `Circuit 2 pump` and `Circuit 2 mixer valve`. They only appear when circuit 2 is set up on the controller. Each controller shows only the settings that apply to its circuit type, so some may be missing.

**Hot water schedule format:** comma-separated `HH:MM-HH:MM` windows on the hour or half hour. The same windows apply to every day. A window can't cross midnight, so split it in two (`22:00-24:00,00:00-02:00`). Use `none` for no windows. If the controller holds different schedules on different days, the entity shows `custom` until you set it.

</details>

---

## 🖥️ Dashboard card

The integration ships a full heat pump card, `custom:econet24-heat-pump-card`, with three tabs:

- **Overview:** what the heat pump is doing now (flow and return, ΔT, flow rate, electricity in, heat out), the cylinder, COP today and SCOP, your rooms, your tariff bands, 24-hour graphs and daily COP bars for the last 7 days.
- **Control:** every mode and setting above, with confirm-on-second-tap for mode changes and boost.
- **Detail:** every other reading, the weather curve recommendation, power and compressor graphs, and firmware versions.

It finds the heat pump's entities by itself and follows Home Assistant's light and dark mode. Rooms, tariff bands, costs and a read-only mode are optional:

```yaml
type: custom:econet24-heat-pump-card
room_target: 19
rooms:
  - name: Living room
    temperature: sensor.living_room_temperature
    humidity: sensor.living_room_humidity
tariff:
  name: Cosy
  minor_unit: p
  bands:
    - { name: Cheap, from: "04:00", to: "07:00", rate: 0.13 }
    - { name: Peak,  from: "16:00", to: "19:00", rate: 0.39 }
    - { name: Standard, rate: 0.26 }
cost_today: sensor.heat_pump_cost_today
```

**[Full card documentation and every option →](docs/card.md)**

---

## 📈 Weather curve recommender

Every day at **06:15** the integration looks back over the last **14 days** of history and works out the flow temperature your house *needed* at each outdoor temperature to hold your room target. It also runs once, two minutes after Home Assistant starts.

1. It keeps only steady space-heating hours: compressor running for at least half the hour, the 3-way valve on heating for at least 90 % of it, and the rooms between target −2 °C and target +3 °C, which leaves out warm-ups.
2. If you set a stove room, it drops hours when that room is more than 1.5 °C warmer than the others.
3. For each hour it corrects the flow temperature to what the radiators would have needed for *exactly* the target, using radiator output ∝ (mean water temperature − room)^1.3.
4. It fits a line through those hours.

The `Weather curve recommendation` sensor reads like `38.5 °C @ -3 °C, 29.0 °C @ 10 °C; flow is 1.2 °C too high; change by -1.2 °C, then wait 48 h`. Its attributes hold the fitted points, the outdoor range seen, the hours used and excluded, and the average room temperature.

It only gives figures within 3 °C of outdoor temperatures it has seen, so the cold points appear after the first cold spell.

- It needs **24 usable heating hours** before it says anything. Until then the state is `Collecting data (n/24 usable heating hours)`.
- With a narrow outdoor range it fits only the slope, and says it needs a cold snap to firm up.
- It never changes a setting. Applying the advice is up to you, or your installer.

---

## 🔬 Where the numbers come from

The controller's own energy and efficiency figures can't be trusted, so the integration works out its own from the live readings:

| Figure | Controller's own | This integration |
|---|---|---|
| **Electricity** | The counter only advances above ~30 Hz, so it misses most low-speed running | Electrical power × time, sampled every poll |
| **Heat** | The onboard heat meter reads 10–15 % high | Flow rate × (flow − return) × 4.18 kJ/L·K, using the 0.1 °C flow and return temperatures |
| **COP / SCOP** | Derived from the above, so it reads high | Heat ÷ electricity from the two rows above |

The 4.18 kJ/L·K factor assumes plain water. With glycol in the system, heat and COP read a few per cent high.

Both sets are exposed. The onboard ones are labelled `(onboard)`, and the undercounting electricity counters are disabled by default.

---

## 🧰 Services

### `econet24_cloud.set_counters`

Sets the counters the integration keeps itself. Use it to carry on from an older setup, such as an integration helper, a template sensor or a bridge, so your history and SCOP don't start from zero. Every field is optional.

| Field | Sets |
|---|---|
| `config_entry_id` | Which heat pump. Only needed if you have more than one |
| `electricity_total` | `Electricity used` (kWh) |
| `heat_total` | `Heat delivered` (kWh) |
| `electricity_today` | `Electricity today` (kWh) |
| `heat_today` | `Heat today` (kWh) |
| `starts_today` | `Compressor starts today` |
| `short_runs_today` | `Short runs today` |

```yaml
action: econet24_cloud.set_counters
data:
  electricity_total: 412.7
  heat_total: 1530.2
```

Tip: to keep an old entity's history, delete the old entity first and rename the new one to the old entity ID. Then call `set_counters` with the old totals.

---

## ⚙️ Options

Open **Settings → Devices & services → econet24 Cloud → Configure**.

| Option | Default | What it does |
|---|---|---|
| Polling interval | 60 s (30–600) | How often to fetch from econet24.com. 60 s matches the app |
| Room temperature sensors | none | Used by the curve recommender to check whether the house held the target |
| Room with a stove or fire | none | Hours when this room runs more than 1.5 °C warmer than the others are excluded |
| Room target temperature | 18 °C (14–24) | The room temperature the curve should hold |
| Service password | none | Adds the [installer settings](#installer-settings) |

**Writes:** a setting change is sent **4 seconds** after your last change, so tapping an arrow five times sends one write. The controller applies it in about 20 seconds, and the integration refreshes 25 seconds after sending.


### Installer settings

The controller keeps some settings behind a **service password**: the one the econet24 app asks for under **Service parameters**. Type it in the options to get these as configuration entities:

| Entity | Type | What it does |
|---|---|---|
| Circuit 1 regulation method | select | `fixed` flow temperature or `weather` compensation |
| Circuit 1 thermostat pump blockade | switch | On: the circuit pump stops when the room reaches its target |
| Hot water temperature correction | number | Extra flow temperature above the cylinder target |
| Circuit temperature correction | number | Extra flow temperature above what the circuit asks for |
| Circuit 1 night flow reduction | number | How much cooler the fixed flow runs in night mode |
| Circuit 1 room temperature correction | number | How far the room temperature adjusts the flow |
| Summer / Winter mode activation temperature | number | Outdoor temperatures for the season change |
| Heating off during hot water | switch | Pauses the circuits while the cylinder heats |
| Ignore circuit critical temperature after hot water | number | Minutes |

Circuit 2 has its own regulation method, blockade, night reduction and room correction. The controller only shows the ones that apply, and sets the allowed range.

> [!WARNING]
> Wrong values here can leave you without heating, and changing installer settings may affect your warranty. Check with your installer, note the old value, and change one thing at a time.

Settings that can stop or damage the system are left out on purpose: hydraulic scheme, heat pump lock, defrost, reboot, heaters, screed drying, mixer tuning and meters. Clear the password to remove these entities.

---

## 🔧 Supported devices

| Tested | |
|---|---|
| Heat pump | Grant Aerona 290 (HPR29012) |
| Controller | Plum ecoMAX360i |
| Panel | ecoTOUCH S024.24 |
| Wi-Fi module | ecoNET300, firmware 3.23.5108 |

Other **ecoMAX360i-based** heat pumps should work. Entities are only created for the parameters your controller reports.

Other Plum controllers, such as ecoMAX pellet boilers, use different parameter numbers, so setup refuses them for now and tells you the model it found.

#### Help add another controller

[Open an issue](https://github.com/IvoryCobra-VC/ha-econet24/issues) with the model named in the setup message, the make and model of the appliance it controls, and the raw `getParm` response. **Download diagnostics** isn't available for these controllers, because setup stops before the device is added.

To get the `getParm` response:

1. On a computer, sign in at [econet24.com](https://www.econet24.com).
2. Press <kbd>F12</kbd> and open the **Network** tab.
3. Open your device, then type `getParm` in the Network tab's filter box.
4. Click the request, open its **Response** tab and copy the text.

> [!WARNING]
> Nothing is redacted for you here. Before posting, remove any device ID, name, address or password. Paste only the response, never the request URL, headers or cookies.

---

## 🆚 How it compares

| | **econet24 Cloud** (this) | [econet300](https://github.com/jontofront/ecoNET-300-Home-Assistant-Integration) | [econext-gateway](https://github.com/LeeNuss/econext-gateway) |
|---|---|---|---|
| Works on ecoNET300 3.23 | ✅ | ❌ (local API removed) | ✅ (doesn't use the module) |
| Extra hardware | None | None | Raspberry Pi + RS485 adapter |
| Connection | Cloud (econet24.com) | Local HTTP | Local RS485 bus |
| Works when the internet is down | ❌ | ✅ | ✅ |
| Measured COP / SCOP | ✅ | ❌ | ❌ |
| Weather curve recommender | ✅ | ❌ | ❌ |
| Dashboard card | ✅ | ❌ | ❌ |

If you want to stay fully local and don't mind wiring, use econext-gateway. If your module is on 3.23 and you'd rather not touch the hardware, use this.

---

## 🩹 Troubleshooting & FAQ

<details>
<summary><b>"econet24 rejected the email or password"</b></summary>

Sign in at [econet24.com](https://www.econet24.com) in a browser with the same details. If that works, check for spaces before or after your email address. Accounts created through an installer sometimes have a different email from the one you expect.

</details>

<details>
<summary><b>"Only ecoMAX360i heat pumps are supported so far"</b></summary>

Your account has a different Plum controller. Please [open an issue](https://github.com/IvoryCobra-VC/ha-econet24/issues) with the model the message names and the raw `getParm` response. [Help add another controller](#help-add-another-controller) has the steps, and what to remove before posting.

</details>

<details>
<summary><b>I changed a setting and it jumped back</b></summary>

The value is sent 4 s after your last change, and the controller takes about 20 s to apply it. If the next poll comes in before then, the old value can show briefly. Wait 30 seconds. If econet24 doesn't accept the change, Home Assistant shows an error. If there is no error and it still reverts, the controller refused the value: check it is within the range your installer allowed.

When several settings change in a row, they are sent one at a time, about 25 s apart.

</details>

<details>
<summary><b>Values are a minute behind the app</b></summary>

The integration polls every 60 seconds by default. You can go down to 30 seconds in the options, but there's little to gain: the econet24 cloud itself only updates about that often.

</details>

<details>
<summary><b>The cylinder stalls 1–2 °C below the hot water target and the house goes cold</b></summary>

This is a known issue on the Aerona 290. If the cylinder target is close to what the heat pump's flow can reach, the compressor stops just short of the target. The 3-way valve then stays on hot water, so no heat goes to the house. Lower the target, or ask your installer to raise the hot water flow offset.

</details>

<details>
<summary><b>COP today looks wrong on the first day</b></summary>

It only counts from when the integration started logging. If you install mid-morning, the overnight electricity is missing and the figure is skewed. It's correct from the first full day. On the card, set `cop_since` to hide the early days from the daily bars.

</details>

<details>
<summary><b>Can I run this alongside econet300 or another bridge?</b></summary>

Don't run two things that write settings to the same heat pump. Read-only tools are fine, but each one adds polling load on your econet24 account.

</details>

---

## 🔒 Privacy & safety

- Your econet24 email and password, and the service password if you set one, are stored in Home Assistant's config entry, like any other integration's. They are sent **only** to `www.econet24.com`.
- The integration has no telemetry and contacts no other servers. The card loads the Source Serif 4 and Inter fonts from Google Fonts by default. Set `load_fonts: false` on the card to stop that.
- **Download diagnostics** redacts your credentials, device ID, name, address and links.
- The integration never calls the econet24 endpoints that update module firmware.
- Writes only touch the settings listed under [Controls](#-entities), within the ranges shown.

---

## 🤝 Contributing

Issues and pull requests are welcome, especially:

- **Diagnostics from other ecoMAX360i heat pumps.** Did a reading show up wrong, or is a setting missing? Attach diagnostics.
- **Other Plum controllers.** Raw `getParm` output helps map their parameter numbers.
- **Translations.** Copy `custom_components/econet24_cloud/translations/en.json`.

The code is in `custom_components/econet24_cloud/`:

| File | Does |
|---|---|
| `api.py` | econet24 sign-in, polling and writes |
| `coordinator.py` | Polling, derived counters, debounced writes |
| `const.py` | Parameter map: keys, units, divisors, ranges |
| `recommender.py` | Weather curve analysis |
| `www/heat-pump-card.js` | The dashboard card |

---

## 📄 Licence

MIT. See [LICENSE](LICENSE).

---

## 🙏 Acknowledgments

- **[Home Assistant](https://www.home-assistant.io/)** and **[HACS](https://hacs.xyz/)** (the Marketplace)
- **[jontofront/ecoNET-300-Home-Assistant-Integration](https://github.com/jontofront/ecoNET-300-Home-Assistant-Integration)**, for years of local ecoNET300 support and for documenting the 3.23 change
- **[LeeNuss/econext-gateway](https://github.com/LeeNuss/econext-gateway)**, the local RS485 alternative
- Built with **[Claude Code](https://claude.com/claude-code)**
