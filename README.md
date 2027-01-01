# Joulo for Home Assistant

A Marketplace (formerly HACS) custom integration for [Joulo](https://joulo.nl) — pulls charger
status, active charging sessions, and lifetime energy/ERE statistics from the
[Joulo API](https://developer.joulo.nl/) into Home Assistant.

## Joulo referral code (2026 / 2027): 6CR5KF

Nog geen Joulo-account om ERE-certificaten te claimen voor thuis laden? Met de actuele Joulo referral code (uitnodigingscode / vriendencode) **6CR5KF** steun je de ontwikkeling van deze integratie en profiteer je direct van het voordeel in de **Joulo Marketplace**.

* **Joulo referral / invite code:** `6CR5KF`
* **Directe aanmeldlink:** [https://joulo.nl/r/6CR5KF](https://joulo.nl/r/6CR5KF)

### Hoe werkt de Joulo uitnodigingscode / kortingscode?
1. Meld je aan via [https://joulo.nl/r/6CR5KF](https://joulo.nl/r/6CR5KF) (code **6CR5KF** wordt automatisch ingevuld).
2. Maak je account aan en koppel je laadpaal voor ERE-certificaten.
3. Zodra je aanmelding actief is, wordt je **Marketplace**-voordeel automatisch verwerkt.

## Entities

Per linked charger (one HA device each):

| Entity | Source | Poll interval |
|---|---|---|
| `sensor.<charger>_status` | `GET /chargers` | 60s |
| `binary_sensor.<charger>_charging` | `GET /chargers` | 60s |
| `sensor.<charger>_session_energy` | `GET /chargers` | 60s |
| `sensor.<charger>_active_tag_id` | `GET /chargers` | 60s |
| `sensor.<charger>_meter_reading` (disabled by default) | `GET /chargers` | 60s |
| `sensor.<charger>_estimated_euro` | `GET /chargers` + `GET /sessions` | 60s while charging, 1h while idle |

`active_tag_id` is the RFID/TAG id of the currently active session (e.g. to
identify the vehicle/driver behind a charge) — `unknown` when no session is
active.

`estimated_euro` is the *ERE payout* estimate for the charger's in-progress
session — not what you paid for the electricity, and `0` while idle (no
session in progress). Joulo's own `GET /sessions` only fills in a session's
real `estimated_euro`/`ere_credits` once it ends, so while charging this is
instead a live approximation: the charger's own most recent finished
session gives an ERE-credits-per-kWh rate (all pulled from the API - no
hardcoded pricing or conversion factor), applied to the live `kwh_so_far`
from `GET /chargers` and priced using `GET /sessions`' current
`estimate_basis` (`price_per_ere`, `effective_fee_pct`). Once the session
ends, this switches to Joulo's own exact figure. The `is_estimate` extra
attribute says which case a given state came from.

Since `/sessions` can only change while a session is in progress, it's polled
on the fast, configurable interval only while at least one charger is
actively charging, and falls back to a fixed 1h cadence while every charger
is idle — switching straight back to the fast interval (with an immediate
refresh) the moment a new session starts.

Account-wide (one "Joulo account" device):

| Entity | Source | Poll interval |
|---|---|---|
| `sensor.joulo_total_energy` | `GET /energy` | 1h |
| `sensor.joulo_total_ere_credits` | `GET /energy` | 1h |
| `sensor.joulo_total_sessions` | `GET /energy` | 1h |
| `sensor.joulo_ere_compliance_year` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_paid` | `GET /ere-position` | 1h |
| `sensor.joulo_ere_payable` | `GET /ere-position` | 1h |
| `sensor.joulo_ere_reserved` | `GET /ere-position` | 1h |
| `sensor.joulo_ere_unsold_forecast` (total) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_unsold_future_forecast` (rest of year) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_unsold_ytd_forecast` (year to date) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_unsold_ytd_ere` (credits, year to date) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_pending_forecast` (in review) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_pending_ere` (credits, in review) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_ytd_expected` | `GET /ere-position` | 1h |
| `sensor.joulo_ere_total_expected` | `GET /ere-position` | 1h |
| `sensor.joulo_ere_indicative_price` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_realized_avg_price` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_paid_price_per_ere` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_fee_pct` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_allocatable` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_forecast_confidence` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_forecast_history` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_current_quarter` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_current_quarter_price_per_ere` (diagnostic) | `GET /ere-position` | 1h |
| `sensor.joulo_ere_current_quarter_sold_ere` | `GET /ere-position` | 1h |
| `sensor.joulo_ere_current_quarter_unsold_ere` | `GET /ere-position` | 1h |
| `sensor.joulo_ere_current_quarter_realized` | `GET /ere-position` | 1h |

The `ere_*` sensors above always show the **current** ERE year, so they start again at
zero on January 1st. Use these for automations and statistics.

Selected ERE year (same "Joulo account" device), for looking back at earlier years:

| Entity | Source | Poll interval |
|---|---|---|
| `select.joulo_ere_year` | — | — |
| `sensor.joulo_ere_selected_year_paid` | `GET /ere-position?year=` | 1h |
| `sensor.joulo_ere_selected_year_payable` | `GET /ere-position?year=` | 1h |
| `sensor.joulo_ere_selected_year_reserved` | `GET /ere-position?year=` | 1h |
| `sensor.joulo_ere_selected_year_unsold` | `GET /ere-position?year=` | 1h |
| `sensor.joulo_ere_selected_year_pending` (in review) | `GET /ere-position?year=` | 1h |
| `sensor.joulo_ere_selected_year_expected` | `GET /ere-position?year=` | 1h |
| `sensor.joulo_ere_selected_year_avg_price` | `GET /ere-position?year=` | 1h |
| `sensor.joulo_ere_selected_year_fee_pct` | `GET /ere-position?year=` | 1h |
| `sensor.joulo_ere_selected_year_energy` | `GET /energy?from=&to=` | 1h |
| `sensor.joulo_ere_selected_year_credits` | `GET /energy?from=&to=` | 1h |
| `sensor.joulo_ere_selected_year_grid_import` (optional) | your own P1 meter | 1h |
| `sensor.joulo_ere_selected_year_claimable_left` (optional) | your own P1 meter + `GET /energy?from=&to=` | 1h |

Pick a year in `select.joulo_ere_year` (2026 and up) and the `ere_selected_year_*`
sensors switch to it. Every other sensor is unaffected. An earlier year keeps being
polled while it's selected, since Joulo still sells and pays out a year's ERE after
that year has ended.

- The selection is shared by everyone using this Home Assistant instance, and goes
  back to the current year after a restart and at New Year.
- These sensors are meant for dashboards: their values jump whenever someone picks
  another year. They're therefore left out of long-term statistics, and aren't
  suitable for automations.
- `ere_selected_year_credits` carries a `months` attribute (`month`, `kwh`,
  `ere_credits`) to draw a chart from, as the example dashboard below does.
- If Joulo can't return a year, the selection stays where it was.

The `ere_indicative_price` sensor also carries the quarterly price breakdown
(`quarters`) from the API as an extra state attribute. All euro-denominated
`ere_*` figures other than `ere_paid` are Joulo's own forecasts/estimates and
can move up or down as market prices and allocations change.

The `ere_current_quarter*` sensors track whichever quarter the API marks as
in-progress (`final: false`) and roll over to the next quarter automatically
— no reconfiguration needed when a new quarter starts. `ere_current_quarter_realized`
also carries a `net_eur_by_status` (paid/payable/reserved) breakdown as an
extra state attribute.

New chargers added in the Joulo dashboard appear automatically on the next poll,
no reload required.

## P1 meter: how many kWh can you still claim? (optional)

ERE can't be claimed for more kWh than you took from the grid that year. What you feed
back into the grid isn't subtracted. Import 3,000 kWh and charge 3,500 kWh, and 3,000 kWh
count.

To keep an eye on that, go to **Settings → Devices & services → Joulo → Configure** and
pick the sensor with your P1 meter's **total import in kWh** (HomeWizard: "Energy import").
Leave it empty and nothing changes. It adds two sensors that follow the selected year:

- `ere_selected_year_grid_import`: what you imported that year, so the maximum.
- `ere_selected_year_claimable_left`: that maximum minus what you charged. It starts low
  in January and grows with your import. Below zero means you charged more than you
  imported so far.

Good to know:

- The yearly total comes from Home Assistant's long-term statistics, so earlier years work
  too if the P1 meter was already connected, and a replaced meter is no problem.
- If the P1 meter was added during a year, that year's maximum is too low. The
  `measured_since` attribute then shows the date it starts.
- Pick the total, not a daily sensor or a single tariff. If your meter only has separate
  tariff sensors, add them up first with a "Combine the state of several sensors" helper.
- It's your own reading, for information only: nothing is sent to Joulo.

## Example dashboard

![Example ERE earnings dashboard](docs/dashboard-example.png)

A card to browse your ERE revenue per year with the arrows at the top, built from the
`ere_selected_year_*` sensors above (figures in the screenshot are made up). Requires
three community cards: [mushroom](https://github.com/piitaya/lovelace-mushroom),
[apexcharts-card](https://github.com/RomRider/apexcharts-card), and
[card-mod](https://github.com/thomasloven/lovelace-card-mod) (install all three
via the Marketplace, or via HACS before Home Assistant 2026.11).

To use it: open the block below for the language your Home Assistant runs in, copy
the YAML with the button in its top right corner, and in your dashboard choose
**Edit → Add card → Manual**, paste it over what's there and save.

<!-- {% raw %} (keeps GitHub Pages from evaluating the templates in the YAML) -->

<details markdown="1">
<summary><b>🇳🇱 Dutch Home Assistant / Nederlandstalige Home Assistant</b></summary>

```yaml
type: custom:mod-card
card_mod:
  style: |
    ha-card {
      background: #12161a;
      border-radius: 16px;
      border: 1px solid rgba(0, 212, 255, 0.15);
      box-shadow: 0 10px 30px rgba(0, 0, 0, 0.5);
      padding: 16px;
    }
card:
  type: vertical-stack
  cards:
    - type: horizontal-stack
      cards:
        - type: custom:mushroom-title-card
          subtitle: 💶 ERE Opbrengsten
        - type: custom:mushroom-chips-card
          alignment: end
          chips:
            - type: template
              entity: select.joulo_account_ere_jaar
              icon: mdi:chevron-left
              icon_color: >-
                {{ 'disabled' if states(entity) == state_attr(entity, 'options') | first
                else 'green' }}
              tap_action:
                action: perform-action
                perform_action: select.select_previous
                target:
                  entity_id: select.joulo_account_ere_jaar
                data:
                  cycle: false
            - type: template
              entity: select.joulo_account_ere_jaar
              content: "{{ states(entity) }}"
              tap_action:
                action: more-info
            - type: template
              entity: select.joulo_account_ere_jaar
              icon: mdi:chevron-right
              icon_color: >-
                {{ 'disabled' if states(entity) == state_attr(entity, 'options') | last
                else 'green' }}
              tap_action:
                action: perform-action
                perform_action: select.select_next
                target:
                  entity_id: select.joulo_account_ere_jaar
                data:
                  cycle: false
    - type: custom:mushroom-chips-card
      alignment: end
      chips:
        - type: template
          entity: sensor.joulo_account_ere_gekozen_jaar_energie
          icon: mdi:ev-station
          icon_color: cyan
          content: >-
            {{ states(entity) | round(0) | int ~ ' kWh' if has_value(entity) else '–' }}
          tap_action:
            action: more-info
        - type: template
          entity: sensor.joulo_account_ere_gekozen_jaar_gemiddelde_prijs
          icon: mdi:currency-eur
          icon_color: green
          content: >-
            {{ states(entity) | round(3) ~ ' EUR/ERE' if has_value(entity) else '–' }}
    # Only shows up when a P1 meter is chosen in the integration's options.
    - type: conditional
      conditions:
        - condition: state
          entity: sensor.joulo_account_ere_gekozen_jaar_nog_in_te_boeken
          state_not:
            - unavailable
            - unknown
      card:
        type: custom:mushroom-template-card
        entity: sensor.joulo_account_ere_gekozen_jaar_nog_in_te_boeken
        icon: mdi:transmission-tower-import
        icon_color: "{{ 'red' if states(entity) | float(0) < 0 else 'green' }}"
        primary: >-
          {% set left = states(entity) | float(0) %}
          {% set kwh = '{:,.0f}'.format(left | abs) | replace(',', '.') %}
          {{ 'Nog ' ~ kwh ~ ' kWh in te boeken' if left >= 0 else kwh ~ ' kWh meer geladen dan import' }}
        secondary: >-
          van {{ '{:,.0f}'.format(states('sensor.joulo_account_ere_gekozen_jaar_import_van_het_net') | float(0)) | replace(',', '.') }} kWh import van het net
        tap_action:
          action: more-info
        card_mod:
          style: |
            ha-card {
              background: transparent;
              border: none;
              box-shadow: none;
            }
    - type: grid
      columns: 2
      square: false
      cards:
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_gekozen_jaar_uitbetaald
          name: Uitbetaald
          icon: mdi:cash-check
          icon_color: green
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: &tile
            style: |
              ha-card {
                background: transparent;
                border: none;
                box-shadow: none;
              }
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_gekozen_jaar_nog_te_ontvangen
          name: Te ontvangen
          icon: mdi:cash-clock
          icon_color: orange
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_gekozen_jaar_gereserveerd
          name: Gereserveerd
          icon: mdi:cash-lock
          icon_color: purple
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_gekozen_jaar_nog_te_verkopen
          name: Te verkopen
          icon: mdi:cash-sync
          icon_color: teal
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_gekozen_jaar_in_controle
          name: In controle
          icon: mdi:progress-clock
          icon_color: blue-grey
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_gekozen_jaar_verwachte_opbrengst
          name: Verwacht
          icon: mdi:chart-line
          icon_color: blue
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
    - type: custom:apexcharts-card
      card_mod:
        style: |
          ha-card {
            background: transparent;
            border: none;
            box-shadow: none;
            padding: 0;
          }
      header:
        show: true
        title: ERE's per maand
        show_states: true
        colorize_states: true
      # The chart always shows January to December; data_generator puts the months
      # of the selected year on it. The offset centers the bars above their label.
      graph_span: 1y
      span:
        start: year
        offset: -15d
      yaxis:
        - min: 0
          decimals: 0
          apex_config:
            tickAmount: 4
            labels:
              style:
                colors: "#6c7a89"
                fontSize: 10px
      apex_config:
        chart:
          toolbar:
            show: false
        legend:
          show: false
        plotOptions:
          bar:
            borderRadius: 4
            columnWidth: 70%
        grid:
          strokeDashArray: 4
          borderColor: rgba(255, 255, 255, 0.05)
        tooltip:
          x:
            format: MMMM
        xaxis:
          axisBorder:
            show: false
          axisTicks:
            show: false
          labels:
            format: MMM
            hideOverlappingLabels: false
            style:
              colors: "#6c7a89"
              fontSize: 10px
      series:
        - entity: sensor.joulo_account_ere_gekozen_jaar_credits
          type: column
          name: ERE
          unit: ERE
          color: "#00ffb3"
          float_precision: 2
          show:
            in_header: raw
          data_generator: |
            const months = entity.attributes.months || [];
            return Array.from({ length: 12 }, (_, i) => {
              const month = months.find((m) => Number(m.month.slice(5)) === i + 1);
              const start = new Date(new Date().getFullYear(), i, 1);
              return [start.getTime(), month ? month.ere_credits : 0];
            });
```

</details>

<details markdown="1">
<summary><b>🇬🇧 English Home Assistant</b></summary>

```yaml
type: custom:mod-card
card_mod:
  style: |
    ha-card {
      background: #12161a;
      border-radius: 16px;
      border: 1px solid rgba(0, 212, 255, 0.15);
      box-shadow: 0 10px 30px rgba(0, 0, 0, 0.5);
      padding: 16px;
    }
card:
  type: vertical-stack
  cards:
    - type: horizontal-stack
      cards:
        - type: custom:mushroom-title-card
          subtitle: 💶 ERE Revenue
        - type: custom:mushroom-chips-card
          alignment: end
          chips:
            - type: template
              entity: select.joulo_account_ere_year
              icon: mdi:chevron-left
              icon_color: >-
                {{ 'disabled' if states(entity) == state_attr(entity, 'options') | first
                else 'green' }}
              tap_action:
                action: perform-action
                perform_action: select.select_previous
                target:
                  entity_id: select.joulo_account_ere_year
                data:
                  cycle: false
            - type: template
              entity: select.joulo_account_ere_year
              content: "{{ states(entity) }}"
              tap_action:
                action: more-info
            - type: template
              entity: select.joulo_account_ere_year
              icon: mdi:chevron-right
              icon_color: >-
                {{ 'disabled' if states(entity) == state_attr(entity, 'options') | last
                else 'green' }}
              tap_action:
                action: perform-action
                perform_action: select.select_next
                target:
                  entity_id: select.joulo_account_ere_year
                data:
                  cycle: false
    - type: custom:mushroom-chips-card
      alignment: end
      chips:
        - type: template
          entity: sensor.joulo_account_ere_selected_year_energy
          icon: mdi:ev-station
          icon_color: cyan
          content: >-
            {{ states(entity) | round(0) | int ~ ' kWh' if has_value(entity) else '–' }}
          tap_action:
            action: more-info
        - type: template
          entity: sensor.joulo_account_ere_selected_year_average_price
          icon: mdi:currency-eur
          icon_color: green
          content: >-
            {{ states(entity) | round(3) ~ ' EUR/ERE' if has_value(entity) else '–' }}
    # Only shows up when a P1 meter is chosen in the integration's options.
    - type: conditional
      conditions:
        - condition: state
          entity: sensor.joulo_account_ere_selected_year_claimable_energy_left
          state_not:
            - unavailable
            - unknown
      card:
        type: custom:mushroom-template-card
        entity: sensor.joulo_account_ere_selected_year_claimable_energy_left
        icon: mdi:transmission-tower-import
        icon_color: "{{ 'red' if states(entity) | float(0) < 0 else 'green' }}"
        primary: >-
          {% set left = states(entity) | float(0) %}
          {% set kwh = '{:,.0f}'.format(left | abs) %}
          {{ kwh ~ ' kWh left to claim' if left >= 0 else kwh ~ ' kWh charged above import' }}
        secondary: >-
          of {{ '{:,.0f}'.format(states('sensor.joulo_account_ere_selected_year_grid_import') | float(0)) }} kWh imported from the grid
        tap_action:
          action: more-info
        card_mod:
          style: |
            ha-card {
              background: transparent;
              border: none;
              box-shadow: none;
            }
    - type: grid
      columns: 2
      square: false
      cards:
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_selected_year_paid_out
          name: Paid out
          icon: mdi:cash-check
          icon_color: green
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: &tile
            style: |
              ha-card {
                background: transparent;
                border: none;
                box-shadow: none;
              }
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_selected_year_payable
          name: Payable
          icon: mdi:cash-clock
          icon_color: orange
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_selected_year_reserved
          name: Reserved
          icon: mdi:cash-lock
          icon_color: purple
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_selected_year_unsold
          name: To be sold
          icon: mdi:cash-sync
          icon_color: teal
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_selected_year_in_review
          name: In review
          icon: mdi:progress-clock
          icon_color: blue-grey
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
        - type: custom:mushroom-entity-card
          entity: sensor.joulo_account_ere_selected_year_expected_revenue
          name: Expected
          icon: mdi:chart-line
          icon_color: blue
          layout: vertical
          primary_info: state
          secondary_info: name
          card_mod: *tile
    - type: custom:apexcharts-card
      card_mod:
        style: |
          ha-card {
            background: transparent;
            border: none;
            box-shadow: none;
            padding: 0;
          }
      header:
        show: true
        title: EREs per month
        show_states: true
        colorize_states: true
      # The chart always shows January to December; data_generator puts the months
      # of the selected year on it. The offset centers the bars above their label.
      graph_span: 1y
      span:
        start: year
        offset: -15d
      yaxis:
        - min: 0
          decimals: 0
          apex_config:
            tickAmount: 4
            labels:
              style:
                colors: "#6c7a89"
                fontSize: 10px
      apex_config:
        chart:
          toolbar:
            show: false
        legend:
          show: false
        plotOptions:
          bar:
            borderRadius: 4
            columnWidth: 70%
        grid:
          strokeDashArray: 4
          borderColor: rgba(255, 255, 255, 0.05)
        tooltip:
          x:
            format: MMMM
        xaxis:
          axisBorder:
            show: false
          axisTicks:
            show: false
          labels:
            format: MMM
            hideOverlappingLabels: false
            style:
              colors: "#6c7a89"
              fontSize: 10px
      series:
        - entity: sensor.joulo_account_ere_selected_year_credits
          type: column
          name: ERE
          unit: ERE
          color: "#00ffb3"
          float_precision: 2
          show:
            in_header: raw
          data_generator: |
            const months = entity.attributes.months || [];
            return Array.from({ length: 12 }, (_, i) => {
              const month = months.find((m) => Number(m.month.slice(5)) === i + 1);
              const start = new Date(new Date().getFullYear(), i, 1);
              return [start.getTime(), month ? month.ere_credits : 0];
            });
```

</details>

<!-- {% endraw %} -->

Home Assistant derives entity IDs from the language it was set to when the entities
were first created. If the card reports entities that can't be found, try the other
block, or look up the actual IDs on the "Joulo account" device under Settings →
Devices & services → Joulo.

## Configuration

Both are available on an already-added entry from Settings → Devices & services → Joulo,
no need to remove and re-add:

- **⋮ → Reconfigure** — swap in a new personal API token (e.g. after rotating it in the
  Joulo dashboard) without recreating the entry or losing entity history.
- **⋮ → Configure** (options) — tune the poll interval (in seconds) for each of the four
  endpoints (chargers, energy, ERE position, sessions) independently. Changing a value
  reloads the entry immediately with the new intervals.

If the Joulo API rejects the stored token (401/403, e.g. because it was revoked or
expired), Home Assistant shows a **Reauthentication required** notification under
Settings → Devices & services. Click it, paste a new personal API token, and the
entry reloads with the new token — no need to remove and re-add the integration.

## Installation

### Via HACS

1. HACS → Integrations → ⋮ → Custom repositories → add this repo URL, category "Integration".
2. Install "Joulo", restart Home Assistant.
3. Settings → Devices & services → Add integration → "Joulo".
4. Paste a personal API token from the Joulo dashboard (Settings → API → Activate).

### Manual

Copy `custom_components/joulo` into your Home Assistant `config/custom_components/`
directory and restart.

## Development

This repo is set up to be opened in VS Code's Dev Containers using Docker Desktop —
it builds a container with a "fake" Home Assistant instance for testing the
integration live, following the same pattern as the official
[integration blueprint](https://github.com/ludeeus/integration_blueprint).

1. Install the [Dev Containers](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers)
   VS Code extension (Docker Desktop must be running).
2. Open this folder in VS Code → "Reopen in Container" when prompted.
3. Wait for `scripts/setup` to finish installing Home Assistant + test deps.
4. Run the **"Run Home Assistant"** task (Terminal → Run Task…), or from a
   container terminal: `bash scripts/develop`.
5. Open http://localhost:8123, complete onboarding, then add the "Joulo"
   integration and enter a real API token to test against the live API.

`custom_components/joulo` is symlinked into `config/custom_components`, so
edits are picked up on restart — no rebuild needed. Home Assistant restarts
can be triggered from Developer Tools → YAML, or by re-running the task.

### Tests

```bash
pytest tests
```

### Lint

```bash
bash scripts/lint
```

