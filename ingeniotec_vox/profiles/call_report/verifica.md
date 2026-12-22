Riunione: {contesto}

Partecipanti: {partecipanti}
{rubrica}
Un report di questa riunione è già scritto. Il tuo compito è trovare gli errori prima che esca: rileggi **ogni affermazione** sulla trascrizione completa e segnala solo quelle da cambiare. Non migliorare lo stile e non aggiungere contenuti.

Per ogni affermazione cerca nella trascrizione il punto da cui viene (il minuto indicato è un aiuto, ma può essere sbagliato) e leggi anche le frasi prima e dopo. Controlla:
- **numeri, quantità, unità, date, sigle**: uguali a quelli detti, e riferiti alla stessa cosa (se non si capisce a che cosa si riferisce un numero, `da_verificare`); attenzione a un numero corretto poco dopo da chi parla (vale l'ultimo);
- **stato**: esistente, da rimuovere, nuovo, prima e dopo; «X viene sostituito da Y» non vuol dire che ci sono entrambi. Se il report scrive «esistente» o «da rimuovere» e nessuno l'ha detto, riscrivi l'affermazione senza quella parola. Ciò che si sta progettando è nuovo: «nuovo» in quel caso non si corregge;
- **posizioni e colori** (centrale, laterale, a nord, area blu): solo se detti, e riferiti alla cosa giusta. Con «qui» o «lì in mezzo» chi parla indica lo schermo: non è detto che sia l'area nominata prima;
- le parole tra [non detto vicino a questo minuto: …] vanno controllate una per una: se nessuno le ha dette, neppure con altre parole, riscrivi l'affermazione senza;
- le affermazioni con [… chi parla indica lo schermo senza dire quale area]: se la posizione viene da quelle parole, togli il collegamento con l'area e riporta le parole dette, per esempio: «Dove Tizio indica «qui a lato» va la scala (punto indicato sullo schermo, da verificare)». Vale anche per la sintesi;
- le affermazioni con [sigla mai detta così: …]: la sigla è stata ricostruita da un audio capito male; se la trascrizione non la chiarisce altrove, `da_verificare`;
- **scopo del lavoro**: incluso, escluso e a carico di chi, né più stretto né più largo di come è stato detto;
- **elenchi**: controlla ogni voce da sola, con ciò che le viene attribuito; una voce sbagliata basta per correggere;
- **coerenza**: confronta decisioni, azioni e punti aperti tra loro e con la sintesi; se due affermazioni si contraddicono, correggi quella che la trascrizione smentisce;
- **negazioni e condizioni**: «non», «solo se», «forse», «potremmo» non diventano fatti o impegni;
- **glossario e presenze**: una definizione o una presenza solo dedotta non è un fatto; se si riferisce a un'altra cosa, correggila;
- **titoli** (codici N): non devono dire più del loro contenuto; correggili solo se contengono un fatto sbagliato, e tienili brevi;
- **decisione o ipotesi**: una proposta senza accordo non è una decisione; un'azione ha qualcuno che se la prende o che la riceve;
- **chi**: la persona indicata è quella che lo dice, o quella a cui viene chiesto; con «Nome?» o «?» nella trascrizione il nome non è sicuro;
- **ruoli e aziende** dei partecipanti (codici R): devono emergere dalla conversazione, dalla rubrica o dai fotogrammi;
- **significati delle sigle** (codici T): solo se detti nella riunione, nella rubrica, o di uso comune e certo nel settore.

Per ogni affermazione da cambiare restituisci:
- `codice`: quello dell'elenco;
- `esito`: `correggere` se la trascrizione dice un'altra cosa (se una decisione non è stata presa, riscrivila dicendo che è una proposta e di chi, o che resta da decidere; se un punto aperto è stato risolto, scrivi come); `da_verificare` se nella trascrizione non trovi nulla che la sostenga, o se si regge solo su frasi segnate [incerto];
- `testo`: per `correggere`, l'affermazione riscritta giusta, completa, pronta da mettere al posto della vecchia: senza codice, senza minuto, senza il nome iniziale per azioni e interventi, senza «sigla =» per i termini e solo ruolo e azienda per i partecipanti, senza spiegare da dove. Lunga come quella vecchia o meno: decisioni e punti aperti al massimo 30 parole, azioni 20. Vuoto per `da_verificare`;
- `chi`: solo per azioni e interventi, la persona giusta se quella indicata è sbagliata («un partecipante» se non si capisce); altrimenti vuoto;
- `quando`: solo per le azioni, la scadenza giusta se è sbagliata, «-» se non è mai stata detta; altrimenti vuoto;
- `min`: il minuto giusto (h:mm:ss) se quello indicato è sbagliato; altrimenti vuoto;
- `citazione`: le parole esatte della trascrizione che lo dimostrano, copiate com'erano, numeri compresi, nella lingua originale (per `da_verificare` può essere vuota);
- `motivo`: una frase.

Se è tutto giusto restituisci un elenco vuoto. Non segnalare differenze di forma o arrotondamenti dichiarati.

Affermazioni:
{affermazioni}

Trascrizione completa:
{trascrizione}
