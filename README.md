# Domestia DME-LAN for Home Assistant

Custom Home Assistant integration for **Domestia DME-LAN** controllers over local TCP (`52001` by default). This is based on a public (so: limited) documentation provided by Domestia (thanks !). This integration is light: it manages only the lamps and the outlets (I don't have anything else managed by my own installation). 

## Features

- Direct local TCP communication with the Domestia DME-LAN controller (no cloud dependency).
- Supports `light` (dimmable and non-dimmable), `switch`, and `virtual` entities configured via `config.json`.
- Periodic state polling using `ATRRELAIS` (`0x3C`) with `0..64` raw dimmer level mapping.
- Dimmer profiles (`standard`, `hysteresis`, `non_dimmable`) to handle hardware thresholds and prevent unintended dimming on relay/non-dimmable channels.

## Design Notes: Why `virtual` and `hysteresis` Exist

### Why `virtual` Entities Exist
In Domestia installations, some addresses or channels do not represent physical relay or dimmer outputs exposed as standard lights/switches, or they are used as logical/virtual triggers and scenes. Mapping them to `entity_type: "virtual"` exposes them cleanly in Home Assistant without assuming dimmer capabilities or physical dimming behavior. They are used to detect when a switch has been operated —for example, to trigger an "all off" scenario. It is then easy to define a script in Home Assistant to turn devices on or off that are not managed via Domestia (such as Philips Hue lights, a soundbar, an air conditioner, etc.). Naturally, these virtual switches must be defined within Domestia using Home Manager.

### Why the `hysteresis` Dimmer Profile Exists
Some dimmable loads and dimmer channels require a higher minimum level to reliably turn on (`min_on`) than to stay lit once already on (`min_dim`), or behave non-linearly at low brightness levels:
- `min_on` (default `11`%): minimum brightness threshold when turning a light on from `OFF` so the load ignites reliably.
- `min_dim` (default `9`%): minimum brightness floor once the light is already `ON` so low-level dimming remains stable without dropping out.
- `standard`: linear `0..100%` to `0..64` Domestia level scaling.
- `non_dimmable`: treats the light as on/off only and blocks `ATCDIM` dimming commands.

## Installation

1. Clone or download this repository from GitHub:
   ```bash
   git clone [https://github.com/](https://github.com/)<your-username>/<your-repo>.git
2. Copy custom_components/domestia_dme into your Home Assistant config/custom_components/ directory:
   <config>/custom_components/domestia_dme/
3. Create a config.json based on config.example.json and copy it to custom_components/domestia_dme/config.json inside Home Assistant. Use Home Manager to check the output numbers if needed.
4. Add a domestia_dme: entry to your configuration.yaml, then verify your configuration and restart Home Assistant.
