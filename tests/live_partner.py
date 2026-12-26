"""The speaking partner (partner.py) with the real ears and voices. Made-up voices read sentences with one learner's mistake in each, and the same
without it: how many mistakes are still there in what he hears, how many has speech recognition put right by itself, and does it ever make one up?
Then a short conversation as he has it, with the model's part written out beforehand, to see that a correction is of what was heard.

No sound is played or recorded, and no call is made. Not run by pytest: the first run downloads about 700 MB into `folder`.

    python tests/live_partner.py C:\\Temp\\jarvis-languages [es fr ...]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import numpy as np

SLIPS = {  # (as a learner might say it, the mistake, what it should be)
    "es": [
        ("Ayer yo voy al cine con mi hermano.", "voy", "fui"), ("La problema es muy grande.", "la problema", "el problema"), ("Yo soy cansado hoy.", "soy", "estoy"),
        ("Me gusta los perros.", "gusta", "gustan"), ("Ella tiene el pelo largo y es alto.", "alto", "alta"), ("Nosotros vive en Madrid.", "vive", "vivimos"),
        ("Quiero que tú vienes a mi casa.", "vienes", "vengas"), ("Yo sabo hablar un poco de español.", "sabo", "sé"), ("Las casa son blancas.", "casa", "casas"),
        ("Tengo muchos amigas en la escuela.", "muchos", "muchas"), ("El sábado pasado yo como pizza.", "como", "comí"), ("Voy a estudiar por ser médico.", "por", "para"),
        ("Mi madre es una doctora buena y trabajan mucho.", "trabajan", "trabaja"), ("Estoy diecisiete años.", "estoy", "tengo"), ("Yo ha comido demasiado.", "ha", "he"),
        ("El agua está frío.", "frío", "fría")],
    "fr": [
        ("Hier je vais au cinéma avec mon frère.", "vais", "suis allé"), ("Je suis dix-sept ans.", "suis", "ai"), ("Le maison est très grande.", "le maison", "la maison"),
        ("J'ai allé à la plage samedi.", "j'ai allé", "je suis allé"), ("Elle est très grand.", "grand", "grande"), ("Nous avons mangé beaucoup des pommes.", "beaucoup des", "beaucoup de"),
        ("Je veux que tu viens chez moi.", "viens", "viennes"), ("Mon sœur est médecin.", "mon sœur", "ma sœur"), ("Ils a deux chiens.", "a", "ont"),
        ("Je ne aime pas le café.", "ne aime", "n'aime"), ("Il faut que je fais mes devoirs.", "fais", "fasse"), ("Je vais à le marché.", "à le", "au"),
        ("Nous allez au restaurant.", "allez", "allons"), ("C'est un bon idée.", "un bon idée", "une bonne idée")],
    "de": [
        ("Gestern ich gehe ins Kino.", "ich gehe", "bin ich gegangen"), ("Ich habe nach Berlin gefahren.", "habe", "bin"), ("Das ist ein großes Mann.", "großes", "großer"),
        ("Ich sehe der Hund.", "der", "den"), ("Er haben zwei Brüder.", "haben", "hat"), ("Ich will nach Hause zu gehen.", "zu gehen", "gehen"), ("Die Mädchen ist schön.", "die", "das"),
        ("Ich bin siebzehn Jahre alt und ich spiele mit mein Bruder.", "mein", "meinem"), ("Weil ich bin müde, bleibe ich zu Hause.", "ich bin müde", "ich müde bin"),
        ("Du sprecht sehr gut Deutsch.", "sprecht", "sprichst"), ("Ich habe gegessen ein Apfel.", "gegessen ein apfel", "einen apfel gegessen"),
        ("Wir gehen in der Schule jeden Tag.", "in der", "in die"), ("Ich mag die Katzen nicht, weil sie sind laut.", "sie sind laut", "sie laut sind"),
        ("Er hat das Buch geleset.", "geleset", "gelesen")],
    "it": [
        ("Ieri io vado al cinema con mio fratello.", "vado", "sono andato"), ("Il mia casa è grande.", "il mia", "la mia"), ("Io sono diciassette anni.", "sono", "ho"),
        ("Mi piace i cani.", "piace", "piacciono"), ("Lei è molto alto.", "alto", "alta"), ("Noi abita ad Roma.", "abita", "abitiamo"),
        ("Ho andato al mare sabato.", "ho andato", "sono andato"), ("Voglio che tu vieni a casa mia.", "vieni", "venga"), ("Il problema sono difficile.", "sono", "è"),
        ("Ho molte amici a scuola.", "molte", "molti"), ("Loro ha due gatti.", "ha", "hanno"), ("La mano è rosso.", "rosso", "rossa"), ("Io penso che lui è simpatico.", "è", "sia"),
        ("Ho mangiato due pizza ieri.", "pizza", "pizze")],
    "pt": [
        ("Ontem eu vou ao cinema com o meu irmão.", "vou", "fui"), ("Eu sou dezessete anos.", "sou", "tenho"), ("A problema é muito grande.", "a problema", "o problema"),
        ("Ela é muito alto.", "alto", "alta"), ("Nós vai à praia.", "vai", "vamos"), ("Quero que você vem à minha casa.", "vem", "venha"),
        ("Eu tenho muitas amigos na escola.", "muitas", "muitos"), ("Eles tem dois cachorro.", "cachorro", "cachorros"), ("O minha casa é grande.", "o minha", "a minha"),
        ("Eu sabo falar um pouco.", "sabo", "sei"), ("Eu estou cansada e ele está cansada.", "ele está cansada", "ele está cansado"), ("Ela trabalho muito.", "trabalho", "trabalha"),
        ("Sábado passado eu como pizza.", "como", "comi"), ("Eu gosto muito cachorros.", "gosto muito cachorros", "gosto muito de cachorros")],
}
TALK = {  # what is said, and how the model answers it
    "es": [("Me gusta el mesa de mi abuela.", "[[fix]] el mesa | la mesa | mesa is feminine\n[[tell]] «Mesa» is feminine, so it's «la mesa».\n[[say]] Qué bonito. ¿Dónde vive tu abuela?\n[[notes]] {\"ease\": 3, \"topic\": \"gender of nouns\"}", True),
           ("Vive en un pueblo muy pequeño.", "[[fix]] una pueblo | un pueblo | pueblo is masculine\n[[tell]] It's «un pueblo».\n[[say]] ¿Y vas mucho a verla?\n[[notes]] {\"ease\": 4}", False)],  # never said, so never put right
    "fr": [("Hier, j'ai mangé une pomme avec ma sœur.", "[[fix]] mangé | manger | infinitive\n[[tell]] It's «manger».\n[[say]] Et ensuite ?\n[[notes]] {\"ease\": 3}", False),  # one sound
           ("Le maison est très grande.", "[[fix]] le maison | la maison | maison is feminine\n[[tell]] «Maison» is feminine, so «la maison».\n[[say]] Combien de chambres y a-t-il ?\n[[notes]] {\"ease\": 3}", True)],
}
ENGLISH = {"es": "es", "fr": "fr-fr", "de": "de", "it": "it", "pt": "pt-br"}


def plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w' ]", " ", text.lower().replace("’", "'")).split())


def has(text: str, words: str) -> bool:
    return f" {plain(words)} " in f" {plain(text)} "


def main(folder: Path, codes: list[str]):
    from jarvis.arabic_ears import ArabicEars
    from jarvis.arabic_voice import same_rate
    from jarvis.between import Hearing, Side
    from jarvis.main import _phonemes
    from jarvis.partner import Partner
    from jarvis.tongue_voice import TongueVoice
    from jarvis.tongues import ALL, Tongue
    from jarvis.voice_out import KokoroSpeaker

    folder.mkdir(parents=True, exist_ok=True)
    speaker = KokoroSpeaker(voices_dir=folder, model="kokoro-v1.0.onnx", device="cpu")
    ears = ArabicEars(folder / "arabic", on=[])
    ears.get_ready()
    quiet = np.zeros(4800, dtype=np.float32)
    kept = tidied = made_up = n = 0
    for code in codes:
        tongue = Tongue(ALL[code], {})
        voice = TongueVoice(tongue, speaker, folder / "languages")
        voice.get_ready()

        def reads(text: str, accent: bool) -> np.ndarray:
            """accent: an American's voice, with the sounds of the language."""
            audio = same_rate(speaker.synth_as(text, "am_michael", ENGLISH[code], 0.8), speaker.sample_rate, 16000) if accent else voice.make(text, 16000)
            return np.concatenate([quiet, audio, quiet]).astype(np.float32)

        side = Side(code, tongue.language, tongue, voice)
        partner = Partner({}, SimpleNamespace(hearing=Hearing(None, ears), side=lambda _: side))
        partner.phonemes = _phonemes(speaker)
        partner.answer(f"practise {tongue.language} with me", lambda *a: "[[say]] Hola.\n[[notes]] {}")
        for said, answer, fixed in TALK.get(code, ()):
            heard, before = partner.hear(reads(said, False)), len(partner.fixes)
            got = partner.answer(heard, lambda *a, answer=answer: answer)
            print(f"{'ok   ' if (len(partner.fixes) > before) == fixed else 'WRONG'} {heard!r} -> {got.text!r}")
            for line in got.lines:
                audio = speaker._made(line, line.pace if hasattr(line, 'pace') else 1.0)
                print(f"        {len(np.ravel(audio)) / speaker.sample_rate:4.1f} s, {line.by.language if line.by else 'his own voice':14} {line}")

        for wrong, slip, better in SLIPS[code]:
            right = re.sub(rf"(?i)(?<!\w){re.escape(slip)}(?!\w)", better, wrong, count=1)
            for accent in (False, True):
                heard, fine = ears.write_down(reads(wrong, accent), code), ears.write_down(reads(right, accent), code)
                n, kept, tidied, made_up = n + 1, kept + has(heard, slip), tidied + (not has(heard, slip) and has(heard, better)), made_up + (has(fine, slip) and not has(fine, better))
                if not has(heard, slip):
                    print(f"{'tidied ' if has(heard, better) else 'garbled'} {'accent' if accent else 'native'} {wrong} -> {heard}")
    print(f"\n{n} readings of a mistake: {kept} still there, {tidied} put right by speech recognition. {made_up} made up in {n} readings without one")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(Path(sys.argv[1]), sys.argv[2:] or list(ENGLISH))
