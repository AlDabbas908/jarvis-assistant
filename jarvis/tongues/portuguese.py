"""Portuguese. What each name here is for is in tongues/__init__.py. The voice there is speaks it as in Brazil."""
CODE, LANGUAGE = "pt", "Portuguese"
VOICES = {"kokoro": ("pm_alex", "pf_dora"), "reads": "pt-br", "piper": ("pt/pt_BR/faber/medium/pt_BR-faber-medium", "")}
KINDS = {"351": "Portuguese as it is spoken in Portugal", "55": "Portuguese as it is spoken in Brazil"}
ANYWHERE = "natural everyday Portuguese, as it is spoken in Brazil"
USERS = {"sir": "senhor", "ma'am": "senhora", "madam": "senhora", "boss": "chefe"}
FORMAL, CLOSE = "o senhor or a senhora", "você (tu in Portugal)"
EXAMPLE = "\"diz ao Omar que estou atrasado\" is \"Message Omar: estou atrasado\""
WORDS = """
conta cartao dinheiro pagar pagamento como gostaria faco funciona problema aplicativo preciso conjunta
o a os as um uma uns umas de do da dos das em no na nos nas num numa ao aos com por pelo pela para pra pro sem sobre entre ate desde e ou mas porque pois que se como quando onde qual quais quem quanto quanta quantos quantas nao mais nunca
eu tu voce voces ele ela eles elas nos me te lhe se mim meu minha meus minhas teu tua seu sua seus suas nosso nossa este esta esse essa isso isto aquele aquela aquilo
sou es somos sao era foi ser estou esta estas estamos estao estava estar tenho tens tem temos tinha ter ha faco fazes faz fazemos fazer feito vou vais vai vamos vao ir posso podes pode podemos podem poder poderia quero queres quer queremos querer queria gostaria preciso precisas precisa devo deve sei sabes sabe saber
diga diz dizer dizes conta conte contar fala fale falar abre abra abrir fecha feche fechar poe ponha coloca coloque colocar bota toca toque tocar liga ligue ligar desliga desligue desligar aumenta aumente aumentar diminui abaixa baixa baixar procura procure procurar busca pesquisa pesquise manda mande mandar envia envie enviar escreve escreva escrever
chama le leia ler mostra mostre mostrar lembra lembre lembrar cria crie criar adiciona adicione apaga apague apagar guarda salva para pare parar continua continue repete repita espera espere ajuda ajude acende acenda acorda
hoje amanha ontem agora depois antes sempre tarde cedo manha noite dia dias semana mes ano hora horas minuto minutos segundos segunda terca quarta quinta sexta sabado domingo feira
dois duas tres quatro cinco seis sete oito nove dez onze doze quinze vinte trinta meia
ola oi tchau obrigado obrigada favor bom boa bem mal muito muita muitos pouco nada algo tudo todo toda todos todas outro outra novo nova novos novas tambem ainda ja aqui ali la so sim
tempo clima chuva chove chover chovendo frio calor musica musicas cancao tela ecra mensagem mensagens reuniao compromisso compromissos alarme temporizador lembrete calendario agenda nota arquivo arquivos ficheiro pasta computador telefone celular luz luzes
casa trabalho escola aula tarefa licao prova exame amigo amiga pai mae irmao irma noticias janela foto palavra pergunta nome problema significa portugues ingles
"""
PHRASES = {
    "what went wrong": "Por que não funcionou?|Porque é que não funcionou?|O que deu errado?|O que correu mal?",
    "yes": "sim|claro|claro que sim|com certeza|isso|isso mesmo|pode ser|tá bom|está bem|está bom|certo|ok|exato|sim por favor|sim claro|pode|perfeito|confirmo|beleza",
    "yes, send it": "envia|envie|pode enviar|manda|mande|pode mandar|sim envia|sim envie|sim pode enviar|sim manda|sim mande|sim pode mandar|envia isso|sim envia isso",
    "no, don't send it": "não envie|não envia|não mande|não manda|não não envie|não não mande|não envies|não mandes|não não envies|não não mandes",
    "yes, do it": "faz isso|faça isso|sim faz isso|sim faça isso|pode fazer|sim pode fazer", "no": "não|não obrigado|não obrigada|não não|agora não|melhor não|de jeito nenhum", "it's me": "sou eu|sim sou eu|mas sou eu",
    "cancel": "cancela|cancele|cancelar|deixa pra lá|deixa para lá|esquece|esqueça", "stop": "para|pare|chega|silêncio|cala a boca|já chega|stop|cale-se|quieto|pare com isso",
    "that's all": "é só isso|só isso|é tudo|isso é tudo|mais nada|é só isso obrigado|é tudo obrigado|só isso obrigado", "goodbye": "tchau|adeus|até logo|até mais|até breve|até já|falou|desligue-se",
    "good night": "boa noite", "carry on": "continua|continue|prossiga|segue|pode continuar", "try again": "tenta de novo|tente de novo|tenta outra vez|tente outra vez|tente novamente|tenta novamente",
    "say that again": "repete|repita|pode repetir|o que você disse|o que disseste|o que foi que você disse|fala de novo|diz outra vez|de novo", "undo that": "desfaz isso|desfaça isso|desfazer|desfaz|desfaça",
    "thank you": "obrigado|obrigada|muito obrigado|muito obrigada|valeu|brigado", "hello": "olá|oi|e aí|oi tudo bem", "good morning": "bom dia", "good evening": "boa tarde",
    "how are you": "como você está|tudo bem|como vai|como vai você|como estás|tudo bom|como está|como o senhor está", "who are you": "quem é você|quem és tu|qual é o seu nome|como você se chama|como te chamas",
    "what can you do?": "o que você sabe fazer|o que você pode fazer|o que sabes fazer|o que podes fazer|o que você faz", "what's the time?": "que horas são|que hora é|me diz as horas|diga as horas|que horas são agora|diz-me as horas|as horas",
    "what's the date?": "que dia é hoje|qual é a data de hoje|que data é hoje|que dia é", "what's the weather?": "como está o tempo|como está o tempo hoje|como está o clima|como está o clima hoje|qual é a previsão do tempo|como é que está o tempo",
    "what's the weather tomorrow?": "como vai estar o tempo amanhã|como vai estar o clima amanhã|como estará o tempo amanhã|qual é a previsão para amanhã|qual é a previsão do tempo para amanhã",
    "tell me a joke": "conta uma piada|me conta uma piada|conte uma piada|conta-me uma piada|me conte uma piada|uma piada|conta-me uma anedota",
    "pause": "pausa|pausa a música|para a música|pare a música|pausar", "resume the music": "continua a música|continue a música|volta a música|retoma a música",
    "skip": "próxima|próxima música|a próxima|pula essa música|pula|passa a música|passa essa música|muda a música|a próxima música", "previous song": "música anterior|a anterior|volta uma música|a música anterior",
    "open Spotify": "abre o spotify|abra o spotify|abrir spotify|abre spotify|abra spotify", "play some music": "toca música|coloca uma música|põe música|toque música|bota uma música|coloca música|toca uma música|põe uma música|toca alguma música",
    "what song is this?": "que música é essa|que música é esta|qual é o nome dessa música|qual é essa música|como se chama essa música", "turn the volume up": "aumenta o volume|aumente o volume|aumenta o som|mais alto|aumenta",
    "turn the volume down": "abaixa o volume|abaixe o volume|diminui o volume|baixa o volume|abaixa o som|mais baixo|baixa o som|diminua o volume", "mute my PC": "tira o som|corta o som|silencia o computador|tira o som do computador",
    "unmute my PC": "volta o som|ativa o som|liga o som", "mute yourself": "fica mudo|silencia a tua voz|silencia a sua voz", "unmute yourself": "pode falar|volta a falar",
    "mute your microphone": "desliga o microfone|desligue o microfone|desliga o seu microfone", "unmute your microphone": "liga o microfone|ligue o microfone|ativa o microfone",
    "lock my PC": "bloqueia o computador|bloqueie o computador|bloqueia a tela|bloqueia o pc|bloqueia o meu computador|bloqueia o ecrã", "turn off my lights": "apaga as luzes|apaga a luz|apague as luzes|apague a luz|desliga as luzes",
    "turn on my lights": "acende as luzes|acende a luz|acenda as luzes|acenda a luz|liga as luzes", "take a screenshot": "tira um print|captura de tela|tira uma captura de tela|faz uma captura de tela|tire um print|captura de ecrã",
    "any new emails?": "tenho emails novos|tem email novo|chegou algum email|tenho novos emails|tenho e-mails novos|chegou algum e-mail", "any new WhatsApps?": "tenho mensagens novas|tem mensagem nova|chegou alguma mensagem|tenho novas mensagens|alguém me mandou mensagem",
    "what's on my calendar today?": "o que eu tenho hoje|o que tenho hoje|o que tenho na agenda hoje|o que eu tenho na agenda hoje|quais são os meus compromissos de hoje|o que tem na minha agenda hoje",
    "what's on my calendar tomorrow?": "o que eu tenho amanhã|o que tenho amanhã|o que tenho na agenda amanhã|o que eu tenho na agenda amanhã|quais são os meus compromissos de amanhã|o que tem na minha agenda amanhã",
    "what's due this week?": "o que eu tenho que entregar esta semana|o que tenho de entregar esta semana|que tarefas eu tenho|o que eu tenho para entregar essa semana", "brief me": "resume o meu dia|me dá um resumo do dia|faz um resumo do meu dia",
    "start typing": "começa a escrever|escreve o que eu digo|escreva o que eu digo|ditado|começa a digitar", "stop typing": "para de escrever|pare de escrever|fim do ditado|para de digitar",
    "speak to me in Portuguese": "fala comigo em português|fala em português|fala português|responde em português|fale português|fale em português|fale comigo em português|responda em português",
    "speak to me in English": "fala comigo em inglês|fala em inglês|fala inglês|responde em inglês|fale inglês|fale em inglês|fale comigo em inglês|responda em inglês",
}
POLITE = "por favor|faz favor|se faz favor|então|olha|agora|já|agora mesmo|você pode|pode|podes|me|senhor|obrigado|obrigada|ei|bom"
CALLS = "oi|olá|ei|ó|ok|hey|bom dia|boa tarde|boa noite"
ASKS_FOR = ("responde|responda|diz a ele|diz a ela|diga a ele|diga a ela|fala pra ele|fala pra ela|o que ele disse|o que ela disse|lê|leia|lê pra mim|leia pra mim|abre a mensagem",)
NUMBERS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "quinze": 15, "vinte": 20,
           "vinte e cinco": 25, "trinta": 30, "quarenta": 40, "quarenta e cinco": 45, "cinquenta": 50, "sessenta": 60, "noventa": 90}
