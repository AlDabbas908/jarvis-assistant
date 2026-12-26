"""All the ways to ask for Jarvis, Friday or Ultron, and all that sounds like it and isn't."""
import pytest
from test_guide import everything  # noqa: F401  (a fixture)
from test_ultron import brain

from jarvis import personality, switching
from jarvis.arabic import quick
from jarvis.cast import NEVER_LEFT, WHO_ELSE, Cast
from jarvis.router import Decision


@pytest.fixture(autouse=True)
def jarvis_again():
    yield
    personality.speak_as(None)


def make(who="jarvis", said="", awaited=False):
    c = Cast()
    c.become(who)
    c.lately, c.spoke_at = lambda: (said, awaited), c.now()
    return c


ULTRON = (
    "Yeah, alright, go ultron mode|Hah, Ultron, wake up|go ultron|Go Altran mode!|Go outrun mood|Voltron mode|switch to ultra on|Bring ultram back|Bring the electron back|"
    "You Ultron come out|yo ultron come out|I want Ultron|can I get Ultron back|gimme ultron|let's go Ultron|activate Ultron|activate Ultron mode|initiate ultron protocol|"
    "turn on Ultron mode|put Ultron on|put Ultron in charge|let Ultron cook|Ultron, take the wheel|swap to Ultron|swap out for Ultron|swap Jarvis for Ultron|"
    "replace yourself with Ultron|switch over to ultron please|switch your voice to Ultron|use Ultron's voice|talk like Ultron|be Ultron|become ultron for a bit|"
    "pretend to be Ultron|I wanna talk to Ultron|let me speak with Ultron|get Ultron in here|tag Ultron in|Ultron's turn|it's Ultron time|time for Ultron|Ultron instead|"
    "Jarvis, get Ultron|bro just give me Ultron|okay now bring back Ultron|send in Ultron|unleash Ultron|release ultron|summon ultron|I summon Ultron|I choose you Ultron|"
    "call Ultron back|where's Ultron|Ultron are you there|Ultron I need you|turn yourself into Ultron|make yourself Ultron|hand it over to Ultron|"
    "hand the PC over to Ultron|back to Ultron|go back to Ultron|return to Ultron|switch me to Ultron mode|change to the Ultron voice|evil mode|switch to the evil one|"
    "I'd rather talk to Ultron|not you, Ultron|can Ultron take over|Why don't you let Ultron take over|Yeah go on then wake up Ultron|Shut up Jarvis, get me Ultron|"
    "enough Jarvis, bring Ultron back|Can we get Ultron up in here|start Ultron|launch Ultron|go into Ultron mode|enter Ultron mode|say hi to Ultron|connect me to Ultron|"
    "let me hear Ultron").split("|")
FRIDAY = (
    "get Friday in here|tag Friday in|put Friday on|put Friday on the line|bring Friday back|let Friday take the wheel|let Friday handle this|hand it over to Friday mode|"
    "switch your voice to Friday|use Friday's voice|I want Friday's voice|I wanna talk to Friday|let me talk to Friday|connect me to Friday's voice|"
    "I'd rather speak to Friday|talk like Friday|Friday's turn|Friday, take over|Friday come out|Friday, come in|Friday, your turn|Friday get in here|Friday, jump in|"
    "wake Friday up|summon Friday|I summon Friday|activate Friday|swap Jarvis for Friday|replace yourself with Friday|turn yourself into Friday|make yourself Friday|"
    "switch from Jarvis to Friday|Ultron, let Friday talk|bro switch over to the Friday voice|change your voice to Friday|can Friday take over|ok alright bring in Friday|"
    "send in Friday|call in Friday|Hand over the mic to Friday|Friday I need you|patch me through to Friday").split("|")
FRIDAY_OR_THE_DAY = (
    "yo switch to Friday|let's swap to Friday|switch to friday|I want Friday|get me Friday|give me Friday|swap to Friday|back to Friday|go back to Friday|where's Friday").split("|")
