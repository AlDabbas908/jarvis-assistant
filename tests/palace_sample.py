"""A memory palace as a model writes one for palace.py, for the tests and for looking at it on his display."""


def _x(name, topic, fact, scene, link, question, answer, accept, why, *shapes):
    return {"name": name, "topic": topic, "fact": fact, "scene": scene, "link": link, "shapes": list(shapes), "question": question, "answer": answer, "accept": accept, "why": why}


ENZYMES = {
    "title": "How enzymes work", "subject": "Biology",
    "rooms": [{"name": "The locksmith's hall", "colour": "#3d5a80"}, {"name": "The furnace", "colour": "#8a3f33"}, {"name": "The kitchen", "colour": "#4b6b4a"}],
    "things": [
        _x("Padlock with teeth", "active site", "The substrate binds to the active site of the enzyme.", "A golden padlock as tall as a door is grinning, with teeth round its keyhole.",
           "The keyhole is the active site. Only what fits between those teeth, the substrate, gets in.", "Where on an enzyme does the substrate bind?", "the active site", ["active site", "at its active site"],
           "Its shape is complementary to the substrate.",
           "box 0 -.3 0 size 1.5 1.2 .6 #e0a526", "tube .12: -.5 .3 0, -.5 .9 0, 0 1.25 0, .5 .9 0, .5 .3 0 #cfd6e4", "ball -.4 .02 .32 size .17 .17 .1 #ffffff", "ball .4 .02 .32 size .17 .17 .1 #ffffff",
           "ball -.4 .02 .41 size .07 .07 .05 #2b1d10", "ball .4 .02 .41 size .07 .07 .05 #2b1d10", "ball 0 -.45 .28 size .45 .26 .08 #5a1420", "box -.27 -.32 .37 size .12 .17 .05 repeat 4 by .18 0 0 #ffffff", "box -.27 -.6 .37 size .12 .15 .05 repeat 4 by .18 0 0 #ffffff"),
        _x("Glove shaking hands", "induced fit", "In induced fit the active site changes shape as the substrate binds.", "An enormous purple glove closes its fingers round a glowing ball, as if it were shaking hands with it.",
           "The glove takes on the shape of what it holds. That is induced fit.", "What is it called when the active site changes shape as the substrate binds?", "induced fit", ["the induced fit model", "induced-fit"],
           "The enzyme moulds itself round the substrate.",
           "box 0 -.35 0 size 1 .7 .4 #8a4bd0", "lathe y at 0 -1.1 0: 0 .5, .3 .42, .42 .42 #f0c23c", "tube .13: -.38 0 0, -.42 .5 .1, -.3 .85 .35 #8a4bd0", "tube .13: -.13 0 0, -.15 .6 .1, -.1 .98 .4 #8a4bd0",
           "tube .13: .13 0 0, .15 .6 .1, .1 .95 .4 #8a4bd0", "tube .13: .38 0 0, .42 .5 .1, .3 .8 .35 #8a4bd0", "tube .14: .45 -.4 0, .85 -.1 .2, .7 .25 .5 #8a4bd0", "ball 0 .35 .5 size .33 .33 .33 #7dfcff glow"),
        _x("Snail on a rocket", "activation energy", "Enzymes lower the activation energy, so the reaction goes faster.", "A fat snail is strapped to a red rocket, roaring under a very low hurdle.",
           "The hurdle is the activation energy. Somebody has lowered it, so even a snail is fast now.", "What do enzymes lower to make a reaction faster?", "the activation energy", ["activation energy", "energy of activation"],
           "With less energy to begin, more collisions succeed.",
           "lathe x at 0 -.2 0: -.8 .22, -.6 .28, .5 .28, .8 .14, .95 0 #d8322a", "ball -1 -.2 0 size .32 .15 .15 #ffb02e glow", "ball -.95 -.2 0 size .2 .09 .09 #fff2b0 glow", "tube .12: -.35 .16 0, 0 .16 0, .4 .2 0, .6 .42 0 #d9c08a",
           "ball -.05 .5 0 size .36 .36 .2 #9b5b2e", "ring z at -.05 .5 .15 radius .2 thick .05 #e8b56b", "tube .03: .6 .45 .05, .7 .75 .1 #d9c08a", "tube .03: .6 .45 -.05, .72 .72 -.1 #d9c08a", "ball .7 .78 .1 size .06 .06 .06 #ffffff", "ball .72 .75 -.1 size .06 .06 .06 #ffffff",
           "rod .05: 1.2 -1 -.5, 1.2 .1 -.5 #ffffff", "rod .05: 1.2 -1 .5, 1.2 .1 .5 #ffffff", "rod .06: 1.2 .05 -.5, 1.2 .05 .5 #2fd0a5"),
        _x("Melting egg king", "denaturation", "Above the optimum temperature the enzyme denatures and its active site loses its shape.", "A fried egg with a crown sits on a burning throne, and it's sagging over the arms.",
           "An egg that is cooked can't be uncooked. The heat has changed its shape for good, and that is denaturation.", "What happens to an enzyme well above its optimum temperature?", "it denatures", ["denatured", "it is denatured", "denaturation"],
           "Heat breaks the bonds that hold the active site in shape.",
           "box 0 -.2 -.3 size 1.2 1.6 .2 #6b3a2a", "box 0 -.65 .1 size 1.3 .3 .9 #6b3a2a", "lathe y at 0 -.45 .1: 0 .75, .06 .8, .1 .6, .13 0 #fbf7ec", "ball 0 -.3 .1 size .32 .25 .32 #ffb81f", "tube .1: .6 -.45 .4, .75 -.7 .5, .7 -1 .5 #fbf7ec",
           "lathe y at 0 -.1 .1: 0 .24, .16 .26 #ffe14d glow", "ball 0 .12 .34 size .05 .08 .05 repeat 6 around y #ff4d6d glow", "lathe y at -.75 -1 .3: 0 .16, .3 .12, .6 0 #ff7a1f glow", "lathe y at .75 -1 .3: 0 .16, .3 .12, .6 0 #ff7a1f glow"),
        _x("Duelling lemons", "effect of pH", "Pepsin works best in the stomach at a pH of about two.", "Two huge lemons with cowboy hats stand back to back, ready to duel.",
           "Lemons are acid, and there are two of them. Pepsin likes a pH of two.", "At about what pH does pepsin work best?", "two", ["pH two", "2", "about two", "pH 2"],
           "The stomach is strongly acidic.",
           "ball -.55 -.1 0 size .42 .55 .42 #f7e02a", "ball .55 -.1 0 size .42 .55 .42 #f7e02a", "lathe y at -.55 .38 0: 0 .6, .05 .6, .06 .28, .35 .24, .4 0 #7a4a24", "lathe y at .55 .38 0: 0 .6, .05 .6, .06 .28, .35 .24, .4 0 #7a4a24",
           "ball -.68 .05 .38 size .07 .09 .05 #22180c", "ball -.42 .05 .38 size .07 .09 .05 #22180c", "ball .42 .05 .38 size .07 .09 .05 #22180c", "ball .68 .05 .38 size .07 .09 .05 #22180c", "tube .06: -.75 -.6 0, -.75 -1 .1 #d0402f", "tube .06: -.35 -.6 0, -.35 -1 .1 #d0402f",
           "tube .06: .35 -.6 0, .35 -1 .1 #2f6bd0", "tube .06: .75 -.6 0, .75 -1 .1 #2f6bd0"),
        _x("Crowded bathtub", "saturation", "At high substrate concentration all the active sites are full, so the rate levels off.", "A bathtub is packed with rubber ducks, and more are queueing up in the air above it.",
           "Every seat in the bath is taken, so more ducks change nothing. The enzyme is saturated.", "Why does the rate level off at a high substrate concentration?", "all the active sites are full", ["the active sites are saturated", "the enzyme is saturated", "every active site is occupied"],
           "Then only more enzyme would make it faster.",
           "smooth lathe y at 0 -.9 0: 0 .6, .15 .85, .55 1, .62 1.06, .66 1 #f4f6fb", "ball -.5 -.1 .3 size .27 .22 .22 repeat 5 around y #ffd21f", "ball -.62 .15 .42 size .15 .15 .15 repeat 5 around y #ffd21f", "ball -.72 .13 .5 size .09 .05 .09 repeat 5 around y #ff7a1f",
           "ball 0 .45 0 size .25 .2 .2 repeat 3 by 0 .5 0 #ffd21f", "ball .16 .68 0 size .14 .14 .14 repeat 3 by 0 .5 0 #ffd21f", "ball .3 .66 0 size .1 .04 .07 repeat 3 by 0 .5 0 #ff7a1f"),
    ],
}
