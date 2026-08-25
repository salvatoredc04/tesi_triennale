#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run.py: il ciclo di controllo, e la registrazione.

    python run.py --modalita A
    python run.py --modalita C --budget 20000 --etichetta prova
    python run.py --modalita B --seed 2

La registrazione si scrive a ogni passo e non a fine run: nessuna metrica del
capitolo 5 si ricostruisce da un log che non la contiene.
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime

import adb
import esploratore as esplo
import modello as mod
import percezione as perc
import prompt as prm


def carica_config(percorso="config.json"):
    with open(percorso, encoding="utf-8") as f:
        return json.load(f)


def cartella_run(conf, modalita, etichetta):
    """`run_<modalita>_<etichetta>_<data>`, come vuole la specifica.

    La data c'e' sempre, anche quando l'etichetta e' data: senza, un secondo
    lancio della campagna riscriverebbe sopra i risultati del primo, e i
    risultati dei run non si toccano.
    """
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    if etichetta:
        nome = "run_%s_%s_%s" % (modalita, etichetta, marca)
    else:
        nome = "run_%s_%s" % (modalita, marca)
    percorso = os.path.join(conf.get("out", "risultati"), nome)
    os.makedirs(os.path.join(percorso, "screenshots"), exist_ok=True)
    os.makedirs(os.path.join(percorso, "xml"), exist_ok=True)
    return percorso


def osserva(elementi_precedenti=None):
    """Le tre osservazioni si acquisiscono sempre, in tutte le condizioni.

    Serve al programma per la copertura, per l'astrazione dello stato e per la
    diagnostica, e ha l'effetto di rendere identico fra le condizioni il costo in
    secondi dell'osservazione.
    """
    xml = adb.dump_xml()
    png = adb.screenshot_png()
    activity = adb.activity_corrente()
    elementi = perc.raccogli(xml)
    return {
        "xml": xml,
        "png": png,
        "activity": activity,
        "elementi": elementi,
        "firma": perc.firma_stato(elementi),
    }


