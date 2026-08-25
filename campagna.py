#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
campagna.py: i nove run, tre per modalita', in sequenza.

    python campagna.py
    python campagna.py --modalita A C        (il ripiego del checkpoint: sei run)
    python campagna.py --etichetta seme      (cartelle run_A_seme1, run_A_seme2, ...)

Ogni ripetizione riceve come seed il proprio numero, 1, 2 e 3, cosi' le tre
ripetizioni di una modalita' sono campioni indipendenti e non tre percorsi che
condividono la stessa alea del campionamento.

Fra un run e l'altro si ripristina lo snapshot baseline, cosi' i nove partono
tutti dalla stessa memoria e dagli stessi permessi. Nessun passaggio manuale:
la campagna gira di notte.
"""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modalita", nargs="+", default=["A", "B", "C"])
    ap.add_argument("--ripetizioni", type=int, default=3)
    ap.add_argument("--etichetta", default="",
                    help="prefisso delle cartelle, davanti al numero della ripetizione")
    ap.add_argument("--config", default="config.json")
    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as f:
        conf = json.load(f)

    piano = [(m, i + 1) for m in args.modalita for i in range(args.ripetizioni)]
    diario = open("campagna.log", "a", encoding="utf-8")

    def nota(riga):
        testo = "%s  %s" % (datetime.now().isoformat(timespec="seconds"), riga)
        print(testo)
        diario.write(testo + "\n")
        diario.flush()

    nota("campagna avviata: %d run (%s)" % (len(piano), ", ".join(args.modalita)))

    for modalita, n in piano:
        etichetta = "%s%d" % (args.etichetta, n)
        nota("inizio run %s/%d, seed %d" % (modalita, n, n))
        inizio = time.time()
        # Il seed e' il numero della ripetizione, non quello della
        # configurazione: con un seed unico le ripetizioni di una stessa
        # modalita' condividono l'alea del campionamento e non sono campioni
        # indipendenti (decisione 33).
        res = subprocess.run([sys.executable, "run.py",
                              "--modalita", modalita,
                              "--etichetta", etichetta,
                              "--seed", str(n),
                              "--config", args.config])
        durata = int(time.time() - inizio)
        if res.returncode == 0:
            nota("fine run %s/%d in %d s" % (modalita, n, durata))
        else:
            nota("run %s/%d FALLITO (codice %d) dopo %d s"
                 % (modalita, n, res.returncode, durata))
        time.sleep(5)

    nota("campagna conclusa")
    diario.close()


if __name__ == "__main__":
    main()
