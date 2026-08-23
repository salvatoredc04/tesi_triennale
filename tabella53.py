#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tabella53.py — rigenera la tabella dei costi di sezione 5.3 con il codice dello
strumento, invece che con quello del pilota.

Serve perche' la vista testuale dello strumento non porta il resource-id come
campo (decisione 7), quindi costa meno di quella misurata dal pilota: la colonna
A della tabella va ricontata, altrimenti sezione 5.3 descrive una
rappresentazione diversa da quella usata nei run.

    set GEMINI_API_KEY=...
    python tabella53.py ..\\Pilota

Legge i dump XML e gli screenshot gia' catturati dal pilota, non tocca
l'emulatore, e stampa la tabella in markdown.
"""

import os
import sys

import percezione as perc

SCHERMATE = ["map", "diary", "statistics", "edit_activities", "settings", "main", "menu"]


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else os.path.join("..", "Pilota")
    modello = os.environ.get("MODELLO", "gemini-3.6-flash")

    chiave = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not chiave:
        print("GEMINI_API_KEY non impostata: il conteggio dei token e' gratuito ma "
              "richiede la chiave.")
        return 1
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=chiave)

    def conta_testo(s):
        return client.models.count_tokens(model=modello, contents=s).total_tokens

    def conta_immagine(png, testo=""):
        parte = types.Part.from_bytes(data=png, mime_type="image/png")
        contenuti = [parte, testo] if testo else [parte]
        return client.models.count_tokens(model=modello, contents=contenuti).total_tokens

    righe = []
    somme = [0, 0, 0, 0]
    for nome in SCHERMATE:
        cartella = os.path.join(base, nome)
        xml = open(os.path.join(cartella, "dump.xml"), encoding="utf-8").read()
        png = open(os.path.join(cartella, "schermata.png"), "rb").read()
        elementi = perc.raccogli(xml)
        oss = {"elementi": elementi, "png": png, "larghezza": 1080, "altezza": 1920}

        a, _ = perc.costruisci("A").blocco(oss)
        b, imm_b = perc.costruisci("B").blocco(oss)
        c, imm_c = perc.costruisci("C").blocco(oss)

        ta = conta_testo(a)
        tb = conta_immagine(imm_b[0], b)
        tc = conta_immagine(imm_c[0], c)
        n = len(elementi)
        righe.append((nome, n, ta, tb, tc))
        somme = [somme[0] + n, somme[1] + ta, somme[2] + tb, somme[3] + tc]
        print("  %-16s %3d widget   A %5d   B %5d   C %5d" % (nome, n, ta, tb, tc))

    k = len(righe)
    print("\n| Schermata | Widget interattivi | A - testo | B - screenshot | C - ibrida |")
    print("|---|---:|---:|---:|---:|")
    for nome, n, ta, tb, tc in righe:
        print("| %s | %d | %d | %d | %d |" % (nome, n, ta, tb, tc))
    print("| **media** | %d | **%d** | **%d** | **%d** |"
          % (somme[0] // k, somme[1] // k, somme[2] // k, somme[3] // k))
    print("\nModello usato per il conteggio: %s" % modello)
    return 0


if __name__ == "__main__":
    sys.exit(main())
