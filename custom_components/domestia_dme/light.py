"""Plateforme lumière (non_dimmable et dimmable) pour Domestia DME-LAN."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from . import DOMAIN
from .const import DOMESTIA_MAX_DIM
from .dme_lan import DomestiaDME
from .entity import DomestiaToggleEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
  """Crée les entités light à partir des sorties de type light."""
  if discovery_info is None:
    return

  dme: DomestiaDME = hass.data[DOMAIN]["dme"]
  entities = [
      DomestiaLight(dme, out_id, cfg)
      for out_id, cfg in sorted(dme.output_configs.items())
      if cfg.get("entity_type") == "light"
  ]

  _LOGGER.debug("Domestia lights créées : %s", [e.unique_id for e in entities])
  async_add_entities(entities)


class DomestiaLight(DomestiaToggleEntity, LightEntity):
  """Entité éclairage Domestia DME-LAN (non_dimmable ou dimmable)."""

  def __init__(
      self, dme: DomestiaDME, output_id: int, cfg: dict[str, Any]
  ) -> None:
    super().__init__(
        dme=dme,
        output_id=output_id,
        cfg=cfg,
        platform_prefix="light",
        default_name_prefix="Domestia Light",
    )
    profile = cfg.get("dimmer_profile", "non_dimmable")
    self._is_dimmable = profile in ("standard", "hysteresis")
    self._last_brightness = 255

    if self._is_dimmable:
      self._attr_color_mode = ColorMode.BRIGHTNESS
      self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    else:
      self._attr_color_mode = ColorMode.ONOFF
      self._attr_supported_color_modes = {ColorMode.ONOFF}

  @property
  def brightness(self) -> int | None:
    if not self._is_dimmable:
      return None
    raw_level = self._dme.levels.get(self._output_id, 0)
    if raw_level <= 0:
      return 0 if not self.is_on else self._last_brightness
    clamped = max(0, min(DOMESTIA_MAX_DIM, int(raw_level)))
    val = round((clamped / DOMESTIA_MAX_DIM) * 255)
    self._last_brightness = max(1, val)
    return val

  async def async_turn_on(self, **kwargs: Any) -> None:
    if not self._is_dimmable:
      await self._async_set_binary_state(True)
      return

    if ATTR_BRIGHTNESS in kwargs:
      ha_brightness = max(1, min(255, int(kwargs[ATTR_BRIGHTNESS])))
      self._last_brightness = ha_brightness
      pct = max(1, round((ha_brightness / 255) * 100))
    else:
      pct = max(1, round((self._last_brightness / 255) * 100))

    await self.hass.async_add_executor_job(
        self._dme.dim_output, self._output_id, pct
    )
    self.async_write_ha_state()
