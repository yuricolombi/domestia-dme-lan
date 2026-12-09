# scripts/probe_discovery.py
"""Lecture seule : types, noms, commande 156 et écho d'identifiant de requête.

Usage : python scripts/probe_discovery.py [--config chemin/domestia_dme.json]

Aucune commande d'écriture n'est envoyée (ATRSTYPE, ATRNOMS, ATRRELAIS,
ATRVOLETS uniquement). Peut être lancé à tout moment.

Questions tranchées :
  1. Types de sortie (ATRSTYPE) : correspondent-ils à votre JSON ?
     (0 toggle, 1 relais, 2-5 timers, 6/7 dimmers, 8-10 volets, 11 capteur,
     12-15 RGB, 255 inutilisée)
  2. Noms des sorties (ATRNOMS), tels que programmés dans Home Manager.
  3. La commande 156 (ATRVOLETS) renvoie-t-elle les mêmes valeurs que 60 ?
  4. Le contrôleur renvoie-t-il un octet supplémentaire envoyé après le CRC
     (technique d'identifiant de requête d'une autre intégration) ?
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from _common import HOST, PORT, PKG_DIR, PROJECT_ROOT, Dme, exchange, hexs, parse_atrrelais

TYPE_NAMES = {
    0: "toggle", 1: "relais", 2: "timer toggle min", 3: "timer toggle s",
    4: "timer relance min", 5: "timer relance s", 6: "dimmer stop",
    7: "dimmer continu", 8: "volet descente", 9: "volet monte",
    10: "volet 1 BP", 11: "relais capteur", 12: "RGB R", 13: "RGB G",
    14: "RGB B", 15: "RGB W", 255: "inutilisée",
}
CMD_ATRNOMS, CMD_ATRSTYPE, CMD_ATRVOLETS = 62, 66, 156


def find_config(explicit: str | None) -> Path | None:
  candidates = [Path(explicit)] if explicit else [
      PROJECT_ROOT / "domestia_dme.json", PKG_DIR / "domestia_dme.json",
      PKG_DIR / "config.json", Path(__file__).resolve().parent / "domestia_dme.json"]
  return next((p for p in candidates if p.exists()), None)


def read_types(dme: Dme) -> dict[int, int] | None:
  raw, _, _ = exchange(dme.frame(CMD_ATRSTYPE, []), idle=0.3)
  print(f"ATRSTYPE : {len(raw)} octets ; début {hexs(raw[:5])} ; fin {hexs(raw[-2:])}")
  if raw[:4] != bytes([0xFF, 0x00, 0x00, 0xC0]) or len(raw) < 196:
    print("  /!\\ Format inattendu (attendu FF 00 00 C0 + 192 types + CRC).")
    return None
  types = raw[4:196]
  if len(raw) >= 197:
    ok = raw[196] == (sum(types) & 0xFF)
    print(f"  CRC final : {'OK' if ok else 'FAUX'} (somme des 192 types & 0xFF)")
  return {i + 1: t for i, t in enumerate(types)}


def read_name(dme: Dme, out_id: int) -> str:
  raw, _, _ = exchange(dme.frame(CMD_ATRNOMS, [out_id]), idle=0.15)
  if len(raw) < 5:
    return f"<réponse invalide {hexs(raw)}>"
  name = ""
  for b in raw[4:]:
    if b in (0x00, 0xFF):
      break
    name += chr(b)
  return name.strip()


def compare_config(types: dict[int, int], cfg_path: Path) -> None:
  data = json.loads(cfg_path.read_text(encoding="utf-8"))
  outputs = data["outputs"] if isinstance(data, dict) else data
  print(f"\n=== Types contrôleur vs {cfg_path.name} ===")
  issues = 0
  for item in outputs:
    oid, etype = int(item["id"]), item.get("entity_type", "light")
    t = types.get(oid)
    prof = item.get("dimmer_profile") or item.get("profile", "non_dimmable")
    msgs = []
    if t == 255:
      msgs.append("sortie INUTILISÉE dans le contrôleur")
    if etype == "light" and t in (6, 7) and prof == "non_dimmable":
      msgs.append("type dimmer mais profil non_dimmable")
    if etype == "light" and t not in (6, 7) and prof in ("standard", "hysteresis"):
      msgs.append(f"profil {prof} mais type {t} ({TYPE_NAMES.get(t, '?')}), pas un dimmer")
    if t in (8, 9, 10):
      msgs.append("c'est un volet (cover), pas une lumière/switch")
    flag = "  /!\\ " + " ; ".join(msgs) if msgs else ""
    issues += bool(msgs)
    print(f"  ID {oid:3d} {item.get('name', ''):<28} cfg={etype}/{prof:<12} "
          f"type={t} ({TYPE_NAMES.get(t, '?')}){flag}")
  declared = {int(i["id"]) for i in outputs}
  extra = [i for i, t in types.items() if t != 255 and i not in declared]
  print(f"\n{issues} incohérence(s). Sorties actives non déclarées dans le JSON : {extra or 'aucune'}")


def compare_60_156(dme: Dme) -> None:
  print("\n=== Commande 60 (ATRRELAIS) vs 156 (ATRVOLETS) ===")
  raw60, info60 = dme.read_levels()
  raw156, _, _ = exchange(dme.frame(CMD_ATRVOLETS, []), idle=0.3)
  print(f"  60 : {len(raw60)} octets, début {hexs(raw60[:4])}")
  print(f"  156: {len(raw156)} octets, début {hexs(raw156[:4])}, fin {hexs(raw156[-2:])}")
  info156 = parse_atrrelais(raw156)
  if not info60 or not info156:
    print("  /!\\ Une des réponses n'a pas l'en-tête FF 00 C0 attendu.")
    return
  diffs = [(i + 1, a, b) for i, (a, b) in enumerate(zip(info60["payload"], info156["payload"])) if a != b]
  print(f"  Octets de fin de 156 : {hexs(info156['extra'])} (CRC ?)")
  print("  Valeurs identiques pour les 192 sorties." if not diffs else
        "  Différences (sortie: valeur60 -> valeur156) : " + ", ".join(f"{o}: {a}->{b}" for o, a, b in diffs[:20]))


def probe_request_id(dme: Dme) -> None:
  print("\n=== Écho d'un octet supplémentaire après le CRC ===")
  frame = dme.frame(dme.const.CMD_ATRRELAIS, [])
  base, _, _ = exchange(frame, idle=0.3)
  rid = 0x2A
  raw, _, _ = exchange(frame + bytes([rid]), idle=0.3)
  print(f"  sans octet : {len(base)} octets ; avec 0x{rid:02X} ajouté : {len(raw)} octets, fin {hexs(raw[-2:])}")
  if len(raw) == len(base) + 1 and raw[-1] == rid:
    print("  => le contrôleur ÉCHO l'octet supplémentaire en fin de réponse.")
  elif len(raw) == len(base):
    print("  => octet supplémentaire ignoré, sans écho.")
  else:
    print("  => comportement inattendu (voir longueurs).")


def main() -> None:
  ap = argparse.ArgumentParser()
  ap.add_argument("--config")
  ap.add_argument("--names", default="config", help="'config' (IDs du JSON), 'all' (sorties actives) ou 'none'")
  args = ap.parse_args()
  print(f"Contrôleur : {HOST}:{PORT}  (lecture seule)\n")
  dme = Dme()
  types = read_types(dme)
  cfg = find_config(args.config)
  if types and cfg:
    compare_config(types, cfg)
  elif types:
    print("Aucun fichier de config trouvé (--config chemin).")
  if types and args.names != "none":
    ids = ([i for i, t in types.items() if t != 255] if args.names == "all"
           else sorted(int(i["id"]) for i in (json.loads(cfg.read_text(encoding="utf-8"))["outputs"] if cfg else [])))
    print(f"\n=== Noms programmés (ATRNOMS) pour {len(ids)} sortie(s) ===")
    for oid in ids:
      print(f"  {oid:3d} : {read_name(dme, oid)}")
  compare_60_156(dme)
  probe_request_id(dme)


if __name__ == "__main__":
  main()
