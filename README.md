# Huckleberry Home Assistant Integration

Home Assistant integration for the Huckleberry baby tracking app.

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Woyken&repository=huckleberry-homeassistant&category=integration)

## Overview

This integration provides real-time baby tracking in Home Assistant by connecting to Huckleberry's Firebase backend using the [`huckleberry-api`](https://pypi.org/project/huckleberry-api/) Python library.

## Features

- 💤 **Sleep Tracking**: Sensors, switches, and automation services
- 🤱 **Nursing Tracking**: Left/right side tracking with switches and services
- 🍼 **Bottle Feeding**: Log bottle feeds with amount and type
- 🤱 **Pumping Tracking**: Track pumping sessions with duration and amount
- 🧸 **Activity Tracking**: Log activities like tummy time, bath, and play
- 🧷 **Diaper Changes**: Log pee, poo, both, or dry checks
- 📏 **Growth Measurements**: Track weight, height, head circumference
- 📅 **Calendar**: Historical events per child in HA's calendar view
- 🔄 **Real-time Sync**: Instant updates via Firebase listeners
- 👶 **Multi-child Support**: Separate devices per child

> **Upgrading from v0.3.x?** See the [Migration Guide](MIGRATION.md) for a full list of breaking changes (renamed services, entity IDs, and removed device actions).

## Installation

### HACS / Marketplace (Recommended)

1. Open **HACS** on Home Assistant 2026.10 or older, or go to **Settings** → **Marketplace** on Home Assistant 2026.11 or newer
2. Search for "Huckleberry Baby Tracker"
3. Click Install
4. Restart Home Assistant

### Manual Installation

1. Copy the `custom_components/huckleberry` folder to your Home Assistant `custom_components` directory
2. Restart Home Assistant

## Configuration

1. Go to **Settings** → **Devices & Services**
2. Click **Add Integration**
3. Search for "Huckleberry"
4. Enter your Huckleberry account email and password
5. Click Submit

## Entities Created

### Per Child:
- **Sensors**:
  - `sensor.{child_name}_sleep` - Sleep status (active, paused, none)
  - `sensor.{child_name}_nursing` - Nursing status (active, paused, none)
  - `sensor.{child_name}_pumping` - Pumping session status (active, paused, none)
  - `sensor.{child_name}_profile` - Child profile information
  - `sensor.{child_name}_growth` - Latest growth measurements
  - `sensor.{child_name}_medication` - Last medication dose (name, amount, units, and notes). Updates from the app and `huckleberry.log_medication`.
  - `sensor.{child_name}_bottle` - Last bottle feeding (time, amount, type)
  - `sensor.{child_name}_solids` - Last solid meal timestamp, with `time`, `foods` as a list of names, optional `notes`, and `reaction` (LOVED/MEH/HATED/ALLERGIC). Updates from the app and `huckleberry.log_solids`.
  - `sensor.{child_name}_diaper` - Last diaper change
  - `sensor.{child_name}_bath`, `_brush_teeth`, `_indoor_play`, `_outdoor_play`, `_screen_time`, `_skin_to_skin`, `_story_time`, `_tummy_time` - Last completed session for each activity, with `time` and `duration`. Modes without a completed session are disabled by default and can be enabled manually.
  - `sensor.{child_name}_activity` - Activity timer status (active, paused, none), with the current mode, start, and end plus the previous mode, start, and duration

- **Switches** (3):
  - `switch.{child_name}_sleep_timer` - Start/stop the sleep timer
  - `switch.{child_name}_nursing_left` - Left side nursing
  - `switch.{child_name}_nursing_right` - Right side nursing

- **Calendar** (1):
  - `calendar.{child_name}_events` - All historical events (sleep, feeds, diapers, potty, health, pumping, activities)

- **Image** (1):
  - `image.{child_name}_picture` - Child profile photo, served through Home Assistant. Unavailable when no photo is set.

### Global:
- `sensor.huckleberry_children` - Number of children

## Services

All services support device selection for easy use in automations:

### Sleep Tracking
- `huckleberry.start_sleep` - Start the sleep timer
- `huckleberry.pause_sleep`
- `huckleberry.resume_sleep`
- `huckleberry.cancel_sleep`
- `huckleberry.complete_sleep` - Complete the sleep timer
- `huckleberry.log_sleep` - Log a finished sleep with its start and end time, without using the sleep timer. Times without a UTC offset are read in Home Assistant's time zone.

### Nursing Tracking
- `huckleberry.start_nursing` - Start nursing
- `huckleberry.pause_nursing`
- `huckleberry.resume_nursing`
- `huckleberry.switch_nursing_side`
- `huckleberry.cancel_nursing`
- `huckleberry.complete_nursing` - Complete nursing

### Bottle Feeding
- `huckleberry.log_bottle` - Log bottle feeding (formula or breastmilk) with amount in oz or ml

### Pumping Tracking
- `huckleberry.log_pump` - Log a pumping session with total amount and duration

### Solid Food Tracking
- `huckleberry.log_solids` - Log a solid food meal with one or more foods, optional notes and reaction (loved, meh, hated, allergic)

