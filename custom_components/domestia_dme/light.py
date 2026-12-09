"""Plateforme lumière (non_dimmable et dimmable) pour Domestia DME-LAN."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DIMMABLE_PROFILES, DOMESTIA_MAX_DIM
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
      entity_cls=DomestiaLight,
      predicate=lambda cfg: cfg.get("entity_type") == "light",
      label="lights",
  )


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
    self._is_dimmable = cfg.get("dimmer_profile", "non_dimmable") in DIMMABLE_PROFILES

    if self._is_dimmable:
      self._attr_color_mode = ColorMode.BRIGHTNESS
      self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    else:
      self._attr_color_mode = ColorMode.ONOFF
      self._attr_supported_color_modes = {ColorMode.ONOFF}

  @property
  def brightness(self) -> int | None:
    """Luminosité 0..255 lue sur le contrôleur (None si éteinte ou non gradable)."""
    if not self._is_dimmable:
      return None
    level = self._dme.levels.get(self._output_id, 0)
    if level <= 0:
      return None
    return max(1, round((min(level, DOMESTIA_MAX_DIM) / DOMESTIA_MAX_DIM) * 255))

  async def async_turn_on(self, **kwargs: Any) -> None:
    if self._is_dimmable and ATTR_BRIGHTNESS in kwargs:
      ha_brightness = max(1, min(255, int(kwargs[ATTR_BRIGHTNESS])))
      pct = max(1, round((ha_brightness / 255) * 100))
      await self._async_run(lambda out_id: self._dme.dim_output(out_id, pct))
      return
    # Sans luminosité demandée : le contrôleur reprend la dernière valeur du dimmer.
    await self._async_run(self._dme.set_output_on)
