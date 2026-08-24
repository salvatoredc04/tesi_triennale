# Strumento di GUI testing automatico per Android

Esploratore automatico di applicazioni Android guidato da un modello linguistico, in cui la
**modalità di percezione della schermata è un parametro di configurazione**. Le tre condizioni sono
identiche in tutto il resto — stesso ciclo, stesso spazio delle azioni, stesso formato della
risposta, stesso budget — e differiscono solo per come lo schermo viene descritto al modello:

- **A**, solo testo: l'elenco strutturato dei widget ricavato dal dump XML di UIAutomator; il
  modello risponde con l'indice dell'elemento;
- **B**, solo screenshot: l'immagine grezza; il modello risponde con una coppia di coordinate;
- **C**, ibrida: lo screenshot annotato con riquadri numerati, più la legenda; il modello risponde
  con il numero del riquadro.

Lo strumento è nato per un confronto preliminare fra le tre modalità su una applicazione del
benchmark Themis, e per questo produce per ogni passo una registrazione completa di ciò che è
successo.

## Requisiti

- Python 3, con `google-genai` e `pillow`: `pip install -r requirements.txt`
- `adb` nel PATH, e un emulatore o un dispositivo collegato
- `aapt2` delle build-tools dell'SDK Android, usato per leggere il manifest dell'app
- L'applicazione sotto test già installata sul dispositivo
- Una chiave per l'API Gemini nella variabile d'ambiente `GEMINI_API_KEY`

La chiave si legge solo dall'ambiente e non va scritta in nessun file:

    setx GEMINI_API_KEY "la-tua-chiave"

## Ambiente di riferimento

I risultati riportati nell'elaborato sono stati ottenuti su un emulatore Nexus_5X, Android 17
(API 37), risoluzione 1080x1920, con `ActivityDiary 1.4.0-debug` (versionCode 134) e uno snapshot
chiamato `baseline` da cui ogni run riparte.

## Configurazione

Tutto sta in `config.json`. Le voci che si toccano più spesso:

| Chiave | Significato |
|---|---|
| `package`, `main_activity` | l'app sotto test e l'activity da cui si parte |
| `activities_escluse` | activity che non entrano nel denominatore della copertura |
| `modalita` | `A`, `B` o `C` |
| `budget_token` | il run termina quando i token cumulati lo raggiungono |
| `modello`, `temperatura`, `top_p`, `seed`, `max_output_tokens` | parametri della generazione |
| `pausa_chiamate`, `tentativi_api`, `attesa_massima_s`, `errori_api_di_fila` | ritmo e tolleranza ai guasti dell'API |
| `cronologia_n` | quante azioni recenti finiscono nel prompt |
| `soglia_stagnazione` | passi con lo stato invariato prima di intervenire |
| `tetto_minuti` | tetto di sicurezza; a terminare i run deve essere il budget |
| `snapshot` | snapshot dell'emulatore ripristinato a inizio run |
| `serial`, `out` | dispositivo da usare e cartella dei risultati |

## Eseguire un run

    python run.py --modalita A

Opzioni: `--budget N` per sovrascrivere il budget, `--etichetta nome` per dare un nome alla
cartella, `--config file.json` per usare un'altra configurazione, `--senza-snapshot` per non
ripristinare lo snapshot all'avvio.

    python run.py --modalita C --budget 15000 --etichetta prova --senza-snapshot

## Eseguire la campagna

    python campagna.py

Esegue nove run in sequenza, tre per modalità, ripristinando lo snapshot fra uno e l'altro e
annotando inizio, fine ed esito di ciascuno in `campagna.log`. Con `--modalita A C` si scelgono le
condizioni e con `--ripetizioni N` quante volte ripeterle.

## Che cosa lascia un run

Una cartella `risultati/run_<modalità>_<etichetta>_<data>/` con dentro:

- `passi.jsonl` — una riga JSON per passo, scritta subito dopo il passo: activity, stato astratto,
  token in ingresso, in uscita e di ragionamento, azione, bersaglio, esito, se lo stato è cambiato,
  latenza, crash, interventi e risposta grezza del modello;
- `riepilogo.json` — copertura, activity visitate, crash unici, bersagli non validi, azioni senza
  effetto, risposte malformate, errori dell'API, interventi e motivo della terminazione;
- `configurazione.json` — la configurazione effettiva, con modello, versione dell'app e dell'API
  level del dispositivo;
- `activities.txt` — il denominatore della copertura, letto dal manifest e mai ricalcolato a run
  iniziato;
- `screenshots/` e `xml/` — uno screenshot e un dump per passo.

Nessuna delle misure si ricostruisce da un log che non la contenga: per questo la registrazione si
scrive a ogni passo e non a fine run.

## Gli altri due script

    python analisi.py [cartella risultati]

Riassume i run di una campagna e ricostruisce, da `passi.jsonl`, i token spesi per raggiungere ogni
activity nuova.

    python tabella53.py <cartella con i dump del pilota>

Conta il costo in token delle tre rappresentazioni sulle stesse schermate, usando l'API di
conteggio. Non tocca il dispositivo.

## I moduli

| File | Contenuto |
|---|---|
| `adb.py` | livello ADB: osservazione, azioni, ciclo di vita dell'app, logcat |
| `percezione.py` | raccolta dei nodi interattivi, recupero delle etichette, le tre modalità |
| `prompt.py` | costruzione del prompt e lettura della risposta |
| `modello.py` | client del modello, conteggio dei token dai metadati |
| `esploratore.py` | copertura, astrazione dello stato, uscita dai tarpit, contenimento, crash |
| `run.py` | ciclo di controllo e registrazione |
| `campagna.py` | i run in sequenza |
| `analisi.py`, `tabella53.py` | rigenerano le tabelle dai dati |

Nessuna condizione sulla modalità esiste fuori da `percezione.py` e da `prompt.py`: è la proprietà
che rende confrontabili i numeri delle tre condizioni, e va verificata con una ricerca sul testo
dopo ogni modifica.

## Nota sui riferimenti numerati

Alcuni commenti nel codice e alcuni messaggi di commit rimandano a una *decisione* o a una *voce*
con un numero, per esempio «(decisione 22)». Sono riferimenti al registro delle decisioni di
progetto, riportato per intero nel capitolo 4 dell'elaborato: il commento resta comprensibile da
solo, il numero serve a ritrovare la discussione estesa e le alternative scartate.
