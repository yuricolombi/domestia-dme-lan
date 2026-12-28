# Custom Home Assistant integration for **Domestia DME-LAN** controllers over local TCP

Custom Home Assistant integration for **Domestia DME-LAN** controllers over local TCP
(port `52001`). It is based on the (limited) public Domestia documentation, and on
measurements made on a real installation. It only manages **lights** (including
dimmers) and **outlets**, plus **virtual outputs** used to detect wall push buttons.
Shutters, thermostats and RGB outputs are not supported.

## Firmware version
This integration has been tested with the 4.20 firmware verson of DME-LAN.

## Features

- Local TCP, no cloud. A **single persistent connection** is used (the controller
  accepts about 3 simultaneous connections, shared with Home Manager and the Domestia
  app) and all accesses are serialized.
- State polling with `ATRRELAIS` (`0x3C`), every `poll_interval` seconds (default
  `0.3`). One poll takes about 30 ms. The state shown in Home Assistant is always the
  one read back from the controller after each command.
- `light` (dimmable and non-dimmable), `switch` and `virtual` entities.
- Entities become `unavailable` when the controller is unreachable, and recover by
  themselves.
- A standard integration entry: reload without restarting, one device per output.
- Commands are checked: the controller answers `OK` or `NOK`; a `NOK` is reported as an
  error in Home Assistant instead of being ignored.

## Installation

1. Copy `custom_components/domestia_dme` into `<config>/custom_components/`
   (or add this repository to HACS as a custom repository).
2. Copy `domestia_dme.example.json` to `<config>/domestia_dme.json` and edit it
   (see below). Use Domestia Home Manager to check the output numbers.
3. Restart Home Assistant, then create the integration in one of two ways:
   - add this line to `configuration.yaml` and restart again: the integration entry is
     then created automatically (the line can be removed afterwards);
   - or go to **Settings > Devices & services > Add integration > Domestia DME-LAN**.

The configuration file is searched in this order: `<config>/domestia_dme.json`,
`<config>/config.json`, then the integration folder. Prefer the first one: a file
placed inside the integration folder is overwritten by updates.

```yaml
domestia_dme:
```

### After editing `domestia_dme.json`

Reload the integration (**Settings > Devices & services > Domestia DME-LAN > three
dots > Reload**): no restart is needed.

### Upgrading from 0.2.x (YAML only)

Entity IDs and unique IDs are unchanged, so entities, history and automations are
kept. On the first start the `domestia_dme:` line creates the integration entry
automatically. Areas follow Home Assistant's rule (an area belongs to the device, the
entity inherits it): an area previously stored on an entity is moved to its device once,
and the `area` key of the JSON file is only used when a device is created. If you see duplicated entities
(`..._2`), delete the orphaned ones in **Settings > Devices & services > Entities**.

## Configuration file

`controller`:

| Key | Default | Description |
|---|---|---|
| `host` | *(required)* | Controller IP address |
| `port` | `52001` | TCP port |
| `poll_interval` | `0.3` | Seconds between two polls (minimum `0.1`) |

Each item of `outputs`:

| Key | Description |
|---|---|
| `id` | Output number, `1` to `192` (as in Home Manager) |
| `name` | Entity name |
| `area` | Suggested area (optional) |
| `entity_type` | `light`, `switch` or `virtual` |
| `dimmer_profile` | Lights only: `non_dimmable` (default), `standard` or `hysteresis` |
| `min_on`, `min_dim` | `hysteresis` only: minimum % to ignite (default `11`) / to stay lit (default `9`) |

Only declare the outputs you actually use: the controller also reports unused outputs
as active, so they cannot be told apart automatically.

### Dimmer profiles

- `non_dimmable`: on/off only. Brightness commands are never sent.
- `standard`: linear `0..100 %` to the controller's `0..64` scale.
- `hysteresis`: some loads need a higher minimum level to ignite (`min_on`) than to
  stay lit (`min_dim`).

Dimming commands (`ATCDIM`) are only accepted by the controller for outputs
`13` to `192`; other outputs are treated as `non_dimmable` (a warning is logged).
Turning a dimmer on without a brightness restores its previous level (`ATRLON`).

### Virtual outputs

In Home Manager, a wall push button is programmed to **set** an otherwise unused output
to a fixed state (ON or OFF), never to toggle it. Declare that output with
`entity_type: "virtual"`: it appears as a switch.

The output behaves like a latch: pressing the button again while it is already in the
"pressed" state changes nothing, so **Home Assistant must re-arm it** after each
detection. Until it is re-armed, further presses are invisible.

- Button sets the output to **ON** (example: `IV3`): trigger on `to: "on"`, then turn the
  switch **off** to re-arm.
- Button sets the output to **OFF** (example: `IV1`): trigger on `to: "off"`, then turn
  the switch **on** to re-arm.

Re-arm as the first action of the automation:

```yaml
automation:
  - alias: IV3 pressed
    trigger:
      - platform: state
        entity_id: switch.iv3
        to: "on"
    action:
      - service: switch.turn_off      # re-arm first
        target:
          entity_id: switch.iv3
      - service: script.turn_everything_off
```

A press is detected within `poll_interval` (default 0.3 s); the controller does not
push events by itself, so polling is required. If the output is already in the
"pressed" state when Home Assistant starts (button pressed while it was down), it is
reported in that state: re-arm it manually or from a start-up automation.

A press detection could be used for other purposes than the light management (e.g. stopping an alarm).

## Protocol notes (verified on hardware)

- Frame: `FF 00 <len_hi> <len_lo> <cmd> <params...> <CRC>`, CRC = sum of the bytes from
  `<cmd>`, modulo 256.
- `ATRRELAIS` reply: 195 bytes = `FF 00 C0` + 192 values (output `N` at index `N + 2`),
  no CRC. Dimmers report `0..64`; non-dimmable outputs report `0` or `1`.
- Commands (`ATTRL`, `ATRLON`, `ATRLOFF`, `ATCDIM`) answer the ASCII text `OK` or `NOK`.
- The controller echoes one extra byte appended after the CRC (undocumented, unused).
- The controller never pushes data by itself (checked while pressing wall buttons), so
  polling is required.
- An idle connection is closed by the controller after 30 s (confirmed on two runs).
  With the default polling the connection is never idle, and the client reconnects
  transparently if it is closed anyway.

## Scripts

`scripts/` contains tools that run without Home Assistant (Python 3.10+, no dependency):

- `main.py`: interactive console. `test_client.py`: validates the client on your
  controller (`--write ID`, `--watch N`).
- `check_atrrelais_offset.py`, `test_dimmers.py`, `test_virtual.py`,
  `probe_connection.py`, `probe_discovery.py`: protocol checks used to validate this
  integration. Use `DME_HOST` / `DME_PORT` to override the address.

## Troubleshooting

- **Entities unavailable**: check IP, port and that the controller is in RUN mode
  (otherwise commands answer `NOK`). Too many other clients connected can also cause
  refused connections.
- **Entities not created**: check the Home Assistant log for configuration warnings
  (unknown output number, duplicate id, invalid profile).
- **Integration shown as "Setup error"**: `domestia_dme.json` is missing or invalid
  (`controller.host` is required); fix it and reload the integration.

## Credits and license

Thanks to Domestia for the public protocol documentation. MIT License.
