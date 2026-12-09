"""Plateforme interrupteur (switch et virtual) pour Domestia DME-LAN."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .dme_lan import DomestiaDME
from .entity import DomestiaToggleEntity, async_setup_domestia_platform


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
  """Crée les entités à partir des sorties de l'entrée de configuration."""
  await async_setup_domestia_platform(
      hass=hass,
      entry=entry,
      async_add_entities=async_add_entities,
      entity_cls=DomestiaSwitch,
      predicate=lambda cfg: cfg.get("entity_type") in ("switch", "virtual"),
      label="switches",
  )


class DomestiaSwitch(DomestiaToggleEntity, SwitchEntity):
  """Entité switch ou virtual Domestia DME-LAN (aucune notion de dimmer).

  Une sortie "virtual" sert de détecteur de bouton poussoir : Domestia la met à
  un état fixe (ON ou OFF, jamais une bascule) à chaque appui. Home Assistant doit
  la réarmer (état opposé) pour permettre une nouvelle détection.
  """

  def __init__(
      self, dme: DomestiaDME, output_id: int, cfg: dict[str, Any]
  ) -> None:
    super().__init__(
        dme=dme,
        output_id=output_id,
        cfg=cfg,
        platform_prefix="switch",
        default_name_prefix="Domestia Switch",
    )
    if cfg.get("entity_type") == "virtual":
      self._attr_icon = "mdi:gesture-tap-button"
      self._attr_extra_state_attributes = {"virtual": True}
