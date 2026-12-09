# scripts/main.py
"""Console de test du client Domestia DME-LAN (sans Home Assistant).

Usage : python scripts/main.py [--config chemin/domestia_dme.json]
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys
from typing import Any

from _common import PKG_DIR, PROJECT_ROOT, load_modules

_, dme_lan = load_modules()
if not hasattr(dme_lan, "DomestiaError"):
  raise SystemExit(
      "custom_components/domestia_dme/dme_lan.py est l'ANCIENNE version (synchrone). "
      "Copiez la nouvelle version de dme_lan.py ET de const.py, puis relancez."
  )
DomestiaDME, DomestiaError = dme_lan.DomestiaDME, dme_lan.DomestiaError


def find_config(explicit: str | None) -> Path:
  candidates = [Path(explicit)] if explicit else [
      PROJECT_ROOT / "domestia_dme.json",
      PKG_DIR / "domestia_dme.json",
      PKG_DIR / "config.json",
  ]
  for path in candidates:
    if path.exists():
      return path
  raise FileNotFoundError(
      "Fichier de configuration introuvable (essayé : "
      + ", ".join(str(c) for c in candidates) + "). Utiliser --config."
  )


def load_config(path: Path) -> dict[str, Any]:
  with path.open("r", encoding="utf-8") as f:
    data = json.load(f)
  if not isinstance(data, dict):
    raise ValueError(f"Format JSON invalide dans {path}.")
  return data


async def ask(prompt: str) -> str:
  return (await asyncio.get_running_loop().run_in_executor(None, input, prompt)).strip()


def print_states(dme: Any) -> None:
  print("\n--- ÉTAT DES SORTIES ---")
  for out_id, cfg in sorted(dme.output_configs.items()):
    etat = "ON" if dme.states.get(out_id, False) else "OFF"
    etype = cfg.get("entity_type", "-")
    profile = cfg.get("dimmer_profile", "-") if etype == "light" else "-"
    print(
        f"ID {out_id:3d} | {cfg['name']:<26} | Type: {etype:<7} "
        f"| Zone: {cfg.get('area') or '-':<18} | Profil: {profile:<12} "
        f"| État: {etat:<3} | Niveau: {dme.levels.get(out_id, 0):2d}/64"
    )


async def watch(dme: Any, interval: float) -> None:
  print("Surveillance des changements (Ctrl+C pour arrêter)...")
  dme.add_listener(
      lambda ch: print("  disponibilité :", "OK" if dme.available else "PERDUE")
      if ch is None
      else [print(f"  sortie {i:3d} {dme.output_configs[i]['name']:<26} -> "
                  f"{dme.levels[i]}") for i in sorted(ch)]
  )
  try:
    await dme.poll_forever(interval)
  except asyncio.CancelledError:
    pass


async def main_async(args: argparse.Namespace) -> None:
  cfg_path = find_config(args.config)
  cfg = load_config(cfg_path)
  ctrl = cfg.get("controller", {})
  host = str(ctrl.get("host") or "")
  if not host:
    sys.exit(f"controller.host est obligatoire dans {cfg_path}.")
  port = int(ctrl.get("port", 52001))
  dme = DomestiaDME(ip=host, tcp_port=port, outputs=cfg.get("outputs", []))
  try:
    await dme.poll_states()
  except DomestiaError as err:
    print(f"[ATTENTION] Contrôleur injoignable : {err}")

  try:
    while True:
      print(f"\n=== DOMESTIA DME-LAN ({host}:{port}, config {cfg_path.name}) ===")
      print("1. Allumer / éteindre une sortie (ATRLON / ATRLOFF)")
      print("2. Contrôler un variateur 0..100 % (ATCDIM)")
      print("3. Lire et afficher l'état de toutes les sorties (ATRRELAIS)")
      print("4. Surveiller les changements (boutons, sorties virtuelles)")
      print("5. Quitter")
      choix = await ask("Choisissez une option (1-5) : ")
      try:
        if choix == "1":
          num = int(await ask("Numéro de sortie : "))
          if num not in dme.output_configs:
            print(f"[ERREUR] Sortie {num} absente de la configuration.")
            continue
          if (await ask("on / off : ")).lower() in ("on", "1"):
            await dme.set_output_on(num)
          else:
            await dme.set_output_off(num)
          print(f"[ACTION] Sortie {num} -> niveau lu : {dme.levels[num]}")
        elif choix == "2":
          num = int(await ask("Numéro de sortie : "))
          pct = int(await ask("Niveau en pourcentage (0 à 100) : "))
          await dme.dim_output(num, pct)
          print(f"[ACTION] Sortie {num} -> niveau lu : {dme.levels[num]}/64")
        elif choix == "3":
          await dme.poll_states()
          print_states(dme)
        elif choix == "4":
          task = asyncio.create_task(watch(dme, args.interval))
          try:
            await task
          except KeyboardInterrupt:
            task.cancel()
        elif choix == "5":
          break
        else:
          print("[ERREUR] Option invalide.")
      except ValueError:
        print("[ERREUR] Veuillez entrer des valeurs numériques valides.")
      except DomestiaError as err:
        print(f"[ERREUR] {err}")
  finally:
    await dme.close()


def main() -> None:
  ap = argparse.ArgumentParser()
  ap.add_argument("--config")
  ap.add_argument("--interval", type=float, default=0.3)
  try:
    asyncio.run(main_async(ap.parse_args()))
  except KeyboardInterrupt:
    print("\nInterrompu.")
  except FileNotFoundError as err:
    sys.exit(str(err))


if __name__ == "__main__":
  main()
