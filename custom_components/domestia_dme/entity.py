"""Entité de base partagée entre light et switch Domestia DME-LAN."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_STATE_UPDATED
from .dme_lan import DomestiaDME, DomestiaError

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
    # suggested_area appartient à DeviceInfo (pas à l'entité) : un appareil par sortie.
    self._attr_device_info = DeviceInfo(
        identifiers={(DOMAIN, f"output_{output_id}")},
        name=self._attr_name,
        manufacturer="Domestia",
        model="Sortie DME-LAN",
        suggested_area=cfg.get("area"),
    )

  @callback
  def _async_migrate_area_to_device(self) -> None:
    """Déplace la pièce de l'entité vers son appareil (une fois).

    Home Assistant n'accepte plus de pièce propre sur une entité qui représente
    son appareil : la pièce appartient à l'appareil, l'entité en hérite. La pièce
    déjà choisie pour l'entité est conservée (elle l'emporte sur celle du JSON).
    """
    entry = self.registry_entry
    if entry is None or entry.area_id is None or entry.device_id is None:
      return
    device = dr.async_get(self.hass).async_get(entry.device_id)
    if device is None:
      return
    if device.area_id != entry.area_id:
      dr.async_get(self.hass).async_update_device(device.id, area_id=entry.area_id)
    er.async_get(self.hass).async_update_entity(entry.entity_id, area_id=None)
    _LOGGER.info(
        "Pièce de %s déplacée de l'entité vers son appareil.", entry.entity_id
    )

  async def async_added_to_hass(self) -> None:
    """Abonne l'entité aux notifications de changement d'état."""
    await super().async_added_to_hass()
    self._async_migrate_area_to_device()
    self.async_on_remove(
        async_dispatcher_connect(
            self.hass, SIGNAL_STATE_UPDATED, self._handle_state_update
        )
    )

  @callback
  def _handle_state_update(self, changed_ids: set[int] | None) -> None:
    """Rafraîchit l'état si cette sortie a changé (None = disponibilité modifiée)."""
    if changed_ids is None or self._output_id in changed_ids:
      self.async_write_ha_state()

  @property
  def available(self) -> bool:
    return self._dme.available

  @property
  def is_on(self) -> bool:
    return bool(self._dme.states.get(self._output_id, False))

  async def _async_run(self, action: Callable[[int], Awaitable[None]]) -> None:
    """Exécute une commande ; l'état affiché est relu depuis le contrôleur."""
    try:
      await action(self._output_id)
    except DomestiaError as err:
      raise HomeAssistantError(f"{self._attr_name} : {err}") from err

  # Pas de async_toggle : le comportement par défaut de Home Assistant appelle
  # turn_on / turn_off, commandes idempotentes (ATTRL ne l'est pas).
  async def async_turn_on(self, **kwargs: Any) -> None:
    await self._async_run(self._dme.set_output_on)

  async def async_turn_off(self, **kwargs: Any) -> None:
    await self._async_run(self._dme.set_output_off)


async def async_setup_domestia_platform(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    entity_cls: type[DomestiaToggleEntity],
    predicate: Callable[[dict[str, Any]], bool],
    label: str,
) -> None:
  """Factorise async_setup_entry pour les plateformes toggle Domestia."""
  dme: DomestiaDME = hass.data[DOMAIN][entry.entry_id]["dme"]
  entities = [
      entity_cls(dme, out_id, cfg)
      for out_id, cfg in sorted(dme.output_configs.items())
      if predicate(cfg)
  ]

  _LOGGER.debug("Domestia %s créées : %s", label, [e.unique_id for e in entities])
  async_add_entities(entities)
