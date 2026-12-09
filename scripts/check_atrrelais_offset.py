# scripts/check_atrrelais_offset.py
"""Valide la structure de la réponse ATRRELAIS et l'offset de chaque sortie.

Usage : python scripts/check_atrrelais_offset.py [N° de sortie]

Le script bascule lui-même la sortie choisie (ATTRL) puis la remet dans son
état initial (2e ATTRL). Choisir une lumière NON gradable (ex. 1 ou 10).

Questions tranchées :
  1. En-tête de la réponse : FF 00 C0 (3 octets) ou FF 00 00 C0 (4 octets) ?
  2. Longueur totale (195 / 196 / 197...) et CRC final présent ou non ?
  3. La sortie N se trouve-t-elle bien en raw[N + 2] (valeur utilisée par
     dme_lan.poll_states) ou ailleurs ?
  4. Réponse de ATTRL : "OK" exact ? (octets bruts)
"""
from __future__ import annotations

import sys
import time

from _common import Dme, HOST, PORT, ack_text, hexs, parse_atrrelais


def describe(label: str, raw: bytes) -> dict | None:
  print(f"\n--- {label} ---")
  print(f"RX : {len(raw)} octets ; début : {hexs(raw[:8])} ; fin : {hexs(raw[-3:])}")
  info = parse_atrrelais(raw)
  if info is None:
    print("  /!\\ En-tête inconnu (ni FF 00 C0 ni FF 00 00 C0).")
    return None
  print(f"  En-tête        : {info['header_len']} octets")
  print(f"  Valeurs        : {len(info['payload'])} (attendu 192)")
  print(f"  Octets en trop : {hexs(info['extra'])}")
  if info["crc_ok"] is not None:
    print(f"  CRC final      : {'OK' if info['crc_ok'] else 'FAUX'} "
          "(somme des 192 valeurs & 0xFF)")
  return info


def main() -> None:
  dme = Dme()
  print(f"Contrôleur : {HOST}:{PORT}")
  out_id = int(sys.argv[1]) if len(sys.argv) > 1 else int(
      input("N° de la sortie à basculer (lumière non gradable) : "))
  toggle = dme.const.CMD_ATTRL

  raw_a, info_a = dme.read_levels()
  describe("Capture A (état initial)", raw_a)
  if info_a is None:
    return

  input(f"\nEntrée pour basculer la sortie {out_id} (ATTRL)...")
  frame, ack = dme.command(toggle, [out_id])
  print(f"TX : {hexs(frame)}\nACK : {ack_text(ack)}")
  time.sleep(0.5)
  raw_b, info_b = dme.read_levels()
  describe("Capture B (après ATTRL)", raw_b)

  frame, ack = dme.command(toggle, [out_id])
  print(f"\nRetour à l'état initial : ACK {ack_text(ack)}")
  time.sleep(0.5)
  raw_c, _ = dme.read_levels()

  print("\n=== Différences A -> B (octets bruts) ===")
  if len(raw_a) != len(raw_b):
    print(f"Longueurs différentes ({len(raw_a)} vs {len(raw_b)}) : relancer.")
    return
  # On ignore l'éventuel octet CRC final : il change avec les valeurs.
  limit = info_a["header_len"] + len(info_a["payload"])
  diffs = [(i, raw_a[i], raw_b[i]) for i in range(limit) if raw_a[i] != raw_b[i]]
  for i, v1, v2 in diffs:
    print(f"  raw[{i:3d}] : {v1:3d} -> {v2:3d}   (raw[i] - N = {i - out_id})")

  print("\n=== Verdict ===")
  if len(diffs) == 1:
    offset = diffs[0][0] - out_id
    print(f"Sortie {out_id} trouvée en raw[N + {offset}].")
    if offset == 2:
      print("=> OK : correspond à poll_states (raw[N + 2]).")
    else:
      print(f"=> A CORRIGER : poll_states utilise N + 2, il faut N + {offset}.")
  elif not diffs:
    print("Aucune différence : la sortie n'a pas changé (ACK NOK ? mode RUN ?).")
  else:
    print("Plusieurs différences (autre action en cours ?) : relancer.")
  stable = raw_a == raw_c
  print("Retour à l'état initial : " + ("identique." if stable else "DIFFÉRENT (vérifier)."))
  print(f"Offset déduit de l'en-tête : raw[N + {info_a['offset']}]")


if __name__ == "__main__":
  main()
