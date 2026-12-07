# Kasa KE100 (Cloud) for Home Assistant

Custom integration that controls TP-Link Kasa KE100 radiator thermostats paired to a KH100 hub through the TP-Link cloud. It needs no access to the local network of the hub, which makes it useful for homes you look after remotely. For thermostats on your own network, the built-in TP-Link Smart Home integration is the better choice.

Each KE100 becomes a climate entity (setpoint, measured temperature, heating state) with a temperature and a battery sensor. The integration polls the cloud every three minutes.

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=lackas&repository=ha-kasa-ke100&category=integration)

Open the repository in the Marketplace of your Home Assistant with the badge above and install it, or copy `custom_components/kasa_ke100` into the `custom_components` folder of your configuration and restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Setup

Add the integration under Settings > Devices & services and log in with the Kasa account that owns the hub. The optional name prefix is put in front of every device name, which keeps entity IDs apart from the rooms of your own home.

## Limitations

Only the setpoint can be changed. Off, frost protection, schedules, and boost stay in the Kasa app. A setpoint is refused while frost protection is on, because the write would switch it off.

TP-Link sends the account a security email on every login. The integration logs in once during setup and again only when the cloud reports the token as expired, at most once an hour. The password is stored in the config entry for that purpose.

The cloud API is not documented by TP-Link. It was reconstructed from the Kasa Android app for interoperability and may change without notice. This project is not affiliated with or endorsed by TP-Link. Kasa and TP-Link are trademarks of their owners.

## License

Apache License 2.0, see `LICENSE`.
