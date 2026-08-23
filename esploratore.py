#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
esploratore.py — il layer di testing.

Sono i meccanismi che trasformano un agente che clicca in un esploratore che
copre. Operano tutti sull'osservazione e sul ciclo, sono identici nelle tre
condizioni e non consumano token. E' la parte che nessuna API fornisce, perche'
nessuna API e' pensata per esplorare a copertura.
"""

import glob
import os
import re
import subprocess
import time

import adb


# --------------------------------------------------------------------------
# Denominatore della copertura
# --------------------------------------------------------------------------

def _trova_aapt2():
    radice = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if not radice:
        casa = os.path.expanduser("~")
        for c in (os.path.join(casa, "AppData", "Local", "Android", "Sdk"),
                  os.path.join(casa, "Android", "Sdk")):
            if os.path.isdir(c):
                radice = c
                break
    if not radice:
        return None
    trovati = sorted(glob.glob(os.path.join(radice, "build-tools", "*", "aapt2*")))
    trovati = [t for t in trovati if t.endswith("aapt2") or t.endswith("aapt2.exe")]
    return trovati[-1] if trovati else None


RE_ELEMENTO = re.compile(r"^(\s*)E:\s*([\w.$-]+)")
RE_ATTRIBUTO = re.compile(r"^(\s*)A:\s")
RE_NOME = re.compile(
    r'A:\s*(?:http://schemas\.android\.com/apk/res/)?android:name'
    r'(?:\(0x[0-9a-fA-F]+\))?\s*=\s*"([^"]*)"')
RE_PACKAGE = re.compile(r'A:\s*package\s*=\s*"([^"]*)"')


def _leggi_manifest(testo):
    """Dal dump di `aapt2 dump xmltree` al package e ai nomi delle activity.

    Si segue l'annidamento per indentazione invece di riconoscere le righe una a
    una: il formato di xmltree cambia fra versioni delle build-tools — nella
    36.0.0 il nome dell'attributo e' preceduto dall'URI dello schema — mentre la
    struttura ad albero e' la stessa da sempre. Cosi' l'attributo `name` di un
    intent-filter non viene scambiato per quello dell'activity che lo contiene.

    Gli `activity-alias` restano fuori: sono un secondo nome per un'activity gia'
    dichiarata, non una schermata in piu' (decisione 19).
    """
    package, nomi = "", []
    pila = []                       # (indentazione, nome dell'elemento aperto)

    for riga in testo.splitlines():
        m = RE_ELEMENTO.match(riga)
        if m:
            indentazione = len(m.group(1))
            while pila and pila[-1][0] >= indentazione:
                pila.pop()
            pila.append((indentazione, m.group(2)))
            continue

        m = RE_ATTRIBUTO.match(riga)
        if not m:
            continue
        indentazione = len(m.group(1))
        while pila and pila[-1][0] >= indentazione:
            pila.pop()
        contenitore = pila[-1][1] if pila else ""

        if contenitore == "manifest" and not package:
            mp = RE_PACKAGE.search(riga)
            if mp:
                package = mp.group(1)
        elif contenitore == "activity":
            mn = RE_NOME.search(riga)
            if mn and mn.group(1):
                nomi.append(mn.group(1))

    return package, nomi


def _espandi(nome, package):
    """`.ui.main.MainActivity` e `MainActivity` sono forme relative al package."""
    if nome.startswith("."):
        return package + nome
    if "." not in nome:
        return package + "." + nome
    return nome


def activity_dichiarate(package, escluse, cartella):
    """Elenco delle activity dell'app, letto dal manifest.

    Non si usa la Activity Resolver Table di dumpsys package, che elenca le sole
    activity con un intent filter (decisione 1). Le activity di diagnostica
    incluse nella build di debug si tolgono per nome.

    La copia di riserva si cerca accanto al programma, non nella cartella del
    run, che a ogni run e' nuova e vuota. Nella cartella del run l'elenco si
    scrive sempre, perche' il denominatore faccia parte di cio' che il run lascia
    sul disco.
    """
    file_run = os.path.join(cartella, "activities.txt")
    file_riserva = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "activities.txt")

    aapt2 = _trova_aapt2()
    if aapt2:
        apk_dispositivo = adb.esegui(["shell", "pm", "path", package]).strip()
        apk_dispositivo = apk_dispositivo.split(":", 1)[-1].strip().splitlines()[0]
        apk_locale = os.path.join(cartella, "app.apk")
        adb.esegui(["pull", apk_dispositivo, apk_locale], timeout=180)
        res = subprocess.run([aapt2, "dump", "xmltree", "--file", "AndroidManifest.xml",
                              apk_locale], capture_output=True)
        testo = res.stdout.decode("utf-8", "replace")
        package_manifest, nomi = _leggi_manifest(testo)
        elenco = sorted({_espandi(n, package_manifest or package) for n in nomi})
        if not elenco:
            raise RuntimeError(
                "aapt2 ha prodotto un manifest da cui non si ricava nessuna "
                "activity: il denominatore sarebbe zero. Controllare il formato "
                "di `aapt2 dump xmltree` di questa versione delle build-tools.")
    elif os.path.exists(file_riserva):
        elenco = [r.strip() for r in open(file_riserva, encoding="utf-8") if r.strip()]
    else:
        raise RuntimeError(
            "aapt2 non trovato e activities.txt assente: il denominatore della "
            "copertura non e' determinabile, e un denominatore sbagliato e' peggio "
            "di un run mancato.")

    elenco = [a for a in elenco if a not in escluse]
    for destinazione in (file_run, file_riserva):
        with open(destinazione, "w", encoding="utf-8") as f:
            for a in elenco:
                f.write(a + "\n")
    return elenco


def normalizza(activity, package):
    """Da package/.Nome oppure package/nome.completo alla forma canonica."""
    if not activity:
        return None
    nome = activity.split("/")[-1]
    if nome.startswith("."):
        nome = package + nome
    return nome


# --------------------------------------------------------------------------
# Crash
# --------------------------------------------------------------------------

RE_ECCEZIONE = re.compile(r"\b([\w$]+(?:\.[\w$]+)*(?:Exception|Error))\b")
RE_FRAME = re.compile(r"\bat\s+([\w.$]+\.[\w$<>]+)\(")


def prefissi_app(package):
    """I prefissi con cui un frame dello stack puo' appartenere all'app.

    L'applicationId della build di debug e' `de.rampro.activitydiary.debug`, ma
    le classi stanno in `de.rampro.activitydiary`: confrontare i frame con il
    solo applicationId non ne troverebbe mai uno. Si prova prima il piu'
    specifico, poi il package senza il suffisso di variante, poi il dominio del
    produttore.
    """
    pezzi = package.split(".")
    prefissi = [package]
    if len(pezzi) > 2:
        prefissi.append(".".join(pezzi[:-1]))
        prefissi.append(".".join(pezzi[:2]))
    fuori = []
    for pre in prefissi:
        if pre not in fuori:
            fuori.append(pre)
    return fuori


def firma_crash(testo, package):
    """Coppia (classe dell'eccezione, primo frame che appartiene al package).

    E' il criterio di unicizzazione: senza il frame i crash si deduplicherebbero
    sulla sola classe dell'eccezione, e due NumberFormatException in due punti
    diversi dell'app conterebbero per una sola (decisione 27).
    """
    if not testo:
        return None
    if "FATAL EXCEPTION" not in testo and "ANR in" not in testo:
        return None
    # Si legge l'ultimo blocco: se in un passo sono avvenuti due crash, quello
    # che conta e' il piu' recente, e il buffer si ripulisce subito dopo.
    inizio = testo.rfind("FATAL EXCEPTION")
    blocco = testo[inizio:] if inizio >= 0 else testo

    eccezione, frame, frames = "", "", []
    for riga in blocco.splitlines():
        if not eccezione:
            m = RE_ECCEZIONE.search(riga)
            if m:
                eccezione = m.group(1)
        m = RE_FRAME.search(riga)
        if m:
            frames.append(m.group(1))
    if not eccezione:
        return None

    for prefisso in prefissi_app(package):
        for f in frames:
            if f.startswith(prefisso + "."):
                frame = f
                break
        if frame:
            break

    return "%s @ %s" % (eccezione, frame or "sconosciuto")


# --------------------------------------------------------------------------
# L'esploratore
# --------------------------------------------------------------------------

class Esploratore(object):

    def __init__(self, conf, cartella):
        self.conf = conf
        self.package = conf["package"]
        self.main = conf["main_activity"]
        self.escluse = set(conf.get("activities_escluse", []))
        self.dichiarate = activity_dichiarate(self.package, self.escluse, cartella)
        self.visitate = set()
        self.crash = {}                 # firma -> numero di occorrenze
        self.stato_precedente = None
        self.stati_uguali = 0
        self.soglia = conf.get("soglia_stagnazione", 3)
        self.token = 0
        self.token_pensiero = 0
        self.budget = conf["budget_token"]
        self.larghezza, self.altezza = adb.dimensioni_schermo()

    # --- copertura --------------------------------------------------------

    def registra_activity(self, activity):
        nome = normalizza(activity, self.package)
        if not nome:
            return
        if nome in self.escluse:
            return
        if nome in self.dichiarate:
            self.visitate.add(nome)

    def copertura(self):
        tot = len(self.dichiarate) or 1
        return len(self.visitate), len(self.dichiarate), 100.0 * len(self.visitate) / tot

    # --- stato e stagnazione ---------------------------------------------

    def aggiorna_stato(self, activity, firma):
        stato = "%s#%s" % (normalizza(activity, self.package) or "?", firma)
        if stato == self.stato_precedente:
            self.stati_uguali += 1
        else:
            self.stati_uguali = 0
        cambiato = stato != self.stato_precedente
        self.stato_precedente = stato
        return stato, cambiato

    def in_stagnazione(self):
        return self.stati_uguali >= self.soglia

    def esci_dal_tarpit(self):
        """Escalation deterministica, in quest'ordine. Ritorna cosa si e' fatto.

        L'intervento si registra come tale e non si attribuisce al modello.
        """
        livello = self.stati_uguali - self.soglia
        if livello <= 0:
            adb.indietro()
            return "indietro"
        if livello == 1:
            adb.scorri("SU", self.larghezza, self.altezza)
            return "scorrimento"
        adb.avvia_app(self.package, self.main)
        self.stati_uguali = 0
        return "riavvio"

    # --- contenimento -----------------------------------------------------

    def _dentro(self):
        activity = adb.activity_corrente()
        pacchetto = activity.split("/")[0] if activity and "/" in activity else None
        nome = normalizza(activity, self.package)
        return pacchetto == self.package and nome not in self.escluse

    def contieni(self):
        """Se non siamo piu' nell'app sotto test si rientra.

        Valgono come fuori anche le activity escluse: LeakCanary sta dentro lo
        stesso package, quindi il controllo sul solo pacchetto non basta.

        Ritorna che cosa si e' fatto, e None solo se non c'era niente da fare:
        premere INDIETRO e poi riportare "nessun intervento" farebbe risultare
        del modello un rientro deciso dal programma.
        """
        premuti = 0
        for tentativo in range(2):
            if self._dentro():
                return "indietro x%d" % premuti if premuti else None
            adb.indietro()
            premuti += 1
            time.sleep(1)
        if not self._dentro():
            adb.avvia_app(self.package, self.main)
            return "riavvio"
        return "indietro x%d" % premuti

    # --- crash ------------------------------------------------------------

    def rileva_crash(self):
        """Legge il buffer dei crash, deduplica sulla firma, ripulisce il buffer.

        Non riavvia niente: il riavvio e' un intervento, e gli interventi vanno
        dopo la verifica dell'effetto dell'azione (decisione 24).
        """
        testo = adb.leggi_crash()
        firma = firma_crash(testo, self.package)
        if not firma:
            return None
        self.crash[firma] = self.crash.get(firma, 0) + 1
        adb.pulisci_logcat()
        return firma

    def riavvia(self):
        adb.avvia_app(self.package, self.main)

    # --- budget -----------------------------------------------------------

    def somma_token(self, token_in, token_out, token_pensiero=0):
        """Tutto quello che la chiamata e' costata, ragionamento compreso.

        Sul modello in uso il ragionamento non si puo' spegnere e vale circa 350
        token per chiamata: escluderlo farebbe terminare i run molto oltre il
        budget dichiarato, e di quanto dipenderebbe dalla modalita' (decisione 22).
        """
        self.token += token_in + token_out + token_pensiero
        self.token_pensiero += token_pensiero

    def budget_esaurito(self):
        return self.token >= self.budget
