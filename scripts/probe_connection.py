# scripts/probe_connection.py
"""Sonde le comportement réseau du contrôleur (lecture seule, aucune commande).

Usage :
  python scripts/probe_connection.py                 # persistance + concurrence + débit
  python scripts/probe_connection.py --watch 30 --ids 21,22,23,24 [--interval 0.2] [--fast]
  python scripts/probe_connection.py --watch 30 --ids all --fast   # toutes les sorties
  python scripts/probe_connection.py --listen 30     # écoute passive (push ?)

Questions tranchées :
  - Le contrôleur ferme-t-il la connexion après chaque réponse ? Accepte-t-il
    plusieurs trames sur une même connexion (-> connexion persistante possible) ?
  - Accepte-t-il plusieurs connexions simultanées (-> verrou indispensable ?)
  - Durée d'un sondage complet (connexion + ATRRELAIS) et fiabilité à cadence rapide.
  - --watch : durée réelle d'un appui sur un bouton relié à une sortie virtuelle
    (état fixe ON/OFF ou impulsion ?), pour choisir poll_interval.
"""
from __future__ import annotations

import argparse
import socket
import statistics
import sys
import threading
import time

from _common import Dme, HOST, PORT, exchange, hexs, parse_atrrelais


def poll_frame(dme: Dme) -> bytes:
  return dme.frame(dme.const.CMD_ATRRELAIS, [])


def probe_persistence(dme: Dme) -> None:
  print("\n=== 1. Connexion persistante ===")
  frame = poll_frame(dme)
  with socket.create_connection((HOST, PORT), timeout=3.0) as sock:
    for n in (1, 2, 3):
      sock.sendall(frame)
      buf = b""
      sock.settimeout(0.7)
      closed = False
      try:
        while True:
          chunk = sock.recv(4096)
          if not chunk:
            closed = True
            break
          buf += chunk
      except socket.timeout:
        pass
      except OSError as err:
        print(f"  trame {n} : erreur {err}")
        return
      print(f"  trame {n} : {len(buf)} octets reçus, connexion "
            f"{'FERMÉE par le contrôleur' if closed else 'restée ouverte'}")
      if closed or not buf:
        print("  => une connexion par requête est nécessaire.")
        return
  print("  => plusieurs requêtes sur une même connexion : OK (persistante possible).")


def probe_concurrency(dme: Dme) -> None:
  print("\n=== 2. Connexions simultanées ===")
  frame = poll_frame(dme)
  for count in (2, 5):
    results: list = [None] * count

    def worker(i: int) -> None:
      t0 = time.monotonic()
      try:
        raw, _, first = exchange(frame, idle=0.5, total=6.0)
        results[i] = (len(raw), first if first >= 0 else time.monotonic() - t0, None)
      except Exception as err:  # noqa: BLE001
        results[i] = (0, time.monotonic() - t0, err)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(count)]
    for t in threads:
      t.start()
    for t in threads:
      t.join()
    ok = sum(1 for r in results if r and r[0] >= 195)
    print(f"  {count} en parallèle : {ok}/{count} réponses complètes")
    for i, (size, dur, err) in enumerate(results):
      print(f"    #{i}: {size} octets en {dur * 1000:.0f} ms" + (f"  ERREUR {err}" if err else ""))
  print("  Délais croissants d'une connexion à l'autre = le contrôleur les traite l'une après l'autre.")
  print("  Réponses incomplètes, refus ou resets = sérialiser les accès (threading.Lock / asyncio.Lock).")


def probe_rate(dme: Dme, runs: int = 20) -> None:
  print(f"\n=== 3. Débit : {runs} sondages consécutifs (nouvelle connexion chacun) ===")
  frame = poll_frame(dme)
  durations, bad = [], 0
  for _ in range(runs):
    t0 = time.monotonic()
    try:
      raw, _, first = exchange(frame, idle=0.3, total=3.0)
    except Exception:  # noqa: BLE001
      raw, first = b"", -1.0
    durations.append(first if first >= 0 else time.monotonic() - t0)
    info = parse_atrrelais(raw)
    if not info or not info["complete"]:
      bad += 1
  print(f"  délai jusqu'au 1er octet min/moy/max : {min(durations) * 1000:.0f} / "
        f"{statistics.mean(durations) * 1000:.0f} / {max(durations) * 1000:.0f} ms")
  print(f"  réponses incomplètes ou invalides : {bad}/{runs}")


