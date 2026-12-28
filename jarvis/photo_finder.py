"""Find objects and places in Pictures. Only the local worker sees the search words."""
from __future__ import annotations

from datetime import date
import time
import multiprocessing
import re
import threading

from . import photo_index as index, photo_model, version_fs
from .personality import normalize
from .pictures import Picture, Up
from .rewind_eyes import pictures_folder

ASK = (f"Download TinyCLIP from Hugging Face (about {photo_model.MB} MB) and index your Pictures folder on this computer? "
       "Your photos and searches stay here. I'll leave out screenshots and never identify people.")
HERE = "Ask me on this computer, with screen sharing off."
FAIL = "I couldn't open the local photo index. Check the computer's Pictures folder and free space."
FIND = re.compile(r"(?:(?:find|search for|look for)(?: me)? (?:the|my) (?:photos?|pictures?)|"
                  r"(?:search )?my (?:photos?|pictures?)|photos) (?:of|with|for) (.+)")
WHEN = re.compile(r" (?:from |in )?(last|this) (summer|spring|autumn|fall|winter|year)$")
PERSON = re.compile(r"\b(?:me|myself|us|him|her|friends?|faces?|people|persons?|family|man|woman|boy|girl|child|kids?|"
                    r"recognize|recognise|identify|who|named|looks? like|mum|mom|dad|sister|brother|selfies?)\b")


# Even general image encoders can match a famous name. Give this one just scene and object
# words, never names, captions, album titles or instructions from a file.
THINGS = set("""
dog puppy cat kitten rabbit bunny hamster pet horse donkey cow sheep goat chicken duck goose geese bird owl eagle
parrot penguin flamingo peacock swan seagull deer fox squirrel bear panda wolf zebra giraffe rhino elephant monkey lion
tiger leopard camel turtle dolphin whale shark fish jellyfish coral crab frog snake lizard spider bee butterfly animal zoo
sea ocean wave water underwater surf sand beach coast shore shell island cliff river lake pond waterfall stream bridge dock
port harbour harbor bay pool fountain mountain hill valley desert dune canyon volcano rock cave field farm forest wood
garden park meadow tree palm leaf leaves grass flower rose tulip cactus blossom sky cloud rain rainbow storm lightning snow
ice glacier sunset sunrise sun star moon night day morning evening spring summer autumn fall winter fire bonfire fireworks
city town village skyline street building tower skyscraper castle palace monument ruin church mosque temple cathedral
landmark statue mural graffiti road path trail tunnel sign square market shop window door stairs house home balcony
roof kitchen bedroom room sofa couch chair table desk bed wall floor lamp mirror plant vase book notebook pen toy
bicycle bike car bus truck van train plane airplane aircraft airport helicopter motorcycle boat yacht sailboat ship
balloon ferry station wheel taxi race track traffic bicycle scooter tent campsite camp hike hiking skiing camping
swimming sailing walking running jumping playing flying surfing skiing kayak canoe snowboard skateboard ski football
soccer tennis padel basketball cricket volleyball stadium field pitch court ball racket net goal medal trophy sport
food dinner lunch breakfast restaurant coffee tea drink cup glass fruit apple banana orange strawberry pizza burger
pasta salad bread sushi chocolate cake dessert candle birthday wedding party gift christmas concert stage festival
guitar piano violin drum camera phone computer laptop watch dress shoe hat bag umbrella flag art painting drawing
""".split())
DETAILS = set("""the a an with and of next to by from in on at near over under behind beside around through during
red green blue black white yellow pink purple brown grey gray gold orange bright dark light big small little long
short tall high large tiny beautiful wet snowy rainy sunny sandy cloudy wild old new wooden stone brick empty""".split())


def scene(subject):
    words = subject.split()
    things = [w for w in words if w in THINGS or w.removesuffix("s") in THINGS or w.endswith("ies") and w[:-3] + "y" in THINGS]
    if not things or PERSON.search(subject):
        return ""
    return " ".join(w for w in words if w in things or w in DETAILS)


