# LaMetric My Data DIY for Home Assistant

Show Home Assistant readings on your LaMetric using the **My Data DIY** app.
For example, show solar production for four seconds, battery level for
three seconds, then the current time. All three share **one Poll URL**.

- A **display** is one reading or the clock.
- A **sequence** is a list of up to eight displays that play in order.
  Each sequence has its own Poll URL.

> **Version guide**
> This README covers the v0.6.0b3 beta with the **My displays** editor.
> For stable installations, see the [stable instructions](https://github.com/sgoelz/ha-lametric-mydata-diy/blob/main/README.md).

## Upgrading an existing installation

Back up Home Assistant, install the beta, restart Home Assistant and reload
your browser. Keep your integration entries and their display settings.

- **From v0.4.0 or v0.6.0b2** keep your existing Poll URL. If Beta 2
  lost your manually entered Home Assistant address, enter it again in
  **Sequence settings → Configure delivery**, then save the sequence.
- **From v0.6.0b1 or an older file-based release** replace each Poll URL
  once. Open **LaMetric** in the sidebar as an administrator, select the
  sequence and choose **Copy Poll URL**. Paste it into **My Data DIY → Poll URL**
  in the LaMetric app and verify that the clock receives fresh readings.
- **From authenticated HTTP mode** update any local clients to the new URL.
  The old endpoint is retired. The new URL grants read access on the local
  network without signing in. Keep it private.

**Check Settings → Repairs for old file paths.** Files such as
`/config/www/lametric/my_data_diy.json` may still expose the last readings
through `/local/`. After verifying the new feed, manually remove only obsolete
feed files. The integration leaves existing files untouched.

## Installation

### Install through HACS

1. Open **HACS** in the Home Assistant sidebar.
2. Search for **LaMetric My Data DIY** and open the integration.
3. Select **Download** and choose `v0.6.0b3` if available. If the beta
   is missing from the list, use the manual instructions below.
4. Restart Home Assistant and reload your browser.
5. For a new installation, continue with [First setup](#first-setup).
   If you already have a sequence, follow the [upgrade instructions](#upgrading-an-existing-installation).

### Manual installation or beta upgrade

Download the beta ZIP from the [release list](https://github.com/sgoelz/ha-lametric-mydata-diy/releases)
if available, or use the locally built `lametric-0.6.0b3.zip`,
and extract it. Copy the complete `lametric_mydata_diy` folder into your
Home Assistant `custom_components` directory. If upgrading, replace the
previous integration folder. Check that `manifest.json` and `panel.js`
sit directly inside `/config/custom_components/lametric_mydata_diy/`.
Restart Home Assistant and reload the browser.

## First setup

These steps use the labels in the 0.6.0b3 setup dialog.

1. Open **Settings → Devices & services → Add integration** and search for
   **LaMetric My Data DIY**. This creates your first sequence.
2. Select the values to show. Choose **Add current time** to include a clock.
   Home Assistant suggests formats and icons based on sensor units and device classes.
3. Choose **Connect LaMetric**. Check the sequence name and local Home
   Assistant address, including the port. If detection fails, enter only the
   local origin, for example `http://homeassistant.local:8123`.
4. Review the generated URL and choose **Save**.

### Which address goes into the LaMetric app?

Select the saved sequence and choose **Copy Poll URL**. Paste the entire URL
into **My Data DIY → Poll URL** and set the poll interval. An example is
`http://homeassistant.local:8123/api/webhook/<generated-id>`. Use your own
generated URL. The sequence name is just a label inside Home Assistant.

If your browser blocks clipboard access, the editor selects the URL for
manual copying. You can also view it using the gear beside the copy button.

**Duration** controls how long a reading stays on screen. **Poll interval**
controls how often the device fetches the sequence. Home Assistant updates
the feed when a sensor changes and every minute for the clock.

## Edit a sequence

In **0.6.0b3**, open **LaMetric** in the Home Assistant sidebar and select
a sequence by name. Administrators can also open `/lametric-displays` directly.

| What you want to do | Where to go |
| --- | --- |
| Add battery level to the same clock | **Add display** → find your battery sensor |
| Change a reading | Select its row, then choose the source, duration and format |
| Move a reading | Drag the row or use the up and down arrows |
| Hide zero values or add a unit | **Text and visibility** |
| Copy the Poll URL | **Copy Poll URL**, then paste it into **My Data DIY → Poll URL** |
| View the URL or edit the local address | Open **Sequence settings** using the gear next to the copy button |
| Set up a separate rotation with its own URL | **Create another sequence** → name it → **Start sequence** |

The preview updates as you edit. You can preview a hidden reading and its
icon while the clock skips it. The editor explains why it is hidden.

**Reset display** restores the selected
row's initial settings. **Discard** drops the entire draft. **Save** publishes
the sequence. Save before reloading the browser. If another window saved
first, reload to get the latest settings before reapplying your edits.

For a new sequence, add at least one display, then choose **Save**.
Review the connection, select **Save and publish** and copy the new Poll URL
into My Data DIY. Adding a display to an existing sequence keeps its URL.

### Search for an icon

1. Select a display and choose **Browse icons**.
2. Type a keyword such as `solar` or `battery`. Matching images appear as you type.
3. Choose an image to see it next to the current reading. Select **Save**
   when the sequence looks right.

For a known icon, enter its **Icon ID** directly. Use **No icon** for text
alone. The clock uses its default icon when its ID is `0`.

### Preview an existing icon

- **Load original icon from LaMetric** fetches a single preview.
- **Automatically load original icons from LaMetric** fetches missing previews
  as you select readings. Enable this once in each browser if you want to see
  saved icons without reopening the gallery.
- The browser stores this preference and up to 64 preview images per user.
  Uncached images require an internet connection. The sidebar plays animated
  icons in the gallery and preview unless your
  system requests reduced motion. The native dialog uses a still image.
  A failed preview leaves the configured ID intact.

Home Assistant fetches up to 2,000 popular icon names when you open the
gallery. It requests thumbnails by numeric ID. LaMetric sees the requesting
server's IP address. Search terms and readings stay local. For other IDs,
visit the [LaMetric gallery](https://developer.lametric.com/icons).

## Native Home Assistant dialog

The **Configure** dialog remains available alongside the beta panel.
The following steps describe that dialog.

### Change a display

Configure opens the existing rotation directly. Add or remove readings,
edit individual rows and choose Save changes. Closing the dialog before
saving discards the draft. Connection and URL shows the address and lets you
change the name or local Home Assistant address.
If another dialog saves first, reopen the feed to work with the latest settings.
Switching a source keeps the chosen format, icon and suffix. Check that the unit
still fits the new reading. The text below the example shows the complete value.

### Format a price and change its position

Open the reading and choose **Number · 27.43** for two
decimal places. Enter `ct` under **Visibility and extra text** as the suffix if the sensor already reports cents.
The suffix labels the value without converting units. Choose zero to three
decimal places, or keep **As reported by the sensor** to preserve the original text.

Under **Order on the LaMetric**, select **Move up**, **Move down** or a specific slot.
Check the new order in the rotation before saving. Duration, icon, source,
format, affixes and hiding rules move together.

### Preview an icon in the native dialog

The editor draws an example locally when opened and after **Next**.
The examples illustrate common symbols. Custom symbols show their number.
The image is a snapshot and long text may be shortened in the illustration.
The feed keeps the full value.

Choose a named icon or select **Enter custom icon number** and enter an ID
from the [LaMetric gallery](https://developer.lametric.com/icons) on the next screen.
To see the original, select **Load original icon from LaMetric** in the preview.
Home Assistant requests
the thumbnail from developer.lametric.com for that ID, with no entity data.
The gallery sees the requesting server's IP address. This opt-in preview
enlarges the first frame of an 8 × 8 thumbnail. A missing image or offline
gallery does not invalidate your ID. Use 0 for text without an icon on
regular readings.

## Display formats and icon examples

- a power sensor + icon `27464` + `power`
- a battery percentage sensor + icon `389` + `percent`
- an energy sensor + icon `7959` + `energy`
- a temperature sensor + icon `2056` + `temperature`
- a voltage sensor + icon `603` + `voltage`
- no entity + icon `7645` + `time`

The `energy` formatter reads the entity unit and scales supported values automatically between
`mWh`, `Wh`, `kWh`, `MWh` and `GWh`. SI prefixes are case sensitive.

The `temperature`, `voltage`, and `current` formatters read the entity unit automatically and
render compact values such as `35.1°C`, `422.1V`, or `200mA`.

- `temperature` supports `°C` and `°F`
- `voltage` supports `V`, `mV` and `MV`
- `current` supports `A`, `mA` and `MA`

Each frame can also be hidden automatically when the source value is `0`, empty, or unavailable.
This is useful for values that should disappear entirely from the rotation instead of showing
`0W` or `--`.

The `time` formatter renders the current Home Assistant system time in `HH:MM`.

Choose Add current time to include a clock.

- no entity is required
- the feed refreshes automatically every minute
- the default clock icon is `7645`
- if a time frame is saved with icon `0`, the integration falls back to the default clock icon

Existing time frames continue to work.

## Local delivery and privacy

Each sequence has a separate random [Home Assistant webhook](https://www.home-assistant.io/triggers/webhook/).
Home Assistant serves the latest JSON from memory on local GET requests and
sets `Cache-Control: no-store`. Keep the clock on the same trusted network.
Anyone with local access and the URL can read the values. Do not expose the
webhook through a public proxy or include its URL in screenshots or bug reports.

## Editing older sequences in Beta 3

- Empty source slots stay hidden on the clock. You can edit other readings
  without first filling or deleting those slots.
- A saved duration above 10 seconds appears alongside the usual choices.
  You can keep it or shorten it. Once you save a shorter duration, the
  standard range of 1 to 10 seconds applies.
- Disabled sequences are hidden in the editor. Re-enable the integration
  entry in Home Assistant and reload the editor to see it again.

## Troubleshooting

**LaMetric is missing from the sidebar.** Check that you installed the
panel beta, signed in as an administrator and set up at least one sequence.
After an upgrade, restart Home Assistant and reload the page.

**The preview changed but the clock still shows the old value.** Save the
sequence, check the URL in **Sequence settings** against the app's Poll URL and
wait for the next poll. The preview shows the Home Assistant value and
cannot confirm what the physical clock is showing.

Power frames convert W, kW, MW and mW. Unitless values are treated as watts.
Missing or invalid power readings show `--` unless hidden.

If the display lags, check the source sensor, then download diagnostics from
the integration entry. Timestamps cover changes observed since setup, successful
publication and the last local webhook request. A request does not confirm
what the device actually displayed. Check the poll interval next to the
poll URL in My Data DIY. A [user reported a five-second setting](https://github.com/sgoelz/ha-lametric-mydata-diy/issues/1#issuecomment-4182280419).

## Local testing

Run `python3 -m unittest discover -s tests` for the standalone tests.
For Home Assistant integration tests use an isolated Python 3.14 environment
with `pytest-homeassistant-custom-component==0.13.375` and
`home-assistant-frontend==20260930.5`. Run
`python -m pytest --asyncio-mode=auto tests`.

## Refresh the feed manually

Home Assistant normally refreshes the feed automatically. To regenerate all
feeds immediately, run this action in **Developer tools → Actions**.

```yaml
service: lametric_mydata_diy.refresh
data: {}
```

To refresh a single sequence, supply its configuration entry ID.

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
