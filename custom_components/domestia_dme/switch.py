"""Plateforme interrupteur (switch et virtual) pour Domestia DME-LAN."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .dme_lan import DomestiaDME
from .entity import DomestiaToggleEntity, async_setup_domestia_platform


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
  """Crée les entités switch à partir des sorties switch et virtual."""
  await async_setup_domestia_platform(
      hass=hass,
      async_add_entities=async_add_entities,
      discovery_info=discovery_info,
      entity_cls=DomestiaSwitch,
      predicate=lambda cfg: cfg.get("entity_type") in ("switch", "virtual"),
      label="switches",
  )


class DomestiaSwitch(DomestiaToggleEntity, SwitchEntity):
  """Entité switch ou virtual Domestia DME-LAN (aucune notion de dimmer)."""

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
