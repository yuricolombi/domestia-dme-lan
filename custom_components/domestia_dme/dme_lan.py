"""Client TCP Domestia DME-LAN conforme à la documentation officielle."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import socket
from typing import Any

from .const import (
    CMD_ATCDIM,
    CMD_ATRLOFF,
    CMD_ATRLON,
    CMD_ATRRELAIS,
    CMD_ATTRL,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DOMESTIA_MAX_DIM,
)

_LOGGER = logging.getLogger(__name__)


class DomestiaDME:
  """Contrôleur de communication TCP avec le module Domestia DME-LAN."""

  def __init__(
      self,
      ip: str = DEFAULT_HOST,
      tcp_port: int = DEFAULT_PORT,
      config_file: str | Path | None = None,
      outputs: list[dict[str, Any]] | None = None,
  ) -> None:
    self.ip = ip
    self.tcp_port = int(tcp_port)
    self.output_configs: dict[int, dict[str, Any]] = {}
    # Valeur brute Domestia (0..64) par ID de sortie
    self.levels: dict[int, int] = {}
    self.states: dict[int, bool] = {}

    if outputs is not None:
      self.load_outputs(outputs)
    elif config_file is not None:
      self.load_config(config_file)

  def load_outputs(self, items: list[dict[str, Any]]) -> None:
    """Charge la configuration des sorties (light, switch, virtual)."""
    self.output_configs.clear()
    for item in items:
      output_id = int(item["id"])
      entity_type = item.get("entity_type", "light")
      if entity_type not in ("light", "switch", "virtual"):
        _LOGGER.warning(
            "Type d'entité ignoré pour la sortie %s : %s",
            output_id,
            entity_type,
        )
        continue

      cfg: dict[str, Any] = {
          "id": output_id,
          "name": item.get("name", f"Output {output_id}"),
          "area": item.get("area"),
          "entity_type": entity_type,
      }

      if entity_type == "light":
        profile = item.get("dimmer_profile") or item.get(
            "profile", "non_dimmable"
        )
        cfg["dimmer_profile"] = profile
        cfg["min_on"] = int(item.get("min_on", 11))
        cfg["min_dim"] = int(item.get("min_dim", 9))

      self.output_configs[output_id] = cfg
      self.levels.setdefault(output_id, 0)
      self.states.setdefault(output_id, False)

    _LOGGER.info(
        "Configuration chargée : %d sorties configurées.",
        len(self.output_configs),
    )

  def load_config(self, filepath: str | Path) -> None:
    """Charge la configuration depuis config.json."""
    try:
      with Path(filepath).open("r", encoding="utf-8") as f:
        data = json.load(f)

      if isinstance(data, dict):
        ctrl = data.get("controller", {})
        if isinstance(ctrl, dict):
          if "host" in ctrl:
            self.ip = str(ctrl["host"])
          if "port" in ctrl:
            self.tcp_port = int(ctrl["port"])
        items = data.get("outputs", [])
      elif isinstance(data, list):
        items = data
      else:
        raise ValueError("Format JSON non reconnu.")

      self.load_outputs(items)
    except Exception as err:
      _LOGGER.error(
          "Impossible de charger la configuration (%s) : %s", filepath, err
      )

  @staticmethod
  def _calculate_crc(frame_without_crc: list[int]) -> int:
    """CRC = somme de tous les octets à partir de l'index 4 (& 0xFF)."""
    return sum(frame_without_crc[4:]) & 0xFF

  def _build_frame(self, cmd_code: int, params: list[int]) -> bytes:
    """Construit une trame FF 00 <lg_hi> <lg_lo> <cmd> <params...> <CRC>."""
    data_len = 1 + len(params)
    frame = [
        0xFF,
        0x00,
        (data_len >> 8) & 0xFF,
        data_len & 0xFF,
        cmd_code & 0xFF,
        *[p & 0xFF for p in params],
    ]
    frame.append(self._calculate_crc(frame))
    return bytes(frame)

  def _send_frame(self, frame: bytes) -> bytes:
    """Envoie une trame brute sur le port TCP et lit la réponse."""
    try:
      with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(3.0)
        sock.connect((self.ip, self.tcp_port))
        sock.sendall(frame)
        return sock.recv(1024)
    except Exception as err:
      _LOGGER.error(
          "Erreur TCP vers %s:%s : %s", self.ip, self.tcp_port, err
      )
      return b""

  def toggle_output(self, output_id: int) -> None:
    """ATTRL (13 / 0x0D) : bascule une sortie (1-192) ou un groupe (193-254)."""
    frame = self._build_frame(CMD_ATTRL, [output_id])
    resp = self._send_frame(frame)
    _LOGGER.debug(
        "ATTRL sortie %s -> tx=%s rx=%s", output_id, frame.hex(), resp.hex()
    )
    new_on = not self.states.get(output_id, False)
    self.states[output_id] = new_on
    self.levels[output_id] = DOMESTIA_MAX_DIM if new_on else 0

  def set_output_on(self, output_id: int) -> None:
    """ATRLON (14 / 0x0E) : active une sortie ou un groupe."""
    frame = self._build_frame(CMD_ATRLON, [output_id])
    resp = self._send_frame(frame)
    _LOGGER.debug(
        "ATRLON sortie %s -> tx=%s rx=%s", output_id, frame.hex(), resp.hex()
    )
    self.states[output_id] = True
    if self.levels.get(output_id, 0) == 0:
      self.levels[output_id] = DOMESTIA_MAX_DIM

  def set_output_off(self, output_id: int) -> None:
    """ATRLOFF (15 / 0x0F) : désactive une sortie ou un groupe."""
    frame = self._build_frame(CMD_ATRLOFF, [output_id])
    resp = self._send_frame(frame)
    _LOGGER.debug(
        "ATRLOFF sortie %s -> tx=%s rx=%s", output_id, frame.hex(), resp.hex()
    )
    self.states[output_id] = False
    self.levels[output_id] = 0

  def dim_output(self, output_id: int, percentage: int) -> None:
    """ATCDIM (16 / 0x10) : commande un dimmer (valeur Domestia 0..64)."""
    cfg = self.output_configs.get(output_id)
    if cfg is not None and cfg.get("entity_type") != "light":
      _LOGGER.warning(
          "Sortie %s de type '%s' : ATCDIM ignoré.",
          output_id,
          cfg.get("entity_type"),
      )
      return

    profile = (cfg or {}).get("dimmer_profile", "non_dimmable")
    if profile not in ("standard", "hysteresis"):
      _LOGGER.warning(
          "Sortie %s non gradable (profil=%s) : ATCDIM ignoré.",
          output_id,
          profile,
      )
      return

    pct = max(0, min(100, int(percentage)))

    if pct == 0:
      level = 0
    elif profile == "hysteresis":
      min_on = (cfg or {}).get("min_on", 11)
      min_dim = (cfg or {}).get("min_dim", 9)
      is_on = self.states.get(output_id, False)
      active_min = min_dim if is_on else min_on
      target_pct = max(pct, active_min)
      min_level = round((active_min * DOMESTIA_MAX_DIM) / 100)
      if target_pct >= 100:
        level = DOMESTIA_MAX_DIM
      else:
        ratio = (target_pct - active_min) / max(1, (100 - active_min))
        level = round(min_level + ratio * (DOMESTIA_MAX_DIM - min_level))
      level = max(min_level, min(DOMESTIA_MAX_DIM, level))
    else:  # standard
      level = round((pct * DOMESTIA_MAX_DIM) / 100)
      level = max(1, min(DOMESTIA_MAX_DIM, level))

    frame = self._build_frame(CMD_ATCDIM, [output_id, level])
    resp = self._send_frame(frame)
    _LOGGER.debug(
        "ATCDIM sortie %s pct=%s%% level=%s/64 -> tx=%s rx=%s",
        output_id,
        pct,
        level,
        frame.hex(),
        resp.hex(),
    )
    self.levels[output_id] = level
    self.states[output_id] = level > 0

  def poll_states(self) -> None:
    """ATRRELAIS (60 / 0x3C) : lit l'état des sorties (valeurs 0..64)."""
    frame = self._build_frame(CMD_ATRRELAIS, [])
    raw = self._send_frame(frame)
    if not raw or len(raw) < 4:
      return

    _LOGGER.debug("ATRRELAIS rx=%s", raw.hex())

    # Sur la trame reçue (195 octets), la sortie N (1-based) est située à raw[N + 2].
    for out_id in self.output_configs:
      raw_idx = out_id + 2
      if 0 <= raw_idx < len(raw):
        val = max(0, min(DOMESTIA_MAX_DIM, int(raw[raw_idx])))
        self.levels[out_id] = val
        self.states[out_id] = val > 0