def request(text, today=None):
    words = re.sub(r"^(?:(?:please|can you|could you) )+| please$", "", normalize(text))
    m = FIND.fullmatch(words)
    if not m or "screenshot" in words or "screen shot" in words:
        return None
    subject = m[1]
    when = WHEN.search(subject)
    if not when:
        # Keep ordinary web picture requests and the existing "show me my photos" route.
        return None if words.startswith("photos ") else (subject, None)
    today = today or date.today()
    month = {"spring": 3, "summer": 6, "fall": 9, "autumn": 9, "winter": 12, "year": 1}[when[2]]
    length = 12 if when[2] == "year" else 3
    year = today.year
    if when[1] == "last":
        # Most recently completed season. Winter can start two calendar years ago.
        while date(year + (month + length - 1) // 12, (month + length - 1) % 12 + 1, 1) > today:
            year -= 1
    elif month == 12 and today.month < 3:
        year -= 1
    end = date(year + (month + length - 1) // 12, (month + length - 1) % 12 + 1, 1)
    return subject[:when.start()], (date(year, month, 1), end)


SEARCH_SECONDS = 3600
STOP_SECONDS = 3


def stop_worker(job):
    job.terminate()
    done = threading.Thread(target=job.join, daemon=True)
    done.start()
    done.join(STOP_SECONDS)
    if done.is_alive():
        job.kill()
        done.join(STOP_SECONDS)
    if done.is_alive():
        raise OSError("Photo search did not stop")


def paused(brain):
    if getattr(brain.gaming, "playing", None):
        return True
    import psutil
    try:
        battery = psutil.sensors_battery()
    except (OSError, NotImplementedError):
        return True
    return bool(battery and not battery.power_plugged)


class PhotoFinder:
    def __init__(self, brain):
        self.brain = brain
        self.folder = version_fs.workspace(brain.cfg) / index.INDEX
        self.lock = threading.Lock()
        self.process = None
        self.generation = 0
        self.ready = lambda finish: finish()

    def _here(self):
        guard = self.brain.screenshots
        return guard._here() and not guard.covered() and not (self.brain.actions and self.brain.actions._locked())

    def handle(self, text):
        query = request(text)
        if not query:
            return None
        b = self.brain
        if b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self._here():
            return HERE
        if not b.actions or not b.files:
            return "File access is switched off."
        b.actions.moved_on()
        b.actions.trace = []
        b.files.moved_on()
        if not (what := scene(query[0])):
            return "Try describing something in the scene, like a beach or a dog. I can't recognise people."
        query = (what, query[1])
        if not self.brain.pictures or not self.brain.stage:
            return "I need the pictures display turned on to show local photos."
        try:
            if self.folder.exists():
                index.check_folder(self.folder)
                if (self.folder / "approved").read_text("ascii") == photo_model.REVISION:
                    return self.start(query)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, version_fs.Unsafe):
            return FAIL
        return self.brain.screenshots._ask(ASK, lambda: self.start(query, approve=True))

    def start(self, query, approve=False):
        with self.lock:
            if not self._here():
                return HERE
            if self.process:
                return "I'm still searching your photos. I'll pause during games and on battery."
            try:
                version_fs.local(self.folder)
                if approve:
                    self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                index.check_folder(self.folder)
                marker = self.folder / "approved"
                if approve:
                    marker.write_text(photo_model.REVISION, encoding="ascii")
                if marker.read_text("ascii") != photo_model.REVISION:
                    return FAIL
                download = any(not (self.folder / name).exists() for name in photo_model.FILES)
                hold = paused(self.brain)
                ctx = multiprocessing.get_context("spawn")
                flag = ctx.Event()
                if hold:
                    flag.set()
                rx, tx = ctx.Pipe(duplex=False)
                job = ctx.Process(target=index.worker, daemon=True, name="Photo search",
                                  args=(tx, flag, pictures_folder(), self.folder, *query, download))
                try:
                    job.start()
                finally:
                    tx.close()
                self.process = job
                self.generation += 1
                threading.Thread(target=self.watch, args=(job, flag, rx, self.generation), daemon=True).start()
            except (OSError, RuntimeError, ValueError, version_fs.Unsafe):
                return FAIL
        return "I'll look once you're plugged in and out of the game." if hold else "I'm checking your photos here. The first search may take a while."

    def watch(self, job, flag, rx, generation):
        error, photos = FAIL, []
        deadline = time.monotonic() + SEARCH_SECONDS
        try:
            with rx:
                while not rx.poll(.35):
                    if generation != self.generation or not job.is_alive():
                        return
                    if time.monotonic() >= deadline:
                        error = "The photo search took too long. Try again later."
                        break
                    flag.set() if paused(self.brain) else flag.clear()
                else:
                    # poll may have seen only the beginning of a large thumbnail message.
                    timer = threading.Timer(60, job.terminate)
                    timer.daemon = True
                    timer.start()
                    try:
                        error, photos = rx.recv()
                    finally:
                        timer.cancel()
        except (EOFError, OSError, ValueError):
            pass
        finally:
            job.join(3)
            with self.lock:
                if self.process is job:
                    if job.is_alive():
                        stop_worker(job)
                    self.process = None
        self.ready(lambda: self.show(generation, error, photos))

    def show(self, generation, error, photos):
        with self.lock:
            if generation != self.generation or not self._here():
                return ""
            if error:
                return error
            if not photos:
                return "None of your photos came close."
            items = [Picture("", f"Photo {i}", data=data, size=size) for i, (data, size) in enumerate(photos, 1)]
            self.brain.pictures._put_up(Up("Your photos", "pictures", items, local=True))
            return "Here are the closest matches." if len(items) > 1 else "Here's the closest match."

    def _cancel(self):
        self.generation += 1
        if job := self.process:
            stop_worker(job)
            self.process = None

    def close(self):
        with self.lock:
            self._cancel()

    def forget(self):
        """Only from the confirmed delete on the privacy page. No path from the index is used."""
        with self.lock:
            self._cancel()
            if pictures := self.brain.pictures:
                pictures.forget_local()
            if self.folder.exists():
                index.check_folder(self.folder)
                for name in index.SAVED:
                    (self.folder / name).unlink(missing_ok=True)
                self.folder.rmdir()
