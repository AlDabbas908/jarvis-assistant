"""The things Jarvis can show in 3D without asking a model (solids.py), all drawn for him from simple shapes (solid_shapes.py): nobody else's
model is used. They are the right parts in the right order, made to be clear and not to scale.

Each: how it is asked for, one line about it, how it works part by part (what he says, and the part that lights up), and the parts.
"""
from __future__ import annotations

import math


def _p(name, does, shapes, apart="", move="", tone="gold"):
    return {"name": name, "does": does, "shapes": shapes, "apart": apart, "move": move, "tone": tone}


def _helix(r: float, turns: float, low: float, high: float, start: float = 0, n: int = 36) -> str:
    return ", ".join(f"{r * math.cos(a):.3f} {low + (high - low) * i / (n - 1):.3f} {r * math.sin(a):.3f}" for i in range(n) for a in [start + 2 * math.pi * turns * i / (n - 1)])


def _rungs(r: float, turns: float, low: float, high: float, n: int, half: int) -> list[str]:
    out = []
    for i in range(n):
        a, y = 2 * math.pi * turns * i / (n - 1), low + (high - low) * i / (n - 1)
        c, s = r * math.cos(a), r * math.sin(a)
        out.append(f"rod .022: {c * (1 - half):.3f} {y:.3f} {s * (1 - half):.3f}, {c * -half:.3f} {y:.3f} {s * -half:.3f}")
    return out


def _coil(x: float, r: float, turns: int, low: float, high: float) -> str:
    n = 40
    return "tube .018: " + ", ".join(f"{x + r * math.cos(a):.3f} {low + (high - low) * i / (n - 1):.3f} {r * math.sin(a):.3f}" for i in range(n) for a in [2 * math.pi * turns * i / (n - 1)])


