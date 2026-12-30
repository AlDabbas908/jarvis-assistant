"""Find scenes in Pictures or Mac Photos, without giving the query or results to a planner."""
from __future__ import annotations

from dataclasses import replace
from datetime import date
import time
import multiprocessing
import re
import threading

from .request_words import after_preface
from . import photo_index as index, photo_model, version_fs
from .mac import IS_MAC, photos as apple
from .personality import normalize
from .pictures import Picture, Up
from .rewind_eyes import pictures_folder

ASK = (f"Download TinyCLIP from Hugging Face (about {photo_model.MB} MB) and index your Pictures folder on this computer? "
       "Your photos and searches stay here. I'll leave out screenshots and never identify people.")
ASK_LIBRARY = (f"Download TinyCLIP if needed (about {photo_model.MB} MB) and index the Photos app on this Mac? "
               "I'll only read photos, leave hidden items out and ask before fetching from iCloud.")
MAC_ONLY = "The Photos app search is for a Mac. Here I can search your Pictures folder."
ASK_SHOTS = (f"Download TinyCLIP if needed (about {photo_model.MB} MB) and index the pictures in your screenshots here? "
             "I'll use Pictures and the system screenshot folder. Nothing is sent or moved.")
HERE = "Ask me on this computer, with screen sharing off."
FAIL = "I couldn't open the local photo index. Check the computer's Pictures folder and free space."
MONTHS = "january february march april may june july august september october november december".split()
WHEN = re.compile(r"(?:^| )(?:(?:from|in|during) )?(?:(last|this) (summer|spring|autumn|fall|winter|year)|("
                  + "|".join(MONTHS) + r")(?: ((?:19|20)\d\d))?|((?:19|20)\d\d))$")
FIND = re.compile(
    r"(?:(?:find|search for|look for|get|pull up|bring up)(?: me)? (?:the|my|that|those) |"
    r"(?:search (?:through )?)?my |show (?:me )?my (?=pictures?)|(?P<bare>))"
    r"(?P<kind>pictures?|photos?|pics?|photographs?|images?|screen ?shots) "
    r"(?:(?:that )?i (?:took|saved) )?(?P<link>of|with|showing|for|from|in|taken in|taken at|taken|at) (?P<what>.+)")
ONE = re.compile(r"(?:(?:find|show|get|pull up)(?: me)? )?(?:the|that) one with (.+)")
IN_MINE = re.compile(r"(?:find|look for|search for)(?: me)? (.+?) in my (photos|pictures|screenshots)")
APP = re.compile(r"(?:(?:find|show|look for|search for)(?: me)? (.+) in (?:my |the )?(?:photos app|apple photos)|"
                 r"(?:search|look in|search in) (?:my |the )?(?:photos app|apple photos) for (.+))")
OPEN = {"open it in photos", "open that one in photos", "show it in photos", "open it in the photos app"}
COPY = {"copy that one to my desktop", "copy it to my desktop", "copy this one to my desktop"}
STOP = {"stop searching my photos", "stop the photo search", "stop looking for photos"}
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
science project experiment laboratory lab chemistry physics biology fair model poster display board presentation
school classroom homework robot robotics rocket volcano circuit wire battery magnet microscope telescope solar system
diagram chart map graph screen game code website timetable schedule recipe menu receipt ticket document whiteboard
lighthouse pineapple flowerpot skyscraper backpack notebook playground museum aquarium trip holiday graduation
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


