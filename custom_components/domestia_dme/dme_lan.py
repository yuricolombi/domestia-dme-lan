"""Client TCP asynchrone du contrôleur Domestia DME-LAN.

Points validés sur matériel réel :
  * connexion TCP persistante (le contrôleur ne la ferme pas) ;
  * ~3 connexions simultanées au plus et traitement séquentiel : une seule
    connexion, accès sérialisés par un verrou ;
  * ATRRELAIS : réponse de 195 octets = FF 00 C0 + 192 valeurs (sans CRC),
    sortie N en raw[N + 2] ; niveaux 0..64 (dimmers), 0/1 (relais) ;
  * commandes ATTRL / ATRLON / ATRLOFF / ATCDIM : réponse ASCII "OK" ou "NOK" ;
  * ATRLON rallume un dimmer à sa dernière valeur ;
  * ATCDIM : sorties 13..192 ; une valeur > 64 est ramenée à 64.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
import logging
from pathlib import Path
from typing import Any

from .const import (
    ATRRELAIS_HEADER,
    ATRRELAIS_REPLY_LEN,
    CMD_ATCDIM,
    CMD_ATRLOFF,
    CMD_ATRLON,
    CMD_ATRRELAIS,
    CMD_ATTRL,
    CONNECT_TIMEOUT,
    DEFAULT_PORT,
    DIMMABLE_PROFILES,
    DOMESTIA_MAX_DIM,
    ENTITY_TYPES,
    MAX_OUTPUT_ID,
    MIN_DIMMER_ID,
    PROFILES,
    REPLY_TIMEOUT,
    RETRY_DELAY,
)

_LOGGER = logging.getLogger(__name__)

# Argument : ensemble des sorties modifiées, ou None si c'est la disponibilité
# du contrôleur qui a changé (toutes les entités doivent se rafraîchir).
Listener = Callable[[set[int] | None], None]


class DomestiaError(Exception):
  """Erreur de communication avec le contrôleur ou commande refusée (NOK)."""


async def _read_ack(reader: asyncio.StreamReader) -> bytes:
  """Lit une réponse de commande : b"OK" ou b"NOK"."""
  first = await reader.readexactly(1)
  if first == b"O":
    reply = first + await reader.readexactly(1)
  elif first == b"N":
    reply = first + await reader.readexactly(2)
  else:
    raise DomestiaError(f"réponse de commande inattendue : {first.hex()}")
  if reply not in (b"OK", b"NOK"):
    raise DomestiaError(f"réponse de commande inattendue : {reply!r}")
  return reply


async def _read_states(reader: asyncio.StreamReader) -> bytes:
  """Lit une réponse ATRRELAIS complète (195 octets) et vérifie l'en-tête."""
  data = await reader.readexactly(ATRRELAIS_REPLY_LEN)
  if data[:3] != ATRRELAIS_HEADER:
    raise DomestiaError(f"en-tête ATRRELAIS inattendu : {data[:4].hex(' ')}")
  return data


