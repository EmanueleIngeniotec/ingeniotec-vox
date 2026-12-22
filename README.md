# Ingeniotec Vox

Programma Windows nato per uso interno in Ingeniotec che, da una registrazione video, produce documenti in .docx e PDF:

- **Dispense di studio** di una lezione online: dispensa con mappa, indice del video, capitoli con i minuti, schermate ritagliate e box VERIFICA FONTI; scheda di ripasso; aggiornamento della guida all'esame del corso.
- **Report di una call**: report snello (1–2 pagine) e allegato con i dettagli e gli interventi di ogni persona (voci riconosciute in locale e abbinate ai nomi dei riquadri di Teams o Google Meet).

La trascrizione gira in locale sulla GPU (faster-whisper large-v3): il video non lascia il PC. Testi, scelta delle schermate e verifica delle fonti sono affidati a Claude Code in modalità non interattiva (`claude -p`), con l'abbonamento Claude dell'utente e senza chiavi API. Modello e impegno sono fissati nel programma (sempre l'ultimo Opus disponibile, effort alto: `MODEL` ed `EFFORT` in `ingeniotec_vox/core/claude.py`), non presi dalle impostazioni di Claude Code del PC.

> Stato: versione 0.1.5, interfaccia grafica, riga di comando e `setup.exe` (Fasi 0–6). **Chi usa il programma** parte da [GUIDA.md](GUIDA.md); quanto segue è per chi lo sviluppa.

## Requisiti
- Windows 10/11 x64 con GPU NVIDIA e driver aggiornati
- Python 3.13
- [Claude Code](https://claude.com/claude-code) installato e con accesso effettuato (`claude` nel PATH)
- Microsoft Word (esportazione PDF e controllo dell'impaginazione)

## Installazione
```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```
Il modello Whisper viene scaricato al primo uso, oppure si legge da `models\faster-whisper-large-v3` o dalla cartella indicata in `VOX_MODEL_DIR` (o con `--model`).

Modello delle voci per i report di call (libero, senza token, ~40 MB), da mettere in `models\diarizzazione\` (o nella cartella indicata in `VOX_DIARIZE_DIR`):
```powershell
New-Item -ItemType Directory -Force models\diarizzazione
curl.exe -L -o models\diarizzazione\3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx `
    https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx
```
Senza il modello il report si fa lo stesso, con gli interventi attribuiti dal solo contenuto.

## Uso
### Finestra
```powershell
.venv\Scripts\python -m ingeniotec_vox.app
```
Si sceglie cosa produrre (report di call o dispense), si trascina il video nella finestra e si preme **Avvia**. La finestra mostra le fasi e l'avanzamento, permette di annullare e, da «Lavori recenti», di riprendere un lavoro interrotto, rifarlo da capo o correggere i nomi di chi parla in una call. Dal pulsante **Impostazioni** si cambiano il tema (chiaro, scuro, come Windows), si apre il codice sorgente su GitHub e si legge la versione. I risultati vanno in `Documenti\Ingeniotec Vox\<nome lavoro>\` (cambiabile).

### Riga di comando
Dispense di una lezione di un corso con esame:
```powershell
.venv\Scripts\python -m ingeniotec_vox.cli lezione "<video>" --corso "Certificazione BIM" --numero 9 `
    [--guida "<cartella corso>\00 - Guida all'esame e glossario.docx"] [--docente "Nome Cognome"]
```
Lezione senza esame (corso, webinar, presentazione tecnica):
```powershell
.venv\Scripts\python -m ingeniotec_vox.cli lezione "<video>" --profilo generico [--corso "..."] [--numero N]
```
Report di una call:
```powershell
.venv\Scripts\python -m ingeniotec_vox.cli call "<video>" [--trascrizione] [--chi-registra "Nome"] [--rubrica "<nome o file .json>"]
```
I risultati vanno in `_out\<nome lavoro>\` (cambiabile con `--out` e `--nome`); i file intermedi, il log `vox.log` e le anteprime delle pagine in `_lavoro\`.

Il lavoro è diviso in fasi salvate su disco: se si interrompe (errore, limite d'uso di Claude), rilanciando lo stesso comando riparte dalla fase mancante. `--rifai <fase>` rifà il lavoro da quella fase in poi. Se l'account Claude ha i crediti a pagamento (uso extra), Vox si ferma al 90% del limite del piano per non consumarli (`THRESHOLD` in `ingeniotec_vox/core/claude.py`); `--crediti` continua lo stesso (dalla finestra: «Continua a pagamento»). Elenco completo delle opzioni con `--help`.

Con `--guida` la versione precedente della guida viene copiata in `_versioni_precedenti\` accanto alla guida prima di modificarla.

## Struttura
```
ingeniotec_vox/
  app/                 interfaccia grafica (PySide6)
  cli.py               riga di comando (usata anche dalla finestra)
  pipeline_call.py     report di una call
  pipeline_lezione.py  dispense di una lezione
  core/                trascrizione, fotogrammi, wrapper di Claude Code, checkpoint, controllo dell'ambiente
  docs/                composizione dei documenti, PDF con Word, impaginazione, guida all'esame
  profiles/            prompt e schemi JSON per tipo di documento (call_report, lesson_exam, lesson_generic)
assets/                loghi e icona
segnalazioni/          problemi trovati rileggendo i report, con causa nel codice e proposta
build/                 build PyInstaller (build.ps1 → dist\Vox\), setup.exe (installer.ps1, vox_setup.iss), icona
```

## Scelte tecniche
- **Pipeline a fasi con checkpoint** in `_lavoro\`: ogni fase salva il risultato e un lavoro interrotto riparte da dove si è fermato. I video lunghi si dividono in blocchi con riassunto progressivo.
- **Contenuto separato dall'impaginazione:** Claude restituisce JSON validato da uno schema (`profiles/`), `docs/` lo impagina sempre con lo stesso stile.
- **Claude Code isolato:** unico punto di contatto `core/claude.py`; le chiamate di solo testo girano con `--tools ""`, gli strumenti (Read sui fotogrammi, ricerca web per le fonti) si abilitano per singola chiamata.
- **Voci senza token:** sherpa-onnx con il modello ERes2Net su CPU; il nome si dà a ogni campione di voce confrontando il riquadro evidenziato di Teams o Meet, così le voci miste emergono. Il bordo evidenziato di Teams si riconosce dalla tinta indaco (`diarize.highlight_masks`), non da un colore fisso: nel tema scuro è (127, 132, 245), nel tema chiaro più scuro e sottile; in Google Meet è azzurro chiaro (#A8C7FA, 4 px). I riquadri si cercano sull'unione delle due tinte e su ciascuna da sola (`diarize.highlight_boxes`): un bordo piccolo e compresso cade a metà tra le tinte, mentre dentro un bordo Meet può esserci l'altra tinta (una felpa blu). Contano solo rettangoli con proporzioni da riquadro (larghezza/altezza 0,5–2,5), così le linee lunghe dei disegni condivisi non passano per bordi; con meno del 5% di fotogrammi chiave con un riquadro il `vox.log` avvisa. Il riquadro di chi registra non è riconoscibile: se il file ha una seconda traccia audio con il solo microfono (OBS, vedi `GUIDA.md`), i pezzi in cui il microfono domina (contando i decimi di secondo, non solo l'energia: `diarize.mic_verdict`) sono di chi è nella sua stanza e si raggruppano a parte, quelli in dubbio restano «?»; se le tracce sono impostate in altro modo, il microfono si trova dall'impronta salvata o dal fatto che il riquadro di chi registra non si evidenzia mai (`diarize.choose_mic`); chi registra è la voce più forte nel microfono e la più simile alla sua impronta delle call precedenti (`%LOCALAPPDATA%\Ingeniotec Vox\impronte.json`, aggiornata solo da call con il microfono a parte e almeno 60 s della sua voce; con una sola traccia l'impronta basta a riconoscerlo, altrimenti le voci con il riquadro acceso di rado restano incerte: `diarize.rarely_lit`), con il nome dato in «Chi registra» (`--chi-registra`). Se l'abbinamento sbaglia, i nomi si correggono dalla finestra (`app/nomi.py`).
- **Registrazioni fuori standard** (`core/ingresso.py`): il file si controlla prima di trascrivere. Si trascrive la traccia che contiene già le altre; se nessuna le contiene (microfono solo sulla traccia 2) si sommano. Volume basso alzato, pacchetti rovinati saltati, buchi riempiti di silenzio per restare in sincrono, solo audio accettato, un fotogramma ogni 5 s se quelli chiave sono radi. I riquadri si cercano a 1080 px di altezza, con un secondo tentativo ingrandito.
- **Incertezza dichiarata:** le frasi capite male da Whisper arrivano a Claude con `[incerto]`, i nomi che poggiano su un solo campione con «Nome?». I segmenti si dividono dove cambia la voce. La fase `verifica` rilegge ogni affermazione del report sulla trascrizione: una correzione vale solo se la citazione che la giustifica esiste davvero (`core/verifica.py`), altrimenti la frase resta segnata «(da verificare)». La riga «Affidabilità» la calcola Vox (`core/affidabilita.py`), non Claude.
- **Lingua per tratto:** Whisper riconosce la lingua ogni ~30 s (`transcribe.PerWindow`) e non una volta sola: con «italiano» fisso traduceva a orecchio chi parla inglese. Oltre 45 minuti si trascrive a tratti tagliati nelle pause, per non riempire la memoria.
- **Rubrica** (`core/rubrica.py`): contiene nomi veri, quindi sta in `%LOCALAPPDATA%\Ingeniotec Vox\rubriche\`, mai nel repository. Un nome si completa solo se in call si sono visti nome e cognome; da «Marco» non si ricava mai un cognome (`tests/test_verifica.py`, tabella `ABBINAMENTI`), al massimo lo si propone in «Correggi nomi».
- **Segnalazioni pubbliche** (`app/supporto.py`): dal log si prendono solo tipo di errore, file e riga del programma. Nel log non si scrive il testo del report.
- **Più monitor affiancati:** una tela OBS 3840×1080 con due schermi (vedi `GUIDA.md`, «Due monitor») si riconosce dalle proporzioni (`frames.screens`: larghezza/altezza diviso 16:9, arrotondato), confermate dal confine: `frames.video_screens` guarda 12 fotogrammi chiave e `frames.split` divide solo se al centro c'è un salto netto, una banda nera o linee orizzontali che non proseguono dall'altra parte. Così un unico monitor ultrawide 32:9 (5120×1440) resta uno schermo. `frames.candidates` cerca i cambi su ogni schermo e salva ogni schermo come candidato a sé (campo `schermo`), così fogli, partecipanti e schermate restano 16:9; i riquadri evidenziati si cercano su tutta la tela e il foglio dei campioni di voce mostra solo lo schermo con il riquadro.
- **DLL NVIDIA:** nel pacchetto solo cuBLAS (`CUDA_KEEP` in `build/vox.spec`, circa −1,3 GB). Se su un PC mancasse cuDNN, va rimesso lì.
- **Dati e log** in `%LOCALAPPDATA%\Ingeniotec Vox`, mai nella cartella di installazione.

## setup.exe
`build\vox_setup.iss` (Inno Setup) produce un unico file, con Python, CUDA e modelli già dentro:
- controlla driver NVIDIA e Word (solo verifica, con istruzioni se mancano);
- installa in `C:\Programmi\Ingeniotec Software\Vox` (modificabile), con collegamenti e disinstallazione da Impostazioni; un aggiornamento si installa sopra;
- all'ultima pagina installa Claude Code e collega l'account **come l'utente** che ha avviato il setup (`core/claude_setup.ps1`), anche se UAC ha chiesto le credenziali dell'IT. Se l'IT installa dal proprio account, Vox al primo avvio mostra il pulsante «Installa e collega Claude».

Il setup (~3,3 GB) e `Guida Ingeniotec Vox.pdf` si distribuiscono dalla cartella di rete aziendale; su GitHub c'è solo il codice e una release per versione, senza allegati.

## Contribuire
Il codice è pubblico perché chiunque possa correggerlo e mantenerlo. Problemi e proposte: [issue su GitHub](https://github.com/EmanueleIngeniotec/ingeniotec-vox/issues) (dal programma: Impostazioni → Segnala un problema…). Modifiche: fork, ramo, pull request.

Nuova versione:
```powershell
# 1. aggiornare __version__ in ingeniotec_vox/__init__.py
build\build.ps1                          # -> dist\Vox\
build\installer.ps1                      # -> dist\installer\Vox-<versione>-setup.exe (serve Inno Setup 6: winget install JRSoftware.InnoSetup)
.venv\Scripts\python build\guida_pdf.py  # -> dist\installer\Guida Ingeniotec Vox.pdf (da GUIDA.md, con Word)
```
Poi pubblicare una release su GitHub con tag `v<versione>`: i programmi già installati la segnalano all'avvio.

## Licenza
[MIT](LICENSE). Il marchio e i loghi Ingeniotec in `assets/` restano di Ingeniotec: chi distribuisce una versione modificata non li usa senza permesso.

