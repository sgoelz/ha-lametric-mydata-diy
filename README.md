# LaMetric My Data DIY for Home Assistant

Generate a LaMetric `My Data DIY` JSON feed directly from Home Assistant entities.

This custom integration lets you configure up to eight rotating LaMetric frames in the Home Assistant UI. Each frame maps one entity to:

- an icon ID
- a duration
- a display format (`power`, `percent`, `energy`, `temperature`, `voltage`, `current`, `time`, `raw`)
- an optional preset for common frame types
- an optional prefix
- an optional suffix

Home Assistant serves each feed directly from memory. It generates a separate
local webhook URL for each entry. You only need to copy it into the LaMetric app.

## Upgrading from a file-based release

**As of v0.4.0, replace each Poll URL once.** Your configured frames and
overrides carry over. Existing `/local/` URLs stop updating and may keep
serving stale values.

1. Back up Home Assistant. Install the stable update and restart Home Assistant.
2. Open **Settings → Devices & services → LaMetric My Data DIY**. Select
   **Configure** for the existing entry to see its new Poll URL. You can close
   the dialog after copying it. Repeat for each entry.
3. In the LaMetric app, open **My Data DIY** and paste the complete URL into
   **Poll URL**. Check that fresh readings arrive after the next poll.
4. **Clean up old files.** Open **Settings → Repairs** for the previous path.
   For example, `www/lametric/my_data_diy.json` means
   `/config/www/lametric/my_data_diy.json`. Check previous custom paths too.
   Verify each file belongs to this integration before removing it. Home
   Assistant [serves files from www without authentication](https://www.home-assistant.io/integrations/http/#hosting-files).
   The integration leaves existing files untouched, so the last readings can
   remain publicly accessible until those files are removed.

The separate v0.6.0b1 preview still uses file output. The instructions here
apply to the stable v0.4.0 release.

## Poll URL and privacy

Open **My Data DIY → Poll URL** on your phone. A typical address has the form
`http://homeassistant.local:8123/api/webhook/<generated-id>`. Use the value
Home Assistant shows you. If only `/api/webhook/…` appears, prepend the local
address and port that your clock can reach. Keep the entire generated path.

- Treat the URL like a password. Avoid posting it in logs, screenshots or issues.
  Anyone with local access and the URL can read the selected values without signing in.
- The [Home Assistant webhook](https://www.home-assistant.io/triggers/webhook/)
  accepts local GET requests only. Keep the clock and Home Assistant on the
  same trusted network. Do not publish the webhook through a reverse proxy.
- A successful poll returns JSON containing `frames`. An empty HTTP 200 response
  can indicate a wrong URL or a request that Home Assistant considers remote.
- The URL survives restarts and settings changes. If a link is exposed, record
  your frame settings, remove the entry to revoke the link and create a new entry.

## Features

- HACS-compatible custom integration
- UI-based configuration via Config Flow
- Two-step config flow with a cleaner separation between general settings and frame details
- Collapsible per-frame sections in setup and options
- One-click frame presets for common LaMetric use cases
- Option flow for later edits
- Multiple feeds via multiple config entries
- Up to 8 frames per feed
- Built-in value formats for `power`, `percent`, `energy`, `temperature`, `voltage`, `current`, `time`, and `raw`
- Dedicated `Use current time` preset per frame
- Iconless text frames by setting icon `0`
- Optional prefixes and suffixes per frame
- Optional per-frame hiding for `0`, empty, or unavailable values
- Automatic refresh on entity state changes
- Automatic minute-based refresh for time frames
- Human-friendly German and English labels in setup and options
- Manual refresh service: `lametric_mydata_diy.refresh`
- One local, read-only webhook per feed with caching disabled

## Installation

[![Open your Home Assistant instance and add this repository inside HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=sgoelz&repository=ha-lametric-mydata-diy&category=integration)

### HACS

1. Add this repository as a custom repository in HACS.
2. Select type `Integration`.
3. Install `LaMetric My Data DIY`.
4. Restart Home Assistant.
5. Go to `Settings -> Devices & Services -> Add Integration`.

### Manual

Copy `custom_components/lametric_mydata_diy` into your Home Assistant `custom_components` folder and restart Home Assistant.

## Configuration

The setup runs in two steps:

1. General settings
   - feed title
   - active frame count
2. Frame settings for the active frames only
   - optional preset
   - current-time toggle
   - entity field
   - icon ID
   - duration
   - format
   - optional hide rule for zero or empty values
   - optional prefix/suffix

Entity fields start empty. Enter your own entity IDs or select the clock.
After saving, copy the generated address into **My Data DIY → Poll URL**
and set the poll interval. You can find it again under **Configure**.

Active frames are controlled by the configured frame count. In the second step, each frame is shown
as its own collapsible section. Setting icon `0` removes the icon and keeps the text for regular
value frames.

Frame presets help fill common combinations quickly. They can prefill icon and format suggestions
for common use cases such as power, battery percentage, energy, temperature, voltage, current, and
clock frames. Presets are apply-on-save helpers: they set the actual frame fields when you save, but
the preset selector itself is not stored and will show `No preset` / `Keine Vorlage` when you reopen
the options. The applied values remain editable afterwards.

You can browse official LaMetric icons in the [LaMetric icon gallery](https://developer.lametric.com/icons).

Example frame combinations:

- a power sensor + icon `27464` + `power`
- a battery percentage sensor + icon `389` + `percent`
- an energy sensor + icon `7959` + `energy`
- a temperature sensor + icon `2056` + `temperature`
- a voltage sensor + icon `603` + `voltage`
- no entity + icon `7645` + `time`

The `energy` formatter reads the entity unit and scales supported values automatically between
`Wh`, `kWh`, `MWh` and `GWh`.

The `temperature`, `voltage`, and `current` formatters read the entity unit automatically and
render compact values such as `35.1°C`, `422.1V`, or `0.2A`.

- `temperature` supports `°C` and `°F`
- `voltage` supports `V` and `mV`
- `current` supports `A` and `mA`

Each frame can also be hidden automatically when the source value is `0`, empty, or unavailable.
This is useful for values that should disappear entirely from the rotation instead of showing
`0W` or `--`.

The `time` formatter renders the current Home Assistant system time in `HH:MM`.

The `Use current time` preset is the simplest way to configure a clock frame:

- no entity is required
- the feed refreshes automatically every minute
- the default clock icon is `7645`
- if a time frame is saved with icon `0`, the integration falls back to the default clock icon

You can also keep using the plain `time` value format if you prefer.

## Service

You can force a refresh manually:

```yaml
service: lametric_mydata_diy.refresh
data: {}
```

Optional:

```yaml
service: lametric_mydata_diy.refresh
data:
  entry_id: YOUR_CONFIG_ENTRY_ID
```

## Output example

```json
{"frames":[
  {"icon":27464,"text":"1.2kW","duration":4000},
  {"icon":389,"text":"59%","duration":3000},
  {"icon":7959,"text":"6.4kWh","duration":3000},
  {"icon":2818,"text":"76%","duration":3000}
]}
```

Clock-frame example:

```json
{"frames":[
  {"text":"11:42","duration":3000,"icon":7645}
]}
```

## Roadmap

- configurable decimal precision for generic numeric values
- diagnostics and repair flow
- richer icon guidance or a lightweight icon picker