def esegui_azione(azione, punto, larghezza, altezza):
    if azione["tipo"] == "INDIETRO":
        adb.indietro()
    elif azione["tipo"] == "SCORRI":
        adb.scorri(azione["bersaglio"], larghezza, altezza)
    elif azione["tipo"] == "TAP":
        adb.tap(*punto)
    elif azione["tipo"] == "TESTO":
        adb.tap(*punto)
        time.sleep(0.5)
        adb.scrivi_testo(azione["valore"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modalita", choices=["A", "B", "C"])
    ap.add_argument("--budget", type=int)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--etichetta")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--senza-snapshot", action="store_true")
    args = ap.parse_args()

    conf = carica_config(args.config)
    if args.modalita:
        conf["modalita"] = args.modalita
    if args.budget:
        conf["budget_token"] = args.budget
    # `is not None` e non un test di verita': lo zero e' un seed legittimo.
    if args.seed is not None:
        conf["seed"] = args.seed

    adb.configura(conf.get("serial"))
    modalita = conf["modalita"]
    cartella = cartella_run(conf, modalita, args.etichetta)
    registro = open(os.path.join(cartella, "passi.jsonl"), "w", encoding="utf-8")

    # --- avvio, una volta per run ----------------------------------------
    if not args.senza_snapshot and conf.get("snapshot"):
        print("ripristino snapshot %s..." % conf["snapshot"])
        adb.carica_snapshot(conf["snapshot"])
    adb.concedi_permessi(conf["package"], conf.get("permessi", []))
    adb.ferma_app(conf["package"])
    adb.pulisci_logcat()
    adb.avvia_app(conf["package"], conf["main_activity"])

    esploratore = esplo.Esploratore(conf, cartella)
    percezione = perc.costruisci(modalita)
    modello = mod.Modello(conf)

    with open(os.path.join(cartella, "configurazione.json"), "w", encoding="utf-8") as f:
        json.dump({
            "istante": datetime.now().isoformat(timespec="seconds"),
            "modalita": modalita,
            "modello": modello.versione(),
            "temperatura": conf.get("temperatura"),
            "top_p": conf.get("top_p"),
            "seed": conf.get("seed"),
            "max_output_tokens": conf.get("max_output_tokens"),
            "budget_token": conf["budget_token"],
            "cronologia_n": conf.get("cronologia_n"),
            "soglia_stagnazione": conf.get("soglia_stagnazione"),
            "package": conf["package"],
            "versione_app": adb.versione_app(conf["package"]),
            "pausa_chiamate": conf.get("pausa_chiamate"),
            "tentativi_api": conf.get("tentativi_api"),
            "denominatore_copertura": len(esploratore.dichiarate),
            "activity_dichiarate": esploratore.dichiarate,
            "android_release": adb.esegui(["shell", "getprop", "ro.build.version.release"]).strip(),
            "android_sdk": adb.esegui(["shell", "getprop", "ro.build.version.sdk"]).strip(),
            "risoluzione": "%dx%d" % (esploratore.larghezza, esploratore.altezza),
        }, f, ensure_ascii=False, indent=2)

    # --- contatori --------------------------------------------------------
    cronologia = []
    passo = 0
    bersagli_non_validi = 0
    azioni_senza_effetto = 0
    risposte_malformate = 0
    errori_api = 0
    errori_di_fila = 0
    interventi = 0
    motivo_fine = "budget"
    inizio = time.time()
    tetto = conf.get("tetto_minuti", 30) * 60

    while True:
        if esploratore.budget_esaurito():
            motivo_fine = "budget"
            break
        if time.time() - inizio > tetto:
            motivo_fine = "tetto di tempo"
            break

        passo += 1
        # Se l'osservazione non riesce nemmeno dopo i tentativi di adb, il run
        # finisce dichiarandolo, invece di morire con un'eccezione: cosi'
        # riepilogo.json viene scritto e i passi gia' fatti restano usabili
        # (decisione 30).
        try:
            oss = osserva()
        except RuntimeError as exc:
            motivo_fine = "osservazione fallita: %s" % exc
            passo -= 1
            break
        oss["larghezza"] = esploratore.larghezza
        oss["altezza"] = esploratore.altezza
        esploratore.registra_activity(oss["activity"])
        stato, _ = esploratore.aggiorna_stato(oss["activity"], oss["firma"])

        testo_prompt, immagini = prm.costruisci(
            percezione, oss, oss["activity"], esploratore.visitate,
            len(esploratore.dichiarate), cronologia[-conf.get("cronologia_n", 15):])

        chiamata = modello.genera(testo_prompt, immagini)
        risposta, errore = chiamata["testo"], chiamata["errore"]
        tin, tout, tpen = (chiamata["token_in"], chiamata["token_out"],
                           chiamata["token_pensiero"])
        latenza = chiamata["latenza_ms"]
        esploratore.somma_token(tin, tout, tpen)

        # Un guasto dell'API non e' una risposta malformata: la prima non dice
        # niente sulla modalita', la seconda e' una delle quantita' da
        # confrontare fra le tre condizioni (decisione 26).
        punto, elemento, azione = None, None, None
        if errore:
            esito = "errore API"
            errori_di_fila += 1
        else:
            errori_di_fila = 0
            azione = prm.leggi_risposta(risposta)
            esito = "ok" if azione else "risposta malformata"
            if azione is None:
                risposte_malformate += 1

        if azione is not None and azione["tipo"] in ("TAP", "TESTO"):
            punto, elemento = percezione.risolvi(azione["bersaglio"], oss)
            if punto is None:
                bersagli_non_validi += 1
                esito = "bersaglio non valido"

        if esito == "ok":
            try:
                esegui_azione(azione, punto, esploratore.larghezza, esploratore.altezza)
            except Exception as exc:
                esito = "esecuzione fallita: %s" % exc
            time.sleep(1)

        # La verifica dell'effetto viene prima di qualunque intervento. Il
        # contenimento e il riavvio dopo un crash cambiano lo stato: eseguirli
        # per primi attribuirebbe al modello l'effetto dell'intervento
        # (decisione 24, e ordine dei passi 8 e 10 della specifica).
        try:
            dopo = perc.raccogli(adb.dump_xml())
        except RuntimeError as exc:
            motivo_fine = "osservazione fallita: %s" % exc
            break
        firma_dopo = perc.firma_stato(dopo)
        activity_dopo = adb.activity_corrente()
        esploratore.registra_activity(activity_dopo)
        cambiato = (firma_dopo != oss["firma"]) or (activity_dopo != oss["activity"])
        if esito == "ok" and not cambiato:
            azioni_senza_effetto += 1

        # Gli interventi del layer di testing, tutti dopo la verifica. Un passo
        # puo' averne piu' di uno e si registrano tutti: sono la parte di cio'
        # che e' successo che non va attribuita al modello.
        del_passo = []
        crash = esploratore.rileva_crash()
        if crash:
            esploratore.riavvia()
            del_passo.append("riavvio dopo crash")
        contenimento = esploratore.contieni()
        if contenimento:
            del_passo.append("contenimento: %s" % contenimento)
        if esploratore.in_stagnazione():
            del_passo.append("tarpit: %s" % esploratore.esci_dal_tarpit())
        intervento = " + ".join(del_passo) or None
        if intervento:
            interventi += 1

        with open(os.path.join(cartella, "screenshots", "passo_%03d.png" % passo), "wb") as f:
            f.write(oss.get("png_annotato") or oss["png"])
        with open(os.path.join(cartella, "xml", "passo_%03d.xml" % passo), "w",
                  encoding="utf-8") as f:
            f.write(oss["xml"])

        record = {
            "istante": datetime.now().isoformat(timespec="seconds"),
            "passo": passo,
            "modalita": modalita,
            "activity": oss["activity"],
            "stato": stato,
            "elementi": len(oss["elementi"]),
            "token_in": tin, "token_out": tout, "token_ragionamento": tpen,
            "token_cumulati": esploratore.token,
            "azione": azione["tipo"] if azione else None,
            "bersaglio": azione["bersaglio"] if azione else None,
            "valore": azione["valore"] if azione else None,
            "motivo": azione["motivo"] if azione else None,
            "provenienza_etichetta_bersaglio": elemento["provenienza"] if elemento else None,
            "risolto": list(punto) if punto else None,
            "esito": esito,
            "stato_cambiato": cambiato,
            "latenza_ms": latenza,
            "tentativi_api": chiamata["tentativi"],
            "crash": crash,
            "intervento": intervento,
            "errore_api": errore,
            "risposta_grezza": risposta,
        }
        registro.write(json.dumps(record, ensure_ascii=False) + "\n")
        registro.flush()

        if azione:
            cronologia.append({"descrizione": prm.descrivi(azione, elemento),
                               "ok": esito == "ok" and cambiato})

        visitate, totale, pct = esploratore.copertura()
        print("passo %3d  %s  %s  token %6d/%d  copertura %d/%d (%.0f%%)  %s"
              % (passo, modalita, (azione or {}).get("tipo", "-"),
                 esploratore.token, conf["budget_token"], visitate, totale, pct, esito))

        if errore:
            errori_api += 1
            print("  errore API: %s" % errore.replace(chr(10), " ")[:160])
            if errori_di_fila >= conf.get("errori_api_di_fila", 3):
                motivo_fine = "errore API persistente"
                break

    registro.close()

    visitate, totale, pct = esploratore.copertura()
    riepilogo = {
        "modalita": modalita,
        "passi": passo,
        "token_totali": esploratore.token,
        "token_ragionamento": esploratore.token_pensiero,
        "budget": conf["budget_token"],
        "copertura": {"visitate": visitate, "totale": totale, "percentuale": round(pct, 1)},
        "activity_visitate": sorted(esploratore.visitate),
        "crash_unici": esploratore.crash,
        "bersagli_non_validi": bersagli_non_validi,
        "azioni_senza_effetto": azioni_senza_effetto,
        "risposte_malformate": risposte_malformate,
        "errori_api": errori_api,
        "interventi": interventi,
        "motivo_terminazione": motivo_fine,
        "durata_s": int(time.time() - inizio),
    }
    with open(os.path.join(cartella, "riepilogo.json"), "w", encoding="utf-8") as f:
        json.dump(riepilogo, f, ensure_ascii=False, indent=2)

    print("\nfine (%s). copertura %d/%d, %d passi, %d token."
          % (motivo_fine, visitate, totale, passo, esploratore.token))
    print("risultati in %s" % cartella)
    return 0


if __name__ == "__main__":
    sys.exit(main())
