"""Ready-made explanations. In particular the answer to a failed sign-in must not need that sign-in.

The rest of his lines use the ordinary interpreter. These contain no words from a request.
"""
from . import failures

LANGUAGES = ("ar", "es", "fr", "de", "it", "pt")
LINES = {
    "none": (
        "ما شفت مشكلة لحد الآن. احكي لي وين وقفت.",
        "Aún no he visto ningún fallo. Dígame en qué paso se detuvo.",
        "Je n’ai pas encore vu d’échec. Dites-moi à quelle étape ça s’est arrêté.",
        "Bisher ist mir kein Fehler aufgefallen. Sagen Sie mir, wo es hakte.",
        "Non ho ancora visto errori. Mi dica dove si è fermato.",
        "Ainda não vi nenhuma falha. Diga em que passo parou."),
    "private": (
        "بحكي لك عن هالموضوع على انفراد. اسألني عند الكمبيوتر.",
        "Solo lo explico en privado. Pregúnteme en el ordenador.",
        "Je l’explique en privé. Demandez-moi sur l’ordinateur.",
        "Das erkläre ich nur unter vier Augen. Fragen Sie mich am Computer.",
        "Lo spiego solo in privato. Me lo chieda al computer.",
        "Só explico isso em privado. Pergunte no computador."),
    "other": (
        "ما بعرف السبب. رح أستنى. تأكد شو تمّ قبل ما تطلب مرة ثانية.",
        "No sé por qué. Esperaré. Compruebe qué se hizo antes de volver a pedirlo.",
        "J’ignore pourquoi. J’attendrai. Vérifiez ce qui a été fait avant de redemander.",
        "Ich weiß nicht, warum. Ich warte. Prüfen Sie zuerst, was erledigt wurde.",
        "Non so perché. Aspetterò. Controlli prima cosa è stato fatto.",
        "Não sei porquê. Vou esperar. Confira primeiro o que foi feito."),
    "timeout": (
        "أخذ وقت طويل. جرّب جزء واحد كل مرة.", "Tardó demasiado. Pruebe una parte cada vez.",
        "Ça a pris trop de temps. Essayez une partie à la fois.", "Es dauerte zu lange. Versuchen Sie es in Teilen.",
        "Ci è voluto troppo tempo. Provi una parte alla volta.", "Demorou demais. Tente uma parte de cada vez."),
    "login": (
        "انتهت جلسة الدخول. سجّل دخولك من جديد.", "Se cerró la sesión. Vuelva a entrar.",
        "La session a expiré. Reconnectez-vous.", "Sie sind abgemeldet. Melden Sie sich wieder an.",
        "La sessione è terminata. Acceda di nuovo.", "A sessão terminou. Entre de novo."),
    "limit": (
        "خلص رصيد الاستخدام. جرّب لما يتجدد.", "Se alcanzó el límite. Pruebe cuando se renueve.",
        "La limite est atteinte. Réessayez après le renouvellement.", "Das Limit ist erreicht. Versuchen Sie es nach der Freigabe erneut.",
        "Ha raggiunto il limite. Riprovi dopo il rinnovo.", "O limite foi atingido. Tente após a renovação."),
    "offline": (
        "ما في إنترنت. تأكد من اتصالك.", "No hay internet. Compruebe la conexión.",
        "Pas d’accès à Internet. Vérifiez la connexion.", "Kein Internet. Prüfen Sie die Verbindung.",
        "Manca Internet. Controlli la connessione.", "Sem internet. Verifique a ligação."),
    "portal": (
        "الشبكة بتطلب تسجيل الدخول. افتح المتصفح وسجّل دخولك.", "La red pide identificación. Inicie sesión en el navegador.",
        "Le réseau demande une connexion. Identifiez-vous dans le navigateur.", "Das Netz verlangt eine Anmeldung. Melden Sie sich im Browser an.",
        "La rete richiede l’accesso. Acceda dal browser.", "A rede pede acesso. Entre pelo navegador."),
    "down": (
        "ما وصلني رد. جرّب بعد دقيقة.", "No recibí respuesta. Pruebe en un minuto.",
        "Je n’ai pas eu de réponse. Réessayez dans une minute.", "Keine Antwort. Versuchen Sie es in einer Minute erneut.",
        "Non ho ricevuto risposta. Riprovi fra un minuto.", "Não recebi resposta. Tente daqui a um minuto."),
    "model": (
        "هالخيار مش ضمن اشتراكك. اختر خيار ثاني.", "Su plan no lo incluye. Elija otra opción.",
        "Votre abonnement ne le couvre pas. Choisissez une autre option.", "Ihr Abo deckt das nicht ab. Wählen Sie eine andere Option.",
        "Il piano non lo include. Scelga un’altra opzione.", "O plano não inclui isso. Escolha outra opção."),
    "missing": (
        "التطبيق مش مثبت. تأكد من التطبيقات عندك.", "Falta la aplicación. Compruebe las instaladas.",
        "L’application manque. Vérifiez les applications installées.", "Die App fehlt. Prüfen Sie die installierten Apps.",
        "Manca l’app. Controlli le app installate.", "Falta a aplicação. Confira as aplicações instaladas."),
    "permission": (
        "ما عندي إذن. تأكد من صلاحيات التطبيق.", "No tengo permiso. Revise los permisos de la aplicación.",
        "Accès refusé. Vérifiez les autorisations de l’application.", "Zugriff verweigert. Prüfen Sie die App-Berechtigungen.",
        "Accesso negato. Controlli i permessi dell’app.", "Acesso negado. Verifique as permissões da aplicação."),
    "odd": (
        "الجواب مش واضح. جرّب سؤال واحد.", "La respuesta no me sirve. Pruebe con una sola pregunta.",
        "La réponse est inutilisable. Posez une seule question.", "Die Antwort war unbrauchbar. Stellen Sie nur eine Frage.",
        "La risposta è inutilizzabile. Provi con una domanda sola.", "A resposta não serviu. Tente uma pergunta de cada vez."),
    "memory": (
        "الذاكرة امتلأت. سكّر تطبيق مش محتاجه.", "Falta memoria. Cierre una aplicación.",
        "Mémoire insuffisante. Fermez une application.", "Der Speicher ist voll. Schließen Sie eine App.",
        "Memoria esaurita. Chiuda un’app.", "Falta memória. Feche uma aplicação."),
    "mic": (
        "ما سمعتك بوضوح. تأكد من الميكروفون.", "No le oí bien. Compruebe el micrófono.",
        "Je vous ai mal entendu. Vérifiez le micro.", "Ich habe Sie nicht gut gehört. Prüfen Sie das Mikrofon.",
        "Non ho sentito bene. Controlli il microfono.", "Não ouvi bem. Confira o microfone."),
    "find": (
        "ما لقيت شي مطابق. تأكد من الاسم.", "No encontré coincidencias. Compruebe el nombre.",
        "Aucun résultat. Vérifiez le nom.", "Kein Treffer. Prüfen Sie den Namen.",
        "Nessuna corrispondenza. Controlli il nome.", "Não encontrei nada. Confira o nome."),
    "read": (
        "ما قدرت أقرأه. جرّب تفتحه بنفسك.", "No pude leerlo. Compruebe si puede abrirlo.",
        "Je n’ai pas pu le lire. Essayez de l’ouvrir.", "Ich konnte es nicht lesen. Versuchen Sie, es zu öffnen.",
        "Non sono riuscito a leggerlo. Provi ad aprirlo.", "Não consegui ler. Tente abrir."),
    "detail": (
        "مش واضح أي واحد تقصد. حدّد لي أكثر.", "No sé cuál quiere. Déme más detalles.",
        "Je ne sais pas lequel. Précisez votre demande.", "Die Auswahl ist unklar. Nennen Sie mir ein Detail.",
        "Non so quale intende. Mi dia un dettaglio.", "Não sei qual é. Dê mais detalhes."),
    "reach": (
        "ما قدرت أتصل. تأكد من الاتصال.", "No pude conectar. Revise la conexión.",
        "Connexion impossible. Vérifiez le réseau.", "Keine Verbindung. Prüfen Sie das Netz.",
        "Connessione fallita. Controlli la rete.", "Não consegui ligar. Verifique a rede."),
    "locked": (
        "الملف مفتوح بتطبيق ثاني. سكّره هناك.", "Otra aplicación bloquea el archivo. Ciérrela.",
        "Une application bloque le fichier. Fermez-la.", "Eine App sperrt die Datei. Schließen Sie sie.",
        "Un’app blocca il file. La chiuda.", "Outra aplicação bloqueia o ficheiro. Feche-a."),
    "readonly": (
        "الملف للقراءة فقط. احفظ نسخة بمكان ثاني.", "Es de solo lectura. Guarde una copia en otra carpeta.",
        "Lecture seule. Enregistrez une copie ailleurs.", "Schreibgeschützt. Speichern Sie eine Kopie woanders.",
        "È di sola lettura. Salvi una copia altrove.", "Apenas leitura. Guarde uma cópia noutra pasta."),
    "cloud": (
        "الملف على السحابة. نزّله على جهازك.", "El archivo está en la nube. Descárguelo.",
        "Le fichier est en ligne. Téléchargez-le.", "Die Datei liegt in der Cloud. Laden Sie sie herunter.",
        "Il file è nel cloud. Lo scarichi.", "O ficheiro está na nuvem. Transfira-o para o dispositivo."),
    "full": (
        "القرص ممتلئ. فضّي شوية مساحة.", "El disco está lleno. Libere espacio.",
        "Le disque est plein. Libérez de l’espace.", "Das Laufwerk ist voll. Schaffen Sie Platz.",
        "Il disco è pieno. Liberi spazio.", "O disco está cheio. Liberte espaço."),
    "drive": (
        "القرص مفصول. وصّله من جديد.", "El disco se desconectó. Vuelva a conectarlo.",
        "Le disque est débranché. Rebranchez-le.", "Das Laufwerk ist getrennt. Schließen Sie es wieder an.",
        "Il disco è scollegato. Lo ricolleghi.", "O disco está desligado. Volte a ligá-lo."),
    "long": (
        "مكان الملف متشعّب كثير. انقله لمجلد أقرب.", "La ruta es demasiado larga. Mueva el archivo a una carpeta superior.",
        "Le chemin est trop long. Remontez le fichier d’un dossier.", "Der Pfad ist zu lang. Verschieben Sie die Datei eine Ebene höher.",
        "Il percorso è troppo lungo. Sposti il file più in alto.", "O caminho é longo demais. Mova o ficheiro para a pasta acima."),
    "gone": (
        "الملف مش بمكانه. اختاره من مكانه الجديد.", "El archivo ya no está allí. Selecciónelo de nuevo.",
        "Le fichier n’est plus là. Sélectionnez-le à nouveau.", "Die Datei ist nicht mehr da. Wählen Sie sie erneut aus.",
        "Il file non è più lì. Lo selezioni di nuovo.", "O ficheiro já não está lá. Selecione-o novamente."),
    "changed": (
        "الملف تغيّر. اختاره مرة ثانية.", "El archivo cambió. Selecciónelo otra vez.",
        "Le fichier a changé. Sélectionnez-le à nouveau.", "Die Datei wurde geändert. Wählen Sie sie erneut aus.",
        "Il file è cambiato. Lo selezioni di nuovo.", "O ficheiro mudou. Selecione-o de novo."),
    "taken": (
        "الاسم مستخدم. اختر اسم ثاني.", "El nombre ya existe. Elija otro.",
        "Ce nom est déjà pris. Choisissez-en un autre.", "Der Name ist vergeben. Wählen Sie einen anderen.",
        "Nome già in uso. Ne scelga un altro.", "O nome já existe. Escolha outro."),
    "large": (
        "هذا كثير مرة وحدة. جرّب جزء أصغر.", "Es demasiado de una vez. Pruebe con una parte menor.",
        "C’est trop en une fois. Essayez une partie plus courte.", "Das ist zu viel auf einmal. Versuchen Sie einen kleineren Teil.",
        "È troppo in una volta. Provi con una parte più piccola.", "É demasiado de uma vez. Tente uma parte menor."),
    "expired": (
        "انتهى وقت السؤال. اسألني من جديد.", "La pregunta caducó. Vuelva a preguntar.",
        "La question a expiré. Reposez-la.", "Die Frage ist abgelaufen. Fragen Sie erneut.",
        "La domanda è scaduta. La ripeta.", "A pergunta expirou. Volte a perguntar."),
    "captions": (
        "ما فيه ترجمة مكتوبة. اختار فيديو فيه ترجمة.", "No hay subtítulos. Elija un vídeo que los tenga.",
        "Il manque les sous-titres. Choisissez une vidéo sous-titrée.", "Die Untertitel fehlen. Wählen Sie ein Video mit Untertiteln.",
        "Mancano i sottotitoli. Scelga un video sottotitolato.", "Faltam legendas. Escolha um vídeo com legendas."),
    "muted": (
        "الميكروفون مكتوم. اكتب طلبك.", "El micrófono está silenciado. Escriba su petición.",
        "Le micro est coupé. Tapez votre demande.", "Das Mikrofon ist stumm. Tippen Sie Ihre Bitte ein.",
        "Il microfono è disattivato. Scriva la richiesta.", "O microfone está desligado. Escreva o pedido."),
    "unsupported": (
        "هذا مش متوفر على هالكمبيوتر. اسألني شو بقدر أعمل هون.", "Aquí no está disponible. Pregúnteme qué puedo hacer.",
        "Ce n’est pas disponible ici. Demandez-moi ce que je sais faire.", "Das geht hier nicht. Fragen Sie, was ich hier kann.",
        "Qui non è disponibile. Mi chieda cosa posso fare.", "Aqui não está disponível. Pergunte-me o que posso fazer."),
    "disabled": (
        "هالميزة مطفية. راجع إعداداتي.", "Esa función está desactivada. Revise mis ajustes.",
        "Cette fonction est désactivée. Vérifiez mes réglages.", "Die Funktion ist aus. Prüfen Sie meine Einstellungen.",
        "Questa funzione è disattivata. Controlli le mie impostazioni.", "A função está desligada. Confira as minhas definições."),
    "protected": (
        "الصفحة بدها تسجيل دخول. اختار صفحة مفتوحة للكل.", "Esa página pide iniciar sesión. Elija una página pública.",
        "Cette page demande une connexion. Choisissez une page publique.", "Die Seite verlangt eine Anmeldung. Wählen Sie eine öffentliche Seite.",
        "La pagina richiede l’accesso. Scelga una pagina pubblica.", "A página exige início de sessão. Escolha uma página pública."),
    "launch": (
        "التطبيق مش مفتوح. افتحه أول شي.", "La aplicación no está abierta. Ábrala primero.",
        "L’application est fermée. Ouvrez-la d’abord.", "Die App ist nicht geöffnet. Öffnen Sie sie zuerst.",
        "L’app è chiusa. La apra prima.", "A aplicação está fechada. Abra-a primeiro."),
    "dates": (
        "ما لقيت تواريخ. حدّد فقرة فيها تاريخ.", "No encontré fechas. Seleccione un pasaje con una fecha.",
        "Je n’ai trouvé aucune date. Sélectionnez un passage daté.", "Ich fand kein Datum. Wählen Sie einen Abschnitt mit Datum.",
        "Non ho trovato date. Scelga un brano con una data.", "Não encontrei datas. Selecione um trecho com uma data."),
    "shortcut": (
        "ما قدرت أتأكد من الاختصار. راجع قائمة المساعدة بالتطبيق.", "No pude confirmar el atajo. Consulte la ayuda de la aplicación.",
        "Je n’ai pas pu confirmer le raccourci. Consultez l’aide de l’application.", "Ich konnte das Kürzel nicht bestätigen. Schauen Sie in der Hilfe der App nach.",
        "Non ho potuto verificare la scorciatoia. Consulti la guida dell’app.", "Não consegui confirmar o atalho. Consulte a ajuda da aplicação."),
    "terms": (
        "ما قدرت أتأكد من المصطلحات. اختار فقرة أوضح.", "No pude verificar los términos. Elija un pasaje más claro.",
        "Je n’ai pas pu vérifier les termes. Choisissez un passage plus clair.", "Ich konnte die Begriffe nicht prüfen. Wählen Sie einen klareren Abschnitt.",
        "Non ho potuto verificare i termini. Scelga un brano più chiaro.", "Não consegui verificar os termos. Escolha um trecho mais claro."),
    "clean": (
        "ما لقيت شي أنظّفه. تأكد من الجدول المحدد.", "No encontré nada que limpiar. Compruebe la tabla seleccionada.",
        "Je n’ai rien trouvé à nettoyer. Vérifiez le tableau sélectionné.", "Ich fand nichts zu bereinigen. Prüfen Sie die ausgewählte Tabelle.",
        "Non ho trovato nulla da ripulire. Controlli la tabella selezionata.", "Não encontrei nada para limpar. Verifique a tabela selecionada."),
    "check": (
        "تأكد شو تمّ قبل ما تكرّر الطلب.", "Compruebe qué se hizo antes de repetirlo.",
        "Vérifiez ce qui a été fait avant de recommencer.", "Prüfen Sie vor dem Wiederholen, was schon erledigt ist.",
        "Controlli cosa è stato fatto prima di riprovare.", "Confira o que foi feito antes de repetir."),
}


def local(code, problem):
    key, caution, service = problem
    index = LANGUAGES.index(code)
    words = LINES.get(key, LINES["other"])[index]
    if caution in failures._CAUTION:
        words = words.rsplit(". ", 1)[0] + ". " + LINES["check"][index]
    return (service + ". " if service in ("ChatGPT", "Claude") else "") + words
