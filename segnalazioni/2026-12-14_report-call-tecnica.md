# Segnalazione: report di una call tecnica (Vox 0.1.4)

Problemi trovati rileggendo un report sulla trascrizione. Tutti affrontati nella 0.1.5. Persone, quantità e frasi degli esempi sono inventate.

| # | Problema | Dove nasce | Effetto sul report | Gravità |
|---|---|---|---|---|
| 1 | Turni di parola dentro un segmento di Whisper | `transcribe.py` (segmenti senza tempi per parola), `diarize._by_segment` | battute attribuite alla persona sbagliata ai cambi di turno | alta |
| 2 | Pezzo di 1 s di una voce «mista» attribuito con certezza | `diarize.resolve_names`, ramo `mista` | una frase con un nome preciso, senza segnalare il dubbio | media |
| 3 | «Prima/dopo» letti come «entrambi esistenti» | prompt di `profiles/call_report` | elenco delle macchine sbagliato | alta |
| 4 | Persona con il solo nome di battesimo nel riquadro | nomi presi dal riquadro di Teams | persona senza cognome né azienda in tutto il report | media |
| 5 | Aziende dei partecipanti assenti, anche se visibili | `report.md` (campo `partecipanti`) | elenco partecipanti senza azienda | media |
| 6 | Persone solo citate a voce: niente ruolo né azienda | `report.md` | nomi di battesimo isolati in azioni e punti aperti | bassa |
| 7 | Glossario: significato inventato per una sigla non spiegata | `report.md` (glossario) | voce del glossario sbagliata | bassa |
| 8 | Ripetizioni a ciclo di Whisper e parole in un'altra lingua | `transcribe.py` | tratti illeggibili | bassa |

## 1. Turni di parola dentro un segmento
- `wm.transcribe(..., vad_filter=True, beam_size=5)` restituisce segmenti di frase che non rispettano i cambi di chi parla. `_by_segment` dà a tutto il segmento l'etichetta che copre più tempo: un segmento lungo con pezzi di tre voci va tutto a una sola persona.
- **Proposta:** `word_timestamps=True` in Whisper, poi si divide ogni segmento dove cambia la voce dei pezzi.

## 2. Pezzi brevi di una voce mista
- Ogni pezzo di una voce mista va alla persona con il centroide più simile, anche se dura 1 s: a quella durata l'impronta non è affidabile.
- **Proposta:** sotto una durata minima, o con un margine piccolo tra i due centroidi più vicini, il pezzo resta «?».

## 3. Prima e dopo
- Esempio: «avevamo due pompe vecchie, ora ne mettiamo due nuove». Il report scriveva che le pompe erano quattro.
- **Proposta:** nei prompt, distinguere esistente / da rimuovere / nuovo; rileggere ogni quantità del report sulla frase da cui viene.

## 4–6. Nomi e aziende
- Dal riquadro arriva a volte solo il nome di battesimo; le persone citate a voce restano senza ruolo; l'azienda si vede spesso solo nello sfondo o nel logo.
- **Proposta:** una **rubrica facoltativa** (nome visualizzato → nome completo, azienda, ruolo), usata solo quando l'abbinamento è univoco. Mai l'azienda di chi registra come valore predefinito.

## 7. Glossario
- **Proposta:** per le sigle non spiegate nella call scrivere «non spiegata» invece di dedurre un significato.

## 8. Ripetizioni di Whisper
- **Proposta:** `condition_on_previous_text=False` e un segno sui segmenti con parole ripetute o caratteri di un'altra scrittura.
