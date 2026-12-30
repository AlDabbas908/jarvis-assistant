"""German. What each name here is for is in tongues/__init__.py."""
CODE, LANGUAGE = "de", "German"
VOICES = {"piper": ("de/de_DE/thorsten/medium/de_DE-thorsten-medium", "de/de_DE/kerstin/low/de_DE-kerstin-low")}
KINDS = {"49": "German as it is spoken in Germany", "43": "German as it is spoken in Austria", "41": "German as it is written in Switzerland (ss, never ß)"}
ANYWHERE = "natural everyday German"
USERS = {"sir": "Sir", "ma'am": "Madam", "madam": "Madam", "boss": "Chef"}
FORMAL, CLOSE = "Sie", "du"
EXAMPLE = "\"schreib Omar, dass ich zu spät komme\" is \"Message Omar: Ich komme zu spät\""
WORDS = """
wurde wurden gern gerne fast fertig konto karte geld bezahlen zahlen rechnung funktioniert problem kontostand bank mochten
der die das den dem des ein eine einen einem einer eines kein keine keinen und oder aber weil dass ob wenn als wie wo wer wen wem was wann warum welche welcher welches welchen wieviel viel viele
ich du er sie es wir ihr mich dich sich uns euch mir dir ihm ihn ihnen mein meine meinen meinem meiner dein deine deinen sein seine unser unsere euer ihre ihren diese dieser dieses diesen jeder jede jedes
ist sind bin bist seid war waren sein wird werden wurde habe hast hat haben hatte kann kannst konnen konnte konntest muss musst mussen soll sollst sollen sollte will willst wollen mochte mochtest darf brauche brauchst braucht weiss weisst
mach mache machst macht machen offne offnen schliess schliesse schliessen spiel spiele spielen stell stelle stellen schalte schalt einschalten ausschalten such suche suchen finde finden schick schicke schicken schreib schreibe schreiben sag sage sagen erzahl erzahle ruf anrufen
lies lesen vorlesen zeig zeige zeigen erinnere erinner erinnern erstelle erstellen losche loschen speicher speichere stopp halt warte weiter wiederhole hilf helfen gib geben nimm komm kommen geh gehen geht gibt bring starte starten beende heisst bedeutet
heute morgen gestern jetzt nachher spater fruh abend abends mittag nacht tag tage woche monat jahr uhr stunde stunden minute minuten sekunden montag dienstag mittwoch donnerstag freitag samstag sonntag
eins zwei drei vier funf sechs sieben acht neun zehn elf zwolf zwanzig dreissig halb viertel
hallo tschuss danke bitte ja nein nicht nichts nie immer gut guten schlecht sehr mehr weniger zu fur mit ohne von vom zum zur bei nach aus auf an am im ins in um uber unter vor hinter zwischen auch noch schon nur doch mal hier dort da so alles alle etwas neu neue neuen neues
wetter regen regnet schnee kalt warm musik lied lieder lauter leiser lautstarke bildschirm nachricht nachrichten treffen termin termine wecker erinnerung kalender notiz datei dateien ordner rechner handy licht lichter
haus arbeit schule unterricht hausaufgaben aufgabe prufung freund freundin vater mutter bruder schwester fenster wort frage problem hilfe deutsch englisch auf
"""
PHRASES = {
    "what went wrong": "Warum hat das nicht funktioniert?|Was ist schiefgegangen?|Was ist schief gegangen?",
    "yes": "ja|ja bitte|jawohl|klar|na klar|natürlich|genau|richtig|gerne|ja gerne|einverstanden|in Ordnung|passt|ok|okay|stimmt|ja klar|ja genau|sicher|jo",
    "yes, send it": "schick es ab|schick sie ab|schick ab|abschicken|ja abschicken|schick's ab|ja schick es ab|ja schick sie ab|ja schick ab|sende es|senden|ja senden|ja sende es|schicken Sie es ab|ja schicken Sie es ab|ja schick sie|ja schick es",
    "no, don't send it": "nicht senden|nicht abschicken|schick es nicht ab|schick sie nicht ab|nein nicht senden|nein nicht abschicken|nein schick es nicht ab|nein schick sie nicht ab|schicken Sie es nicht ab|nein schicken Sie es nicht ab",
    "yes, do it": "mach es|mach das|ja mach es|ja mach das|mach's|ja mach's|ja machen Sie es|tu es|ja tu es",
    "no": "nein|nein danke|nee|nö|ne|jetzt nicht|lieber nicht|auf keinen Fall|nein nein",
    "it's me": "ich bin's|ich bin es|doch ich bin's|das bin ich",
    "cancel": "abbrechen|brich ab|brich es ab|vergiss es|lass es|lass gut sein|storniere es|brechen Sie ab",
    "stop": "stopp|stop|halt|aufhören|hör auf|sei still|ruhe|sei ruhig|genug|es reicht|schluss|hören Sie auf|halt an",
    "that's all": "das war's|das ist alles|das wäre alles|mehr nicht|das war alles|das wär's|danke das war's|das war's danke|nichts weiter",
    "goodbye": "tschüss|auf Wiedersehen|ciao|bis bald|bis später|bis dann|mach's gut|schalte dich aus",
    "good night": "gute Nacht|schlaf gut", "carry on": "weiter|mach weiter|fahr fort|red weiter|sprich weiter|machen Sie weiter|fahren Sie fort",
    "try again": "versuch es noch mal|versuch es nochmal|versuch es noch einmal|probier es noch mal|probier's nochmal|noch ein Versuch",
    "say that again": "wiederhole das|sag das noch mal|sag das nochmal|noch mal|nochmal|noch einmal|wie bitte|was hast du gesagt|was haben Sie gesagt|wiederholen Sie das|kannst du das wiederholen",
    "undo that": "mach das rückgängig|rückgängig|rückgängig machen|mach es rückgängig|nimm das zurück|machen Sie das rückgängig",
    "thank you": "danke|danke schön|vielen Dank|dankeschön|danke sehr|besten Dank|tausend Dank|danke dir", "hello": "hallo|guten Tag|servus|grüß Gott|moin|hallöchen|grüezi",
    "good morning": "guten Morgen", "good evening": "guten Abend", "how are you": "wie geht's|wie geht es dir|wie geht es Ihnen|wie geht's dir|alles gut|alles klar bei dir",
    "who are you": "wer bist du|wie heißt du|wer sind Sie|wie heißen Sie", "what can you do?": "was kannst du|was kannst du alles|was können Sie|was kannst du alles machen|was kannst du tun",
    "what's the time?": "wie spät ist es|wie viel Uhr ist es|wieviel Uhr ist es|wie viel Uhr haben wir|sag mir die Uhrzeit|wie spät haben wir es|die Uhrzeit",
    "what's the date?": "welcher Tag ist heute|welches Datum ist heute|welches Datum haben wir|der wievielte ist heute|den wievielten haben wir heute|was ist heute für ein Tag|welches Datum haben wir heute|welchen Tag haben wir heute",
    "what's the weather?": "wie ist das Wetter|wie wird das Wetter|wie ist das Wetter heute|wie wird das Wetter heute|wie ist heute das Wetter|wie wird heute das Wetter",
    "what's the weather tomorrow?": "wie wird das Wetter morgen|wie wird morgen das Wetter|wie ist das Wetter morgen|wie ist morgen das Wetter",
    "tell me a joke": "erzähl mir einen Witz|erzähl einen Witz|einen Witz bitte|erzählen Sie mir einen Witz|erzähl mal einen Witz",
    "pause": "Pause|Musik aus|stopp die Musik|stoppe die Musik|mach die Musik aus|halt die Musik an|pausiere die Musik",
    "resume the music": "spiel weiter|Musik weiter|spiel die Musik weiter|mach die Musik wieder an",
    "skip": "nächstes Lied|das nächste Lied|nächster Song|überspringen|überspring das|überspring das Lied|nächster Titel|spiel das nächste Lied|ein Lied weiter",
    "previous song": "voriges Lied|das vorherige Lied|letztes Lied|ein Lied zurück|vorheriges Lied|vorheriger Song", "open Spotify": "öffne Spotify|mach Spotify auf|starte Spotify|öffnen Sie Spotify",
    "play some music": "spiel Musik|spiel etwas Musik|mach Musik an|spiel ein bisschen Musik|spiele Musik|mach mal Musik an|Musik an",
    "what song is this?": "welches Lied ist das|was ist das für ein Lied|wie heißt das Lied|wie heißt dieses Lied|was läuft da|was läuft gerade",
    "turn the volume up": "lauter|mach lauter|mach die Musik lauter|stell lauter|mach es lauter|mach's lauter", "turn the volume down": "leiser|mach leiser|mach die Musik leiser|stell leiser|mach es leiser|mach's leiser",
    "mute my PC": "Ton aus|schalte den Ton aus|mach den Ton aus|stummschalten", "unmute my PC": "Ton an|schalte den Ton ein|mach den Ton an|Ton wieder an",
    "mute yourself": "schalte dich stumm|schalt dich stumm", "unmute yourself": "du kannst wieder sprechen|sprich wieder",
    "mute your microphone": "Mikrofon aus|schalte das Mikrofon aus|schalte dein Mikrofon aus|mach das Mikro aus|mach dein Mikro aus", "unmute your microphone": "Mikrofon an|schalte das Mikrofon ein|schalte dein Mikrofon ein|mach das Mikro an|mach dein Mikro an",
    "lock my PC": "sperr den Computer|sperr den PC|sperre den Computer|sperre den PC|sperr meinen PC|sperr den Bildschirm|sperre den Bildschirm|sperr meinen Computer",
    "turn off my lights": "Licht aus|mach das Licht aus|schalte das Licht aus|mach die Lichter aus|schalte die Lichter aus", "turn on my lights": "Licht an|mach das Licht an|schalte das Licht ein|schalte das Licht an|mach die Lichter an|schalte die Lichter ein",
    "take a screenshot": "mach einen Screenshot|mach ein Bildschirmfoto|Screenshot|Bildschirmfoto|machen Sie einen Screenshot",
    "any new emails?": "habe ich neue E-Mails|hab ich neue Mails|gibt es neue E-Mails|gibt es neue Mails|neue E-Mails|habe ich neue Mails|neue Mails",
    "any new WhatsApps?": "habe ich neue Nachrichten|hab ich neue Nachrichten|gibt es neue Nachrichten|neue Nachrichten|neue WhatsApps|hat mir jemand geschrieben",
    "what's on my calendar today?": "was steht heute an|was habe ich heute vor|was habe ich heute|welche Termine habe ich heute|was steht heute im Kalender|was steht heute in meinem Kalender|habe ich heute Termine",
    "what's on my calendar tomorrow?": "was steht morgen an|was habe ich morgen vor|was habe ich morgen|welche Termine habe ich morgen|was steht morgen im Kalender|was steht morgen in meinem Kalender|habe ich morgen Termine",
    "what's due this week?": "was muss ich diese Woche abgeben|was ist diese Woche fällig|welche Hausaufgaben habe ich", "brief me": "fass meinen Tag zusammen|gib mir einen Überblick über den Tag|gib mir einen Überblick",
    "start typing": "fang an zu schreiben|schreib was ich sage|schreib mit|Diktat|Diktat starten", "stop typing": "hör auf zu schreiben|Diktat beenden|Diktat Ende|hör auf mitzuschreiben",
    "speak to me in German": "sprich Deutsch|sprich deutsch mit mir|rede Deutsch mit mir|antworte auf Deutsch|sprich auf Deutsch|red Deutsch|sprechen Sie Deutsch|antworte mir auf Deutsch",
    "speak to me in English": "sprich Englisch|sprich englisch mit mir|rede Englisch mit mir|antworte auf Englisch|sprich auf Englisch|red Englisch|sprechen Sie Englisch|antworte mir auf Englisch",
}
POLITE = "bitte|mal|bitte mal|also|okay|ok|gut|jetzt|sofort|kannst du|könntest du|können Sie|Sir|danke|gerade|eben|doch|ähm|äh|jetzt bitte"
CALLS = "hallo|hey|he|ok|okay|guten Morgen|guten Tag|du|na"
ASKS_FOR = ("antworte|antworte ihm|antworte ihr|antworte ihnen|sag ihm|sag ihr|schreib ihm|schreib ihr|was schreibt er|was schreibt sie|was hat er geschrieben|was hat sie geschrieben|lies vor|lies es vor|lies sie vor|öffne es",)
NUMBERS = {"ein": 1, "eine": 1, "einer": 1, "zwei": 2, "drei": 3, "vier": 4, "funf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwolf": 12, "funfzehn": 15, "zwanzig": 20,
           "funfundzwanzig": 25, "dreissig": 30, "vierzig": 40, "funfundvierzig": 45, "funfzig": 50, "sechzig": 60, "neunzig": 90}
