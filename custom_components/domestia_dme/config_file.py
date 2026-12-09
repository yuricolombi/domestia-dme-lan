"""Recherche et lecture du fichier de configuration JSON de l'intégration."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant

from .const import DEFAULT_CONFIG_FILE, DOMAIN

_LOGGER = logging.getLogger(__name__)
FALLBACK_CONFIG_FILENAME = f"{DOMAIN}.json"


def resolve_config_path(hass: HomeAssistant) -> Path:
  """Cherche la config : <config>/domestia_dme.json, <config>/config.json, puis le dossier de l'intégration.

  Préférer <config>/domestia_dme.json : un fichier placé dans le dossier de
  l'intégration est écrasé à chaque mise à jour (HACS).
  """
  ha_domain_config = Path(hass.config.path(FALLBACK_CONFIG_FILENAME))
  if ha_domain_config.exists():
    return ha_domain_config

  ha_root_config = Path(hass.config.path(DEFAULT_CONFIG_FILE))
  if ha_root_config.exists():
    return ha_root_config

  module_config = Path(__file__).resolve().parent / DEFAULT_CONFIG_FILE
  if module_config.exists():
    return module_config

  return ha_domain_config


def load_local_config(config_path: Path) -> dict[str, Any]:
  """Charge le fichier de configuration JSON (bloquant : à lancer dans l'exécuteur)."""
  if not config_path.exists():
    _LOGGER.error("Fichier de configuration introuvable : %s", config_path)
    return {}

  try:
    with config_path.open("r", encoding="utf-8") as file_obj:
      data = json.load(file_obj)
  except Exception as err:  # noqa: BLE001
    _LOGGER.error("Erreur lors de la lecture de %s : %s", config_path, err)
    return {}

  if not isinstance(data, dict):
    _LOGGER.error("Format de configuration invalide dans %s.", config_path)
    return {}

  return data
