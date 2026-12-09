# scripts/test_dimmers.py
"""Valide ATCDIM / ATRLON / ATRLOFF sur les dimmers, avec lecture ATRRELAIS.

Usage : python scripts/test_dimmers.py [--ids 25,26,...] [--negative [--nondim 1]]

Pour chaque dimmer (interactif, 's' pour passer) :
  1. ATCDIM 32/64    -> ACK + niveau lu juste après et 0,3 s après (latence)
  2. ATRLOFF         -> niveau 0 ?
  3. ATRLON          -> revient-il à 32 (dernière valeur) ou saute-t-il à 64 ?
  4. ATCDIM 0 puis ATRLON -> même question après un 0 explicite
  5. Restauration de l'état initial

Avec --negative : ATCDIM sur une sortie non gradable (attendu "NOK") et
ATCDIM avec une valeur > 64 sur le 1er dimmer testé.
"""
from __future__ import annotations

import argparse
import time

from _common import Dme, HOST, PORT, ack_text, hexs

DIMMABLE_IDS = [25, 26, 29, 31, 32, 33, 34, 35]
TEST_LEVEL = 32  # 50 % sur l'échelle 0..64


def lvl(dme: Dme, out_id: int, wait: float = 0.3) -> int | None:
  time.sleep(wait)
  return dme.level(out_id)


def send(dme: Dme, label: str, cmd: int, params: list[int]) -> bytes:
  frame, ack = dme.command(cmd, params)
  print(f"  {label:<10} TX {hexs(frame)}  RX {ack_text(ack)}")
  return ack


def test_one(dme: Dme, out_id: int) -> dict:
  c = dme.const
  res: dict = {"id": out_id}
  res["initial"] = dme.level(out_id)
  print(f"  niveau initial : {res['initial']}/64")

  res["ack_dim"] = send(dme, "ATCDIM 32", c.CMD_ATCDIM, [out_id, TEST_LEVEL])
  t0 = time.monotonic()
  res["immediate"] = dme.level(out_id)
  res["immediate_ms"] = int((time.monotonic() - t0) * 1000)
  res["after_dim"] = lvl(dme, out_id)
  print(f"  niveau lu tout de suite : {res['immediate']} ; après 0,3 s : {res['after_dim']}")

  send(dme, "ATRLOFF", c.CMD_ATRLOFF, [out_id])
  res["after_off"] = lvl(dme, out_id)
  print(f"  après ATRLOFF : {res['after_off']}")

  send(dme, "ATRLON", c.CMD_ATRLON, [out_id])
  res["after_on"] = lvl(dme, out_id)
  print(f"  après ATRLON  : {res['after_on']}")

  send(dme, "ATCDIM 0", c.CMD_ATCDIM, [out_id, 0])
  res["after_dim0"] = lvl(dme, out_id)
  send(dme, "ATRLON", c.CMD_ATRLON, [out_id])
  res["after_on2"] = lvl(dme, out_id)
  print(f"  après ATCDIM 0 : {res['after_dim0']} ; puis ATRLON : {res['after_on2']}")

  init = res["initial"] or 0
  if init == 0:
    send(dme, "restaure", c.CMD_ATRLOFF, [out_id])
  else:
    send(dme, "restaure", c.CMD_ATCDIM, [out_id, init])
  res["restored"] = lvl(dme, out_id)
  print(f"  niveau restauré : {res['restored']} (initial {res['initial']})")
  return res


def negative_tests(dme: Dme, nondim: int, dimmable: int | None) -> None:
  c = dme.const
  print(f"\n=== Tests négatifs ===\nATCDIM sur la sortie NON gradable {nondim} :")
  before = dme.level(nondim)
  send(dme, "ATCDIM 32", c.CMD_ATCDIM, [nondim, TEST_LEVEL])
  after = lvl(dme, nondim)
  print(f"  niveau {before} -> {after} (attendu : NOK et pas de changement)")
  if dimmable is not None:
    print(f"ATCDIM valeur > 64 sur le dimmer {dimmable} :")
    before = dme.level(dimmable)
    for val in (65, 255):
      send(dme, f"ATCDIM {val}", c.CMD_ATCDIM, [dimmable, val])
      print(f"  niveau lu : {lvl(dme, dimmable)}")
    init = before or 0
    send(dme, "restaure", c.CMD_ATCDIM if init else c.CMD_ATRLOFF,
         [dimmable, init] if init else [dimmable])


def verdict(results: list[dict]) -> None:
  print("\n=== Synthèse ===")
  for r in results:
    ok_dim = r["after_dim"] == TEST_LEVEL
    restores = r["after_on"] == TEST_LEVEL
    print(f"ID {r['id']:3d} | ACK dim {r['ack_dim']!r} | niveau {r['after_dim']} "
          f"({'OK' if ok_dim else 'DIFFÉRENT de 32'}) | lecture immédiate "
          f"{r['immediate']} ({r['immediate_ms']} ms) | ATRLON -> {r['after_on']} "
          f"({'dernière valeur' if restores else '64/autre'}) | "
          f"après ATCDIM 0 + ATRLON -> {r['after_on2']} | restauré {r['restored']}")
  print("\nLecture : si ATRLON restaure la dernière valeur, dme_lan.set_output_on "
        "ne doit plus forcer le niveau à 64 (états optimistes faux).")


def main() -> None:
  ap = argparse.ArgumentParser()
  ap.add_argument("--ids", default=",".join(map(str, DIMMABLE_IDS)))
  ap.add_argument("--negative", action="store_true")
  ap.add_argument("--nondim", type=int, default=1)
  args = ap.parse_args()
  ids = [int(x) for x in args.ids.split(",") if x.strip()]

  print(f"Contrôleur : {HOST}:{PORT}")
  dme = Dme()
  results = []
  for out_id in ids:
    rep = input(f"\nEntrée = tester la sortie {out_id} (50 %), 's' = passer : ")
    if rep.strip().lower() == "s":
      continue
    print(f"--- Sortie {out_id} ---")
    results.append(test_one(dme, out_id))
  if results:
    verdict(results)
  if args.negative:
    negative_tests(dme, args.nondim, ids[0] if ids else None)


if __name__ == "__main__":
  main()
