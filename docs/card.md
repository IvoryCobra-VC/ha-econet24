# econet24 Heat Pump card

A full heat pump dashboard card for heat pumps connected through the **econet24 Cloud** integration (Grant Aerona 290, Plum ecoMAX360i and similar). It has three tabs:

- **Overview**: what the heat pump is doing now (flow and return, ΔT, flow rate, electricity in and heat out), the hot water cylinder, measured COP today and SCOP, your room sensors, your tariff bands, 24-hour temperature and room graphs, and daily COP bars for the last 7 days.
- **Control**: heat pump, season, circuit 1 and hot water modes, room and flow temperatures, heating curve and shift, hysteresis, cylinder target, the every-day hot water schedule and a hot water boost button. Mode changes and boost need a second tap within 4 seconds to confirm. Number changes are sent 1.5 s after your last tap. With a service password set in the integration options, an **Installer settings** section appears; numbers there are only sent when you tap **Set**, and an unconfirmed value is dropped after 20 seconds.
- **Detail**: every other reading (operation, temperatures, water, compressor cycling, energy, efficiency, cost), the weather curve recommendation, power and compressor graphs, and firmware versions.

The card follows Home Assistant's light/dark mode.

## Installing

Nothing to install separately. The integration serves the card at `/econet24_cloud/heat-pump-card.js` and loads it automatically. Add it from the dashboard editor (search for "econet24 Heat Pump") or in YAML:

```yaml
type: custom:econet24-heat-pump-card
```

That is a complete configuration. The card finds the econet24 entities by itself, so you never type an entity id for the heat pump. It works best as the only card in a **Panel** view, or full width in a Sections view.

If a reading isn't reported by your controller, the integration doesn't create that entity and the card hides the tile, row or graph that would show it.

## Options

All options are optional.

| Option | Default | What it does |
| --- | --- | --- |
| `device` | first econet24 device | Device id of the heat pump, if you have more than one econet24 device. Find it in the URL of the device page (Settings > Devices). |
| `title` | `Heat pump` | Heading at the top of the card. |
| `room_target` | `18`, or the `room_target` attribute of the curve recommendation sensor | Room temperature the room tiles compare against. Rooms more than 1° under it turn blue; more than 1.5° over turn orange. |
| `rooms` | none | List of room sensors to show. The Rooms panel and graph are hidden if you leave this out. See below. |
| `tariff` | none | Your electricity tariff bands. The tariff panel is hidden if you leave this out. See below. |
| `cost_today` | none | Entity id of a sensor with the heat pump's cost today. |
| `cost_month` | none | Entity id of a sensor with the heat pump's cost this month. |
| `compare` | none | A second tariff to compare costs against, for example the one you are on while a switch goes through. See below. |
| `show_control` | `true` | Set to `false` to hide the Control tab (for a read-only wall panel, for example). |
| `show_installer` | `true` | Set to `false` to hide the installer settings on the Control tab. |
| `control_warning` | none | Text for a warning banner at the top of the Control tab, such as "Ask the installer before changing anything". |
| `dhw_hint` | none | Short hint shown under the cylinder target, such as "no thermostatic mixer: keep at or below 48°". |
| `cop_since` | none | Date (`YYYY-MM-DD`). Daily COP bars only include days from this date on. Useful if the electricity readings before a date are wrong. |
| `load_fonts` | `true` | The card loads the Source Serif 4 and Inter fonts from Google Fonts. Set to `false` to use your system fonts and make no request to Google. |

### `rooms`

Each room is:

