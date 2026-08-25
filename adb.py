#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
adb.py: livello ADB.

Tutto cio' che parla con il dispositivo passa di qui. Nessun altro modulo
chiama subprocess. Adattato da pilota.py, che e' gia' stato provato su questo
emulatore.
"""

import re
import subprocess
import time

ADB = "adb"
SERIAL = None                      # valorizzato da run.py leggendo la configurazione
DEVICE_XML = "/sdcard/strumento_dump.xml"
DEVICE_PNG = "/sdcard/strumento_shot.png"
APICE = chr(39)
BACKSLASH = chr(92)


def configura(serial=None, adb_path="adb"):
    global SERIAL, ADB
    SERIAL = serial
    ADB = adb_path


def esegui(args, binario=False, timeout=60, tollera_errore=False):
    """Esegue un comando adb. Ritorna bytes se binario=True, altrimenti str.

    Un comando che non risponde entro il timeout diventa un `RuntimeError` come
    qualunque altro fallimento. Chi chiama deve poter intercettare un tipo solo:
    il `TimeoutExpired` di subprocess e' un'altra classe, e passava attraverso
    tutte le protezioni scritte per il caso normale (decisione 34).
    """
    cmd = [ADB]
    if SERIAL:
        cmd += ["-s", SERIAL]
    cmd += args
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("nessuna risposta in %d s: %s" % (timeout, " ".join(args)))
    if res.returncode != 0 and not tollera_errore:
        err = res.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError("comando fallito: %s\n%s" % (" ".join(args), err))
    return res.stdout if binario else res.stdout.decode("utf-8", "replace")


# --------------------------------------------------------------------------
# Osservazione
# --------------------------------------------------------------------------

def dump_xml(tentativi=3, pausa=1.5):
    """Gerarchia della GUI. Ritorna il testo XML.

    `uiautomator dump` fallisce a intermittenza (durante un'animazione, o
    quando il servizio di accessibilita' e' momentaneamente occupato), e un
    fallimento isolato non e' una ragione per perdere un run intero
    (decisione 30). Si controlla anche che il file contenga davvero una
    gerarchia: il comando puo' riuscire e lasciare un dump vuoto.
    """
    ultimo = None
    for tentativo in range(tentativi):
        try:
            esegui(["shell", "uiautomator", "dump", DEVICE_XML])
            testo = esegui(["exec-out", "cat", DEVICE_XML],
                           binario=True).decode("utf-8", "replace")
            if "<hierarchy" in testo:
                return testo
            ultimo = RuntimeError("dump riuscito ma senza gerarchia")
        except RuntimeError as exc:
            ultimo = exc
        if tentativo < tentativi - 1:
            time.sleep(pausa)
    raise ultimo


def screenshot_png(tentativi=3, pausa=1.5):
    """Screenshot. Ritorna i byte del PNG.

    Stessa ripetizione di `dump_xml`, e per la stessa ragione: `screencap` puo'
    non rispondere entro il timeout quando l'emulatore e' occupato, e un
    fallimento isolato non deve costare un run intero (decisione 34).
    """
    ultimo = None
    for tentativo in range(tentativi):
        try:
            dati = esegui(["exec-out", "screencap", "-p"], binario=True)
            if not dati.startswith(b"\x89PNG"):
                esegui(["shell", "screencap", "-p", DEVICE_PNG])
                dati = esegui(["exec-out", "cat", DEVICE_PNG], binario=True)
            if dati.startswith(b"\x89PNG"):
                return dati
            ultimo = RuntimeError("screencap non ha prodotto un PNG")
        except RuntimeError as exc:
            ultimo = exc
        if tentativo < tentativi - 1:
            time.sleep(pausa)
    raise ultimo


def activity_corrente():
    """Activity in primo piano, nella forma package/Classe, oppure None.

    Su Android 17 il campo si chiama topResumedActivity; su versioni precedenti
    mResumedActivity. Si accettano entrambe le grafie (decisione 2). La riserva
    su dumpsys window serve quando in primo piano c'e' un dialogo, che non e'
    un'activity.
    """
    try:
        testo = esegui(["shell", "dumpsys", "activity", "activities"])
    except RuntimeError:
        return None
    for campo in ("topResumedActivity", "mResumedActivity", "ResumedActivity"):
        m = re.search(campo + r"[=:]\s*\S+\s+\S+\s+(\S+)", testo)
        if m:
            return m.group(1)
    try:
        m = re.search(r"mCurrentFocus=.*?\s(\S+/\S+)\}", esegui(["shell", "dumpsys", "window"]))
        return m.group(1) if m else None
    except RuntimeError:
        return None


def pacchetto_corrente():
    a = activity_corrente()
    return a.split("/")[0] if a and "/" in a else None


# --------------------------------------------------------------------------
# Azioni
# --------------------------------------------------------------------------

def tap(x, y):
    esegui(["shell", "input", "tap", str(int(x)), str(int(y))])


def per_shell(valore):
    """Quota il testo per la shell del dispositivo.

    `adb shell` concatena gli argomenti e li fa interpretare dalla shell di
    Android: un apostrofo, una parentesi o una e commerciale nel testo scelto dal
    modello romperebbero il comando, e l'azione TESTO fallirebbe per un motivo
    che non ha niente a che vedere con la percezione. Gli spazi restano %s, che
    e' la forma che `input text` vuole.
    """
    testo = (valore or "").replace(" ", "%s")
    return APICE + testo.replace(APICE, APICE + BACKSLASH + APICE + APICE) + APICE


def scrivi_testo(valore, invio=True):
    esegui(["shell", "input", "text", per_shell(valore)])
    if invio:
        esegui(["shell", "input", "keyevent", "KEYCODE_ENTER"], tollera_errore=True)


def scorri(direzione, larghezza, altezza):
    """Scorrimento verticale al centro dello schermo.

    SU porta in vista il contenuto che sta sotto il bordo inferiore,
    GIU' riporta verso l'inizio.
    """
    x = larghezza // 2
    alto, basso = int(altezza * 0.25), int(altezza * 0.75)
    if direzione == "SU":
        esegui(["shell", "input", "swipe", str(x), str(basso), str(x), str(alto), "300"])
    else:
        esegui(["shell", "input", "swipe", str(x), str(alto), str(x), str(basso), "300"])


def indietro():
    esegui(["shell", "input", "keyevent", "KEYCODE_BACK"])


# --------------------------------------------------------------------------
# Ciclo di vita dell'app e dell'emulatore
# --------------------------------------------------------------------------

def avvia_app(package, main_activity):
    """Avvio esplicito. Mai monkey -c LAUNCHER: la build di debug dichiara piu'
    di una activity di avvio e il comando apre quella di LeakCanary."""
    esegui(["shell", "am", "start", "-n", "%s/%s" % (package, main_activity)])
    time.sleep(2)


def ferma_app(package):
    esegui(["shell", "am", "force-stop", package], tollera_errore=True)


def concedi_permessi(package, permessi):
    for p in permessi:
        esegui(["shell", "pm", "grant", package, p], tollera_errore=True)


def versione_app(package):
    """versionName e versionCode dell'app sotto test.

    Vanno nella configurazione del run: senza, l'appendice non puo' dire su
    quale build sono stati ottenuti i numeri.
    """
    testo = esegui(["shell", "dumpsys", "package", package], tollera_errore=True)
    nome = re.search(r"versionName=(\S+)", testo)
    codice = re.search(r"versionCode=(\d+)", testo)
    return "%s (versionCode %s)" % (nome.group(1) if nome else "?",
                                    codice.group(1) if codice else "?")


def dimensioni_schermo():
    testo = esegui(["shell", "wm", "size"])
    m = re.search(r"(\d+)x(\d+)", testo)
    return (int(m.group(1)), int(m.group(2))) if m else (1080, 1920)


def carica_snapshot(nome):
    esegui(["emu", "avd", "snapshot", "load", nome], timeout=180)
    time.sleep(5)


# --------------------------------------------------------------------------
# Crash
# --------------------------------------------------------------------------

def pulisci_logcat():
    esegui(["logcat", "-c"], tollera_errore=True)


def leggi_crash():
    """Ritorna il testo del buffer crash, vuoto se non c'e' niente."""
    return esegui(["logcat", "-d", "-b", "crash"], tollera_errore=True)
