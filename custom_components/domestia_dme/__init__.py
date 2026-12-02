"""Initialisation de l'intégration personnalisée Domestia DME-LAN."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import threading
from typing import Any

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.discovery import async_load_platform
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_CONTROLLER,
    CONF_HOST,
    CONF_POLL_INTERVAL,
    CONF_PORT,
    DEFAULT_CONFIG_FILE,
    DEFAULT_HOST,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    PLATFORMS,
)
from .dme_lan import DomestiaDME

_LOGGER = logging.getLogger(__name__)
SIGNAL_STATE_UPDATED = f"{DOMAIN}_state_updated"
FALLBACK_CONFIG_FILENAME = f"{DOMAIN}.json"


def _resolve_config_path(hass: HomeAssistant) -> Path:
  """Recherche la config dans l'intégration, puis domestia_dme.json ou config.json à la racine."""
  module_config = Path(__file__).resolve().parent / DEFAULT_CONFIG_FILE
  if module_config.exists():
    return module_config

  ha_domain_config = Path(hass.config.path(FALLBACK_CONFIG_FILENAME))
  if ha_domain_config.exists():
    return ha_domain_config

  ha_root_config = Path(hass.config.path(DEFAULT_CONFIG_FILE))
  if ha_root_config.exists():
    return ha_root_config

  return ha_domain_config


def _load_local_config(config_path: Path) -> dict[str, Any]:
  """Charge le fichier de configuration JSON de l'intégration."""
  if not config_path.exists():
    _LOGGER.error("Fichier de configuration introuvable : %s", config_path)
    return {}

  try:
    with config_path.open("r", encoding="utf-8") as file_obj:
      data = json.load(file_obj)
  except Exception as err:
    _LOGGER.error(
        "Erreur lors de la lecture de %s : %s", config_path, err
    )
    return {}

  if not isinstance(data, dict):
    _LOGGER.error("Format de configuration invalide dans %s.", config_path)
    return {}

  return data


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
  """Configure l'intégration Domestia DME-LAN depuis le fichier JSON."""
  config_path = _resolve_config_path(hass)
  local_cfg = await hass.async_add_executor_job(_load_local_config, config_path)
  if not local_cfg:
    _LOGGER.error(
        "Démarrage de %s impossible sans fichier de configuration valide.",
        DOMAIN,
    )
    return False

  ctrl = local_cfg.get(CONF_CONTROLLER, {})
  if not isinstance(ctrl, dict):
    ctrl = {}

  host = str(ctrl.get(CONF_HOST, DEFAULT_HOST))
  port = int(ctrl.get(CONF_PORT, DEFAULT_PORT))
  poll_interval = max(
      0.5, float(ctrl.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL))
  )
  outputs = local_cfg.get("outputs", [])

  dme = DomestiaDME(ip=host, tcp_port=port, outputs=outputs)

  def _on_state_changed(changed_ids: set[int]) -> None:
    hass.loop.call_soon_threadsafe(
        async_dispatcher_send, hass, SIGNAL_STATE_UPDATED, changed_ids
    )

  stop_event = threading.Event()
  last_levels: dict[int, int] = dict(dme.levels)

  def _poll_loop() -> None:
    _LOGGER.info(
        "Surveillance DME-LAN démarrée sur %s:%s (intervalle %.1fs).",
        host,
        port,
        poll_interval,
    )
    while not stop_event.is_set():
      try:
        dme.poll_states()
        changed_ids = {
            out_id
            for out_id, lvl in dme.levels.items()
            if last_levels.get(out_id) != lvl
        }
        if changed_ids:
          for out_id in changed_ids:
            last_levels[out_id] = dme.levels[out_id]
          _on_state_changed(changed_ids)
      except Exception as err:
        _LOGGER.debug("Erreur lors du sondage DME-LAN : %s", err)

      stop_event.wait(poll_interval)

    _LOGGER.info("Surveillance DME-LAN arrêtée.")

  poll_thread = threading.Thread(
      target=_poll_loop, name=f"{DOMAIN}_poll", daemon=True
  )

  hass.data[DOMAIN] = {
      "dme": dme,
      "config": local_cfg,
      "stop_event": stop_event,
  }

  async def _start_polling(_event: Event) -> None:
    if not poll_thread.is_alive():
      poll_thread.start()

  async def _stop_polling(_event: Event) -> None:
    stop_event.set()
    if poll_thread.is_alive():
      await hass.async_add_executor_job(poll_thread.join, 2.0)

  hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _start_polling)
  hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _stop_polling)

  for platform in PLATFORMS:
    await async_load_platform(hass, platform, DOMAIN, {}, config)

  return True
