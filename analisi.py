# -*- coding: utf-8 -*-
"""Riassume i run di una campagna. Non fa parte dello strumento.

    python analisi.py
    python analisi.py risultati
    python analisi.py --campagna seme

Le cartelle si chiamano `run_<modalita>_<etichetta><ripetizione>_<data>`. La
parte non numerica dell'etichetta identifica la campagna: `run_A_1` appartiene
alla campagna senza nome, `run_A_seme1` alla campagna `seme`. Le campagne si
riassumono separatamente, perche' differiscono per come e' scelto il seed e
mescolarle nasconderebbe proprio la differenza che si vuole misurare.
"""
import argparse
import glob
import io
import json
import os
import re

RE_CARTELLA = re.compile(r"^run_([ABC])_(.+)_(\d{8}_\d{6})$")


def campagna_di(etichetta):
    """`1` sta nella campagna senza nome, `seme2` nella campagna `seme`."""
    return etichetta.rstrip("0123456789")


def ripetizione_di(etichetta):
    cifre = etichetta[len(campagna_di(etichetta)):]
    return int(cifre) if cifre else None


def carica(cartella):
    """Il riepilogo e i passi di un run, oppure None se il run non e' finito."""
    nome = os.path.basename(cartella.rstrip("/" + os.sep))
    m = RE_CARTELLA.match(nome)
    if not m:
        return None
    modalita, etichetta, data = m.groups()
    ripetizione = ripetizione_di(etichetta)
    if ripetizione is None:
        return None                       # run di prova, non di campagna
    percorso = os.path.join(cartella, "riepilogo.json")
    if not os.path.exists(percorso):
        return None                       # run interrotto: nessun riepilogo
    d = json.load(io.open(percorso, encoding="utf-8"))
    d["nome"] = nome
    d["campagna"] = campagna_di(etichetta)
    d["ripetizione"] = ripetizione
    d["data"] = data
    d["passi_log"] = [json.loads(x) for x in
                      io.open(os.path.join(cartella, "passi.jsonl"), encoding="utf-8")]
    return d


def token_per_copertura(passi):
    """Token cumulati quando ogni activity nuova viene raggiunta la prima volta."""
    viste, tappe = set(), {}
    for x in passi:
        a = (x.get("activity") or "").split("/")[-1]
        if a and a not in viste:
            viste.add(a)
            tappe[len(viste)] = x["token_cumulati"]
    return tappe


def riassumi(run, denominatore):
    print("%-24s %-3s %5s %8s %7s %6s %6s %8s %6s %6s"
          % ("run", "mod", "passi", "token", "cop.", "pens%", "nonval",
             "senzaeff", "malf", "inter"))
    for d in run:
        pens = 100.0 * d["token_ragionamento"] / max(1, d["token_totali"])
        print("%-24s %-3s %5d %8d %4d/%-2d %5.0f%% %6d %8d %6d %6d"
              % (d["nome"][4:28], d["modalita"], d["passi"], d["token_totali"],
                 d["copertura"]["visitate"], d["copertura"]["totale"], pens,
                 d["bersagli_non_validi"], d["azioni_senza_effetto"],
                 d["risposte_malformate"], d["interventi"]))

    print()
    print("Token spesi per raggiungere la n-esima activity")
    print("%-24s %-3s %s" % ("run", "mod",
                             "  ".join("%6d" % n for n in range(1, denominatore + 1))))
    for d in run:
        t = token_per_copertura(d["passi_log"])
        celle = ["%6s" % (t[n] if n in t else "-") for n in range(1, denominatore + 1)]
        print("%-24s %-3s %s" % (d["nome"][4:28], d["modalita"], "  ".join(celle)))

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
    print("%-4s %4s %8s %8s %8s %8s %9s"
          % ("mod", "run", "passi", "token", "cop.med", "nonval", "senzaeff"))
    for m in ("A", "B", "C"):
        d = [x for x in run if x["modalita"] == m]
        if not d:
            continue
        k = len(d)
        print("%-4s %4d %8.1f %8.0f %7.1f%% %8.1f %8.1f"
              % (m, k,
                 sum(x["passi"] for x in d) / k,
                 sum(x["token_totali"] for x in d) / k,
                 sum(x["copertura"]["percentuale"] for x in d) / k,
                 sum(x["bersagli_non_validi"] for x in d) / k,
                 sum(x["azioni_senza_effetto"] for x in d) / k))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cartella", nargs="?", default="risultati")
    ap.add_argument("--campagna",
                    help="riassume solo questa campagna; senza, le riassume tutte, "
                         "ognuna per conto suo")
    args = ap.parse_args()

    run = [d for d in (carica(c) for c in
                       sorted(glob.glob(os.path.join(args.cartella, "run_*"))))
           if d]
    if not run:
        raise SystemExit("nessun run concluso in %s" % args.cartella)

    campagne = sorted({d["campagna"] for d in run})
    if args.campagna is not None:
        if args.campagna not in campagne:
            raise SystemExit("campagna %r assente. Presenti: %s"
                             % (args.campagna, ", ".join(repr(c) for c in campagne)))
        campagne = [args.campagna]

    for campagna in campagne:
        di_questa = sorted((d for d in run if d["campagna"] == campagna),
                           key=lambda d: (d["modalita"], d["ripetizione"]))
        titolo = "campagna %s" % (repr(campagna) if campagna else "senza nome")
        print("=" * 78)
        print("%s  (%d run)" % (titolo, len(di_questa)))
        print("=" * 78)
        denominatore = max(d["copertura"]["totale"] for d in di_questa)
        riassumi(di_questa, denominatore)
        print()


if __name__ == "__main__":
    main()
