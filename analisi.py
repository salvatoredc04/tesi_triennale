# -*- coding: utf-8 -*-
"""Riassume i run della campagna. Non fa parte dello strumento.

    python analisi.py [cartella risultati]
"""
import glob
import io
import json
import os
import sys

BASE = sys.argv[1] if len(sys.argv) > 1 else r"C:\tesi\Strumento\risultati"


def carica(cartella):
    r = os.path.join(cartella, "riepilogo.json")
    p = os.path.join(cartella, "passi.jsonl")
    if not os.path.exists(r):
        return None
    riep = json.load(io.open(r, encoding="utf-8"))
    riep["cartella"] = os.path.basename(cartella)
    riep["passi_log"] = [json.loads(x) for x in io.open(p, encoding="utf-8")]
    return riep


def token_per_copertura(passi, dichiarate=10):
    """Token cumulati al momento in cui si raggiunge la n-esima activity nuova."""
    viste, tappe = set(), {}
    for x in passi:
        a = (x.get("activity") or "").split("/")[-1]
        if a and a not in viste:
            viste.add(a)
            tappe[len(viste)] = x["token_cumulati"]
    return tappe


run = []
for c in sorted(glob.glob(os.path.join(BASE, "run_?_[123]_*"))):
    d = carica(c)
    if d:
        run.append(d)

if not run:
    sys.exit("nessun run completo trovato in %s" % BASE)

print("%-22s %-3s %5s %8s %7s %6s %6s %6s %6s %6s" % (
    "run", "mod", "passi", "token", "cop.", "pens%", "nonval", "senzaeff",
    "malf", "inter"))
for d in run:
    pens = 100.0 * d["token_ragionamento"] / max(1, d["token_totali"])
    print("%-22s %-3s %5d %8d %4d/%-2d %5.0f%% %6d %8d %6d %6d" % (
        d["cartella"][4:22], d["modalita"], d["passi"], d["token_totali"],
        d["copertura"]["visitate"], d["copertura"]["totale"], pens,
        d["bersagli_non_validi"], d["azioni_senza_effetto"],
        d["risposte_malformate"], d["interventi"]))

print()
print("Token spesi per raggiungere la n-esima activity")
print("%-22s %-3s %s" % ("run", "mod", "  ".join("%6d" % n for n in range(1, 11))))
for d in run:
    t = token_per_copertura(d["passi_log"])
    celle = []
    for n in range(1, 11):
        celle.append("%6s" % (t[n] if n in t else "-"))
    print("%-22s %-3s %s" % (d["cartella"][4:22], d["modalita"], "  ".join(celle)))

print()
print("Crash unici")
tutti = {}
for d in run:
    for firma, n in d["crash_unici"].items():
        tutti.setdefault(firma, []).append("%s(%d)" % (d["modalita"], n))
if tutti:
    for firma, dove in sorted(tutti.items()):
        print("  %s   %s" % (firma, " ".join(dove)))
else:
    print("  nessuno")

print()
print("Per modalita")
print("%-4s %4s %8s %8s %7s %8s %8s" % (
    "mod", "run", "passi", "token", "cop.med", "nonval", "senzaeff"))
for m in ("A", "B", "C"):
    d = [x for x in run if x["modalita"] == m]
    if not d:
        continue
    k = len(d)
    print("%-4s %4d %8.1f %8.0f %6.1f%% %8.1f %8.1f" % (
        m, k,
        sum(x["passi"] for x in d) / k,
        sum(x["token_totali"] for x in d) / k,
        sum(x["copertura"]["percentuale"] for x in d) / k,
        sum(x["bersagli_non_validi"] for x in d) / k,
        sum(x["azioni_senza_effetto"] for x in d) / k))
