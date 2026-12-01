"""Plateforme lumière pour l'intégration Domestia DME-LAN."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ColorMode,
    LightEntity,
)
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
  """Crée les entités lumière à partir des sorties actives de config.json."""
  if discovery_info is None:
    return

  dme: DomestiaDME = hass.data[DOMAIN]["dme"]
  entities: list[DomestiaLight] = []

  for out_id, cfg in sorted(dme.output_configs.items()):
    if not cfg.get("enabled", True):
      continue
    if cfg.get("entity_type", "light") != "light":
      continue
    entities.append(DomestiaLight(dme, out_id, cfg))

  _LOGGER.debug("Domestia lights créées : %s", [e.unique_id for e in entities])
  async_add_entities(entities)


class DomestiaLight(LightEntity):
  """Représentation d'une sortie d'éclairage Domestia DME-LAN."""

  _attr_should_poll = False

  def __init__(
      self, dme: DomestiaDME, output_id: int, cfg: dict[str, Any]
  ) -> None:
    self._dme = dme
    self._output_id = output_id
    self._cfg = cfg

    self._attr_name = cfg.get("name", f"Domestia Light {output_id}")
    self._attr_unique_id = f"{DOMAIN}_light_{output_id}"
    self._attr_brightness = 255

    profile = cfg.get("dimmer_profile") or cfg.get("profile", "non_dimmable")
    if profile in ("standard", "hysteresis"):
      self._attr_color_mode = ColorMode.BRIGHTNESS
      self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    else:
      self._attr_color_mode = ColorMode.ONOFF
      self._attr_supported_color_modes = {ColorMode.ONOFF}

    _LOGGER.debug(
        "Init light %s (id=%s, profile=%s, color_mode=%s, state_init=%s)",
        self._attr_name,
        self._output_id,
        profile,
        self._attr_color_mode,
        self._dme.states.get(self._output_id),
    )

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

  async def _set_output_power(self, turn_on: bool) -> None:
    """Envoie la commande d'allumage ou d'extinction selon le profil de la sortie."""
    profile = self._cfg.get("dimmer_profile") or self._cfg.get("profile", "non_dimmable")
    if profile == "non_dimmable":
      if turn_on and hasattr(self._dme, "turn_on"):
        await self.hass.async_add_executor_job(self._dme.turn_on, self._output_id)
        return
      if not turn_on and hasattr(self._dme, "turn_off"):
        await self.hass.async_add_executor_job(self._dme.turn_off, self._output_id)
        return
      if hasattr(self._dme, "set_output"):
        await self.hass.async_add_executor_job(self._dme.set_output, self._output_id, turn_on)
        return

    await self.hass.async_add_executor_job(
        self._dme.dim_output, self._output_id, 100 if turn_on else 0
    )

  async def async_turn_on(self, **kwargs: Any) -> None:
    current_state = self.is_on
    raw_state = self._dme.states.get(self._output_id)

    if (
        ATTR_BRIGHTNESS in kwargs
        and ColorMode.BRIGHTNESS in self.supported_color_modes
    ):
      brightness = int(kwargs[ATTR_BRIGHTNESS])
      self._attr_brightness = brightness
      pct = max(1, round((brightness / 255) * 100))
      _LOGGER.debug(
          "Light %s (id=%s) turn_on brightness=%s -> pct=%s%% (is_on=%s, raw_state=%s)",
          self._attr_name,
          self._output_id,
          brightness,
          pct,
          current_state,
          raw_state,
      )
      await self.hass.async_add_executor_job(
          self._dme.dim_output, self._output_id, pct
      )
    elif ColorMode.BRIGHTNESS in self.supported_color_modes:
      pct = round((self._attr_brightness / 255) * 100)
      _LOGGER.debug(
          "Light %s (id=%s) turn_on pct=%s%% (is_on=%s, raw_state=%s)",
          self._attr_name,
          self._output_id,
          pct,
          current_state,
          raw_state,
      )
      await self.hass.async_add_executor_job(
          self._dme.dim_output, self._output_id, pct
      )
    else:
      _LOGGER.debug(
          "Light %s (id=%s) turn_on non_dimmable (is_on=%s, raw_state=%s)",
          self._attr_name,
          self._output_id,
          current_state,
          raw_state,
      )
      await self._set_output_power(True)

    self.async_write_ha_state()

  async def async_turn_off(self, **kwargs: Any) -> None:
    current_state = self.is_on
    raw_state = self._dme.states.get(self._output_id)
    _LOGGER.debug(
        "Light %s (id=%s) turn_off: is_on=%s, raw_state=%s",
        self._attr_name,
        self._output_id,
        current_state,
        raw_state,
    )
    await self._set_output_power(False)
    self.async_write_ha_state()