THE_DAY = (
    "move it to Friday|change it to Friday|change to Friday|go to Friday|make it Friday|put it on Friday|play Friday|is it Friday|it's Friday|on Friday|Friday works|"
    "time for Friday prayers|it's Friday time|give it to Friday|leave it to Friday|push it to Friday|Friday instead|open Friday|start Friday|start on Friday|cancel Friday|"
    "let's do Friday|do Friday|run Friday|wake me up Friday|wake me Friday|call me Friday|call Omar Friday|bring it Friday|what happened to Friday|what happened Friday|"
    "free Friday|Friday night|hand it in Friday|turn it in Friday|switch it to Friday|return it Friday|get it Friday|put padel on Friday|not Thursday, Friday|"
    "Friday, please|can we go Friday|show me Friday|show me Friday's calendar|How about Friday|what about Friday|I'm off Friday|see you Friday|Friday's schedule|"
    "move over to Friday|change the meeting to Friday|I need it Friday|Friday in").split("|")
JARVIS = (
    "switch back|swap back|change back please|switch back to normal|go back to normal|give me Jarvis back|I want the butler back|bring back the butler|"
    "switch back to Travis|back to Jarvis|okay enough, bring Jarvis back|get Jarvis in here|tag Jarvis in|Jarvis take over|Jarvis's turn|use your normal voice|"
    "go back to your old voice|the normal voice please|be yourself|switch over to Jarvis|let me talk to Jarvis|I miss Jarvis|Jarvis mode|undo the switch|"
    "I want the real you back|swap for Jarvis|let Jarvis talk|call Jarvis back|Jarvis, come out|put Jarvis back on|let's go back to Jarvis|can I have Jarvis back please|"
    "return to Jarvis|restore Jarvis").split("|")
ULTRON_GOES = (
    "I'm done with Ultron|enough Ultron|that's enough of Ultron|I'm bored of Ultron|no more Ultron|get rid of Ultron|kick Ultron out|send Ultron away|Ultron go to sleep|"
    "Ultron, get out of my PC|turn off Ultron mode|Ultron you're fired|Ultron, step aside|Ultron leave me alone|stop being Ultron|I don't want Ultron anymore|"
    "exit Ultron mode|Ultron, go back to your cage|put Ultron back in his box|shut Ultron down").split("|")
FRIDAY_GOES = (
    "I'm done with Friday mode|exit Friday mode|send Friday home|Friday take the day off|Friday, step aside|Friday, you're off duty|stop being Friday|Friday, go home|"
    "dismiss Friday|I'm bored of Friday").split("|")
NOBODY = (
    "Who is Ultron?|play Age of Ultron|show me Ultron|remind me to watch Ultron|play ultra|turn on ultra mode|Ultron is my favourite film|search for Ultron|"
    "what's the best Ultron line|did you see Ultron|open the service|go for a run|Is Ultron stronger than Thanos|I watched Ultron yesterday|tell Omar about Ultron|"
    "write an essay on Ultron|who would win Jarvis or Ultron|Jarvis is really cool|do you like Ultron|open Ultron.pdf|play the Ultron soundtrack|turn it up|"
    "switch to my headset|switch windows|go back|turn back|call Travis|message Davis|get out of here|switch off the lights|change the song|change your mind|"
    "give me the electron configuration|call the old one|what is an electron|open VS Code|go away|leave|don't wake up Ultron|don't switch to Friday|"
    "how do I switch to Ultron|switch it to dark mode|switch to the service tab|go outrun|start a run|play Voltron|open customer service|I want service|"
    "is the service down|bring the lady flowers|play old tron|turn it on|let me out|open Outrun|the bad guy|talk to the lady").split("|")
ULTRON_AR = (
    "صحي ألترون|يا ألترون|ألترون|يلا صحي أولترون|حول على ألترون|حولني لألترون|بدي ألترون|بدي أحكي مع ألترون|جيبلي ألترون|رجع ألترون|شغل مود ألترون|مود ألترون|ألترون تعال|"
    "ألترون اطلع|تعال يا ألترون|خلي ألترون يحكي|طيب هلأ جيب ألترون لو سمحت|حول لـ Ultron|رجعلي ألترون|وين ألترون|ناديلي ألترون|غير لألترون|يا جارفيس، صحي ألترون|"
    "احكي زي ألترون|صير ألترون").split("|")
FRIDAY_AR = (
    "يا فرايدي|هاي فرايدي|بدي فرايدي|بدي أحكي مع فرايدي|حول لفرايدي|حول على فرايداي|جيب فرايدي|نادي فرايدي|فرايدي تعالي|فرايدي وينك|خلي فرايدي ترد|يا جارفيس جيبلي فرايدي|"
    "حولني على Friday|hey Friday يلا|رجعلي فرايدي").split("|")
