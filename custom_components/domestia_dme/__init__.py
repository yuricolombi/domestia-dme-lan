"""Initialisation de l'intégration personnalisée Domestia DME-LAN."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from .config_file import load_local_config, resolve_config_path
from .const import (
    CONF_CONTROLLER,
    CONF_HOST,
    CONF_POLL_INTERVAL,
    CONF_PORT,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    MIN_POLL_INTERVAL,
    PLATFORMS,
    SIGNAL_STATE_UPDATED,
)
from .dme_lan import DomestiaDME, DomestiaError

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
  """Importe la ligne `domestia_dme:` de configuration.yaml en entrée de configuration."""
  if DOMAIN in config:
    hass.async_create_task(
        hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_IMPORT}, data={}
        )
    )
  return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
  """Démarre le client DME-LAN depuis le fichier JSON."""
  config_path = await hass.async_add_executor_job(resolve_config_path, hass)
  local_cfg = await hass.async_add_executor_job(load_local_config, config_path)
  if not local_cfg:
    raise ConfigEntryError(
        f"Fichier de configuration introuvable ou invalide : {config_path}"
    )

  ctrl = local_cfg.get(CONF_CONTROLLER, {})
  if not isinstance(ctrl, dict):
    ctrl = {}
  try:
    host = str(ctrl.get(CONF_HOST) or "").strip()
    port = int(ctrl.get(CONF_PORT, DEFAULT_PORT))
    poll_interval = max(
        MIN_POLL_INTERVAL,
        float(ctrl.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)),
    )
  except (TypeError, ValueError) as err:
    raise ConfigEntryError(
        f"Section 'controller' invalide dans {config_path} : {err}"
    ) from err
  if not host:
    raise ConfigEntryError(
        f"controller.host est obligatoire dans {config_path} "
        "(adresse IP du contrôleur)."
    )

  outputs = local_cfg.get("outputs", [])
  if not isinstance(outputs, list):
    raise ConfigEntryError(f"'outputs' doit être une liste dans {config_path}.")

  dme = DomestiaDME(ip=host, tcp_port=port, outputs=outputs)
  if not dme.output_configs:
    raise ConfigEntryError(f"Aucune sortie valide dans {config_path}.")

  entry.async_on_unload(
      dme.add_listener(
          lambda changed: async_dispatcher_send(hass, SIGNAL_STATE_UPDATED, changed)
      )
  )

  # Lecture initiale avant la création des entités : évite de fausses
  # transitions OFF -> ON (et donc de fausses automations) au démarrage.
  try:
    await dme.poll_states()
  except DomestiaError as err:
    _LOGGER.warning(
        "Contrôleur DME-LAN injoignable au démarrage (%s) : entités indisponibles "
        "jusqu'à sa reconnexion automatique.",
        err,
    )

  _LOGGER.info(
      "Surveillance DME-LAN sur %s:%s (intervalle %.2f s).", host, port, poll_interval
  )
  poll_task = hass.async_create_background_task(
      dme.poll_forever(poll_interval), name=f"{DOMAIN}_poll"
  )
  hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
      "dme": dme,
      "poll_task": poll_task,
      "config": local_cfg,
  }

  async def _shutdown(_event: Event) -> None:
    await _async_stop(hass, entry)

  entry.async_on_unload(
      hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _shutdown)
  )

  await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
  return True


async def _async_stop(hass: HomeAssistant, entry: ConfigEntry) -> None:
  """Arrête le sondage puis ferme la connexion (dans cet ordre)."""
  data = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
  if data is None:
    return
  task: asyncio.Task = data["poll_task"]
  # Attendre la fin du sondage avant de fermer : sinon il pourrait rouvrir la connexion.
  task.cancel()
  try:
    await task
  except asyncio.CancelledError:
    pass
  await data["dme"].close()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
  """Décharge l'entrée (rechargement possible depuis l'interface)."""
  if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
    return False
  await _async_stop(hass, entry)
  return True