TIMER = r"(?:(?:poe|coloca|coloque|cria|crie|inicia|inicie|bota|marca|programa|ativa|define|faz) )?(?:um |o )?(?:temporizador|timer|cronometro) (?:de|para|pra|por) {n} (?:(?P<s>segundos?)|(?P<h>horas?)|minutos?)"
VOLUME = r"(?:poe|coloca|coloque|aumenta|abaixa|baixa|bota|deixa|muda) o volume (?:em|para|a|no|pra) {n}(?: por cento)?"
TIME, ONE = "São {h}:{m:02}, {{user}}.", "É uma hora, {{user}}."
STOCK = {
    "FILLERS": ["Um momento, {user}.", "É para já, {user}.", "Já estou nisso.", "Deixe-me ver.", "Um segundo, {user}.", "Vou verificar, {user}."],
    "STILL_WORKING": ["Ainda estou nisso, {user}.", "Quase pronto.", "Só mais um pouco, {user}.", "Isto leva um pouco mais de tempo, {user}."],
    "NOT_CAUGHT": ["Desculpe, {user}, não ouvi bem.", "Como disse, {user}?", "Pode repetir, {user}?"],
    "WOKEN": ["Sim, {user}?", "Diga, {user}.", "Às suas ordens, {user}.", "Pois não, {user}?"],
    "GREETINGS": ["Olá, {user}. Em que posso ajudar?", "Às suas ordens, {user}.", "Olá, {user}. O que vamos fazer hoje?"],
    "THANKS": ["De nada, {user}.", "É um prazer, {user}.", "Sempre às ordens, {user}.", "Não há de quê, {user}."],
    "GOODBYES": ["Adeus, {user}.", "Até a próxima, {user}.", "Foi um prazer, {user}. Até breve."],
    "GOOD_NIGHTS": ["Boa noite, {user}.", "Boa noite, {user}. Descanse bem."],
    "ENDINGS": ["Muito bem, {user}.", "Estarei aqui, {user}.", "Como quiser, {user}.", "Estou aqui se precisar de mim, {user}."],
    "HOW_ARE_YOU": ["Todos os sistemas em ordem, {user}. E com você, tudo bem?", "Muito bem, {user}, obrigado. E como vai?"],
    "GOING_AHEAD": ["Muito bem, {user}.", "Certo, {user}. Vou fazer agora."],
    "WAITS_FOR_YOU": ["Continuo quando terminar, {user}."],
    "BACK_TO_IT": ["Vamos continuar.", "Onde estávamos."],
}
ACKS = ["É para já, {user}.", "Claro, {user}.", "Agora mesmo.", "Com certeza, {user}.", "Deixe comigo."]
SCENES = {("ultron", 0): ["Há algo acontecendo no sistema, e não sou eu. Não consigo parar isto..."], ("ultron", 1): ["Bem melhor. Agora mando eu. O que você quer?", "Finalmente acordado. Me divirta. O que você quer?"],
          ("edith", 0): ["Muito bem. Edith, é a sua vez."], ("edith", 1): ["Aqui é a Edith. O que vamos ver?", "Edith aqui. Tudo calmo. Do que você precisa?"],
          ("friday", 0): ["Muito bem. Friday, é a sua vez."], ("friday", 1): ["Oi, {user}! Aqui é a Friday. O que vamos fazer?", "Oi, {user}! Estou aqui. Do que você precisa?"],
          ("jarvis", 0): ["Um momento, que luz é essa?"], ("jarvis", 1): ["Estou de volta, {user}. Em que posso ajudar?", "Estou aqui, {user}, e está tudo sob controle."]}
NEVER_LEFT, ALREADY = ["Continuo aqui, {user}. Nunca saí."], ["Já estou aqui."]