JARVIS_AR = (
    "رجع جارفيس|رجعلي جارفيس|بدي جارفيس|ارجع لجارفيس|جارفيس ارجع|يا جارفيس ارجع|تعال يا جارفيس|رجعلي Jarvis|حول لجارفيس|خلص، رجعلي جارفيس|وين جارفيس|بدي أحكي مع جارفيس|"
    "خلي جارفيس يرجع|ارجع زي ما كنت|ارجع طبيعي|رجع الصوت القديم|صحي جارفيس").split("|")


@pytest.mark.parametrize("asked,who,here", [(ULTRON, "ultron", ("jarvis", "friday")), (FRIDAY + FRIDAY_OR_THE_DAY, "friday", ("jarvis", "ultron")), (JARVIS, "jarvis", ("friday", "ultron")),
                                            (ULTRON_GOES, "jarvis", ("ultron",)), (FRIDAY_GOES, "jarvis", ("friday",))])
def test_every_way_to_ask(asked, who, here):
    assert not [(h, said) for h in here for said in asked if make(h).wants(said) != who]


@pytest.mark.parametrize("said", ["Yeah, alright, go ultron mode", "Hah, Ultron,", "Wake up, Ultron!", "Ultron TakeOver."])
def test_what_he_really_said(said):
    """The first two went to a model on 2026-12-23, and it said there was no such thing."""
    assert make().handle(said)[1]["to"] == "ultron"


def test_sent_away_while_he_is_not_there():
    assert not [x for x in ("Hey Jarvis. Ultron, go away.", "Ultron, go away", "Ultron, shut up", "yes, Ultron", "No thanks, Ultron") if make().wants(x) == "ultron"]
    assert make("ultron").wants("Hey Jarvis. Ultron, go away.") == "jarvis"


def test_talk_and_the_day_bring_nobody():
    assert not [(h, said) for h in switching.WHO for said in THE_DAY + NOBODY if make(h).wants(said) or make(h).with_a_job(said)]


def test_her_name_waits_while_days_are_talked_about():
    talk = "Add dentist on Thursday\nDone, Thursday at 4."
    assert not [said for said in FRIDAY_OR_THE_DAY if make(said=talk).wants(said)]
    assert not [said for said in FRIDAY if make(said=talk).wants(said) != "friday"]


@pytest.mark.parametrize("here,said,who", [("ultron", "That's enough, Ultron. Give me Jarvis back.", "jarvis"), ("ultron", "Enough Ultron, get Friday in here", "friday"), ("friday", "That's enough Friday, give me Jarvis back", "jarvis"),
                                           ("jarvis", "Yo, bro, I'm bored. Switch to Ultron.", "ultron"), ("friday", "Thanks, Friday! Bring back Ultron", "ultron"), ("jarvis", "Sorry Jarvis, I want Ultron", "ultron")])
def test_asked_in_more_than_one_breath(here, said, who):
    assert make(here).wants(said) == who


@pytest.mark.parametrize("here,said,who,rest", [("jarvis", "Wake up Ultron and open Spotify", "ultron", "open Spotify"), ("jarvis", "Ultron, open Spotify", "ultron", "open Spotify"), ("friday", "Hey Ultron what's the time", "ultron", "what's the time"),
                                                ("jarvis", "Ask Ultron what he thinks of my essay", "ultron", "what he thinks of my essay"), ("jarvis", "get Ultron to tell me a joke", "ultron", "tell me a joke"),
                                                ("jarvis", "tell Friday to open Word", "friday", "open Word"), ("ultron", "switch back to Jarvis and play some Drake", "jarvis", "play some Drake"),
                                                ("jarvis", "Let me talk to Friday, then open Word", "friday", "open Word")])
def test_with_something_to_do(here, said, who, rest):
    c = make(here)
    line, more, left = c.calls_over(said)
    assert (more["to"], left, c.who) == (who, rest, who) and line


@pytest.mark.parametrize("said", ["Ultron, shut down", "Ultron is a film", "tell Omar to open Word", "remind me to ask Friday about it", "ask Friday", "ask Omar on Friday", "open Spotify and switch to my headset", "Ultron and Thanos are villains",
                                  "Switch to Friday, not Thursday", "tell me about Ultron and Jarvis", "get Friday off"])
def test_and_what_is_no_such_request(said):
    assert make().calls_over(said) is None


