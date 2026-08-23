#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
prompt.py — costruzione del prompt e lettura della risposta.

Prefisso e suffisso li costruisce una sola funzione, comune alle tre modalita';
solo il blocco centrale viene dalla percezione. Un solo parser legge le tre
condizioni, cosi' il tasso di risposte malformate resta confrontabile.
"""

import re

RUOLO = (
    "Sei un tester che esplora una applicazione Android per raggiungere il maggior "
    "numero possibile di schermate diverse.\n"
    "Non hai un compito da portare a termine: il tuo scopo e' visitare parti dell'app "
    "che non hai ancora visto.\n"
    "Preferisci le azioni che portano a schermate nuove. Non ripetere azioni che nella "
    "cronologia risultano gia' fatte o fallite. Se sei bloccato, torna indietro."
)

AZIONI = (
    "AZIONI DISPONIBILI\n"
    "TAP        tocca un elemento\n"
    "TESTO      scrivi in un campo di testo\n"
    "SCORRI     scorri la schermata in verticale\n"
    "INDIETRO   torna alla schermata precedente"
)


def _suffisso(modalita):
    if modalita == "B":
        forma = "le coordinate del punto da toccare, nella forma x,y"
    else:
        forma = "il numero dell'elemento"
    return (
        "FORMATO DELLA RISPOSTA\n"
        "Rispondi esattamente in quattro righe, senza altro testo:\n"
        "MOTIVO: <una frase breve>\n"
        "AZIONE: TAP | TESTO | SCORRI | INDIETRO\n"
        "BERSAGLIO: per TAP e TESTO %s; per SCORRI scrivi SU oppure GIU; "
        "per INDIETRO scrivi -\n"
        "VALORE: il testo da inserire se l'azione e' TESTO, altrimenti -" % forma
    )


def _nome_breve(activity):
    """Solo il nome della classe: il ciclo tiene i nomi completi, ma nel
    prompt il package ripetuto dieci volte e' un costo senza informazione."""
    return (activity or "sconosciuta").split("/")[-1].split(".")[-1]


def costruisci(percezione, osservazione, activity, visitate, totale, cronologia):
    """Prefisso fisso, blocco variabile, suffisso fisso.

    Ritorna (testo, immagini).
    """
    parti = [RUOLO, ""]

    parti.append("STATO DELL'ESPLORAZIONE")
    parti.append("Schermata corrente: %s" % _nome_breve(activity))
    if visitate:
        parti.append("Schermate gia' visitate (%d su %d):" % (len(visitate), totale))
        for a in sorted(visitate):
            parti.append("  %s" % _nome_breve(a))
    else:
        parti.append("Nessuna schermata ancora visitata.")
    parti.append("")

    if cronologia:
        parti.append("AZIONI RECENTI")
        for voce in cronologia:
            esito = "" if voce.get("ok", True) else "   [non ha avuto effetto]"
            parti.append("  %s%s" % (voce["descrizione"], esito))
        parti.append("")

    parti.append(AZIONI)
    parti.append("")

    blocco, immagini = percezione.blocco(osservazione)
    parti.append(blocco)
    parti.append("")
    parti.append(_suffisso(percezione.nome))

    return "\n".join(parti), immagini


# --------------------------------------------------------------------------
# Lettura della risposta
# --------------------------------------------------------------------------

TIPI = ("TAP", "TESTO", "SCORRI", "INDIETRO")


def leggi_risposta(testo):
    """Ritorna un'Azione come dizionario, oppure None se la risposta e' malformata.

    None significa risposta malformata e si conta: e' una delle quantita' che si
    confrontano fra le tre modalita', ed e' la ragione per cui non si usa
    l'uscita strutturata dell'API, che la azzererebbe (decisione 13).
    """
    if not testo:
        return None
    campi = {}
    for riga in testo.splitlines():
        m = re.match(r"\s*(MOTIVO|AZIONE|BERSAGLIO|VALORE)\s*:\s*(.*)", riga.strip(), re.I)
        if m:
            campi[m.group(1).upper()] = m.group(2).strip()

    tipo = (campi.get("AZIONE") or "").upper().strip()
    tipo = re.sub(r"[^A-Z]", "", tipo)
    if tipo not in TIPI:
        return None

    bersaglio = (campi.get("BERSAGLIO") or "").strip()
    valore = (campi.get("VALORE") or "").strip()
    if valore == "-":
        valore = ""

    if tipo == "INDIETRO":
        bersaglio = None
    elif tipo == "SCORRI":
        b = bersaglio.upper().replace("Ù", "U")
        if "SU" in b and "GIU" not in b:
            bersaglio = "SU"
        elif "GIU" in b:
            bersaglio = "GIU"
        else:
            return None
    else:
        if not bersaglio or bersaglio == "-":
            return None
        if tipo == "TESTO" and not valore:
            valore = "prova"

    return {
        "tipo": tipo,
        "bersaglio": bersaglio,
        "valore": valore,
        "motivo": (campi.get("MOTIVO") or "").strip(),
    }


def descrivi(azione, elemento=None):
    """Riga di cronologia leggibile, usata nel prompt del passo successivo."""
    if azione["tipo"] == "INDIETRO":
        return "INDIETRO"
    if azione["tipo"] == "SCORRI":
        return "SCORRI %s" % azione["bersaglio"]
    nome = ""
    if elemento:
        nome = elemento["etichetta"] or elemento["classe"]
    else:
        nome = str(azione["bersaglio"])
    if azione["tipo"] == "TESTO":
        return "TESTO su '%s' con '%s'" % (nome, azione["valore"])
    return "TAP su '%s'" % nome