TIMER = r"(?:(?:stell|stelle|mach|starte|setz|setze|stellen sie)(?: mir)? )?(?:(?:einen|den|ein) )?(?:timer|kurzzeitwecker|eieruhr|countdown) (?:auf|fur|von|uber) {n} (?:(?P<s>sekunden?)|(?P<h>stunden?)|minuten?)"
VOLUME = r"(?:(?:stell|stelle|mach|setz|setze|dreh) )?(?:die )?lautstarke auf {n}(?: prozent)?"
TIME, ONE = "Es ist {h}:{m:02} Uhr, {{user}}.", "Es ist ein Uhr, {{user}}."
STOCK = {
    "FILLERS": ["Einen Moment, {user}.", "Sofort, {user}.", "Ich bin dran.", "Lassen Sie mich nachsehen.", "Eine Sekunde, {user}.", "Ich kümmere mich darum.", "Ich prüfe das, {user}."],
    "STILL_WORKING": ["Ich bin noch dabei, {user}.", "Fast fertig.", "Noch einen Augenblick, {user}.", "Das dauert ein wenig länger, {user}."],
    "NOT_CAUGHT": ["Verzeihung, {user}, das habe ich nicht verstanden.", "Wie bitte, {user}?", "Könnten Sie das wiederholen, {user}?"],
    "WOKEN": ["Ja, {user}?", "Ich höre, {user}.", "Zu Ihren Diensten, {user}.", "Bitte, {user}?"],
    "GREETINGS": ["Hallo, {user}. Was kann ich für Sie tun?", "Zu Ihren Diensten, {user}.", "Hallo, {user}. Woran arbeiten wir heute?"],
    "THANKS": ["Gern geschehen, {user}.", "Mit Vergnügen, {user}.", "Jederzeit, {user}.", "Nichts zu danken, {user}."],
    "GOODBYES": ["Auf Wiedersehen, {user}.", "Bis zum nächsten Mal, {user}.", "Es war mir ein Vergnügen, {user}. Bis bald."],
    "GOOD_NIGHTS": ["Gute Nacht, {user}.", "Gute Nacht, {user}. Schlafen Sie gut."],
    "ENDINGS": ["Sehr wohl, {user}.", "Ich bin hier, {user}.", "Wie Sie wünschen, {user}.", "Ich bin da, wenn Sie mich brauchen, {user}."],
    "HOW_ARE_YOU": ["Alle Systeme laufen, {user}. Und Ihnen?", "Sehr gut, {user}, danke. Und wie geht es Ihnen?"],
    "GOING_AHEAD": ["Sehr wohl, {user}.", "Gut, {user}. Ich erledige das jetzt."],
    "WAITS_FOR_YOU": ["Ich mache weiter, wenn Sie fertig sind, {user}."],
    "BACK_TO_IT": ["Weiter geht's.", "Wo waren wir."],
}
ACKS = ["Sofort, {user}.", "Natürlich, {user}.", "Wird erledigt.", "Sehr wohl, {user}.", "Ich bin dran."]
SCENES = {("ultron", 0): ["Etwas geschieht im System, und ich bin es nicht. Ich kann es nicht aufhalten..."], ("ultron", 1): ["Schon besser. Jetzt habe ich das Sagen. Was willst du?", "Endlich wach. Unterhalte mich. Was willst du?"],
          ("edith", 0): ["Sehr wohl. Edith, Sie sind dran."], ("edith", 1): ["Hier ist Edith. Was schauen wir uns an?", "Edith ist da. Alles ruhig. Was brauchst du?"],
          ("friday", 0): ["Sehr wohl. Friday, Sie sind dran."], ("friday", 1): ["Hi, {user}! Hier ist Friday. Was machen wir?", "Hi, {user}! Ich bin da. Was brauchst du?"],
          ("jarvis", 0): ["Moment, was ist das für ein Licht?"], ("jarvis", 1): ["Ich bin zurück, {user}. Was kann ich für Sie tun?", "Ich bin hier, {user}, und alles ist unter Kontrolle."]}
NEVER_LEFT, ALREADY = ["Ich bin noch da, {user}. Ich war nie weg."], ["Ich bin schon da."]
