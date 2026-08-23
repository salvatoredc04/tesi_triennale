#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
modello.py — client del modello.

I token non si stimano mai: si leggono dai metadati della risposta. E' la
ragione per cui la terminazione a budget e' un criterio e non un'approssimazione.
"""

import logging
import os
import time

# La libreria avvisa a ogni chiamata che non conviene usare l'automatic function
# calling fuori da Chat. Non usiamo funzioni: l'avviso e' solo rumore, e su
# migliaia di chiamate rende illeggibile il diario della campagna.
for _nome in ("google_genai.models", "google.genai.models"):
    logging.getLogger(_nome).setLevel(logging.ERROR)


class Modello(object):

    def __init__(self, conf):
        chiave = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not chiave:
            raise RuntimeError(
                "GEMINI_API_KEY non impostata. Su Windows:  set GEMINI_API_KEY=...")
        from google import genai
        from google.genai import types
        self.genai = genai
        self.tipi = types
        self.client = genai.Client(api_key=chiave)
        self.nome = conf["modello"]
        self.conf = conf
        self.ultima_chiamata = 0.0

    def _attendi(self):
        pausa = self.conf.get("pausa_chiamate", 4)
        trascorso = time.time() - self.ultima_chiamata
        if trascorso < pausa:
            time.sleep(pausa - trascorso)
        self.ultima_chiamata = time.time()

    def genera(self, testo, immagini):
        """Ritorna (risposta, token_in, token_out, token_pensiero, latenza_ms, errore).

        I token di ragionamento si restituiscono a parte perche' sul modello in
        uso non si possono spegnere, valgono circa 350 per chiamata e si pagano:
        sommarli al budget e' l'unico modo perche' la terminazione a budget
        misuri quello che dice di misurare (decisione 22).
        """
        self._attendi()
        contenuti = []
        for png in immagini:
            contenuti.append(self.tipi.Part.from_bytes(data=png, mime_type="image/png"))
        contenuti.append(testo)

        cfg = self.tipi.GenerateContentConfig(
            temperature=self.conf.get("temperatura", 1.0),
            top_p=self.conf.get("top_p", 0.9),
            max_output_tokens=self.conf.get("max_output_tokens", 120),
            seed=self.conf.get("seed"),
        )

        inizio = time.time()
        try:
            r = self.client.models.generate_content(
                model=self.nome, contents=contenuti, config=cfg)
        except Exception as exc:
            return None, 0, 0, 0, int((time.time() - inizio) * 1000), str(exc)
        latenza = int((time.time() - inizio) * 1000)

        uso = getattr(r, "usage_metadata", None)
        token_in = getattr(uso, "prompt_token_count", 0) or 0
        token_out = getattr(uso, "candidates_token_count", 0) or 0
        token_pensiero = getattr(uso, "thoughts_token_count", 0) or 0
        testo_risposta = getattr(r, "text", None)
        return testo_risposta, token_in, token_out, token_pensiero, latenza, None

    def versione(self):
        """Nome esatto del modello, da salvare con il run: senza, i numeri non
        sono riproducibili."""
        try:
            info = self.client.models.get(model=self.nome)
            return getattr(info, "name", self.nome).replace("models/", "")
        except Exception:
            return self.nome
