"""Entrée de configuration pour Domestia DME-LAN.

La configuration réelle (adresse du contrôleur, sorties) reste dans le fichier
JSON : l'entrée n'en est que le support. Elle est créée automatiquement à
partir de la ligne `domestia_dme:` de configuration.yaml (import), ou depuis
Paramètres > Appareils et services > Ajouter une intégration.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .config_file import resolve_config_path
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
ENTRY_TITLE = "Domestia DME-LAN"


class DomestiaConfigFlow(ConfigFlow, domain=DOMAIN):
  """Configuration de l'intégration (une seule entrée)."""

  VERSION = 1

  async def _async_config_file_exists(self) -> bool:
    def _exists() -> bool:
      return resolve_config_path(self.hass).exists()

    return await self.hass.async_add_executor_job(_exists)

  async def _async_create(self) -> ConfigFlowResult:
    await self.async_set_unique_id(DOMAIN)
    self._abort_if_unique_id_configured()
    if not await self._async_config_file_exists():
      _LOGGER.error(
          "domestia_dme.json est introuvable dans le dossier de configuration de "
          "Home Assistant : entrée non créée."
      )
      return self.async_abort(reason="no_config_file")
    return self.async_create_entry(title=ENTRY_TITLE, data={})

  async def async_step_import(
      self, import_data: dict[str, Any] | None = None
  ) -> ConfigFlowResult:
    """Création automatique depuis `domestia_dme:` dans configuration.yaml."""
    return await self._async_create()

  async def async_step_user(
      self, user_input: dict[str, Any] | None = None
  ) -> ConfigFlowResult:
    """Ajout manuel depuis l'interface."""
    if user_input is None:
      await self.async_set_unique_id(DOMAIN)
      self._abort_if_unique_id_configured()
      if not await self._async_config_file_exists():
        return self.async_abort(reason="no_config_file")
      return self.async_show_form(step_id="user")
    return await self._async_create()
