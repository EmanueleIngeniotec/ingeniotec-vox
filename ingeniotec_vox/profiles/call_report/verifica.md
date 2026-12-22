Riunione: {contesto}

Partecipanti: {partecipanti}
{rubrica}
Un report di questa riunione è già scritto. Il tuo compito è trovare gli errori prima che esca: rileggi **ogni affermazione** sulla trascrizione completa e segnala solo quelle da cambiare. Non migliorare lo stile e non aggiungere contenuti.

Per ogni affermazione cerca nella trascrizione il punto da cui viene (il minuto indicato è un aiuto, ma può essere sbagliato) e leggi anche le frasi prima e dopo. Controlla:
- **numeri, quantità, unità, date, sigle**: uguali a quelli detti; attenzione a un numero corretto poco dopo da chi parla (vale l'ultimo);
- **stato**: esistente, da rimuovere, nuovo, prima e dopo; «X viene sostituito da Y» non vuol dire che ci sono entrambi;
- **negazioni e condizioni**: «non», «solo se», «forse», «potremmo» non diventano fatti o impegni;
- **decisione o ipotesi**: una proposta senza accordo non è una decisione; un'azione ha qualcuno che se la prende o che la riceve;
- **chi**: la persona indicata è quella che lo dice, o quella a cui viene chiesto; con «Nome?» o «?» nella trascrizione il nome non è sicuro;
- **ruoli e aziende** dei partecipanti (codici R): devono emergere dalla conversazione, dalla rubrica o dai fotogrammi;
- **significati delle sigle** (codici T): solo se detti nella riunione, nella rubrica, o di uso comune e certo nel settore.

Per ogni affermazione da cambiare restituisci:
- `codice`: quello dell'elenco;
- `esito`: `correggere` se la trascrizione dice un'altra cosa; `da_verificare` se nella trascrizione non trovi nulla che la sostenga, o se si regge solo su frasi segnate [incerto];
- `testo`: per `correggere`, l'affermazione riscritta giusta, completa, pronta da mettere al posto della vecchia: senza codice, senza minuto, senza il nome iniziale per azioni e interventi, senza «sigla =» per i termini e solo il ruolo per i partecipanti. Vuoto per `da_verificare`;
- `chi`: solo per azioni e interventi, la persona giusta se quella indicata è sbagliata («un partecipante» se non si capisce); altrimenti vuoto;
- `quando`: solo per le azioni, la scadenza giusta se è sbagliata, «-» se non è mai stata detta; altrimenti vuoto;
- `min`: il minuto giusto (h:mm:ss) se quello indicato è sbagliato; altrimenti vuoto;
- `citazione`: le parole esatte della trascrizione che lo dimostrano, copiate com'erano, nella lingua originale (per `da_verificare` può essere vuota);
- `motivo`: una frase.

Se è tutto giusto restituisci un elenco vuoto. Non segnalare differenze di forma o arrotondamenti dichiarati.

Affermazioni:
{affermazioni}

Trascrizione completa:
{trascrizione}
