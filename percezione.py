#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
percezione.py — il parametro manipolabile del lavoro.

Un'interfaccia, tre implementazioni. Il resto del programma non sa quale sia
attiva: se una condizione sulla modalita' compare fuori da questo file e da
prompt.py, i numeri smettono di rispondere alla RQ1.

La raccolta dei nodi e il recupero delle etichette vengono da pilota.py, quindi
i numeri di sezione 5.3 descrivono le rappresentazioni davvero usate nei run.
"""

import io
import json
import re
import xml.etree.ElementTree as ET

# Classi interattive anche quando clickable e' false.
CLASSI_INTERATTIVE = (
    "EditText", "CheckBox", "Switch", "RadioButton", "SeekBar",
    "Spinner", "ToggleButton", "RatingBar",
)

CLASSI_EDITABILI = ("EditText", "AutoCompleteTextView", "TextInputEditText")

RE_BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


# --------------------------------------------------------------------------
# Analisi della gerarchia
# --------------------------------------------------------------------------

def leggi_bounds(valore):
    m = RE_BOUNDS.match(valore or "")
    if not m:
        return None
    x1, y1, x2, y2 = (int(g) for g in m.groups())
    if x2 <= x1 or y2 <= y1:
        return None
    return (x1, y1, x2, y2)


def centro(b):
    return ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)


def nodo_interattivo(attr):
    if attr.get("clickable") == "true":
        return True
    if attr.get("long-clickable") == "true":
        return True
    if attr.get("checkable") == "true":
        return True
    if attr.get("scrollable") == "true":
        return True
    cls = attr.get("class", "")
    return any(cls.endswith(c) for c in CLASSI_INTERATTIVE)


def etichetta_propria(attr):
    """Ritorna (valore, fonte). La fonte serve alla decisione 7."""
    v = (attr.get("text") or "").strip()
    if v:
        return v, "testo"
    v = (attr.get("content-desc") or "").strip()
    if v:
        return v, "content-desc"
    return "", ""


def da_resource_id(attr):
    """Ultimo pezzo del resource-id, reso leggibile. Non e' una vera etichetta:
    e' informazione che nessuno screenshot puo' contenere, e per questo si usa
    solo come ultima istanza e se ne registra la provenienza."""
    rid = attr.get("resource-id") or ""
    if "/" not in rid:
        return ""
    return re.sub(r"[_\-]+", " ", rid.split("/")[-1]).strip()


def raccogli_nodi(radice):
    nodi = []

    def visita(el, genitore_idx):
        attr = dict(el.attrib)
        idx = len(nodi)
        propria, _ = etichetta_propria(attr)
        nodi.append({
            "attr": attr,
            "bounds": leggi_bounds(attr.get("bounds")),
            "figli": [],
            "testo_proprio": propria,
        })
        if genitore_idx is not None:
            nodi[genitore_idx]["figli"].append(idx)
        for figlio in el:
            visita(figlio, idx)

    for el in radice:
        visita(el, None)
    return nodi


def testo_dai_discendenti(nodi, idx):
    """Recupero dai figli: e' lo stadio che fa il lavoro."""
    pezzi = []
    coda = list(nodi[idx]["figli"])
    while coda:
        j = coda.pop(0)
        t = nodi[j]["testo_proprio"]
        if t:
            pezzi.append(t)
        coda.extend(nodi[j]["figli"])
    return " ".join(pezzi).strip()


def testo_dal_vicino(nodi, idx, raggio=250):
    b = nodi[idx]["bounds"]
    if not b:
        return ""
    cx, cy = centro(b)
    migliore, distanza_migliore = "", None
    for j, n in enumerate(nodi):
        if j == idx or not n["bounds"] or not n["testo_proprio"]:
            continue
        jx, jy = centro(n["bounds"])
        d = ((jx - cx) ** 2 + (jy - cy) ** 2) ** 0.5
        if d <= raggio and (distanza_migliore is None or d < distanza_migliore):
            migliore, distanza_migliore = n["testo_proprio"], d
    return migliore