def period(when, today):
    season, month_name, year = when[2], when[3], when[5]
    if month_name:
        month = MONTHS.index(month_name) + 1
        if not when[4]:
            return index.Filters(month=month)
        year, length = int(when[4]), 1
    elif year:
        year, month, length = int(year), 1, 12
    else:
        month = {"spring": 3, "summer": 6, "fall": 9, "autumn": 9, "winter": 12, "year": 1}[season]
        length = 12 if season == "year" else 3
        year = today.year
        if when[1] == "last":
            # Most recently completed season. Winter can start two calendar years ago.
            while date(year + (month + length - 1) // 12, (month + length - 1) % 12 + 1, 1) > today:
                year -= 1
        elif month == 12 and today.month < 3:
            year -= 1
    end = date(year + (month + length - 1) // 12, (month + length - 1) % 12 + 1, 1)
    return (date(year, month, 1), end)


def request(text, today=None):
    words = re.sub(r"^(?:(?:please|can you|could you|would you) )+| please$", "", normalize(after_preface(text)))
    if re.search(r"\b(?:then|and (?:send|share|move|copy|open|delete|post|email|submit|print))\b", words):
        return None
    if app := APP.fullmatch(words):
        what = re.sub(r"^(?:(?:my|the) )?(?:photos?|pictures?) (?:of |with )?", "", app[1] or app[2])
        query = request("my pictures of " + what, today)
        if query:
            return query[0], replace(index.filters(query[1]), source="library")
        return None
    bare = shots = False
    if m := FIND.fullmatch(words):
        shots = m["kind"].startswith("screen")
        bare = m["bare"] is not None
        subject = (m["link"].removeprefix("taken ") + " " if m["link"] in ("from", "in", "at", "taken in", "taken at") else "") + m["what"]
    elif m := ONE.fullmatch(words):
        subject = m[1]
    elif m := IN_MINE.fullmatch(words):
        subject, shots = m[1], m[2] == "screenshots"
    else:
        return None
    if re.search(r"\bscreen ?shots?\b", subject):
        return None
    dates = place = None
    # Both orders, e.g. "from May in Aqaba" and "in Aqaba last summer".
    for _ in range(2):
        if not dates and (when := WHEN.search(subject)):
            dates = period(when, today or date.today())
            subject = subject[:when.start()]
        elif not place and (where := re.search(r"(?:^| )(?:in|from|at|near) ((?:(?!(?:in|from|at|near) )[\w ])+)$", subject)):
            from .globe import find
            town = find(where[1])
            if not town or town["kind"] == "country" or scene(where[1]):
                break
            place = (where[1], town["lat"], town["lon"])
            subject = subject[:where.start()]
        else:
            break
    if bare and not (shots or dates or place):
        return None  # "pictures of Petra" is still for the web
    subject = re.sub(r"^(?:from |in |at |with |of |the one with |the ones with )+", "", subject)
    if subject and not place and not scene(subject) and not PERSON.search(subject):
        from .globe import find
        town = find(subject)
        if town and town["kind"] != "country":
            place = (subject, town["lat"], town["lon"])
            subject = ""
    if shots or place:
        dates = replace(index.filters(dates), shots=shots, place=place)
    return subject, dates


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


def source_name(scope, source):
    if scope.shots:
        return "your screenshot folders"
    return {"library": "the Photos app", "both": "Pictures and the Photos app", "folders": "Pictures"}[source]


class PhotoFinder:
    def __init__(self, brain):
        self.brain = brain
        self.folder = version_fs.workspace(brain.cfg) / index.INDEX
        self.lock = threading.Lock()
        self.process = None
        self.generation = 0
        self.query = self.card = self.before = None
        self.assets = []
        self.ready = lambda finish: finish()

    def _here(self):
        guard = self.brain.screenshots
        return guard._here() and not guard.covered() and not (self.brain.actions and self.brain.actions._locked())

    def handle(self, text):
        b = self.brain
        query = request(text)
        words = normalize(text)
        if not query and words not in OPEN | COPY | STOP and not self.card:
            return None
        if b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if words in STOP and self.process:
            if not self._here():
                return HERE
            self.close()
            return "I stopped the photo search."
        if not query:
            if not self.card or not self.query or not b.pictures or b.pictures.showing() is not self.card:
                return None
            if words in OPEN | COPY:
                if not self._here():
                    return HERE
                if not IS_MAC:
                    return MAC_ONLY
                if not b.actions or not b.files:
                    return "File access is switched off."
                b.actions.moved_on()
                b.actions.trace = []
                b.files.moved_on()
                return self.selected(words in COPY)
            if b.actions and b.actions.awaiting():
                return None
            subject, previous = self.query
            scope = index.filters(previous)
            if words in ("more", "show me more", "not those", "more please"):
                if not self.before:
                    return "There are no more close matches." if self._here() else HERE
                query = subject, replace(scope, before=self.before)
            elif (m := re.fullmatch(r"only (?:from|in) (\w+)", words)) and m[1] in MONTHS:
                query = subject, replace(scope, month=MONTHS.index(m[1]) + 1, before=None)
            else:
                return None
        if not self._here():
            return HERE
        if not b.actions or not b.files:
            return "File access is switched off."
        b.actions.moved_on()
        b.actions.trace = []
        b.files.moved_on()
        settings = b.cfg.raw.get("pictures") or {}
        scope = index.filters(query[1])
        if scope.source == "library" and not IS_MAC:
            return MAC_ONLY
        if scope.source == "library" and not settings.get("apple_photos", True):
            return "Searching the Photos app is switched off."
        if not settings.get("local_search", True) or scope.shots and not settings.get("visual_screenshots", True):
            return "That local picture search is switched off."
        what = scene(query[0])
        if not what and (query[0] or not (scope.period or scope.month or scope.place)):
            return "Try describing something in the scene, like a beach or a dog. I can't recognise people."
        query = (what, query[1])
        if not self.brain.pictures or not self.brain.stage:
            return "I need the pictures display turned on to show local photos."
        try:
            if self.folder.exists():
                index.check_folder(self.folder)
                state = (self.folder / scope.marker).read_text("ascii")
                if state == photo_model.REVISION or scope.source == "library" and state == "denied":
                    return self.start(query)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, version_fs.Unsafe):
            return FAIL
        generation = self.generation
        question = ASK_LIBRARY if scope.source == "library" else ASK_SHOTS if scope.shots else ASK
        return b.screenshots._ask(question, lambda: self.start(query, approve=True) if generation == self.generation else "Ask me again.")

    def start(self, query, approve=False):
        with self.lock:
            if not self._here():
                return HERE
            if self.process:
                return "I'm still searching your photos. I'll pause during games and on battery."
            try:
                version_fs.local(self.folder)
                if index.in_library(self.folder):
                    return FAIL
                if approve:
                    self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                index.check_folder(self.folder)
                scope = index.filters(query[1])
                marker = self.folder / scope.marker
                if approve:
                    marker.write_text(photo_model.REVISION, encoding="ascii")
                state = marker.read_text("ascii")
                if state != photo_model.REVISION and not (state == "denied" and scope.source == "library"):
                    return FAIL
                settings = self.brain.cfg.raw.get("pictures") or {}
                if not settings.get("local_search", True) or scope.shots and not settings.get("visual_screenshots", True):
                    return "That local picture search is switched off."
                use_library = IS_MAC and settings.get("apple_photos", True)
                if scope.source != "folders" and not use_library:
                    return "Searching the Photos app is switched off."
                if use_library and not scope.shots and scope.source == "folders":
                    permission = self.folder / apple.MARKER
                    if permission.exists() and permission.read_text("ascii") in (photo_model.REVISION, "denied"):
                        scope = replace(scope, source="both")
                        query = query[0], scope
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
                # Never carry network permission into "more" or a subsequent request.
                self.query = (query[0], replace(scope, fetch=frozenset())) if scope.fetch else query
                self.assets, self.card, self.before = [], None, None
                self.generation += 1
                threading.Thread(target=self.watch, args=(job, flag, rx, self.generation), daemon=True).start()
            except (OSError, RuntimeError, ValueError, version_fs.Unsafe):
                return FAIL
        if hold:
            return "I'll look once you're plugged in and out of the game."
        where = source_name(scope, scope.source)
        return f"I'm checking {where} here. The first search may take a while."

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
            scope = index.filters(self.query[1] if self.query else None)
            source = getattr(photos, "source", "folders")
            where = source_name(scope, source)
            said = f"I searched {where}. " if IS_MAC or source != "folders" else ""
            if photos:
                self.assets = getattr(photos, "assets", [])
                items = [Picture("", f"Photo {i}", data=data, size=size) for i, (data, size) in enumerate(photos, 1)]
                self.card = Up("Your screenshots" if scope.shots else "Your photos", "pictures", items, local=True)
                self.before = getattr(photos, "before", None)
                self.brain.pictures._put_up(self.card)
                if getattr(photos, "unsure", False):
                    n = len(items)
                    said += "This might be it." if n == 1 else "These two might be it." if n == 2 else f"These {n} might be it."
                else:
                    said += "Here are the closest matches." if len(items) > 1 else "Here's the closest match."
            else:
                said += "None of your screenshots came close." if scope.shots else "None of your photos came close."
            if not (cloud := getattr(photos, "cloud", None)):
                return said
            n = len(cloud)
            said += " One more is only in iCloud." if n == 1 else f" {n:,} more are only in iCloud."
            said += " I couldn't check for a match there."
            if not self.query or photos.fetched or scope.before or self.brain.actions.awaiting():
                return said
            subject = self.query[0]

            def fetch():
                if generation != self.generation or not self._here():
                    return "Please search again on this computer."
                return self.start((subject, replace(scope, fetch=cloud)))

            return self.brain.screenshots._ask(said + " Shall I fetch those pictures for this search?", fetch)

    def selected(self, copy, network=False):
        """Only the selected item of the current private card, checked again after any yes."""
        b = self.brain
        if not self._here():
            return HERE
        if not self.card or b.pictures.showing() is not self.card:
            return apple.GONE
        at = self.card.at
        if at is None and len(self.card.items) != 1:
            return "Choose one of these pictures first."
        at = at or 0
        if not self.assets or not (asset := self.assets[at]):
            return "That picture came from a folder on this computer."
        try:
            card = self.card
            library = apple.Library()
            current = library.current(asset)
            data, suffix = library.original(current, network=network)
            library.current(asset)
        except apple.InCloud:
            if network:
                return "I couldn't fetch that picture from iCloud."
            if not self._here() or self.card is not card:
                return HERE

            def fetch():
                if self.card is not card or (card.at or 0) != at:
                    return apple.GONE
                return self.selected(copy, network=True)

            return b.screenshots._ask("The full picture is only in iCloud. Shall I fetch it now?", fetch)
        except FileNotFoundError:
            return apple.GONE
        except PermissionError:
            return apple.DENIED
        except Exception:
            return "I couldn't read that still from Photos."
        if not self._here() or self.card is not card or b.pictures.showing() is not card or (card.at or 0) != at:
            return HERE
        try:
            if copy:
                name = apple.desktop_copy(data, suffix)
                return f"I put a copy on your Desktop as {name}."
            apple.open_item(asset)
            return "Opening it in Photos."
        except Exception:
            return "I couldn't make the Desktop copy." if copy else "I couldn't open Photos. Check Automation in Privacy and Security."

    def _cancel(self):
        self.query = self.card = self.before = None
        self.assets = []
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