| Key | Required | What it is |
| --- | --- | --- |
| `name` | no (defaults to the sensor's name) | Label on the tile. |
| `temperature` | yes | Entity id of a temperature sensor. |
| `humidity` | no | Entity id of a humidity sensor, shown next to the temperature. |
| `note` | no | A small tag after the name, such as `stove` or `no radiator`. |

### `tariff`

| Key | What it is |
| --- | --- |
| `name` | Panel heading, such as `Octopus Cosy`. Defaults to `Tariff`. |
| `short_name` | Shorter name for the cost comparison and the Cost per day legend. Defaults to `name`. |
| `currency` | Currency symbol for costs and rates. Defaults to `£`. |
| `minor_unit` | If set (for example `p` or `c`), rates are shown in the minor unit: a rate of `0.245` shows as `24.50p`. Otherwise it shows as `£0.2450`. |
| `bands` | List of bands, below. |

Each band is:

| Key | What it is |
| --- | --- |
| `name` | Band name, such as `Peak`. |
| `from`, `to` | Start and end time, `HH:MM`. A band can run past midnight (`from: "23:30"`, `to: "05:30"`). Leave both out on one band to make it the band for **all other times**. |
| `rate` | Price per kWh, as a number in your main currency unit (`0.245`), or the entity id of a sensor or `input_number` that holds it. |
| `color` | Optional CSS colour for the band. By default bands cheaper than the "all other times" band are green, dearer ones are red, and the "all other times" band is grey. |

The panel shows a 24-hour strip with a marker for now, which band you are in and when it ends, how long until the cheapest band, and each band's rate. If you set `cost_today` or `cost_month`, those costs appear under it. If you set costs but no tariff, a small Cost panel shows them on their own.

With `cost_today` set, the Overview tab also shows a **Cost per day** bar chart for the last 7 days. It reads the long-term statistics of the `cost_today` sensor, so that sensor needs `state_class: total` or `measurement`.

### `compare`

Shows a second tariff's costs next to your main one: today and this month side by side, which is cheaper and by how much, and a second bar per day in Cost per day. You supply the second tariff's cost sensors yourself, priced on the same kWh as your main ones.

| Key | What it is |
| --- | --- |
| `name` | Name of the other tariff, such as `E.ON Flex`. |
| `short_name` | Shorter name for the comparison and the chart legend. Defaults to `name`. |
| `rate` | Optional flat price per kWh, a number or an entity id, shown under the comparison as "all day". |
| `cost_today` | Entity id of the other tariff's cost-today sensor. |
| `cost_month` | Entity id of the other tariff's cost-this-month sensor. |

```yaml
compare:
  name: E.ON Flex
  short_name: Flex
  rate: input_number.flex_rate
  cost_today: sensor.heat_pump_cost_today_flex
  cost_month: sensor.heat_pump_cost_this_month_flex
```

## Example

```yaml
type: custom:econet24-heat-pump-card
title: Heat pump
room_target: 19
rooms:
  - name: Living room
    temperature: sensor.living_room_temperature
    humidity: sensor.living_room_humidity
    note: stove
  - name: Bedroom
    temperature: sensor.bedroom_temperature
  - name: Loft
    temperature: sensor.loft_temperature
tariff:
  name: Smart Saver
  currency: "£"
  minor_unit: p
  bands:
    - name: Super off-peak
      from: "02:00"
      to: "05:00"
      rate: input_number.super_off_peak_rate
    - name: Peak
      from: "16:00"
      to: "19:00"
      rate: 0.3412
    - name: Off-peak
      rate: 0.2345
cost_today: sensor.heat_pump_cost_today
cost_month: sensor.heat_pump_cost_this_month
control_warning: Ask the installer before changing heating modes.
dhw_hint: "no thermostatic mixer: keep at or below 48°"
cop_since: "2026-12-05"
```

## Where the figures come from

- **Flow and return** use the 0.1° readings when the controller reports them, and fall back to the whole-degree ones.
- **Heat out, COP now, COP today and SCOP measured** are calculated by the integration from flow rate × ΔT and the electrical power reading. The controller's own COP, SCOP and heating power figures tend to overread, and its own electricity counters undercount. The Detail tab shows both, labelled.
- **Daily COP bars** use Home Assistant's long-term statistics of the integration's *heat delivered* and *electricity from power* counters, so they fill in day by day after you install the integration. Days with less than 0.5 kWh of electricity are left out.
- **Graphs** show the last 24 hours from the recorder and refresh every 5 minutes. Hover or tap a graph to read values.
