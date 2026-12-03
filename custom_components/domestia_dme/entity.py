"""Entité de base partagée entre light et switch Domestia DME-LAN."""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import DiscoveryInfoType

from . import DOMAIN, SIGNAL_STATE_UPDATED
from .dme_lan import DomestiaDME

_LOGGER = logging.getLogger(__name__)


class DomestiaToggleEntity(Entity):
  """Base commune pour les entités pilotant une sortie (light, switch, virtual)."""

  _attr_should_poll = False

  def __init__(
      self,
      dme: DomestiaDME,
      output_id: int,
      cfg: dict[str, Any],
      platform_prefix: str,
      default_name_prefix: str,
  ) -> None:
    self._dme = dme
    self._output_id = output_id
    self._cfg = cfg
    self._attr_name = cfg.get("name", f"{default_name_prefix} {output_id}")
    self._attr_unique_id = f"{DOMAIN}_{platform_prefix}_{output_id}"
    if cfg.get("area"):
      self._attr_suggested_area = cfg["area"]

  async def async_added_to_hass(self) -> None:
    """Abonne l'entité aux notifications de changement d'état."""
    await super().async_added_to_hass()
    self.async_on_remove(
        async_dispatcher_connect(
            self.hass, SIGNAL_STATE_UPDATED, self._handle_state_update
        )
    )

  @callback
  def _handle_state_update(self, changed_ids: set[int]) -> None:
    """Rafraîchit l'état Home Assistant si cette sortie a changé."""
    if self._output_id in changed_ids:
      self.async_write_ha_state()

  @property
  def is_on(self) -> bool:
    return bool(self._dme.states.get(self._output_id, False))

  async def _async_set_binary_state(self, turn_on: bool) -> None:
    """Active ou désactive la sortie si son état courant diffère."""
    if self.is_on == turn_on:
      _LOGGER.debug(
          "%s (id=%s) déjà à %s, aucune commande envoyée.",
          self._attr_name,
          self._output_id,
          turn_on,
      )
      return

    method = self._dme.set_output_on if turn_on else self._dme.set_output_off
    await self.hass.async_add_executor_job(method, self._output_id)
    self.async_write_ha_state()

  async def async_turn_on(self, **kwargs: Any) -> None:
    await self._async_set_binary_state(True)

  async def async_turn_off(self, **kwargs: Any) -> None:
    await self._async_set_binary_state(False)

  async def async_toggle(self, **kwargs: Any) -> None:
    await self.hass.async_add_executor_job(
        self._dme.toggle_output, self._output_id
    )
    self.async_write_ha_state()


async def async_setup_domestia_platform(
    hass: HomeAssistant,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None,
    entity_cls: type[DomestiaToggleEntity],
    predicate: Callable[[dict[str, Any]], bool],
    label: str,
) -> None:
  """Factorise async_setup_platform pour les plateformes toggle Domestia."""
  if discovery_info is None:
    return

  dme: DomestiaDME = hass.data[DOMAIN]["dme"]
  entities = [
      entity_cls(dme, out_id, cfg)
      for out_id, cfg in sorted(dme.output_configs.items())
      if predicate(cfg)
  ]

  _LOGGER.debug("Domestia %s créées : %s", label, [e.unique_id for e in entities])
  async_add_entities(entities)
