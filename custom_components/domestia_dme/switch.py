"""Plateforme interrupteur (switch et virtual) pour Domestia DME-LAN."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from . import DOMAIN
from .dme_lan import DomestiaDME
from .entity import DomestiaToggleEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
  """Crée les entités switch à partir des sorties switch et virtual."""
  if discovery_info is None:
    return

  dme: DomestiaDME = hass.data[DOMAIN]["dme"]
  entities = [
      DomestiaSwitch(dme, out_id, cfg)
      for out_id, cfg in sorted(dme.output_configs.items())
      if cfg.get("entity_type") in ("switch", "virtual")
  ]

  _LOGGER.debug("Domestia switches créés : %s", [e.unique_id for e in entities])
  async_add_entities(entities)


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