LIBRARY = [
    {
        "title": "Jet engine", "says": r"(?:jet|turbofan|(?:air)?plane|aircraft|turbine) engines?|turbofans?|jet turbines?",
        "about": "A turbofan, the kind on an airliner.",
        "how": [("The fan at the front pulls in air. Most of it goes straight round the outside, and that is most of the push.", "Fan"),
                ("The rest goes into the compressor, where row after row of blades squeezes it until it is very hot.", "Compressor"),
                ("Fuel is sprayed in here and burns the whole time, so the gas swells and rushes back.", "Combustion chamber"),
                ("On its way out it spins the turbine, and that turns the fan and the compressor through the shaft.", "Turbine"),
                ("Then the nozzle narrows, the gas speeds up, and the plane is pushed the other way.", "Nozzle")],
        "parts": [
            _p("Cowling", "guides the air in", ["smooth lathe x at 0 0 0: -1.12 .6, -1.24 .64, -1.2 .7, -.9 .75, -.4 .74, -.05 .66"], "-1.15 0 0"),
            _p("Fan", "pulls the air in", ["smooth lathe x at -.95 0 0: -.3 0, -.24 .07, -.12 .13, 0 .16, .1 .16", "blades x at -.92 0 0 count 22 from .15 to .59 wide .16 twist 34"], "-.62 0 0", "spin x .35"),
            _p("Compressor", "squeezes it", ["blades x at -.55 0 0 count 26 from .16 to .42 wide .07 twist 12", "blades x at -.43 0 0 count 26 from .17 to .39 wide .07 twist 12", "blades x at -.31 0 0 count 26 from .18 to .36 wide .06 twist 12",
                                             "blades x at -.2 0 0 count 26 from .19 to .33 wide .06 twist 12", "lathe x at 0 0 0: -.6 .15, -.14 .2"], "-.2 0 0", "spin x .6"),
            _p("Combustion chamber", "burns the fuel", ["smooth lathe x at 0 0 0: -.06 .28, .03 .36, .2 .37, .34 .28", "tube .045: -.02 .28 0, .1 .3 0, .24 .29 0 repeat 12 around x", "cloud .15 0 0 size .16 .33 .33 count 500"], ".08 0 0", "", "hot"),
            _p("Turbine", "turns the fan", ["blades x at .43 0 0 count 30 from .16 to .32 wide .07 twist -14", "blades x at .55 0 0 count 30 from .16 to .37 wide .08 twist -14", "blades x at .68 0 0 count 30 from .15 to .42 wide .09 twist -14", "lathe x at 0 0 0: .38 .16, .74 .14"], ".42 0 0", "spin x .6"),
            _p("Nozzle", "pushes the plane", ["smooth lathe x at 0 0 0: .76 .47, .95 .44, 1.15 .33", "smooth lathe x at 0 0 0: .8 .16, 1 .13, 1.25 0"], ".78 0 0"),
            _p("Shaft", "joins turbine and fan", ["lathe x at 0 0 0: -.98 .05, .78 .05"], "0 -.78 0", "spin x .35", "pale"),
        ],
    },
    {
        "title": "Heart", "says": r"(?:human )?hearts?(?: beats?)?|(?:human )?heart valves?",
        "about": "A human heart, seen from the front, so its left side is on your right.",
        "how": [("Blood that has given up its oxygen comes back through the vena cava into the right atrium.", "Right atrium"),
                ("It drops into the right ventricle, which pushes it out to the lungs.", "Right ventricle"),
                ("From the lungs it returns, full of oxygen, to the left atrium.", "Left atrium"),
                ("Then the left ventricle, which has the thickest wall, squeezes hardest of all.", "Left ventricle"),
                ("That sends it up through the aorta and round the whole body.", "Aorta")],
        "parts": [
            _p("Right atrium", "takes in used blood", ["ball -.4 .3 .1 size .27 .32 .27"], "-.6 .16 0", "beat .05 1.1 .5", "cool"),
            _p("Left atrium", "takes in fresh blood", ["ball .24 .36 -.2 size .32 .25 .24"], ".52 .3 -.2", "beat .05 1.1 .5"),
            _p("Right ventricle", "pumps to the lungs", ["smooth lathe y at -.17 0 .2: -.62 0, -.5 .17, -.25 .31, 0 .35, .14 .27, .2 .1"], "-.42 -.3 .25", "beat .07 1.1", "cool"),
            _p("Left ventricle", "pumps to the body", ["smooth lathe y at .2 0 0: -.86 0, -.74 .16, -.45 .35, -.1 .42, .1 .33, .18 .12", "smooth lathe y at .2 0 0: -.66 0, -.55 .1, -.35 .2, -.1 .24, .08 .16"], ".48 -.3 0", "beat .08 1.1"),
            _p("Valves", "stop it flowing back", ["ring y at -.2 .17 .16 radius .15 thick .022", "ring y at .2 .16 -.06 radius .16 thick .022", "blades y at -.2 .15 .16 count 3 from .01 to .14 wide .08 twist 20", "blades y at .2 .14 -.06 count 2 from .01 to .15 wide .1 twist 20"], "0 .04 .75", "beat .06 1.1 .25", "pale"),
            _p("Aorta", "carries it to the body", ["tube .115: .08 .16 .02, .05 .5 .05, -.05 .8 .02, .12 .98 -.08, .36 .86 -.2, .42 .5 -.32, .42 -.1 -.38", "tube .05: -.02 .9 0, -.08 1.2 .02", "tube .045: .12 .98 -.08, .14 1.25 -.08", "tube .045: .26 .95 -.14, .36 1.2 -.14"], ".05 .5 0"),
            _p("Pulmonary artery", "carries it to the lungs", ["tube .1: -.14 .16 .26, -.02 .45 .27, .1 .62 .1, .36 .66 -.05, .62 .6 -.08", "tube .07: .08 .62 .1, -.2 .62 -.12, -.55 .58 -.14"], ".12 .28 .55", "", "cool"),
            _p("Vena cava", "brings it back", ["tube .1: -.42 1.1 -.02, -.43 .75 0, -.42 .45 .06", "tube .11: -.4 .08 .02, -.42 -.3 -.08, -.4 -.72 -.1"], "-.85 .3 0", "", "cool"),
        ],
    },
    {
        "title": "Car engine", "says": r"(?:car|petrol|gasoline|combustion|internal combustion|four[- ]stroke|piston|diesel) engines?|pistons?|engine cylinders?|v ?8s?(?: engines?)?",
        "about": "One cylinder of a petrol engine. A car usually has four of these, taking turns.",
        "how": [("On the way down, the piston sucks in air and petrol through the open inlet valve.", "Inlet valve"),
                ("Coming back up with both valves shut, it squeezes them into almost nothing.", "Piston"),
                ("The spark plug lights it, and the burst drives the piston down. That is the only stroke that gives power.", "Spark plug"),
                ("The connecting rod turns that push into a turn of the crankshaft, which goes on to the wheels.", "Crankshaft"),
                ("Then the piston rises again and clears the smoke out through the exhaust valve.", "Exhaust valve")],
        "parts": [
            _p("Cylinder", "keeps the piston straight", ["lathe y at 0 0 0: -.2 .36, .86 .36, .86 .42, -.2 .42, -.2 .36"], "0 0 -1"),
            _p("Piston", "is pushed by the burst", ["lathe y at 0 .38 0: -.17 .33, .13 .33, .17 .3, .17 0", "ring y at 0 .44 0 radius .335 thick .012", "ring y at 0 .38 0 radius .335 thick .012", "lathe z at 0 .3 0: -.3 .05, .3 .05"], "0 .06 .95", "slide y .24 .4", "hot"),
            _p("Connecting rod", "joins it to the crank", ["rod .05 .065: 0 .3 0, 0 -.52 0", "ring z at 0 -.58 0 radius .12 thick .035", "ring z at 0 .3 0 radius .075 thick .025"], "-.95 0 .5", "slide y .24 .4; swing z 17 .4 .25 at 0 .3 0"),
            _p("Crankshaft", "turns the wheels", ["lathe z at 0 -.82 0: -.85 .09, -.2 .09", "lathe z at 0 -.82 0: .2 .09, .85 .09", "lathe z at 0 -.58 0: -.18 .075, .18 .075", "box 0 -.8 -.19 size .22 .62 .07", "box 0 -.8 .19 size .22 .62 .07"], "0 -.5 0", "spin z -.4 at 0 -.82 0", "pale"),
            _p("Inlet valve", "lets air and petrol in", ["lathe y at -.17 0 0: .86 .14, .9 .12, .96 .025, 1.38 .025, 1.38 .07, 1.42 .07", "tube .1: -.24 1.02 0, -.45 1.08 0, -.75 1.22 0"], "-.6 .42 0", "slide y .035 .2 .5", "cool"),
            _p("Exhaust valve", "lets the smoke out", ["lathe y at .17 0 0: .86 .14, .9 .12, .96 .025, 1.38 .025, 1.38 .07, 1.42 .07", "tube .1: .24 1.02 0, .45 1.08 0, .75 1.22 0"], ".6 .42 0", "slide y .035 .2"),
            _p("Spark plug", "lights it", ["lathe y at 0 0 0: .84 .018, .92 .04, 1.02 .055, 1.08 .075, 1.16 .075, 1.18 .045, 1.5 .035, 1.52 .02", "cloud 0 .8 0 size .07 .05 .07 count 70"], "0 .8 0", "", "hot"),
        ],
    },
    {
        "title": "Electric motor", "says": r"(?:electric|dc|d c) motors?|motors?",
        "about": "A simple direct current motor.",
        "how": [("Current comes in through the brushes, which rub against a split ring.", "Brushes"),
                ("The commutator is that ring. It turns with the coil and swaps the current over every half turn.", "Commutator"),
                ("The current makes the coil a magnet, so the magnets on either side push one edge up and the other down.", "Coil"),
                ("That is a turning force, and the shaft carries it out to whatever needs turning.", "Shaft")],
        "parts": [
            _p("North pole", "pulls and pushes the coil", ["plate z at -.78 0 0 thick 1: -.22 -.5, .1 -.5, .25 -.3, .32 0, .25 .3, .1 .5, -.22 .5"], "-.75 0 0", "", "hot"),
            _p("South pole", "does the opposite", ["plate z at .78 0 0 thick 1: .22 -.5, -.1 -.5, -.25 -.3, -.32 0, -.25 .3, -.1 .5, .22 .5"], ".75 0 0", "", "cool"),
            _p("Coil", "becomes a magnet", ["rod .018: -.34 0 -.5, .34 0 -.5, .34 0 .5, -.34 0 .5, -.34 0 -.5", "rod .018: -.34 .04 -.46, .34 .04 -.46, .34 .04 .46, -.34 .04 .46, -.34 .04 -.46", "rod .018: -.34 -.04 -.46, .34 -.04 -.46, .34 -.04 .46, -.34 -.04 .46, -.34 -.04 -.46", "box 0 0 0 size .56 .13 .8"], "0 .55 0", "spin z .25"),
            _p("Commutator", "swaps the current", ["lathe z at 0 0 .74: -.1 .12, .1 .12", "line: -.12 0 .64, -.12 0 .84 repeat 2 around z", "line: -.12 .02 .64, -.12 .02 .84 repeat 2 around z"], "0 0 .42", "spin z .25"),
            _p("Brushes", "bring the current in", ["box -.18 0 .74 size .11 .09 .14", "box .18 0 .74 size .11 .09 .14", "tube .014: -.23 0 .74, -.42 -.1 .8, -.5 -.6 .85", "tube .014: .23 0 .74, .42 -.1 .8, .5 -.6 .85"], "0 -.45 .5", "", "pale"),
            _p("Shaft", "carries the turning out", ["lathe z at 0 0 0: -1.15 0, -1.15 .035, 1.05 .035, 1.05 0"], "0 -.7 0", "spin z .25", "pale"),
        ],
    },
    {
        "title": "Rocket", "says": r"(?:space |moon |multi ?stage |two[- ]stage |liquid[- ]fuel(?:l?ed)? )?rockets?(?: engines?| ships?)?|spaceships?",
        "about": "A two-stage rocket that burns liquid fuel.",
        "how": [("Most of a rocket is tank. One holds fuel, and the other holds oxygen, as there is none to burn it with in space.", "Oxygen tank"),
                ("The engines burn the two and throw the gas down, so the rocket is thrown up. It needs no air to push against.", "Engines"),
                ("When the first stage is empty it is dropped, because carrying dead weight wastes fuel.", "Fuel tank"),
                ("The second stage lights, and does the rest of the way to orbit.", "Second stage"),
                ("The nose opens like a shell once the air is gone, and lets the satellite out.", "Nose cone")],
        "parts": [
            _p("Nose cone", "shields the load", ["smooth lathe y at 0 0 0: 1.02 .21, 1.2 .21, 1.4 .15, 1.56 .05, 1.6 0"], "0 .85 0", "", "pale"),
            _p("Satellite", "what it is all for", ["box 0 1.12 0 size .15 .2 .15", "plate z at 0 1.12 0 thick .01: -.18 -.05, .18 -.05, .18 .05, -.18 .05", "ring y at 0 1.25 0 radius .06 thick .012"], "0 .6 0", "", "cool"),
            _p("Second stage", "goes on to orbit", ["lathe y at 0 0 0: .62 .2, 1 .2", "smooth lathe y at 0 0 0: .66 0, .7 .14, .82 .17, .94 .14, .98 0", "smooth lathe y at 0 0 0: .4 .12, .5 .08, .6 .035"], "0 .32 0"),
            _p("Oxygen tank", "to burn the fuel with", ["lathe y at 0 0 0: -.18 .22, .36 .22", "smooth lathe y at 0 0 0: -.16 0, -.1 .16, .1 .2, .28 .16, .34 0"], "0 -.02 0", "", "cool"),
            _p("Fuel tank", "what it burns", ["lathe y at 0 0 0: -.92 .22, -.18 .22", "smooth lathe y at 0 0 0: -.9 0, -.84 .16, -.5 .2, -.28 .16, -.2 0"], "0 -.3 0"),
            _p("Fins", "keep it straight", ["plate z at 0 0 0 thick .015: .22 -1.15, .46 -1.3, .46 -1.12, .22 -.75 repeat 4 around y"], ".6 -.45 0", "", "pale"),
            _p("Engines", "throw the gas down", ["lathe y at 0 0 0: -1.12 .22, -.92 .22", "smooth lathe y at .11 0 0: -1.34 .09, -1.24 .065, -1.14 .03 repeat 5 around y", "smooth lathe y at 0 0 0: -1.34 .09, -1.24 .065, -1.14 .03"], "0 -.62 0", "", "hot"),
            _p("Flame", "hot gas", ["cloud 0 -1.6 0 size .15 .3 .15 count 700", "smooth lathe y at 0 0 0: -1.95 0, -1.7 .1, -1.45 .16, -1.36 .14"], "0 -.75 0", "beat .05 2.5", "hot"),
        ],
    },
    {
        "title": "Space station", "says": r"(?:the )?(?:international )?space stations?|(?:the )?i ?s ?s",
        "about": "The International Space Station, much simplified. It goes round the Earth about every ninety minutes.",
        "how": [("The crew live and work in these modules, in air like ours, seven of them most of the time.", "Modules"),
                ("The big wings turn to follow the Sun and make its electricity.", "Solar wings"),
                ("The radiators do the opposite. They get rid of heat, which has no air to escape into.", "Radiators"),
                ("The truss is the backbone that holds everything together, over a hundred metres long.", "Truss"),
                ("People and food arrive in a capsule, which docks and stays as the way home.", "Capsule")],
        "parts": [
            _p("Truss", "the backbone", ["box 0 0 0 size 2.5 .09 .09", "line: -1.25 -.045 .045, -1.15 .045 .045, -1.05 -.045 .045 repeat 12 by .21 0 0", "line: -1.25 -.045 -.045, -1.15 .045 -.045, -1.05 -.045 -.045 repeat 12 by .21 0 0"], "0 .1 0", "", "pale"),
            _p("Solar wings", "make electricity", ["box -1.12 .5 0 size .24 .8 .012", "box -1.12 -.5 0 size .24 .8 .012", "box -.8 .5 0 size .24 .8 .012", "box -.8 -.5 0 size .24 .8 .012", "box 1.12 .5 0 size .24 .8 .012", "box 1.12 -.5 0 size .24 .8 .012", "box .8 .5 0 size .24 .8 .012", "box .8 -.5 0 size .24 .8 .012",
                                                "line: -1.24 .14 0, -1 .14 0 repeat 10 by 0 .08 0", "line: -.92 .14 0, -.68 .14 0 repeat 10 by 0 .08 0", "line: 1 .14 0, 1.24 .14 0 repeat 10 by 0 .08 0", "line: .68 .14 0, .92 .14 0 repeat 10 by 0 .08 0"], "0 0 -.75", "swing y 12 .06"),
            _p("Modules", "where the crew live", ["lathe z at 0 -.16 0: -.75 .07, -.7 .11, -.3 .11, -.26 .07", "lathe z at 0 -.16 0: -.26 .07, -.22 .11, .16 .11, .2 .07", "lathe z at 0 -.16 0: .2 .07, .24 .12, .62 .12, .66 .07", "lathe x at 0 -.16 .42: -.62 .07, -.58 .11, -.16 .11, -.12 .07", "lathe x at 0 -.16 .42: .12 .07, .16 .11, .56 .11, .6 .07"], "0 -.45 .2"),
            _p("Radiators", "get rid of heat", ["plate y at -.32 .02 -.3 thick .012: -.12 -.3, .12 -.3, .12 .3, -.12 .3", "plate y at .32 .02 -.3 thick .012: -.12 -.3, .12 -.3, .12 .3, -.12 .3", "line: -.44 .02 -.55, -.2 .02 -.55 repeat 6 by 0 0 .1", "line: .2 .02 -.55, .44 .02 -.55 repeat 6 by 0 0 .1"], "0 .5 -.3", "", "cool"),
            _p("Robot arm", "catches and moves things", ["rod .018: .1 0 .1, .25 .3 .2, .5 .22 .5, .56 .1 .55", "ball .25 .3 .2 size .035 .035 .035", "ball .5 .22 .5 size .035 .035 .035"], ".2 .55 .35", "", "pale"),
            _p("Capsule", "the way home", ["lathe z at 0 -.16 0: .7 .06, .76 .1, .9 .1, 1.02 .05, 1.03 0"], "0 -.45 .7", "", "hot"),
        ],
    },
    {
        "title": "DNA", "says": r"(?:a )?(?:d ?n ?a|double helix)(?: (?:molecules?|strands?|helix|double helix))?",
        "about": "A short piece of DNA. All of what is in one of your cells would be about two metres long.",
        "how": [("Two long backbones of sugar and phosphate wind round each other. That is the double helix.", "First backbone"),
                ("They run in opposite directions, so each is the other's mirror.", "Second backbone"),
                ("Between them are the bases, in pairs. A only ever goes with T, and C with G.", "Bases"),
                ("So if the two halves are pulled apart, each has all it takes to build the other again. That is how it is copied.", "Partner bases")],
        "parts": [
            _p("First backbone", "sugar and phosphate", ["tube .045: " + _helix(.4, 1.8, -1.2, 1.2)], "-.62 0 0", "spin y .06"),
            _p("Second backbone", "runs the other way", ["tube .045: " + _helix(.4, 1.8, -1.2, 1.2, math.pi)], ".62 0 0", "spin y .06", "cool"),
            _p("Bases", "A, T, C and G", _rungs(.4, 1.8, -1.12, 1.12, 12, 0), "-.62 0 0", "spin y .06", "hot"),
            _p("Partner bases", "always the same match", _rungs(.4, 1.8, -1.12, 1.12, 12, 1), ".62 0 0", "spin y .06", "pale"),
        ],
    },
    {
        "title": "Wind turbine", "says": r"(?:wind )?turbines?|wind ?mills?",
        "about": "A wind turbine. The big ones are taller than most buildings in Amman.",
        "how": [("The blades are shaped like wings, so wind going past them pulls them round.", "Blades"),
                ("That turns slowly, so the gearbox trades strength for speed.", "Gearbox"),
                ("The generator spins magnets past coils of wire, and that makes the electricity.", "Generator"),
                ("The tower holds it up where the wind is stronger and steadier.", "Tower")],
        "parts": [
            _p("Blades", "are pulled round by the wind", ["plate z at 0 .75 .42 thick .02: 0 .06, .07 .16, .05 .5, .015 1, -.015 1, -.03 .5, -.04 .16", "plate z at 0 .75 .42 thick .02: -.052 -.03, -.174 -.019, -.458 -.207, -.874 -.487, -.859 -.513, -.418 -.276, -.119 -.115",
                                                         "plate z at 0 .75 .42 thick .02: .052 -.03, .104 -.141, .408 -.293, .859 -.513, .874 -.487, .448 -.224, .159 -.045", "smooth lathe z at 0 .75 .42: -.08 .09, .04 .085, .14 .04, .17 0"], "0 0 .8", "spin z -.12 at 0 .75 0"),
            _p("Gearbox", "makes it turn faster", ["lathe z at 0 .75 .2: -.07 .09, .07 .09", "blades z at 0 .75 .2 count 20 from .07 to .11 wide .12 twist 0", "lathe z at 0 .75 0: .12 .025, .4 .025"], "0 .42 .3", "spin z -.12 at 0 .75 0", "hot"),
            _p("Generator", "makes the electricity", ["lathe z at 0 .75 -.12: -.13 0, -.13 .1, .13 .1, .13 0", "ring z at 0 .75 -.12 radius .11 thick .02", "ring z at 0 .75 -.2 radius .11 thick .02", "ring z at 0 .75 -.04 radius .11 thick .02"], "0 .42 -.3", "", "cool"),
            _p("Housing", "keeps the weather out", ["box 0 .75 0 size .28 .28 .72"], "0 -.0 -.95"),
            _p("Tower", "lifts it into the wind", ["lathe y at 0 0 0: -1.25 .13, .6 .07", "ring y at 0 -1.25 0 radius .22 thick .03", "ring y at 0 -.35 0 radius .1 thick .01"], "0 -.35 0", "", "pale"),
        ],
    },
    {
        "title": "Eye", "says": r"(?:human )?eyes?(?:balls?)?",
        "about": "A human eye, looking to your left.",
        "how": [("Light comes in through the cornea, the clear window at the front, which does most of the bending.", "Cornea"),
                ("The iris is the coloured part. It opens in the dark and closes in the light.", "Iris"),
                ("The lens does the fine focusing, by changing shape.", "Lens"),
                ("The picture lands upside down on the retina, where millions of cells turn it into signals.", "Retina"),
                ("The optic nerve takes those to the brain, which turns it the right way up.", "Optic nerve")],
        "parts": [
            _p("Cornea", "the clear window", ["smooth lathe x at 0 0 0: -1.06 0, -1.03 .16, -.93 .32, -.8 .43"], "-.95 0 0", "", "cool"),
            _p("Iris", "opens and closes", ["lathe x at 0 0 0: -.8 .16, -.78 .42", "blades x at -.79 0 0 count 60 from .17 to .41 wide .01 twist 0", "ring x at -.8 0 0 radius .16 thick .012"], "-.55 0 0", "", "hot"),
            _p("Lens", "focuses", ["smooth lathe x at -.64 0 0: -.12 0, -.09 .16, 0 .29, .1 .17, .15 0"], "-.2 0 0", "", "pale"),
            _p("White of the eye", "the tough outside", ["smooth lathe x at 0 0 0: -.8 .44, -.62 .65, -.3 .85, 0 .9, .35 .83, .65 .62, .84 .32, .9 .1"], ".35 0 0"),
            _p("Retina", "turns light into signals", ["smooth lathe x at 0 0 0: -.1 .8, .2 .78, .5 .62, .72 .36, .8 .1", "cloud .35 0 0 size .44 .76 .76 count 500"], ".95 0 0", "", "hot"),
            _p("Optic nerve", "takes them to the brain", ["tube .1 .085: .84 0 0, 1.1 -.03 0, 1.35 -.12 0, 1.5 -.2 0", "tube .02: .84 .03 0, .74 .2 .1, .55 .5 .2", "tube .02: .84 -.03 0, .74 -.25 -.1, .5 -.55 -.15"], "1.05 0 0"),
        ],
    },
    {
        "title": "Inside the Earth", "says": r"(?:the )?(?:inside (?:of )?(?:the )?earth|earth'?s? (?:layers|core|mantle|crust|structure)|layers of the earth|structure of the earth)",
        "about": "The Earth, layer by layer. It is about 6,370 kilometres to the middle.",
        "how": [("We live on the crust, which is thinner than the skin of an apple beside the rest.", "Crust"),
                ("Under it is the mantle, rock so hot that it creeps, a few centimetres a year, and carries the continents with it.", "Mantle"),
                ("The outer core is liquid iron. Its swirling makes the Earth's magnetic field.", "Outer core"),
                ("In the middle is a ball of iron as hot as the surface of the Sun, kept solid by the weight above it.", "Inner core")],
        "parts": [
            _p("Crust", "what we live on", ["ball 0 0 0 size 1 1 1", "cloud 0 0 0 size 1 1 1 count 700"], "-1.5 0 0", "spin y .03"),
            _p("Mantle", "slow, hot rock", ["ball 0 0 0 size .94 .94 .94"], "-.2 0 0", "spin y .03", "hot"),
            _p("Outer core", "liquid iron", ["ball 0 0 0 size .55 .55 .55", "cloud 0 0 0 size .5 .5 .5 count 600"], "1.05 0 0", "spin y .07", "pale"),
            _p("Inner core", "solid iron", ["ball 0 0 0 size .2 .2 .2"], "1.95 0 0", "spin y .05", "hot"),
        ],
    },
]