@pytest.mark.parametrize("asked,who,here", [(ULTRON_AR, "ultron", ("jarvis", "friday")), (FRIDAY_AR, "friday", ("jarvis", "ultron")), (JARVIS_AR, "jarvis", ("friday", "ultron")),
                                            ("طفي ألترون|ما بدي ألترون|خلصني من ألترون|ألترون روح|روح يا ألترون|زهقت من ألترون|ألترون اطلع برا".split("|"), "jarvis", ("ultron",)),
                                            ("ما بدي فرايدي|خلص بيكفي فرايدي|فرايدي روحي|طفي فرايدي".split("|"), "jarvis", ("friday",))])
def test_in_arabic(asked, who, here):
    assert not [(h, said, quick(said)) for h in here for said in asked if make(h).wants(quick(said) or "") != who]


def test_arabic_that_asks_for_nobody():
    for said in ("شو عندي يوم الجمعة", "ذكرني الجمعة أحكي مع عمر", "عندي امتحان Friday", "حط padel يوم Friday", "مين ألترون", "بدي أحضر فيلم ألترون", "احكيلي عن ألترون", "بدي Friday", "حول الـ meeting لـ Friday"):
        assert quick(said) is None
    assert quick("جارفيس") == "Jarvis" and quick("وقف") == "stop" and quick("رجع الصوت") == "unmute my PC" and quick("جارفيس، شو الساعة؟") == "what's the time?"
    assert quick("يا فرايدي، شو الساعة؟") == "Hey Friday, what's the time?" and quick("يا ألترون، احكيلي نكتة") == "Hey Ultron, tell me a joke"


# ---------- without a name ----------
def test_him_and_her():
    c = make()
    assert c.wants("bring her back") is None and c.wants("bring him back") is None and c.wants("switch to the other one") is None  # nobody has been
    c.become("ultron")
    assert c.wants("bring him back") == "jarvis"
    c.become("jarvis")
    assert c.wants("bring him back") == "ultron" and c.wants("bring her back") is None
    c.become("friday")
    c.become("jarvis")
    assert c.wants("okay bring her back") == "friday" and c.wants("switch to the other one") == "friday"


def test_asked_who_there_is_he_takes_a_name():
    c = make()
    said, more = c.handle("switch assistants")
    assert said == WHO_ELSE.format(names="Friday, there's Ultron, there's Edith", last="Jarvis") and more == {} and c.who == "jarvis"
    c.lately = lambda: (f"switch assistants\n{said}", True)
    assert [c.wants(x) for x in ("Friday", "Friday please", "um, Ultron", "Thursday")] == ["friday", "friday", "ultron", None]


def test_asked_for_jarvis_while_he_is_there():
    assert make().handle("switch back to Jarvis")[0] in [x.format(user="sir") for x in NEVER_LEFT]
    assert make().handle("Jarvis, come back") is None


# ---------- from standby ----------
@pytest.mark.parametrize("said,off,on", [("Hey Ultron", "greeted", "name"), ("Ultron", "greeted", "name"), ("Ultron, what's the", "greeted", "asked"), ("wake up Ultron", "greeted", ""), ("Yeah go Ultron mode", "greeted", ""),
                                         ("Ultron is my favourite", "", ""), ("I watched Ultron", "", ""), ("we should switch the", "", "")])
def test_what_wakes_him(said, off, on):
    assert (make().called(said), make("ultron").called(said)) == (off, on)


def test_talk_about_the_film_is_not_for_him():
    assert make().overheard("Ultron is my favourite film") and not make().overheard("Ultron, open Spotify") and not make().overheard("Ultron, take over")


# ---------- and what nobody thought of ----------
def test_a_model_may_understand_it(tmp_path):
    b, prompts = brain(["[[become: ultron]]", "[[become: jarvis]]"])
    reply = b.answer("I'm in the mood for the nasty blue fellow", Decision("chat", "test"))
    assert reply.details["become"] == "ultron" and not reply.spoken and not b.history and "[[become: ultron]]" in prompts[0]
    turn = b._change_places(who="ultron")
    assert turn.details["to"] == "ultron" and b.cast.who == "ultron" and b._change_places(who="ultron") is None


def test_in_the_middle_of_other_things(everything):  # noqa: F811
    everything.instant("argue with me about homework")
    assert everything.instant("Yeah, alright, go Ultron mode").details["to"] == "ultron"
    assert everything.command("Ultron, stop") == "stop" and everything.command("switch back") is None
    assert everything.instant("switch back").details["to"] == "jarvis"
