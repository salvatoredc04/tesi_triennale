#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
modello.py — client del modello.

I token non si stimano mai: si leggono dai metadati della risposta. E' la
ragione per cui la terminazione a budget e' un criterio e non un'approssimazione.
"""

import logging
import os
import re
import time

# La libreria avvisa a ogni chiamata che non conviene usare l'automatic function
# calling fuori da Chat. Non usiamo funzioni: l'avviso e' solo rumore, e su
# migliaia di chiamate rende illeggibile il diario della campagna.
for _nome in ("google_genai.models", "google.genai.models"):
    logging.getLogger(_nome).setLevel(logging.ERROR)


TRANSITORI = ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE",
              "500", "INTERNAL", "DEADLINE_EXCEEDED", "504")


def transitorio(messaggio):
    """Un guasto che ha senso riprovare, invece di uno che si ripetera' uguale."""
    return any(s in messaggio for s in TRANSITORI)


def attesa_suggerita(messaggio, predefinita=20):
    """I secondi che l'API stessa chiede di aspettare, se li dice.

    Il messaggio del 429 li porta in due forme, `retryDelay': '57s'` e
    `Please retry in 57.5s`: si prende la prima che si trova.
    """
    for schema in (r"retryDelay'?\s*:\s*'?(\d+(?:\.\d+)?)s",
                   r"retry in\s+(\d+(?:\.\d+)?)s"):
        m = re.search(schema, messaggio)
        if m:
            return float(m.group(1)) + 1
    return predefinita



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
        """Una chiamata al modello. Ritorna un dizionario, mai un'eccezione.

        Distingue due cose che il ciclo non deve confondere: una risposta che
        arriva e non si lascia leggere, che e' una risposta malformata e si
        conta, e una chiamata che non arriva affatto, che e' un guasto
        dell'infrastruttura e non dice niente sulla modalita' (decisione 26).
        """
        contenuti = []
        for png in immagini:
            contenuti.append(self.tipi.Part.from_bytes(data=png, mime_type="image/png"))
        contenuti.append(testo)

        cfg = self.tipi.GenerateContentConfig(
            temperature=self.conf.get("temperatura", 1.0),
            top_p=self.conf.get("top_p", 0.9),
            max_output_tokens=self.conf.get("max_output_tokens", 1024),
            seed=self.conf.get("seed"),
        )

        tentativi = max(1, self.conf.get("tentativi_api", 3))
        attesa_massima = self.conf.get("attesa_massima_s", 90)
        inizio = time.time()
        ultimo_errore = ""

        for tentativo in range(tentativi):
            self._attendi()
            try:
                r = self.client.models.generate_content(
                    model=self.nome, contents=contenuti, config=cfg)
            except Exception as exc:
                ultimo_errore = str(exc)
                if tentativo < tentativi - 1 and transitorio(ultimo_errore):
                    time.sleep(min(attesa_suggerita(ultimo_errore), attesa_massima))
                    continue
                break

            uso = getattr(r, "usage_metadata", None)
            return {
                "testo": getattr(r, "text", None),
                "token_in": getattr(uso, "prompt_token_count", 0) or 0,
                "token_out": getattr(uso, "candidates_token_count", 0) or 0,
                "token_pensiero": getattr(uso, "thoughts_token_count", 0) or 0,
                "latenza_ms": int((time.time() - inizio) * 1000),
                "tentativi": tentativo + 1,
                "errore": None,
            }

        return {
            "testo": None, "token_in": 0, "token_out": 0, "token_pensiero": 0,
            "latenza_ms": int((time.time() - inizio) * 1000),
            "tentativi": tentativi, "errore": ultimo_errore,
        }

    def versione(self):
        """Nome esatto del modello, da salvare con il run: senza, i numeri non
        sono riproducibili."""
        try:
            info = self.client.models.get(model=self.nome)
            return getattr(info, "name", self.nome).replace("models/", "")
        except Exception:
            return self.nome
