"""Worlds that Jarvis has ready (dream.py), in the same words a model writes one in. They go up at once and need no model."""


def _put(name, like, *at, tint="", **more):
    return {"name": name, "like": like, "tint": tint, "shapes": [], "at": list(at), "spread": {}, "move": "", "far": 0, **more}


def _many(name, like, count, small, big, tint="", on="land", **more):
    spread = {"count": count, "on": on, "small": small, "big": big, **{k: more.pop(k) for k in ("x", "z", "radius", "low", "high") if k in more}}
    return _put(name, like, tint=tint, spread=spread, **more)


READY = [
    {"says": r"(?:floating|flying|sky) (?:islands?|city|temples?)(?: (?:at sunset|in the (?:sky|clouds)|above the clouds))?|islands? (?:in|floating in) the (?:sky|clouds)",
     "title": "The floating islands", "say": "Islands that hang over a sea of cloud, sir, with the sun going down behind the temple.",
     "sky": {"time": "sunset", "way": 335, "clouds": 0.5}, "haze": {"far": 520, "colour": "#e9a184"}, "land": {"form": "floating", "high": 90, "rough": 0.3, "low": "#5f8f49", "top": "#7da458", "steep": "#6e5f55"},
     "water": {"kind": "clouds", "level": -95, "colour": "#ffd9c4"}, "air": {"kind": "petals", "much": 0.35}, "start": [0, 25, 0],
     "things": [_put("temple", "temple", "0 -62 0 1"), _many("blossom trees", "blossom", 90, 0.7, 1.5), _many("pines", "pine", 120, 0.6, 1.3), _many("grass", "grass", 420, 0.8, 1.6),
                _many("lanterns", "sky lantern", 46, 0.8, 1.6, on="air", radius=230, low=8, high=70), _many("small islands", "floating rock", 34, 0.8, 3.2, on="air", radius=380, low=-20, high=80),
                _put("airship", "airship", "0 -60 0 1.6 46", far=95), _many("birds", "birds", 9, 0.7, 1.1, on="air", radius=160, low=25, high=60, move="circle", far=50), _put("waterfall", "waterfall", "73 -34 90 1.5 62", spread={"on": "air"})],
     "spots": [{"name": "The temple", "thing": "temple", "text": "The temple was here before the islands rose. It is always evening on its steps."},
               {"name": "The airship", "thing": "airship", "text": "The airship goes round the temple all day and has never once landed."},
               {"name": "The falls", "thing": "waterfall", "text": "The water goes over the edge and never reaches the clouds."}]},
    {"says": r"(?:a )?(?:snowy|icy|frozen|winter)(?: mountains?| valley| land| wonderland)?(?: (?:with|and) (?:a |an )?castle)?(?: at night| (?:under|with) the (?:northern lights|aurora))?|(?:a )?castle in the (?:snow|mountains)",
     "title": "The winter castle", "say": "Snow over the mountains, sir, a castle on the lake, and the northern lights above it.",
     "sky": {"time": "night", "way": 140, "aurora": 0.95, "top": "#081430", "low": "#24416b"}, "haze": {"far": 440, "colour": "#1e3557"}, "land": {"form": "mountains", "high": 210, "rough": 0.4, "low": "#c9d8ea", "top": "#f3f8ff", "steep": "#4a566b"},
     "water": {"kind": "ice", "level": 11, "colour": "#7fb4d6"}, "air": {"kind": "snow", "much": 0.55}, "start": [0, 95, 0],
     "things": [_put("castle", "castle", "0 -30 0 1.15"), _many("pines", "pine", 620, 0.7, 1.7, tint="#4d6f74"), _many("rocks", "boulders", 70, 0.6, 2, tint="#66738a"), _many("village", "house", 9, 0.95, 1.15, x=62, z=36, radius=42, tint="#b7a58e"),
                _many("lanterns", "lantern", 26, 1, 1.1, x=20, z=30, radius=60), _put("snowman", "snowman", "9 62 10 1.2"), _put("dragon", "dragon", "0 -40 0 1.7 62", tint="#3f5d8a", far=90)],
     "spots": [{"name": "The castle", "thing": "castle", "text": "Every window is lit, and nobody has ever been seen at one."}, {"name": "The village", "thing": "village", "text": "Nine houses, and the last of them always has a fire on."},
               {"name": "The dragon", "thing": "dragon", "text": "The dragon keeps watch over the towers. It is older than they are."}, {"name": "The snowman", "thing": "snowman", "text": "Somebody was here before us."}]},
    {"says": r"(?:a |the )?(?:coral reefs?|under ?water(?: (?:world|kingdom|city))?|bottom of the (?:sea|ocean)|(?:deep )?(?:sea|ocean)(?: ?(?:bed|floor))?)|under the (?:sea|ocean|water)",
     "title": "The reef", "say": "The bottom of a warm sea, sir. There is a wreck behind the coral, and something large going round it.",
     "sky": {"time": "day", "way": 160, "top": "#3fb4d0", "low": "#0f5f86", "sun": "#bff4ff", "clouds": 0}, "haze": {"far": 125, "colour": "#0d5a80"}, "land": {"form": "seabed", "high": 26, "rough": 0.4, "low": "#c8bd93", "top": "#a9b28e", "steep": "#5d6f74"},
     "water": {}, "air": {"kind": "bubbles", "much": 0.7}, "start": [0, 50, 0],
     "things": [_put("wreck", "shipwreck", "-14 -48 35 1.5"), _many("red coral", "coral", 210, 0.7, 2.6), _many("violet fans", "fan coral", 170, 0.7, 2.2), _many("brain coral", "brain coral", 90, 0.5, 2), _many("yellow coral", "coral", 120, 0.5, 1.8, tint="#ffc94d"),
                _many("seaweed", "seaweed", 340, 0.7, 1.9), _many("rocks", "boulders", 60, 0.8, 3, tint="#5f7277"), _many("orange fish", "fish", 40, 0.6, 1.1, on="air", radius=110, low=3, high=16, move="circle", far=14),
                _many("blue fish", "fish", 40, 0.6, 1.2, tint="#4fc3ff", on="air", radius=130, low=4, high=22, move="circle", far=20), _put("whale", "whale", "0 -30 0 1.6 26", far=62), _many("turtles", "turtle", 6, 0.9, 1.3, on="air", radius=70, low=4, high=14, move="circle", far=18),
                _many("jellyfish", "jellyfish", 26, 0.7, 1.8, on="air", radius=120, low=8, high=26), _put("chest of light", "crystal", "24 -70 0 1.2", tint="#ffd36b")],
     "spots": [{"name": "The wreck", "thing": "wreck", "text": "She went down with a full hold, and the fish have the captain's cabin now."}, {"name": "The whale", "thing": "whale", "text": "The whale comes round the wreck about once a minute. It means no harm."},
               {"name": "The gold crystal", "thing": "chest of light", "text": "Something down here still shines, a long way from the sun."}]},
    {"says": r"(?:a )?(?:neon|cyberpunk|futuristic|future) (?:city|town|tokyo)(?: (?:at night|in the rain|at night in the rain))?|(?:a )?city (?:of the future|at night(?: in the rain)?)",
     "title": "Neon city", "say": "A city that never turned its lights off, sir. It has been raining since Tuesday.",
     "sky": {"time": "night", "way": 210, "top": "#0b0a24", "low": "#43205c", "clouds": 0.7, "stars": 0.1}, "haze": {"far": 300, "colour": "#38204f"}, "land": {"form": "flat", "high": 4, "rough": 0.2, "low": "#171a26", "top": "#1d2130", "steep": "#262a3a"},
     "water": {"kind": "water", "level": -0.3, "colour": "#1a1c33"}, "air": {"kind": "rain", "much": 0.8}, "start": [0, 85, 0],
     "things": [_put("great tower", "neon tower", "0 -60 0 1.9"), _many("towers", "skyscraper", 80, 0.6, 1.5, radius=330), _many("pink towers", "neon tower", 16, 0.6, 1.2, radius=300), _many("green towers", "neon tower", 14, 0.5, 1.1, tint="#3dffb0", radius=300),
                _many("street lights", "lantern", 150, 1.4, 1.8, tint="#ff6fd0", radius=170), _many("blue lights", "lantern", 130, 1.4, 1.8, tint="#5ad7ff", radius=190),
                _many("airships", "airship", 5, 0.9, 1.4, tint="#3a4468", on="air", radius=90, low=45, high=95, move="circle", far=80), _put("gate", "portal", "0 30 0 1.5", tint="#ff58c0")],
     "spots": [{"name": "The great tower", "thing": "great tower", "text": "A hundred and thirty floors, and the lift only stops at the top."}, {"name": "The gate", "thing": "gate", "text": "Nobody will say where the gate goes. They only ask that you shut it."},
               {"name": "The airships", "thing": "airships", "text": "The airships carry the mail, and a certain amount of gossip."}]},
    {"says": r"(?:a |the )?desert(?: (?:with|and) (?:the )?pyramids?| at (?:sunset|dawn|night))?|(?:ancient )?egypt|(?:the )?pyramids?(?: (?:in the desert|at (?:sunset|dawn)))?",
     "title": "The desert of pyramids", "say": "Three pyramids in a sea of sand, sir, and an oasis that is quite real this time.",
     "sky": {"time": "dawn", "way": 60, "top": "#6b86b8", "low": "#ffcf9a"}, "haze": {"far": 480, "colour": "#f0c493"}, "land": {"form": "dunes", "high": 26, "rough": 0.3, "low": "#dba765", "top": "#f0c583", "steep": "#c58d4f"},
     "water": {}, "air": {"kind": "dust", "much": 0.5}, "start": [0, 110, 0],
     "things": [_put("great pyramid", "pyramid", "-10 -70 0 2.2"), _put("small pyramids", "pyramid", "95 -110 20 1.4", "-120 -30 0 1.1"), _many("palms", "palm", 34, 0.8, 1.5, x=62, z=30, radius=26), _many("grass", "grass", 150, 0.8, 1.8, x=62, z=30, radius=28, tint="#8aa04a"),
                _many("tents", "hut", 6, 0.9, 1.2, x=40, z=44, radius=20, tint="#d9c7a0"), _put("fire", "campfire", "38 48 0 1.2"), _many("rocks", "rock", 60, 0.5, 2.4, tint="#b98a57"), _put("temple ruins", "ruins", "-60 40 25 1.6", tint="#d9b982"),
                _many("cacti", "cactus", 60, 0.6, 1.3), _many("birds", "birds", 7, 0.8, 1.2, on="air", radius=140, low=25, high=60, move="circle", far=60)],
     "spots": [{"name": "The great pyramid", "thing": "great pyramid", "text": "The great pyramid took twenty years, and the door is still being looked for."}, {"name": "The oasis", "thing": "palms", "text": "Palms, shade and a fire. The travellers left it burning."},
               {"name": "The ruins", "thing": "temple ruins", "text": "A temple stood here, until the sand took an interest."}]},
    {"says": r"(?:a |an )?(?:glowing|enchanted|magic(?:al)?|fairy|bioluminescent) (?:forest|woods?|jungle)(?: at night)?|(?:a )?forest that glows(?: at night)?|(?:a )?(?:forest|wood) of (?:glowing |giant )?mushrooms",
     "title": "The glowing forest", "say": "A forest that makes its own light, sir. Mind the mushrooms, they are taller than they look.",
     "sky": {"time": "night", "way": 300, "top": "#0a0f2e", "low": "#1f3a5c", "moon_size": 2.6}, "haze": {"far": 210, "colour": "#143047"}, "land": {"form": "hills", "high": 26, "rough": 0.4, "low": "#1f4438", "top": "#2b5a4a", "steep": "#35404a"},
     "water": {"kind": "water", "level": -1.6, "colour": "#1b5e70"}, "air": {"kind": "fireflies", "much": 1}, "start": [0, 55, 0],
     "things": [_many("blue mushrooms", "glowing mushroom", 150, 0.5, 2.6), _many("violet mushrooms", "glowing mushroom", 110, 0.4, 2, tint="#b06bff"), _many("trees", "oak", 330, 1, 2.6, tint="#24584d"), _many("bare trees", "bare tree", 60, 1, 2.2, tint="#2d3444"),
                _many("grass", "grass", 520, 0.8, 1.8, tint="#2f7a5d"), _many("crystals", "crystal", 60, 0.4, 1.5), _put("great mushroom", "glowing mushroom", "0 -55 0 6", tint="#58f0d0"), _put("stone circle", "standing stones", "48 -20 0 1.2", tint="#5f6b78"),
                _put("portal", "portal", "48 -20 -70 0.8 1", tint="#b98cff"), _many("jellies", "jellyfish", 30, 0.6, 1.5, tint="#8fd0ff", on="air", radius=140, low=9, high=26)],
     "spots": [{"name": "The great mushroom", "thing": "great mushroom", "text": "The oldest one. The rest of the forest is said to be its idea."}, {"name": "The stone circle", "thing": "stone circle", "text": "Nine stones, and a door between them that is open at night."}]},
]
SURPRISE = [w["title"] for w in READY]
