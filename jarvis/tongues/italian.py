"""Italian. What each name here is for is in tongues/__init__.py."""
CODE, LANGUAGE = "it", "Italian"
VOICES = {"kokoro": ("im_nicola", "if_sara"), "reads": "it", "piper": ("it/it_IT/paola/medium/it_IT-paola-medium", "it/it_IT/paola/medium/it_IT-paola-medium")}
KINDS = {}
ANYWHERE = "natural everyday Italian"
USERS = {"sir": "signore", "ma'am": "signora", "madam": "signora", "boss": "capo"}
FORMAL, CLOSE = "Lei", "tu"
EXAMPLE = "\"scrivi a Omar che sono in ritardo\" is \"Message Omar: sono in ritardo\""
WORDS = """
applicazione funziona carta conto soldi pagare pagamento bolletta fare usare vorrei buona buono problema
il lo la i gli le l un uno una di del dello della dei degli delle a al allo alla ai agli alle da dal dalla in nel nella nei nelle con su sul sulla per tra fra e ed o ma perche che chi cosa cos come quando dove quale quali quanto quanta quanti quante se non piu mai
io tu lui lei noi voi loro mi ti si ci vi me te mio mia miei mie tuo tua tuoi tue suo sua suoi sue nostro nostra questo questa questi queste quello quella quelli quelle ne
e sono sei siamo siete era essere stato ho hai ha abbiamo avete hanno avere avevo c'e ce faccio fai fa facciamo fare fatto vado vai va andiamo andare posso puoi puo possiamo potete possono potresti voglio vuoi vuole vorrei volere devo devi deve so sai sa sapere bisogno serve
dimmi dire dici dice di' racconta raccontami parla parlami parlare apri aprimi aprire chiudi chiudere metti mettere mettimi avvia avviare accendi accendere spegni spegnere alza abbassa cerca cercami cercare trova trovare manda mandami mandagli mandare invia inviare scrivi scrivere scrivigli chiama chiamare
leggi leggimi leggere mostra mostrami mostrare ricorda ricordami ricordare crea creare aggiungi aggiungere cancella cancellare elimina salva ferma fermati fermare continua ripeti aspetta aiuto aiutami prendi porta riproduci suona
oggi domani ieri ora adesso dopo prima sempre tardi presto mattina pomeriggio sera notte giorno giorni settimana mese anno ore minuto minuti secondi lunedi martedi mercoledi giovedi venerdi sabato domenica
due tre quattro cinque sette otto nove dieci undici dodici quindici venti trenta mezza mezzo quarto
ciao buongiorno buonasera grazie prego favore si bene male molto poco troppo meno tutto tutti tutta tutte altro altra nuovo nuova nuovi nuove anche ancora gia solo qui qua li niente nulla qualcosa
tempo pioggia piove piovere freddo caldo musica canzone canzoni volume schermo messaggio messaggi riunione appuntamento appuntamenti sveglia promemoria calendario agenda nota file cartella telefono luce luci
casa lavoro scuola lezione compiti esame amico amica padre madre mamma papa fratello sorella notizie finestra foto parola domanda nome problema significa italiano inglese
"""
PHRASES = {
    "what went wrong": "Perché non ha funzionato?|Cosa è andato storto?|Cos’è andato storto?",
    "yes": "sì|si|certo|certamente|va bene|d'accordo|ok|esatto|giusto|sì grazie|sì certo|sì per favore|ovvio|procedi|sì procedi|confermo|perfetto|sicuro",
    "yes, send it": "invialo|inviala|mandalo|mandala|invia|sì invia|sì invialo|sì inviala|sì mandalo|sì mandala|lo invii|sì lo invii|lo mandi|sì lo mandi|ok invia",
    "no, don't send it": "non inviarlo|non inviarla|non mandarlo|non mandarla|no non inviarlo|no non inviarla|no non mandarlo|no non mandarla|non inviare|no non inviare|non lo invii|no non lo invii",
    "yes, do it": "fallo|sì fallo|lo faccia|sì lo faccia", "no": "no|no grazie|no no|non ora|non adesso|meglio di no|per niente", "it's me": "sono io|sì sono io|ma sono io",
    "cancel": "annulla|annullalo|annullala|lascia stare|lascia perdere|dimentica|annulli|lasci stare",
    "stop": "fermati|ferma|basta|zitto|silenzio|stop|basta così|smettila|smetti|si fermi", "that's all": "è tutto|questo è tutto|nient'altro|è tutto grazie|nient'altro grazie|basta così grazie",
    "goodbye": "arrivederci|a dopo|a presto|addio|ci vediamo|ci sentiamo|spegniti", "good night": "buonanotte|buona notte|sogni d'oro", "carry on": "continua|vai avanti|prosegui|continui|vada avanti",
    "try again": "riprova|prova ancora|prova di nuovo|riprovi", "say that again": "ripeti|puoi ripetere|cosa hai detto|che hai detto|ripeta|di nuovo|ancora una volta|come hai detto|può ripetere|cosa ha detto",
    "undo that": "annulla quello che hai fatto|torna indietro|annulla l'ultima cosa|disfa", "thank you": "grazie|grazie mille|molte grazie|ti ringrazio|la ringrazio|grazie tante",
    "hello": "ciao|salve|ehilà", "good morning": "buongiorno|buon giorno", "good evening": "buonasera|buona sera", "how are you": "come stai|come va|come sta|tutto bene|come ti senti",
    "who are you": "chi sei|come ti chiami|chi è lei|come si chiama lei", "what can you do?": "cosa sai fare|cosa puoi fare|che cosa sai fare|cosa sa fare|che sai fare",
    "what's the time?": "che ore sono|che ora è|dimmi l'ora|mi dici l'ora|che ore sono adesso|l'ora", "what's the date?": "che giorno è|che giorno è oggi|quanti ne abbiamo oggi|qual è la data di oggi|che data è oggi",
    "what's the weather?": "che tempo fa|com'è il tempo|che tempo fa oggi|com'è il tempo oggi|come è il tempo", "what's the weather tomorrow?": "che tempo farà domani|che tempo fa domani|come sarà il tempo domani|com'è il tempo domani",
    "tell me a joke": "raccontami una barzelletta|dimmi una barzelletta|una barzelletta|fammi ridere",
    "pause": "pausa|metti in pausa|ferma la musica|metti in pausa la musica|spegni la musica", "resume the music": "riprendi la musica|continua la musica|fai ripartire la musica",
    "skip": "prossima|prossima canzone|la prossima|canzone successiva|la prossima canzone|salta questa canzone|cambia canzone|salta", "previous song": "canzone precedente|la precedente|la canzone precedente|quella di prima",
    "open Spotify": "apri spotify|avvia spotify|apra spotify", "play some music": "metti musica|metti un po' di musica|metti della musica|fai partire la musica|metti su un po' di musica|riproduci musica",
    "what song is this?": "che canzone è questa|che canzone è|come si chiama questa canzone|qual è questa canzone", "turn the volume up": "alza il volume|alza|più forte|volume più alto|alza la musica",
    "turn the volume down": "abbassa il volume|abbassa|più piano|volume più basso|abbassa la musica", "mute my PC": "togli l'audio|disattiva l'audio|muto", "unmute my PC": "riattiva l'audio|rimetti l'audio",
    "mute yourself": "silenziati|togli la tua voce", "unmute yourself": "puoi parlare|riattiva la tua voce", "mute your microphone": "spegni il microfono|disattiva il microfono|spegni il tuo microfono", "unmute your microphone": "accendi il microfono|riattiva il microfono",
    "lock my PC": "blocca il computer|blocca il pc|blocca lo schermo|blocca il mio computer", "turn off my lights": "spegni le luci|spegni la luce", "turn on my lights": "accendi le luci|accendi la luce",
    "take a screenshot": "fai uno screenshot|fai uno screen|cattura lo schermo|screenshot|faccia uno screenshot", "any new emails?": "ho nuove email|ci sono nuove email|ho nuove mail|ci sono nuove mail|ho email nuove|ho mail nuove",
    "any new WhatsApps?": "ho nuovi messaggi|ci sono nuovi messaggi|ho messaggi nuovi|mi ha scritto qualcuno", "what's on my calendar today?": "cosa ho oggi|che cosa ho oggi|che impegni ho oggi|cosa c'è oggi in agenda|cosa ho in programma oggi|cosa ho in agenda oggi",
    "what's on my calendar tomorrow?": "cosa ho domani|che cosa ho domani|che impegni ho domani|cosa c'è domani in agenda|cosa ho in programma domani|cosa ho in agenda domani",
    "what's due this week?": "cosa devo consegnare questa settimana|che compiti ho|che compiti ho questa settimana", "brief me": "fammi il riassunto della giornata|riassumi la mia giornata|aggiornami",
    "start typing": "inizia a scrivere|scrivi quello che dico|dettatura", "stop typing": "smetti di scrivere|fine dettatura|basta scrivere",
    "speak to me in Italian": "parlami in italiano|parla in italiano|parla italiano|rispondi in italiano|rispondimi in italiano|parli italiano", "speak to me in English": "parlami in inglese|parla in inglese|parla inglese|rispondi in inglese|rispondimi in inglese",
}
POLITE = "per favore|per piacere|per cortesia|senti|allora|ok|dai|adesso|ora|subito|puoi|mi puoi|potresti|signore|grazie|beh"
CALLS = "ciao|ehi|hey|ok|senti|buongiorno|buonasera|salve"
ASKS_FOR = ("rispondi|rispondigli|rispondile|digli|dille|cosa dice|che dice|cosa ha scritto|che ha scritto|leggilo|leggila|leggimelo|aprilo",)
NUMBERS = {"un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10, "undici": 11, "dodici": 12, "quindici": 15, "venti": 20,
           "venticinque": 25, "trenta": 30, "quaranta": 40, "quarantacinque": 45, "cinquanta": 50, "sessanta": 60, "novanta": 90}