def _recv_exact(sock: socket.socket, size: int) -> bytes:
  buf = b""
  while len(buf) < size:
    chunk = sock.recv(size - len(buf))
    if not chunk:
      raise ConnectionError("connexion fermée par le contrôleur")
    buf += chunk
  return buf


def watch(
    dme: Dme, seconds: float, ids: list[int], interval: float, fast: bool
) -> None:
  mode = "connexion persistante (rapide)" if fast else "nouvelle connexion à chaque sondage"
  shown = "toutes (1-192)" if len(ids) == 192 else str(ids)
  print(f"\n=== Surveillance {seconds:.0f} s, sorties {shown}, mode : {mode} ===")
  frame = poll_frame(dme)
  last: dict[int, int] = {}
  since: dict[int, float] = {}
  polls = fails = changes = 0
  sock: socket.socket | None = None
  print("Appuyez sur vos boutons : appui bref, appui long, double appui...\n")
  t_start = time.monotonic()
  while time.monotonic() - t_start < seconds:
    t = time.monotonic() - t_start
    raw = b""
    try:
      if fast:
        if sock is None:
          sock = socket.create_connection((HOST, PORT), timeout=2.0)
        sock.sendall(frame)
        raw = _recv_exact(sock, 195)
      else:
        raw, _, _ = exchange(frame, idle=0.15, total=2.0)
    except (OSError, ConnectionError):
      if sock is not None:
        sock.close()
        sock = None
    polls += 1
    info = parse_atrrelais(raw)
    if not info or not info["complete"]:
      fails += 1
      continue
    for out_id in ids:
      val = info["payload"][out_id - 1]
      if out_id in last and last[out_id] != val:
        changes += 1
        print(f"  t={t:7.3f} s  sortie {out_id:3d}: {last[out_id]:2d} -> {val:2d}"
              f"  (resté {t - since[out_id]:.3f} s dans l'état précédent)")
      if last.get(out_id) != val:
        since[out_id] = t
      last[out_id] = val
    if interval > 0:
      time.sleep(interval)
  if sock is not None:
    sock.close()
  elapsed = time.monotonic() - t_start
  print(f"\n=== Bilan : {polls} sondages ({polls / elapsed:.1f}/s), "
        f"{fails} échecs, {changes} changements détectés ===")
  base = {i: last.get(i) for i in ids[:8]}
  print(f"Dernières valeurs lues (8 premières sorties suivies) : {base}")
  print("Lecture : 0 échec + 0 changement = rien n'a bougé OU impulsion plus courte "
        "que l'intervalle réel entre sondages (essayer --fast).")


def listen(seconds: float) -> None:
  """Connexion ouverte sans rien envoyer : le contrôleur pousse-t-il des données ?"""
  print(f"\n=== Écoute passive {seconds:.0f} s (aucune requête envoyée) ===")
  print("Appuyez sur vos boutons pendant l'écoute...\n")
  count = 0
  with socket.create_connection((HOST, PORT), timeout=3.0) as sock:
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
      sock.settimeout(0.5)
      try:
        chunk = sock.recv(4096)
      except socket.timeout:
        continue
      t = time.monotonic() - t0
      if not chunk:
        print(f"  t={t:7.2f} s  connexion FERMÉE par le contrôleur")
        break
      count += 1
      print(f"  t={t:7.2f} s  {len(chunk)} octets : {hexs(chunk[:32])}")
  print(f"\nBilan : {count} message(s) spontané(s) reçu(s).")
  print("0 message = le contrôleur ne pousse rien en TCP : le sondage est nécessaire.")


def main() -> None:
  ap = argparse.ArgumentParser()
  ap.add_argument("--watch", type=float, default=0)
  ap.add_argument("--listen", type=float, default=0, help="écoute passive N secondes")
  ap.add_argument("--ids", default="21,22,23,24", help="liste séparée par des virgules, ou 'all'")
  ap.add_argument("--interval", type=float, default=0.2, help="pause entre sondages (s)")
  ap.add_argument("--fast", action="store_true", help="connexion persistante, sondages en continu")
  args = ap.parse_args()
  print(f"Contrôleur : {HOST}:{PORT}")
  dme = Dme()
  if args.listen:
    listen(args.listen)
    return
  if args.watch:
    ids = list(range(1, 193)) if args.ids == "all" else [int(x) for x in args.ids.split(",")]
    watch(dme, args.watch, ids, 0.0 if args.fast and "--interval" not in sys.argv else args.interval, args.fast)
    return
  probe_persistence(dme)
  probe_concurrency(dme)
  probe_rate(dme)


if __name__ == "__main__":
  main()
