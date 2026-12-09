# scripts/test_virtual.py
"""Teste les commandes d'écriture sur UNE seule sortie virtuelle (défaut : 23 / IV3).

Usage : python scripts/test_virtual.py [--id 23]

Séquence (état lu par ATRRELAIS après chaque commande) :
  ATRLON, ATRLOFF, ATWRELAIS 0xFE, ATWRELAIS 0, ATTRL, ATWRELAIS 0xFF (x2),
  ATWRELAIS 1, ATWRELAIS 64, puis retour à l'état initial.

Questions tranchées : valeur lue quand la sortie est "ON" (1 ou 64 ?), ATWRELAIS
0xFE = "ON dernière valeur" ?, ATWRELAIS 0xFF = bascule (comme le suggère la doc) ?,
réponse (ACK) d'ATWRELAIS.
/!\\ Peut déclencher le scénario Domestia lié à cette sortie : n'utiliser que
sur une sortie dont l'action est sans conséquence.
"""
from __future__ import annotations

import argparse
import time

from _common import Dme, HOST, PORT, ack_text, hexs

CMD_ATWRELAIS = 150


def main() -> None:
  ap = argparse.ArgumentParser()
  ap.add_argument("--id", type=int, default=23)
  out = ap.parse_args().id
  dme = Dme()
  c = dme.const
  print(f"Contrôleur : {HOST}:{PORT} ; sortie testée : {out}")
  initial = dme.level(out)
  print(f"État initial lu : {initial}")
  input("Entrée pour lancer la séquence (Ctrl+C pour annuler)...")

  steps = [
      ("ATRLON", c.CMD_ATRLON, [out]),
      ("ATRLOFF", c.CMD_ATRLOFF, [out]),
      ("ATWRELAIS FE", CMD_ATWRELAIS, [out, 0xFE]),
      ("ATWRELAIS 0", CMD_ATWRELAIS, [out, 0]),
      ("ATTRL", c.CMD_ATTRL, [out]),
      ("ATWRELAIS FF", CMD_ATWRELAIS, [out, 0xFF]),
      ("ATWRELAIS FF", CMD_ATWRELAIS, [out, 0xFF]),
      ("ATWRELAIS 1", CMD_ATWRELAIS, [out, 1]),
      ("ATWRELAIS 64", CMD_ATWRELAIS, [out, 64]),
  ]
  summary = []
  for label, cmd, params in steps:
    frame, ack = dme.command(cmd, params)
    time.sleep(0.2)
    lvl = dme.level(out)
    print(f"  {label:<13} TX {hexs(frame)}  RX {ack_text(ack)}  -> niveau lu : {lvl}")
    summary.append((label, ack, lvl))

  print("\nRetour à l'état initial...")
  if (initial or 0) == 0:
    dme.command(c.CMD_ATRLOFF, [out])
  else:
    dme.command(c.CMD_ATRLON, [out])
  time.sleep(0.2)
  print(f"  niveau final : {dme.level(out)} (initial {initial})")

  print("\n=== Lecture ===")
  on_vals = sorted({lvl for _, _, lvl in summary if lvl})
  print(f"Valeurs lues quand ON : {on_vals}")
  fe = next(l for n, _, l in summary if n == "ATWRELAIS FE")
  print(f"ATWRELAIS FE -> {fe} ({'ON' if fe else 'resté OFF'})")
  ff = [l for n, _, l in summary if n == "ATWRELAIS FF"]
  print(f"ATWRELAIS FF x2 -> {ff} ({'bascule' if ff[0] != ff[1] else 'PAS une bascule'})")
  print("ACK ATWRELAIS : " + ", ".join(sorted({repr(a) for n, a, _ in summary if n.startswith('ATWR')})))


if __name__ == "__main__":
  main()