def raccogli(xml_testo):
    """Dal dump XML alla lista di Elemento, con id progressivo da 1.

    I controlli disattivati restano fuori: non sono azionabili, quindi non sono
    opzioni. Nelle modalita' visive il modello li vede comunque sullo schermo, e
    se li prende di mira il tentativo si conta come bersaglio non valido.
    """
    try:
        radice = ET.fromstring(xml_testo)
    except ET.ParseError:
        return []
    nodi = raccogli_nodi(radice)

    elementi = []
    for i, n in enumerate(nodi):
        attr = n["attr"]
        if not nodo_interattivo(attr) or not n["bounds"]:
            continue
        if attr.get("enabled") == "false":
            continue

        propria, fonte = etichetta_propria(attr)
        etichetta, provenienza = propria, fonte
        if not etichetta:
            etichetta = testo_dai_discendenti(nodi, i)
            provenienza = "figli" if etichetta else ""
        if not etichetta:
            etichetta = testo_dal_vicino(nodi, i)
            provenienza = "vicino" if etichetta else ""
        if not etichetta:
            etichetta = da_resource_id(attr)
            provenienza = "resource-id" if etichetta else "nessuna"

        classe = attr.get("class", "").split(".")[-1]
        elementi.append({
            "id": len(elementi) + 1,
            "classe": classe,
            "bounds": n["bounds"],
            "centro": centro(n["bounds"]),
            "etichetta": etichetta,
            "provenienza": provenienza,
            "clickable": attr.get("clickable") == "true",
            "checkable": attr.get("checkable") == "true",
            "checked": attr.get("checked") == "true",
            "selected": attr.get("selected") == "true",
            "scrollable": attr.get("scrollable") == "true",
            "editable": any(classe.endswith(c) for c in CLASSI_EDITABILI),
        })
    return elementi