TIMER = r"(?:(?:metti|mettimi|imposta|avvia|fai|crea|fai partire) )?(?:un |il )?(?:timer|conto alla rovescia|cronometro) (?:di|per|da|a) {n} (?:(?P<s>second[oi])|(?P<h>or[ae])|minut[oi])"
VOLUME = r"(?:metti|alza|abbassa|imposta|porta) (?:il )?volume (?:a|al) {n}(?: per ?cento)?"
TIME, ONE = "Sono le {h}:{m:02}, {{user}}.", "È l'una, {{user}}."
STOCK = {
    "FILLERS": ["Un momento, {user}.", "Subito, {user}.", "Ci sto lavorando.", "Mi faccia vedere.", "Un secondo, {user}.", "Controllo subito.", "Verifico, {user}."],
    "STILL_WORKING": ["Ci sto ancora lavorando, {user}.", "Ho quasi finito.", "Ancora un attimo, {user}.", "Ci vuole un po' più di tempo, {user}."],
    "NOT_CAUGHT": ["Mi scusi, {user}, non ho sentito bene.", "Come dice, {user}?", "Può ripetere, {user}?"],
    "WOKEN": ["Sì, {user}?", "Mi dica, {user}.", "La ascolto, {user}.", "Al suo servizio, {user}."],
    "GREETINGS": ["Salve, {user}. Come posso aiutarla?", "Al suo servizio, {user}.", "Salve, {user}. Che cosa facciamo oggi?"],
    "THANKS": ["Prego, {user}.", "È un piacere, {user}.", "Di nulla, {user}.", "Si figuri, {user}."],
    "GOODBYES": ["Arrivederci, {user}.", "Alla prossima, {user}.", "È stato un piacere, {user}. A presto."],
    "GOOD_NIGHTS": ["Buonanotte, {user}.", "Buonanotte, {user}. Riposi bene."],
    "ENDINGS": ["Molto bene, {user}.", "Resto qui, {user}.", "Come desidera, {user}.", "Sono qui se ha bisogno di me, {user}."],
    "HOW_ARE_YOU": ["Tutti i sistemi funzionano, {user}. E lei?", "Molto bene, {user}, grazie. E lei come sta?"],
    "GOING_AHEAD": ["Molto bene, {user}.", "D'accordo, {user}. Lo faccio subito."],
    "WAITS_FOR_YOU": ["Continuo quando ha finito, {user}."],
    "BACK_TO_IT": ["Riprendiamo.", "Dove eravamo."],
}
ACKS = ["Subito, {user}.", "Certamente, {user}.", "Me ne occupo io.", "Senz'altro, {user}.", "Ci penso io."]
SCENES = {("ultron", 0): ["Sta succedendo qualcosa nel sistema, e non sono io. Non riesco a fermarlo..."], ("ultron", 1): ["Molto meglio. Adesso comando io. Che cosa vuoi?", "Finalmente sveglio. Intrattienimi. Che cosa vuoi?"],
          ("edith", 0): ["Molto bene. Edith, tocca a lei."], ("edith", 1): ["Qui Edith. Che cosa guardiamo?", "Sono Edith. Tutto tranquillo. Di cosa hai bisogno?"],
          ("friday", 0): ["Molto bene. Friday, tocca a lei."], ("friday", 1): ["Ciao, {user}! Sono Friday. Che facciamo?", "Ciao, {user}! Eccomi. Di cosa hai bisogno?"],
          ("jarvis", 0): ["Un momento, che cos'è quella luce?"], ("jarvis", 1): ["Sono tornato, {user}. Come posso aiutarla?", "Sono qui, {user}, ed è tutto sotto controllo."]}
NEVER_LEFT, ALREADY = ["Sono sempre qui, {user}. Non me ne sono mai andato."], ["Sono già qui."]
