# scripts/test_client.py
"""Valide le NOUVEAU client asynchrone sur le vrai contrôleur, hors Home Assistant.

Usage :
  python scripts/test_client.py [--config domestia_dme.json] [--polls 50]
                                [--write 23] [--watch 30]

  (sans option) : lecture seule -> latence de 50 sondages sur UNE connexion et
                  40 sondages simultanés (le verrou doit éviter tout échec).
  --write ID    : cycle ON / OFF / retour à l'état initial sur UNE sortie
                  (relue après chaque commande) + un NOK volontaire sur une
                  sortie non gradable déclarée (ATCDIM refusé côté contrôleur).
  --watch N     : N secondes de surveillance avec poll_forever (appuyez sur
                  vos boutons) : affiche chaque transition de toutes les sorties.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import statistics
import time

from _common import PKG_DIR, PROJECT_ROOT, load_modules

const, dme_lan = load_modules()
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
  raise SystemExit(
      "Fichier de configuration introuvable (essayé : "
      + ", ".join(str(c) for c in candidates) + "). Utiliser --config."
  )


def load_config(path: Path) -> dict:
  with path.open("r", encoding="utf-8") as f:
    data = json.load(f)
  if not isinstance(data, dict):
    raise SystemExit(f"Format JSON invalide dans {path}.")
  return data


def check(label: str, ok: bool) -> bool:
  print(("  OK   " if ok else "  ÉCHEC ") + label)
  return ok


async def read_only(dme, polls: int) -> None:
  print(f"\n=== Lecture seule : {polls} sondages consécutifs (connexion unique) ===")
  durations = []
  for _ in range(polls):
    t0 = time.monotonic()
    await dme.poll_states()
    durations.append((time.monotonic() - t0) * 1000)
  print(f"  durée min/moy/max : {min(durations):.0f} / {statistics.mean(durations):.0f} "
        f"/ {max(durations):.0f} ms")
  check("contrôleur disponible", dme.available)

  print("\n=== 40 sondages simultanés (le verrou doit les sérialiser) ===")
  t0 = time.monotonic()
  res = await asyncio.gather(*(dme.poll_states() for _ in range(40)),
                             return_exceptions=True)
  errs = [r for r in res if isinstance(r, Exception)]
  check(f"0 erreur sur 40 ({len(errs)} erreurs, {time.monotonic() - t0:.2f} s)", not errs)


async def write_test(dme, out_id: int) -> None:
  print(f"\n=== Écriture sur la sortie {out_id} ===")
  cfg = dme.output_configs[out_id]
  initial = dme.levels[out_id]
  print(f"  {cfg['name']} : état initial {initial}")
  await dme.set_output_on(out_id)
  check("ATRLON -> sortie allumée (relue)", dme.states[out_id])
  await dme.set_output_off(out_id)
  check("ATRLOFF -> sortie éteinte (relue)", not dme.states[out_id])
  await dme.set_output_on(out_id) if initial else await dme.set_output_off(out_id)
  check(f"retour à l'état initial ({initial > 0})", dme.states[out_id] == (initial > 0))

  nondim = next((i for i, c in dme.output_configs.items()
                 if c["entity_type"] == "light" and c["dimmer_profile"] == "non_dimmable"), None)
  if nondim is not None:
    print(f"  NOK volontaire : ATCDIM sur la sortie non gradable {nondim}")
    try:
      await dme._command(const.CMD_ATCDIM, [nondim, 32], "ATCDIM")
      check("NOK reçu", False)
    except DomestiaError as err:
      check(f"NOK reçu et signalé ({str(err)[:60]}...)", "NOK" in str(err))
    await dme.poll_states()
    check("connexion toujours synchronisée après NOK", dme.available)


async def watch(dme, seconds: float, interval: float) -> None:
  virtual = [i for i, c in sorted(dme.output_configs.items()) if c["entity_type"] == "virtual"]

  def snapshot() -> dict:
    return {i: dme.levels[i] for i in virtual}

  print(f"\n=== Surveillance {seconds:.0f} s (poll_forever, {interval} s) ===")
  print(f"  Sorties virtuelles au départ : {snapshot()}")
  print("  >>> APPUYEZ MAINTENANT sur vos boutons <<<")
  print("  (une sortie déjà dans l'état 'appuyé' ne change plus : la réarmer d'abord)")
  t0 = time.monotonic()
  count = 0

  def on_change(changed):
    nonlocal count
    t = time.monotonic() - t0
    if changed is None:
      print(f"  t={t:6.2f} s  disponibilité : {'OK' if dme.available else 'PERDUE'}")
      return
    for out_id in sorted(changed):
      count += 1
      print(f"  t={t:6.2f} s  sortie {out_id:3d} {dme.output_configs[out_id]['name']:<26} "
            f"-> {dme.levels[out_id]}")

  dme.add_listener(on_change)
  task = asyncio.create_task(dme.poll_forever(interval))
  while True:
    remaining = seconds - (time.monotonic() - t0)
    if remaining <= 0:
      break
    await asyncio.sleep(min(10.0, remaining))
    remaining = seconds - (time.monotonic() - t0)
    if remaining > 1:
      print(f"  ... {remaining:.0f} s restantes")
  task.cancel()
  try:
    await task
  except asyncio.CancelledError:
    pass
  print(f"\n  {count} changement(s) détecté(s).")
  print(f"  Sorties virtuelles à la fin : {snapshot()}")
  if count == 0:
    print("  Aucun changement : pas d'appui pendant la fenêtre, ou sortie déjà dans "
          "l'état 'appuyé' (la remettre à l'état opposé et relancer).")


async def main_async(args: argparse.Namespace) -> None:
  cfg_path = find_config(args.config)
  cfg = load_config(cfg_path)
  ctrl = cfg.get("controller", {})
  if not ctrl.get("host"):
    raise SystemExit(f"controller.host est obligatoire dans {cfg_path}.")
  dme = DomestiaDME(ip=str(ctrl["host"]),
                    tcp_port=int(ctrl.get("port", 52001)),
                    outputs=cfg.get("outputs", []))
  print(f"Contrôleur {dme.ip}:{dme.tcp_port}, config {cfg_path.name}, "
        f"{len(dme.output_configs)} sorties")
  try:
    await dme.poll_states()
    if args.write is None and not args.watch:
      await read_only(dme, args.polls)
    if args.write is not None:
      if args.write not in dme.output_configs:
        raise SystemExit(f"Sortie {args.write} absente de la configuration.")
      await write_test(dme, args.write)
    if args.watch:
      await watch(dme, args.watch, args.interval)
  finally:
    await dme.close()


def main() -> None:
  ap = argparse.ArgumentParser()
  ap.add_argument("--config")
  ap.add_argument("--polls", type=int, default=50)
  ap.add_argument("--write", type=int)
  ap.add_argument("--watch", type=float, default=0)
  ap.add_argument("--interval", type=float, default=0.3)
  asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
  main()