def firma_stato(elementi):
    """Firma della schermata: l'insieme ordinato di (classe, etichetta).

    Distingue una lista dalla stessa lista dopo uno scorrimento, e il menu
    aperto dal menu chiuso, che sono i due casi che contano su questa app.
    """
    import hashlib
    voci = sorted("%s|%s" % (e["classe"], e["etichetta"]) for e in elementi)
    return hashlib.sha1("\n".join(voci).encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------
# Annotazione Set-of-Mark (modalita' C)
# --------------------------------------------------------------------------

COLORI = [(230, 30, 30), (30, 110, 220), (20, 150, 70), (200, 120, 0),
          (140, 40, 190), (0, 150, 160), (190, 0, 110)]


def annota(png_bytes, elementi):
    """Disegna i riquadri numerati sopra lo screenshot. Ritorna i byte del PNG.

    Si annotano tutti gli elementi, senza tetto e senza filtri (decisione 14):
    C riceve esattamente gli stessi elementi di A.
    """
    from PIL import Image, ImageDraw, ImageFont

    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    d = ImageDraw.Draw(img)

    dim = max(18, img.width // 40)
    font = None
    for percorso in (r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(percorso, dim)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()

    spessore = max(2, img.width // 400)
    occupati = []

    def libero(r):
        for o in occupati:
            if not (r[2] <= o[0] or r[0] >= o[2] or r[3] <= o[1] or r[1] >= o[3]):
                return False
        return True

    for e in elementi:
        x1, y1, x2, y2 = e["bounds"]
        colore = COLORI[(e["id"] - 1) % len(COLORI)]
        d.rectangle([x1, y1, x2, y2], outline=colore, width=spessore)

        testo = str(e["id"])
        try:
            l, t, r, b = d.textbbox((0, 0), testo, font=font)
            tw, th = r - l, b - t
        except Exception:
            tw, th = d.textsize(testo, font=font)
        pad = max(2, dim // 6)
        lw, lh = tw + 2 * pad, th + 2 * pad

        candidati = [(x1, y1 - lh), (x1, y1), (x2 - lw, y1), (x2 - lw, y1 - lh),
                     (x1, y2 - lh), (x2 - lw, y2 - lh)]
        for k in range(1, 12):
            candidati.append((x1 + k * lw // 2, y1))

        scelto = None
        for (cx, cy) in candidati:
            cx = max(0, min(cx, img.width - lw))
            cy = max(0, min(cy, img.height - lh))
            rect = (cx, cy, cx + lw, cy + lh)
            if libero(rect):
                scelto = rect
                break
        if scelto is None:
            cx = max(0, min(x1, img.width - lw))
            cy = max(0, min(y1, img.height - lh))
            scelto = (cx, cy, cx + lw, cy + lh)

        occupati.append(scelto)
        d.rectangle(list(scelto), fill=colore)
        d.text((scelto[0] + pad, scelto[1] + pad), testo, fill=(255, 255, 255), font=font)

    fuori = io.BytesIO()
    img.save(fuori, format="PNG")
    return fuori.getvalue()


# --------------------------------------------------------------------------
# L'interfaccia e le tre implementazioni
# --------------------------------------------------------------------------

def _voce_testuale(e):
    """La voce della vista testuale, nella stessa forma di pilota.py.

    Il resource-id non compare come campo: si usa solo come etichetta di ultima
    istanza, dentro `label`, quando testo, content-desc, figli e vicino non hanno
    dato niente (decisione 7). I bounds restano, perche' la posizione sullo
    schermo e' informazione che la gerarchia contiene davvero.
    """
    voce = {"id": e["id"], "class": e["classe"], "bounds": list(e["bounds"])}
    if e["etichetta"]:
        voce["label"] = e["etichetta"]
    if e["editable"]:
        voce["editable"] = True
    if e["checkable"]:
        voce["checked"] = e["checked"]
    if e["selected"]:
        voce["selected"] = True
    if e["scrollable"]:
        voce["scrollable"] = True
    return voce


class Percezione(object):
    """Contratto comune. Tre metodi, nient'altro."""

    nome = "?"

    def blocco(self, osservazione):
        """Ritorna (testo, immagini) da inserire nel prompt."""
        raise NotImplementedError

    def risolvi(self, bersaglio, osservazione):
        """Ritorna (punto, elemento), oppure (None, None) se il bersaglio non
        e' valido.

        L'elemento lo restituisce la percezione e non lo ricerca il ciclo: solo
        qui si sa come il bersaglio e' stato indirizzato, e la ricerca per
        contenimento sbaglia meta' delle attribuzioni (decisione 23).
        """
        raise NotImplementedError


def _per_indice(bersaglio, osservazione):
    try:
        n = int(str(bersaglio).strip())
    except (TypeError, ValueError):
        return None, None
    for e in osservazione["elementi"]:
        if e["id"] == n:
            return e["centro"], e
    return None, None


class PercezioneTesto(Percezione):
    """A — il modello legge la gerarchia, non vede lo schermo."""

    nome = "A"

    def blocco(self, osservazione):
        # Una riga per elemento, senza spazi di allineamento. La forma
        # indentata costava il 46% dei token di questa modalita' in sole
        # spaziature, cioe' piu' di qualunque differenza fra le tre
        # rappresentazioni (decisione 25).
        righe = [json.dumps(_voce_testuale(e), ensure_ascii=False,
                            separators=(",", ":"))
                 for e in osservazione["elementi"]]
        testo = "ELEMENTI DELLA SCHERMATA\n" + "\n".join(righe)
        return testo, []

    def risolvi(self, bersaglio, osservazione):
        return _per_indice(bersaglio, osservazione)


class PercezioneScreenshot(Percezione):
    """B — il modello vede lo schermo e risponde con coordinate."""

    nome = "B"

    def blocco(self, osservazione):
        testo = ("SCHERMATA\nL'immagine allegata e' lo schermo del dispositivo, "
                 "%d per %d pixel, con l'origine in alto a sinistra."
                 % (osservazione["larghezza"], osservazione["altezza"]))
        return testo, [osservazione["png"]]

    def risolvi(self, bersaglio, osservazione):
        m = re.search(r"(-?\d+)\s*[,; ]\s*(-?\d+)", str(bersaglio))
        if not m:
            return None, None
        x, y = int(m.group(1)), int(m.group(2))
        if not (0 <= x < osservazione["larghezza"] and 0 <= y < osservazione["altezza"]):
            return None, None
        # Il punto deve cadere su un elemento azionabile col tocco: altrimenti e'
        # un fallimento di grounding, ed e' una delle due metriche originali.
        #
        # I contenitori scorrevoli non contano: un RecyclerView copre quasi tutto
        # lo schermo, quindi accettarlo farebbe risultare valida qualunque
        # coordinata e il contatore sarebbe zero per costruzione. Fra i candidati
        # si prende il piu' piccolo, cioe' quello piu' interno.
        candidati = []
        for e in osservazione["elementi"]:
            if not (e["clickable"] or e["checkable"] or e["editable"]):
                continue
            x1, y1, x2, y2 = e["bounds"]
            if x1 <= x <= x2 and y1 <= y <= y2:
                candidati.append(((x2 - x1) * (y2 - y1), e))
        if not candidati:
            return None, None
        candidati.sort(key=lambda c: c[0])
        return (x, y), candidati[0][1]


class PercezioneIbrida(Percezione):
    """C — il modello vede lo schermo annotato e risponde con un numero."""

    nome = "C"

    def blocco(self, osservazione):
        # L'immagine annotata si costruisce qui e non nel ciclo, cosi' il ciclo
        # non deve sapere quale modalita' e' attiva. Resta nell'osservazione
        # perche' run.py la salvi accanto allo screenshot grezzo.
        annotato = annota(osservazione["png"], osservazione["elementi"])
        osservazione["png_annotato"] = annotato
        righe = []
        for e in osservazione["elementi"]:
            etichetta = (" - " + e["etichetta"]) if e["etichetta"] else ""
            righe.append("%d: %s%s" % (e["id"], e["classe"], etichetta))
        testo = ("SCHERMATA ANNOTATA\nOgni elemento interattivo e' racchiuso in un "
                 "riquadro numerato. Legenda dei riquadri:\n" + "\n".join(righe))
        return testo, [annotato]

    def risolvi(self, bersaglio, osservazione):
        return _per_indice(bersaglio, osservazione)


def costruisci(modalita):
    return {"A": PercezioneTesto, "B": PercezioneScreenshot, "C": PercezioneIbrida}[modalita]()
