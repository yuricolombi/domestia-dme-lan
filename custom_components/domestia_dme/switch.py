"""Plateforme interrupteur pour l'intégration Domestia DME-LAN."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from . import DOMAIN, SIGNAL_STATE_UPDATED
from .dme_lan import DomestiaDME

_LOGGER = logging.getLogger(__name__)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
  """Crée les entités interrupteur à partir des sorties switch/virtual de config.json."""
  if discovery_info is None:
    return

  dme: DomestiaDME = hass.data[DOMAIN]["dme"]
  entities: list[DomestiaSwitch] = []

  for out_id, cfg in sorted(dme.output_configs.items()):
    entity_type = cfg.get("entity_type")
    if entity_type not in ("switch", "virtual"):
      continue
    entities.append(DomestiaSwitch(dme, out_id, cfg))

  _LOGGER.debug(
      "Domestia switches créés : %s", [e.unique_id for e in entities]
  )
  async_add_entities(entities)


class DomestiaSwitch(SwitchEntity):
  """Représentation d'une sortie tout-ou-rien ou virtuelle Domestia DME-LAN."""

  _attr_should_poll = False

  def __init__(
      self, dme: DomestiaDME, output_id: int, cfg: dict[str, Any]
  ) -> None:
    self._dme = dme
    self._output_id = output_id
    self._is_virtual = cfg.get("entity_type") == "virtual" or bool(
        cfg.get("virtual", False)
    )

    self._attr_name = cfg.get("name", f"Domestia Switch {output_id}")
    self._attr_unique_id = f"{DOMAIN}_switch_{output_id}"

    # Aucune pièce associée pour les interrupteurs virtuels
    if self._is_virtual:
      self._attr_icon = "mdi:gesture-tap-button"
      self._attr_extra_state_attributes = {"virtual": True}

  async def async_added_to_hass(self) -> None:
    """Abonne l'entité aux notifications de changement d'état du DME-LAN."""
    await super().async_added_to_hass()
    self.async_on_remove(
        async_dispatcher_connect(
            self.hass, SIGNAL_STATE_UPDATED, self._handle_state_update
        )
    )

  @callback
  def _handle_state_update(self, changed_ids: set[int]) -> None:
    """Met à jour l'état Home Assistant si cette sortie a changé."""
    if self._output_id in changed_ids:
      self.async_write_ha_state()

  @property
  def is_on(self) -> bool:
    return bool(self._dme.states.get(self._output_id, False))

  async def async_turn_on(self, **kwargs: Any) -> None:
    if not self.is_on:
      await self.hass.async_add_executor_job(
          self._dme.toggle_output, self._output_id
      )
    self.async_write_ha_state()

  async def async_turn_off(self, **kwargs: Any) -> None:
    if self.is_on:
      await self.hass.async_add_executor_job(
          self._dme.toggle_output, self._output_id
      )
    self.async_write_ha_state()