class DomestiaDME:
  """Client du module Domestia DME-LAN (connexion unique, accès sérialisés)."""

  def __init__(
      self,
      ip: str,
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
    self.available = False
    self._reader: asyncio.StreamReader | None = None
    self._writer: asyncio.StreamWriter | None = None
    self._lock = asyncio.Lock()
    self._listeners: list[Listener] = []

    if outputs is not None:
      self.load_outputs(outputs)
    elif config_file is not None:
      self.load_config(config_file)

  # ------------------------------------------------------------------
  # Configuration
  # ------------------------------------------------------------------
  def load_outputs(self, items: list[dict[str, Any]]) -> None:
    """Charge et valide la configuration des sorties (light, switch, virtual)."""
    self.output_configs.clear()
    for item in items:
      try:
        output_id = int(item["id"])
      except (KeyError, TypeError, ValueError):
        _LOGGER.warning("Sortie ignorée (id manquant ou invalide) : %s", item)
        continue
      if not 1 <= output_id <= MAX_OUTPUT_ID:
        _LOGGER.warning(
            "Sortie %s ignorée : id hors de la plage 1..%d.",
            output_id,
            MAX_OUTPUT_ID,
        )
        continue
      if output_id in self.output_configs:
        _LOGGER.warning("Sortie %s déclarée plusieurs fois : doublon ignoré.", output_id)
        continue
      entity_type = item.get("entity_type", "light")
      if entity_type not in ENTITY_TYPES:
        _LOGGER.warning(
            "Type d'entité ignoré pour la sortie %s : %s", output_id, entity_type
        )
        continue

      cfg: dict[str, Any] = {
          "id": output_id,
          "name": item.get("name", f"Output {output_id}"),
          "area": item.get("area"),
          "entity_type": entity_type,
      }

      if entity_type == "light":
        profile = item.get("dimmer_profile") or item.get("profile", "non_dimmable")
        if profile not in PROFILES:
          _LOGGER.warning(
              "Sortie %s : profil '%s' inconnu, traitée comme non_dimmable.",
              output_id,
              profile,
          )
          profile = "non_dimmable"
        if profile in DIMMABLE_PROFILES and output_id < MIN_DIMMER_ID:
          _LOGGER.warning(
              "Sortie %s : ATCDIM n'accepte que les sorties %d..%d, traitée "
              "comme non_dimmable.",
              output_id,
              MIN_DIMMER_ID,
              MAX_OUTPUT_ID,
          )
          profile = "non_dimmable"
        cfg["dimmer_profile"] = profile
        cfg["min_on"] = int(item.get("min_on", 11))
        cfg["min_dim"] = int(item.get("min_dim", 9))

      self.output_configs[output_id] = cfg
      self.levels.setdefault(output_id, 0)
      self.states.setdefault(output_id, False)

    _LOGGER.info(
        "Configuration chargée : %d sorties configurées.", len(self.output_configs)
    )

  def load_config(self, filepath: str | Path) -> None:
    """Charge la configuration depuis un fichier JSON (bloquant)."""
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
      _LOGGER.error("Impossible de charger la configuration (%s) : %s", filepath, err)

  # ------------------------------------------------------------------
  # Abonnements et disponibilité
  # ------------------------------------------------------------------
  def add_listener(self, listener: Listener) -> Callable[[], None]:
    """Enregistre un rappel ; retourne la fonction qui le retire."""
    self._listeners.append(listener)

    def _remove() -> None:
      if listener in self._listeners:
        self._listeners.remove(listener)

    return _remove

  def _notify(self, changed: set[int] | None) -> None:
    for listener in list(self._listeners):
      try:
        listener(changed)
      except Exception:  # noqa: BLE001 - un abonné ne doit pas casser le client
        _LOGGER.exception("Erreur dans un abonné DME-LAN")

  def _set_available(self, available: bool) -> None:
    if self.available != available:
      self.available = available
      self._notify(None)

  # ------------------------------------------------------------------
  # Trames
  # ------------------------------------------------------------------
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

  # ------------------------------------------------------------------
  # Connexion
  # ------------------------------------------------------------------
  async def _connect(self) -> None:
    if self._writer is not None and not self._writer.is_closing():
      return
    await self._close()
    try:
      self._reader, self._writer = await asyncio.wait_for(
          asyncio.open_connection(self.ip, self.tcp_port), CONNECT_TIMEOUT
      )
    except (OSError, asyncio.TimeoutError) as err:
      raise DomestiaError(f"connexion impossible : {err!r}") from err

  async def _close(self) -> None:
    writer, self._reader, self._writer = self._writer, None, None
    if writer is not None:
      writer.close()
      try:
        await writer.wait_closed()
      except OSError:
        pass

  def _drop(self) -> None:
    """Ferme sans attendre (annulation en cours d'échange : le flux serait désynchronisé)."""
    writer, self._reader, self._writer = self._writer, None, None
    if writer is not None:
      writer.close()

  async def close(self) -> None:
    """Ferme la connexion (à appeler à l'arrêt)."""
    async with self._lock:
      await self._close()

  async def _exchange(
      self,
      frame: bytes,
      read_reply: Callable[[asyncio.StreamReader], Any],
  ) -> Any:
    """Envoie une trame et lit la réponse (verrou déjà pris par l'appelant).

    Au moindre échec la connexion est fermée (flux potentiellement désynchronisé)
    et l'échange est retenté une fois sur une connexion neuve : ATRRELAIS, ATRLON,
    ATRLOFF et ATCDIM sont idempotents, et une connexion périmée n'a pas
    traité la trame.
    """
    last_err: Exception | None = None
    for attempt in (1, 2):
      try:
        await self._connect()
        assert self._reader is not None and self._writer is not None
        self._writer.write(frame)
        await self._writer.drain()
        reply = await asyncio.wait_for(read_reply(self._reader), REPLY_TIMEOUT)
      except asyncio.CancelledError:
        self._drop()
        raise
      except (OSError, EOFError, asyncio.TimeoutError, DomestiaError) as err:
        last_err = err
        await self._close()
        _LOGGER.debug("Échange DME-LAN raté (essai %d/2) : %r", attempt, err)
        continue
      self._set_available(True)
      return reply
    self._set_available(False)
    raise DomestiaError(f"{self.ip}:{self.tcp_port} : {last_err!r}") from last_err

  # ------------------------------------------------------------------
  # Lecture de l'état
  # ------------------------------------------------------------------
  def _apply_states(self, data: bytes) -> set[int]:
    changed: set[int] = set()
    for out_id in self.output_configs:
      val = max(0, min(DOMESTIA_MAX_DIM, data[out_id + 2]))
      if self.levels.get(out_id) != val:
        changed.add(out_id)
      self.levels[out_id] = val
      self.states[out_id] = val > 0
    return changed

  async def poll_states(self) -> set[int]:
    """ATRRELAIS (60 / 0x3C) : lit l'état des sorties ; retourne celles modifiées."""
    async with self._lock:
      data = await self._exchange(
          self._build_frame(CMD_ATRRELAIS, []), _read_states
      )
    changed = self._apply_states(data)
    if changed:
      self._notify(changed)
    return changed

  async def poll_forever(self, interval: float) -> None:
    """Sonde en continu ; se reconnecte seul ; ne logue que les transitions."""
    failed = False
    while True:
      delay = interval
      try:
        await self.poll_states()
        if failed:
          _LOGGER.info("Contrôleur DME-LAN de nouveau joignable.")
          failed = False
      except DomestiaError as err:
        if not failed:
          _LOGGER.warning("Contrôleur DME-LAN injoignable : %s", err)
          failed = True
        delay = max(interval, RETRY_DELAY)
      except Exception:  # noqa: BLE001
        _LOGGER.exception("Erreur inattendue pendant le sondage DME-LAN")
        delay = max(interval, RETRY_DELAY)
      await asyncio.sleep(delay)

  # ------------------------------------------------------------------
  # Commandes
  # ------------------------------------------------------------------
  async def _command(self, cmd: int, params: list[int], label: str) -> None:
    frame = self._build_frame(cmd, params)
    async with self._lock:
      reply = await self._exchange(frame, _read_ack)
    _LOGGER.debug("%s %s -> tx=%s rx=%r", label, params, frame.hex(), reply)
    if reply != b"OK":
      raise DomestiaError(
          f"{label} sortie {params[0]} refusé (NOK) : contrôleur hors mode RUN, "
          "sortie non gradable ou numéro invalide"
      )
    # Relecture immédiate : l'état affiché est celui du contrôleur, pas une
    # supposition (ATRLON restaure la dernière valeur d'un dimmer, etc.).
    try:
      await self.poll_states()
    except DomestiaError as err:
      _LOGGER.debug("Relecture après %s impossible : %s", label, err)

  async def toggle_output(self, output_id: int) -> None:
    """ATTRL (13 / 0x0D) : bascule une sortie (1-192) ou un groupe (193-254)."""
    await self._command(CMD_ATTRL, [output_id], "ATTRL")

  async def set_output_on(self, output_id: int) -> None:
    """ATRLON (14 / 0x0E) : active ; un dimmer reprend sa dernière valeur."""
    await self._command(CMD_ATRLON, [output_id], "ATRLON")

  async def set_output_off(self, output_id: int) -> None:
    """ATRLOFF (15 / 0x0F) : désactive une sortie ou un groupe."""
    await self._command(CMD_ATRLOFF, [output_id], "ATRLOFF")

  def _dim_level(self, output_id: int, pct: int) -> int:
    cfg = self.output_configs.get(output_id)
    if cfg is None:
      raise DomestiaError(f"sortie {output_id} non déclarée")
    profile = cfg.get("dimmer_profile", "non_dimmable")
    if cfg.get("entity_type") != "light" or profile not in DIMMABLE_PROFILES:
      raise DomestiaError(f"sortie {output_id} non gradable (profil {profile})")
    if output_id < MIN_DIMMER_ID:
      raise DomestiaError(f"ATCDIM n'accepte que les sorties {MIN_DIMMER_ID}..{MAX_OUTPUT_ID}")

    pct = max(0, min(100, int(pct)))
    if pct == 0:
      return 0
    if profile == "hysteresis":
      min_on = cfg.get("min_on", 11)
      min_dim = cfg.get("min_dim", 9)
      active_min = min_dim if self.states.get(output_id, False) else min_on
      target_pct = max(pct, active_min)
      min_level = round((active_min * DOMESTIA_MAX_DIM) / 100)
      if target_pct >= 100:
        level = DOMESTIA_MAX_DIM
      else:
        ratio = (target_pct - active_min) / max(1, 100 - active_min)
        level = round(min_level + ratio * (DOMESTIA_MAX_DIM - min_level))
      return max(min_level, min(DOMESTIA_MAX_DIM, level))
    # standard : linéaire
    return max(1, min(DOMESTIA_MAX_DIM, round((pct * DOMESTIA_MAX_DIM) / 100)))

  async def dim_output(self, output_id: int, percentage: int) -> None:
    """ATCDIM (16 / 0x10) : commande un dimmer (valeur Domestia 0..64)."""
    level = self._dim_level(output_id, percentage)
    await self._command(CMD_ATCDIM, [output_id, level], "ATCDIM")