### Activity Tracking
- `huckleberry.log_activity` - Log an activity session (bath, brushTeeth, indoorPlay, outdoorPlay, screenTime, skinToSkin, storyTime, tummyTime) with optional start time, duration and notes

### Diaper Changes
- `huckleberry.log_diaper_pee`
- `huckleberry.log_diaper_poo`
- `huckleberry.log_diaper_both`
- `huckleberry.log_diaper_dry`

### Growth Tracking
- `huckleberry.log_growth`

### Temperature Tracking
- `huckleberry.log_temperature` - Log a body-temperature reading in Celsius or Fahrenheit with optional start time and notes

### Medication Tracking
- `huckleberry.log_medication` - Log a medication dose by name in ml, oz, tsp, or drops. An existing medication is reused, otherwise it is created, with optional start time and notes

## Calendar

Each child gets a calendar entity that displays all historical events:

- **💤 Sleep events**: Duration, notes, and any recorded sleep conditions or locations
- **🍼 Feeding events**: Nursing duration with left/right sides, bottle amount and type, or solids foods and reaction, plus notes
- **🩲 Diaper and potty events**: Type, amounts, color, consistency, diaper rash, potty result, and notes
- **🩺 Health events**: Growth measurements with units, medication doses, temperature readings, and notes
- **🍼 Pumping events**: Duration, left/right or total amounts, and notes
- **🧸 Activity events**: Activity type, duration, and notes

The calendar can be added to dashboards and used in automations. Events are automatically fetched when you view the calendar for a specific date range.

### Adding to Dashboard

Add the calendar card to your dashboard:
```yaml
type: calendar
entities:
  - calendar.baby_name_events
```

## Example Automations

### Bedtime Notification
```yaml
automation:
  - alias: "Baby Sleep Started"
    trigger:
      - platform: state
        entity_id: sensor.baby_name_sleep
        to: "active"
    action:
      - service: notify.mobile_app
        data:
          message: "Baby started sleeping"
```

### Feeding Timer Alert
```yaml
automation:
  - alias: "Nursing Duration Alert"
    trigger:
      - platform: state
        entity_id: sensor.baby_name_nursing
        to: "active"
        for:
          minutes: 20
    action:
      - service: notify.mobile_app
        data:
          message: "Baby has been nursing for 20 minutes"
```

### Log Bottle Feeding
```yaml
automation:
  - alias: "Log Bottle at Scheduled Time"
    trigger:
      - platform: time
        at: "09:00:00"
    action:
      - service: huckleberry.log_bottle
        target:
          device_id: YOUR_DEVICE_ID  # Select your child's device
        data:
          amount: 120.0
          bottle_type: Formula
          units: ml
```

Set `start_time` to log a feeding that happened earlier instead of now.

### Log Solid Food Meal
```yaml
automation:
  - alias: "Log Lunch Solids"
    trigger:
      - platform: time
        at: "12:30:00"
    action:
      - service: huckleberry.log_solids
        target:
          device_id: YOUR_DEVICE_ID
        data:
          foods:
            - Banana
            - Yogurt
          notes: Lunch
          reaction: loved
```

### Log Pumping Session
```yaml
automation:
  - alias: "Log Morning Pump"
    trigger:
      - platform: time
        at: "08:00:00"
    action:
      - service: huckleberry.log_pump
        target:
          device_id: YOUR_DEVICE_ID
        data:
          total_amount: 150.0
          duration: 15
          duration_unit: minutes
          units: ml
```

### Log Activity Session
```yaml
automation:
  - alias: "Log Tummy Time"
    trigger:
      - platform: time
        at: "10:30:00"
    action:
      - service: huckleberry.log_activity
        target:
          device_id: YOUR_DEVICE_ID
        data:
          mode: tummyTime
          duration: 300
          notes: Morning play mat session
```

### Log a Nap After the Fact
```yaml
automation:
  - alias: "Log Nap From Helpers"
    trigger:
      - platform: state
        entity_id: input_button.log_nap
    action:
      - service: huckleberry.log_sleep
        target:
          device_id: YOUR_DEVICE_ID
        data:
          start_time: "{{ states('input_datetime.nap_start') }}"
          end_time: "{{ states('input_datetime.nap_end') }}"
          notes: Daycare
```

## Device Actions

Device actions have been removed in v0.4.0. Use HA services instead — they support the same `device_id` selector in the automation editor. See [Services](#services) above and the [Migration Guide](MIGRATION.md).

## Documentation

- **Migration Guide**: See `MIGRATION.md` (upgrading from v0.3.x)

## Development

- `uv sync --dev`
- `uv run ruff check .`
- `uv run ty check`
- `uv run pytest`

## Requirements

- Home Assistant 2026.3 or newer
- Huckleberry account
- `huckleberry-api>=0.2.2` (automatically installed)

## Support

For issues, questions, or feature requests, please open an issue on GitHub.

## Related Projects

- [huckleberry-api](https://github.com/Woyken/py-huckleberry-api) - Python API library used by this integration

## Disclaimer

This is an unofficial, community-developed integration. Not affiliated with, endorsed by, or connected to Huckleberry Labs Inc.

## License

MIT License
