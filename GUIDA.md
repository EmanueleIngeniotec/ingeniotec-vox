# Ingeniotec Vox – Guida per chi lo usa

Vox prende una registrazione video o anche solo audio (una call di Teams o Google Meet, o una lezione online) e prepara i documenti in Word e PDF: il **report della call** oppure le **dispense della lezione**. Il video resta sul tuo PC. A Claude vanno il testo trascritto, alcune immagini prese dal video (schermate, riquadri delle persone), il nome del file, il nome di chi registra e, se la usi, la rubrica.

## Cosa serve
| | |
|---|---|
| PC | Windows 10 o 11 a 64 bit, con **scheda video NVIDIA** e driver aggiornato |
| Programmi | **Microsoft Word** (per i PDF) |
| Account | Il tuo account **Claude aziendale** (se non ce l'hai chiedilo all'IT) |
| Per registrare le call | **OBS Studio**, gratuito: da obsproject.com, o chiedi all'IT |
| Spazio | 5 GB per il programma, almeno 10 GB liberi per i lavori |
| Internet | Per collegare Claude e durante il lavoro (la trascrizione no) |

## Installazione
1. Avvia `Vox-<versione>-setup.exe`. Windows chiede il permesso di modificare il PC: rispondi **Sì** (se non hai i diritti, lo fa l'IT con le sue credenziali).
2. Se manca il driver NVIDIA o Word, il programma di installazione lo dice e spiega cosa fare. Puoi installare lo stesso e sistemare dopo.
3. Cartella proposta: `C:\Program Files\Ingeniotec Software\Vox` (in italiano compare come `C:\Programmi\…`). Va bene così.
4. L'installazione copia circa 4 GB: qualche minuto.
5. Alla fine lascia spuntato **«Installa Claude Code e collega l'account»** e premi **Fine**:
   - si apre una finestra blu dal titolo «Ingeniotec Vox - Claude Code», che installa Claude (serve internet);
   - poi si apre il browser: accedi con l'account Claude aziendale e conferma;
   - quando la finestra blu scrive «Fatto: collegato come …» (o «Account già collegato»), premi Invio per chiuderla: poi si apre Vox.

Trovi **Vox** sul desktop e nel menu Start.

> Se l'installazione l'ha fatta l'IT con il proprio account, il passo 5 va rifatto da te: al primo avvio Vox mostra il pulsante **«Installa e collega Claude»**.

## Primo avvio
Vox controlla il PC (riquadro «Controllo del PC»):
- ✔ verde: tutto a posto;
- ✖ rosso: manca qualcosa, il messaggio dice cosa. Per Claude c'è il pulsante **«Installa e collega Claude»**; dopo aver sistemato, premi **«Ricontrolla»**;
- avviso «Claude va aggiornato»: premi **«Aggiorna Claude»** e segui la finestra blu (un paio di minuti). Puoi lavorare anche prima, ma i report possono essere meno precisi.

La prima volta Vox ti propone di leggere come impostare OBS. Questa guida si riapre sempre da **Impostazioni → Guida**.

Poi:
1. Scegli **Report di una call** o **Dispense di una lezione**.
2. Trascina la registrazione nella finestra (o premi «Scegli…»). Per una lezione scegli anche il **Tipo di lezione**: **Corso con esame** se alla fine c'è un esame (servono **Corso** e **Numero della lezione**), **Lezione generica** per webinar e presentazioni (lì sono facoltativi). **Docente** e **Guida all'esame** sono sempre facoltativi: se indichi la guida Word del corso, Vox la aggiorna con la nuova lezione e tiene una copia della versione precedente.
3. Premi **Avvia**. Puoi usare il PC nel frattempo; il PC non va in sospensione finché il lavoro è in corso.
4. Alla fine: **Apri il report** / **Apri la dispensa**, oppure **Apri cartella**.

I risultati vanno in `Documenti\Ingeniotec Vox\` (si cambia da **Impostazioni → Cartella dei risultati**).

Tempi indicativi (misurati su questo tipo di PC): una call di 1 ora e mezza circa 20 minuti, una lezione di 3 ore e mezza circa 45–60 minuti.

## Quanto fidarsi del report
Vox prova a ricavare il massimo da qualsiasi registrazione, anche se non è fatta come dice questa guida: bassa risoluzione, volume basso, tracce audio impostate male, solo audio, file interrotto. Quello che non è sicuro lo dice:
- nella prima tabella del report la riga **«Affidabilità»** è *Alta*, *Media* o *Bassa*, con il motivo. Se è bassa, controlla i punti importanti prima di mandare il report ad altri;
- **«da verificare»** accanto a una frase: una parola si capisce male, oppure Vox ha riletto il report sulla trascrizione e non ha trovato una conferma chiara. La riga «Affidabilità» dice quante sono, nel report e nell'allegato;
- **«un partecipante»** al posto di un nome: Vox non sa chi parlava e non tira a indovinare. Se lo sai tu, usa **Correggi nomi…**;
- all'inizio dell'allegato, se ce ne sono, trovi i minuti che si capiscono male, da riascoltare se servono.

«Alta» riguarda l'audio e i nomi: il report è scritto da un programma, quindi prima di usare un numero o un impegno importante riascolta quel minuto.

Una parola che nella registrazione non si sente non si recupera: per le prossime call conviene impostare OBS come sotto.

## Rubrica del progetto (facoltativa)
Serve a scrivere giusti nomi, aziende e sigle. Nella schermata iniziale, riga **Rubrica**, premi **Nuova…**: dai un nome (per esempio quello del progetto), scrivi le persone o incollale da Excel (quattro colonne: *nome in Teams o Meet, nome completo, azienda, ruolo*) e, nella seconda scheda, le sigle con il significato. Compila solo ciò che sai. Poi scegli la rubrica prima di premere **Avvia**.
- Vox scrive il nome completo solo se in call ha visto nome e cognome. Se c'è solo «Marco» scrive «Marco», anche se in rubrica hai un solo Marco: potrebbe essere un altro. Il cognome lo confermi tu in **Correggi nomi…**, dove la rubrica lo propone.
- La rubrica resta sul tuo PC. Durante il lavoro il suo contenuto va a Claude insieme alla trascrizione.

## Registrare una call con OBS (perché la tua voce abbia il tuo nome)
Vox dà un nome alle voci guardando quale riquadro di Teams o Meet è evidenziato mentre una persona parla. Il **tuo** riquadro però non si riconosce (è piccolo, spesso con le sole iniziali): se la registrazione ha una sola traccia audio, la tua voce finisce sotto il nome di un altro. Per evitarlo OBS registra il tuo microfono anche su una **seconda traccia audio**, e Vox riconosce la tua voce da lì.

Come sono fatte le due tracce:

| Traccia | Contenuto | A cosa serve |
|---|---|---|
| 1 | tutto: audio del desktop (gli altri in call) + il tuo microfono | trascrizione e voci degli altri |
| 2 | solo il tuo microfono | riconoscere quando parli tu (o chi è nella tua stanza) |

Si imposta una volta sola; i nomi dei comandi sono quelli di OBS 33 in italiano (tra parentesi in inglese); in altre versioni possono cambiare di poco.

### 1. Cosa registrare
Conviene registrare **solo la finestra della riunione**, non tutto lo schermo: posta, notifiche e altre finestre restano fuori dal video.
1. Entra nella riunione (va bene anche una riunione di prova da solo), così la sua finestra esiste.
2. Nel riquadro **Fonti** premi **+** → **Cattura la finestra** (Window Capture), dalle un nome e conferma. Poi imposta:
   - **Finestra** (Window): quella della riunione. Teams ha due finestre, quella principale con le chat e quella della riunione: serve la seconda, che porta il titolo della riunione. Per Google Meet scegli la finestra del browser;
   - **Metodo di acquisizione** (Capture Method): **Moderna (WGC)**;
   - **Tipo di ricerca della finestra** (Window Match Priority): la voce che finisce con «**…altrimenti cercare una finestra dello stesso eseguibile**», così OBS ritrova Teams anche nella riunione dopo.
3. Se nell'anteprima la finestra non riempie l'immagine: tasto destro sulla fonte → **Trasforma → Adatta allo schermo** (Transform → Fit to screen). Un po' di nero intorno non dà problemi.
4. Se la finestra non si riesce a catturare, usa **Cattura schermo** (Display Capture) del monitor in cui tieni la riunione.
5. Nel **Mixer audio** devono comparire **Audio del desktop** (Desktop Audio) e **Microfono/disp. ausiliario** (Mic/Aux). Se mancano: **Archivio → Impostazioni → Audio**, sezione **Dispositivi audio globali**: in **Audio desktop** scegli le cuffie o le casse da cui senti la call, in **Audio mic/ausiliario** il microfono che usi in Teams.

### 2. Due tracce nel file
1. **Archivio → Impostazioni → Uscita** (Settings → Output), **Modalità di uscita: Semplice** (Simple).
2. Nella sezione **Registrazione**, in **Qualità della registrazione** scegli una voce diversa da «La stessa della diretta» (Same as stream), per esempio **Alta qualità, dimensioni dei file medie**: solo così compaiono le caselle **Traccia audio** (Audio Track).
3. In **Traccia audio** spunta **1** e **2**.
4. **Formato di registrazione**: **Video Matroska (.mkv)** oppure **MP4 ibrido (.mp4)**; se OBS o il PC si bloccano, il file resta leggibile. Vox li legge entrambi. **OK**.

### 3. Cosa va su ogni traccia
1. Nel **Mixer audio** premi i tre puntini (⋮) o l'ingranaggio → **Proprietà audio avanzate** (Advanced Audio Properties).
2. Nella colonna **Tracce** (Tracks): **Audio del desktop** solo **1**; **Microfono/disp. ausiliario** (Mic/Aux) **1** e **2**; ogni altra fonte con audio (per esempio la cattura finestra) solo **1**.
3. Chiudi. Di base OBS mette ogni fonte su tutte le tracce: se lasci così, la traccia 2 contiene tutta la call e Vox la ignora.

### 4. In Vox
1. Nella riga **Chi registra** scrivi il tuo nome come appare in Teams (resta salvato).
2. Le prime volte Vox chiede se la call l'hai registrata tu: rispondi **No, un'altra persona** se il file te l'ha dato un collega, altrimenti le sue parole uscirebbero con il tuo nome. Quando ha imparato la tua voce non lo chiede più.
3. Se per sbaglio hai elaborato come tua una registrazione di un altro: **Impostazioni → Dimentica la voce di chi registra…**, poi **Rifai da capo** e rispondi **No, un'altra persona**.

### 5. A ogni call: registrare, con 10 secondi di controllo
Entra nella riunione e in OBS premi **Avvia la registrazione** (Start Recording); alla fine premi **Termina la registrazione** (Stop Recording). Il file si trova con **Archivio → Mostra le registrazioni** (File → Show Recordings): è quello da trascinare in Vox.

Appena parte la registrazione, guarda l'anteprima di OBS:
- **si vede la riunione**, con i riquadri delle persone? Se si vedono le chat di Teams, un'altra finestra o tutto nero: doppio clic sulla fonte e in **Finestra** scegli quella della riunione;
- nel **Mixer audio** le due barre si muovono, una quando parlano gli altri e una quando parli tu?

La finestra della riunione può stare dietro ad altre, ma **non va ridotta a icona**.

### 6. Controllo dopo la prima registrazione
1. Registra un minuto di prova in cui parli tu e parla qualcun altro (anche un video sul PC).
2. Apri il file con VLC (un lettore video gratuito, da videolan.org): menu **Audio → Traccia audio** deve mostrare **due tracce**; sulla traccia 2 senti solo la tua voce (gli altri al massimo molto bassi).
3. Dopo il primo report, premi **Apri cartella**, entra in `_lavoro` e apri `vox.log` con un doppio clic: cerca le righe «traccia del microfono: …» e «chi registra (traccia del microfono): …»: confermano che Vox ha usato la traccia 2. Se trovi «una sola traccia audio» o «la traccia 2 non è il solo microfono», ricontrolla le sezioni **2. Due tracce nel file** e **3. Cosa va su ogni traccia**.

### 7. Due monitor: se condividi tu lo schermo
Serve se hai due monitor e durante la call condividi tu un documento o un disegno. Se OBS registra solo la finestra della riunione, quello che condividi non finisce nel video. La soluzione: OBS registra **la finestra della riunione a sinistra e il secondo monitor a destra** in un'unica immagine larga il doppio, e Vox la divide da solo nei due schermi (da Vox 0.1.4).

1. **Archivio → Impostazioni → Video** (Settings → Video): **Risoluzione di base (inquadratura)** (Base Canvas Resolution) **3840x1080** e **Risoluzione effettiva di uscita (scalata)** (Output Resolution) **3840x1080**. Scrivi i valori a mano se non sono nell'elenco. **OK**.
2. La fonte con la finestra della riunione (sezione 1): tasto destro → **Trasforma → Modifica trasformazione…** (Transform → Edit Transform). **Posizione** (Position) **0** e **0**; **Tipo di limiti** (Bounding Box Type) **Adatta** (Scale to inner bounds); **Limiti** (Bounding Box Size): larghezza **1920**, altezza **1080**.
3. Nel riquadro **Fonti** premi **+** → **Cattura schermo** (Display Capture) e in **Schermo** scegli **il monitor su cui condividi**, non quello della riunione. Stessa finestra del punto 2, ma con **Posizione** **1920** e **0**.
4. Nell'anteprima di OBS devi vedere la riunione nella metà **sinistra** e il monitor nella metà destra. Con questi limiti ognuno sta nella sua metà anche se ha una risoluzione diversa (per esempio 2560x1440): Vox divide l'immagine in due metà uguali.
5. Durante la call condividi il monitor ripreso a destra, oppure una finestra che sta lì. Sull'altro monitor tieni la finestra della riunione grande e con i riquadri dei partecipanti: se Teams la riduce a una miniatura quando inizi a condividere, riaprila e ingrandiscila, poi guarda che nell'anteprima di OBS si veda ancora.

Nel `vox.log` del lavoro la riga «registrazione con 2 schermi affiancati» conferma che Vox ha diviso l'immagine. Il file pesa di più, quanto dipende da cosa cambia sul secondo monitor: con un documento o un disegno fermo poco, con molti scorrimenti o un video fino al doppio (in genere 1–4 GB all'ora). Tutto quello che c'è sul secondo monitor finisce nella registrazione, anche quando non condividi: chiudi lì posta e chat private. Se hai un solo monitor, salta questa sezione.

### Consigli
- **Cuffie con microfono**: con le casse del portatile la voce degli altri rientra un po' nel microfono. Vox lo regge (conta da dove viene la maggior parte dell'energia), ma con le cuffie la traccia 2 è più pulita.
- **Teams a schermo**: tieni la finestra della riunione grande e mai ridotta a icona, con i riquadri dei partecipanti visibili (vista Galleria, o la striscia dei riquadri durante una condivisione). Vox legge i nomi dai riquadri.
- **Tema di Teams**: chiaro e scuro vanno bene entrambi (da Vox 0.1.3).
- **Google Meet**: va bene anche Meet (da Vox 0.1.4), nel browser con i riquadri dei partecipanti visibili, come per Teams. Tieni la riunione in una finestra del browser tutta sua: se cambi scheda, OBS registra l'altra scheda.
- **Microfono silenziato**: con NVIDIA Broadcast o programmi simili, mentre sei in muto la traccia 2 è silenzio totale. È normale, non è un errore di registrazione.
- **Un collega nella tua stanza**: il tuo microfono sente anche lui, e Vox lo tiene come voce a parte («nella stanza, dal microfono»). Tu sei la voce più forte nel microfono (sei il più vicino) e, dalle call successive, quella più simile alla tua voce salvata da Vox. Vox salva la tua voce solo da call in cui hai parlato almeno un minuto. Se i due indizi non bastano, in **Correggi nomi…** la tua voce compare come «chi registra? da controllare»: controlla le frasi e scegli il nome giusto.

## Problemi comuni
| Cosa vedi | Cosa fare |
|---|---|
| «Nessuna GPU NVIDIA rilevata» | Aggiorna il driver da nvidia.com/drivers (o chiedi all'IT) e riavvia il PC. Senza scheda NVIDIA Vox non funziona. |
| «Claude Code non è installato» / «non è collegato» | Premi **Installa e collega Claude**, segui la finestra blu e il browser, poi **Ricontrolla**. |
| «Claude va aggiornato» | Premi **Aggiorna Claude**. Claude è il programma che scrive i report: con una versione vecchia possono essere meno precisi. Lavori e account restano come sono. Se la finestra blu dice che Claude è in uso, chiudi le altre finestre di Claude e riprova; se non riesce, incolla in una mail all'IT il messaggio che ha già copiato per te. |
| La finestra blu dice «Download non riuscito» | Manca internet o un firewall blocca `claude.ai`: riprova da un'altra rete o chiedi all'IT. |
| «In attesa (limite Claude)» nei lavori recenti | Hai esaurito l'uso di Claude per qualche ora (il messaggio dice quando si azzera). Più tardi premi **Riprendi**: il lavoro riparte da dove si era fermato. |
| Finestra «Limite d'uso di Claude» | L'account ha i crediti a pagamento (uso extra) e Vox si è fermato al 90% del limite per non consumarli. **Aspetta**: riprendi quando il limite si azzera, senza costi. **Continua a pagamento**: il lavoro prosegue subito e la parte oltre il limite viene addebitata sull'account. |
| «Il file è rovinato» / «non ha audio» / «l'audio è muto» | Vox non può lavorare su questo file. Prova ad aprirlo con VLC: se non si apre o non si sente niente, il problema è nella registrazione (chiedi se qualcun altro l'ha registrata). |
| Nel report c'è «Affidabilità: Bassa» | La riga dice il motivo. Vedi «Quanto fidarsi del report». |
| Lavoro interrotto (PC spento, errore) | In **Lavori recenti** premi **Riprendi**. **Rifai da capo** solo se il risultato era sbagliato. |
| «Completato (non riletto…)» nei lavori recenti | Il report c'è, ma Vox non è riuscito a rileggerlo sulla trascrizione (di solito per la connessione). **Riprendi** ci riprova. |
| Nomi sbagliati nel report di una call | **Correggi nomi…**: scegli il nome giusto per ogni voce, Vox rifà il report. |
| Nel report quasi nessuna voce ha un nome; nel `vox.log` c'è «ATTENZIONE: quasi nessun riquadro di chi parla riconosciuto» | Nel video Vox non vede quale riquadro di Teams o Meet è evidenziato: finestra della riunione ridotta a icona, coperta o troppo piccola, oppure una vista senza riquadri. Per questa call usa **Correggi nomi…**; per le prossime vedi «Consigli» in «Registrare una call con OBS». |
| Quello che hai detto tu è attribuito a un altro, o il report dice «una sola traccia audio» | La registrazione ha una sola traccia audio, e la tua voce si riconosce solo se Vox l'ha già imparata da una call con due tracce: imposta OBS come in «Registrare una call con OBS». Per le call già registrate usa **Correggi nomi…**. |
| «Vox non può riscrivere un documento perché è aperto» | Chiudi il report in Word e premi **Riprendi**. |
| Errore su Word o sul PDF | Chiudi le finestre di dialogo aperte in Word e premi **Riprendi**. |
| «Spazio libero insufficiente» | Libera spazio o scegli un'altra cartella dei risultati. |
| Avviso «È disponibile la versione …» | Prendi il nuovo `setup.exe` dalla cartella di rete aziendale dei programmi e installalo sopra: lavori e impostazioni restano. Il link «Novità» spiega cosa cambia. |

Qualcosa non va? **Impostazioni → Segnala un problema…** prepara una segnalazione pubblica con i soli dettagli tecnici dell'errore, senza nomi né contenuti. Serve un account GitHub (il sito dove si raccolgono le segnalazioni). Se non ce l'hai, scrivi a chi ti ha dato il programma e allega `vox.log` dalla cartella `_lavoro` del lavoro: quel file contiene nomi e titoli, quindi mandalo solo a persone dell'azienda.

## Disinstallare
**Impostazioni di Windows → App → App installate → Ingeniotec Vox → Disinstalla.**
Restano, perché sono tuoi: i documenti in `Documenti\Ingeniotec Vox\`, le impostazioni di Vox, le rubriche, l'impronta della voce di chi registra e il registro errori (`%LOCALAPPDATA%\Ingeniotec Vox\`), e Claude Code (si toglie a parte, se non serve ad altro).
