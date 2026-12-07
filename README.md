# Kasa KE100 (Cloud) for Home Assistant

Control TP-Link Kasa KE100 radiator thermostats through the TP-Link cloud. The KH100 hub does not have to be on the same network as Home Assistant, so this works for a second home or a relative's flat. On the same network, use the built-in TP-Link Smart Home integration instead.

## What you get

For each KE100:

- a climate entity with current temperature, setpoint, and whether it is heating
- a temperature sensor
- a battery sensor

For each KH100 hub:

- a button for every scene in the Kasa app that only sets thermostat temperatures
- a sensor showing which of these scenes matches the current setpoints

Values update every three minutes. A new setpoint usually reaches the thermostat within a minute.

## Requirements

- KE100 thermostats paired to a KH100 hub
- the Kasa account the hub belongs to
- Home Assistant 2026.12 or newer

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=lackas&repository=ha-kasa-ke100&category=integration)

Or copy `custom_components/kasa_ke100` into your `custom_components` folder and restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Setup

Add **Kasa KE100 (Cloud)** under Settings > Devices & services and log in with the Kasa account. The optional name prefix goes in front of every device name.

## Limitations

- Only the setpoint can be changed and scenes started. Off, frost protection, schedules, and boost stay in the Kasa app.
- While frost protection is on, a new setpoint is refused.
- TP-Link sends a security email on every login. The integration logs in once during setup and again only when the session expires.
- If TP-Link asks for email verification, Home Assistant shows a field for the code during setup.
- Your Kasa password is stored in Home Assistant to renew the session.
- The integration uses the unofficial cloud API of the Kasa app, which TP-Link can change at any time.

Not affiliated with TP-Link. Apache License 2.0.
