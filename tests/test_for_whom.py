"""After an answer he goes on listening without his name: is what he hears meant for him?"""
import pytest

from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.for_whom import meant_you, to_someone_else

from test_convlog import Ask

CFG = load_config()


@pytest.mark.parametrize("said", ["Mum, I'm coming.", "Abbas, pass me the ball"])
def test_plainly_for_someone_else(said):
    assert to_someone_else(said, {"Abbas"}, "")


@pytest.mark.parametrize("said", ["And tomorrow?", "What about Abbas?", "Text Abbas that I'm late", "Thanks", "Jarvis, call mum", "Yes"])
def test_perhaps_for_him(said):
    assert not to_someone_else(said, {"Abbas"}, "It's sunny today.")


def test_saying_it_was_for_him():
    assert meant_you("I was talking to you") and not meant_you("I was talking to Abbas")


def test_the_model_may_say_it_was_not_for_him():
    prompts = []

    class Aside(Ask):
        def __call__(self, prompt, **kw):
            prompts.append(prompt)
            return super().__call__(prompt, **kw)
    b = Brain(CFG, ask=Aside("[[not me]]"))
    b.perhaps_not_me = True
    reply = b.answer("No the blue one is over there next to the bags")
    assert reply.details.get("not_for_me") and "not me" not in reply.spoken and not list(b.history)
    b.perhaps_not_me = False
    prompts.clear()
    b.answer("What is a neutrino?")
    assert not any("[[not me]]" in p for p in prompts)  # with his name, there is no doubt
