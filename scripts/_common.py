"""Outils communs aux scripts de validation (sans dépendance à Home Assistant).

Adresse du contrôleur : variables d'environnement DME_HOST / DME_PORT, sinon
controller.host / controller.port de domestia_dme.json (racine du projet, puis
dossier de l'intégration). Aucune adresse n'est codée en dur.

Volontairement, les E/S réseau ne passent PAS par DomestiaDME._send_frame :
ce script valide le protocole, il ne doit pas dépendre du code à valider
(recv unique, exceptions avalées). Seul _build_frame (CRC/longueur) est réutilisé.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import time
import types

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = PROJECT_ROOT / "custom_components" / "domestia_dme"


def _resolve_target() -> tuple[str, int]:
  host = os.environ.get("DME_HOST")
  port = os.environ.get("DME_PORT")
  if not host:
    for path in (
        PROJECT_ROOT / "domestia_dme.json",
        PKG_DIR / "domestia_dme.json",
        PKG_DIR / "config.json",
    ):
      if not path.exists():
        continue
      try:
        ctrl = json.loads(path.read_text(encoding="utf-8")).get("controller", {})
      except (OSError, ValueError, AttributeError):
        continue
      host = ctrl.get("host")
      port = port or ctrl.get("port")
      if host:
        break
  if not host:
    raise SystemExit(
        "Adresse du contrôleur inconnue : définir DME_HOST (et DME_PORT) ou "
        "renseigner controller.host dans domestia_dme.json."
    )
  return str(host), int(port or 52001)


HOST, PORT = _resolve_target()
N_OUTPUTS = 192


def load_modules():
  """Charge const et dme_lan sans exécuter __init__.py (qui importe HA)."""
  pkg_name = "domestia_dme"
  if pkg_name not in sys.modules:
    pkg_mod = types.ModuleType(pkg_name)
    pkg_mod.__path__ = [str(PKG_DIR)]
    sys.modules[pkg_name] = pkg_mod
  mods = {}
  for name in ("const", "dme_lan"):
    full = f"{pkg_name}.{name}"
    if full not in sys.modules:
      spec = importlib.util.spec_from_file_location(full, PKG_DIR / f"{name}.py")
      assert spec is not None and spec.loader is not None
      module = importlib.util.module_from_spec(spec)
      sys.modules[full] = module
      spec.loader.exec_module(module)
    mods[name] = sys.modules[full]
  return mods["const"], mods["dme_lan"]


def hexs(data: bytes) -> str:
  return data.hex(" ").upper() if data else "<VIDE>"


def exchange(
    frame: bytes, idle: float = 0.5, total: float = 5.0
) -> tuple[bytes, bool, float]:
  """Envoie une trame et lit tout ce qui arrive.

  S'arrête quand rien n'arrive pendant `idle` s, ou à la fermeture par le
  contrôleur, ou après `total` s.
  Retourne (octets reçus, fermé_par_le_contrôleur, durée_du_premier_octet_s).
  """
  buf = b""
  closed = False
  first = -1.0
  t0 = time.monotonic()
  with socket.create_connection((HOST, PORT), timeout=3.0) as sock:
    sock.sendall(frame)
    while time.monotonic() - t0 < total:
      sock.settimeout(idle)
      try:
        chunk = sock.recv(4096)
      except socket.timeout:
        break
      if not chunk:
        closed = True
        break
      if first < 0:
        first = time.monotonic() - t0
      buf += chunk
  return buf, closed, first


def parse_atrrelais(raw: bytes) -> dict | None:
  """Analyse une réponse ATRRELAIS selon les deux dispositions possibles.

  - 'A' : FF 00 C0 + 192 valeurs            (doc, ligne ATRRELAIS ; 195 octets)
  - 'B' : FF 00 00 C0 + 192 valeurs + CRC   (autres lignes de la doc ; 197)
  Retourne None si aucune des deux ne correspond.
  """
  if raw[:3] == bytes([0xFF, 0x00, 0xC0]):
    hdr = 3
  elif raw[:4] == bytes([0xFF, 0x00, 0x00, 0xC0]):
    hdr = 4
  else:
    return None
  payload = raw[hdr:hdr + N_OUTPUTS]
  extra = raw[hdr + N_OUTPUTS:]
  crc_ok = None
  if len(extra) == 1:
    crc_ok = extra[0] == (sum(payload) & 0xFF)
  return {
      "header_len": hdr,
      "payload": payload,
      "extra": extra,
      "crc_ok": crc_ok,
      "complete": len(payload) == N_OUTPUTS,
      # raw[N + offset] = sortie N (N = 1..192)
      "offset": hdr - 1,
  }


class Dme:
  """Petit client de test : construit les trames avec le code du dépôt."""

  def __init__(self) -> None:
    const, dme_lan = load_modules()
    self.const = const
    self._dev = dme_lan.DomestiaDME(ip=HOST, tcp_port=PORT)

  def frame(self, cmd: int, params: list[int]) -> bytes:
    return self._dev._build_frame(cmd, params)

  def read_levels(self) -> tuple[bytes, dict | None]:
    raw, _, _ = exchange(self.frame(self.const.CMD_ATRRELAIS, []))
    return raw, parse_atrrelais(raw)

  def level(self, out_id: int) -> int | None:
    """Niveau (0..64) d'une sortie selon l'analyse auto de l'en-tête."""
    _, info = self.read_levels()
    if not info or not info["complete"]:
      return None
    return info["payload"][out_id - 1]

  def command(self, cmd: int, params: list[int]) -> tuple[bytes, bytes]:
    frame = self.frame(cmd, params)
    raw, _, _ = exchange(frame)
    return frame, raw


def ack_text(raw: bytes) -> str:
  if not raw:
    return "AUCUNE RÉPONSE"
  txt = raw.decode("ascii", errors="replace").strip()
  return f"{txt!r} (HEX: {hexs(raw)})"
