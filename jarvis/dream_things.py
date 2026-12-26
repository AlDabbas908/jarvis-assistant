"""What Jarvis has ready to put in the worlds he builds (dream.py): trees, rocks, houses, a dragon. All drawn for him from simple shapes, in metres,
standing on y 0 and facing z. dream_world.py says how a line is read. `tint` is the colour a world may change; the one after it is its own."""

THINGS = {
    # growing
    "pine": ("tint #2f5d43", "sway", """
        tube .28 .1: 0 0 0, 0 9 0 | #5a4030
        lathe y at 0 0 0: 1.6 0, 1.5 2.5, 4.4 .7 | tint rough .18
        lathe y at 0 0 0: 3.6 0, 3.5 2, 6.2 .5 | tint rough .18
        lathe y at 0 0 0: 5.5 0, 5.4 1.5, 9.6 0 | tint rough .18"""),
    "oak": ("tint #4f7d3a", "sway", """
        tube .5 .3: 0 0 0, .1 2 0, 0 4 .1 | #5d4633
        tube .22 .1: 0 3 0, 1.4 4.6 .4 | #5d4633
        tube .22 .1: 0 3 0, -1.3 4.8 -.3 | #5d4633
        ball 0 6.2 0 size 2.7 2.1 2.6 | tint rough .5
        ball 1.7 5.1 .5 size 1.7 1.4 1.6 | tint rough .5
        ball -1.6 5.3 -.4 size 1.8 1.4 1.7 | tint rough .5"""),
    "blossom": ("tint #f2a9c4", "sway", """
        tube .34 .2: 0 0 0, .3 1.6 0, -.1 3.4 .2 | #4d3a36
        tube .16 .07: .1 2.2 0, 1.6 4 .5 | #4d3a36
        tube .16 .07: 0 2.5 0, -1.7 4.1 -.3 | #4d3a36
        ball 0 5 0 size 2.1 1.4 2 | tint rough .55
        ball 1.8 4.4 .6 size 1.4 1 1.3 | tint rough .55
        ball -1.8 4.5 -.4 size 1.5 1.1 1.4 | tint rough .55
        cloud 0 3.6 0 size 3 1.6 3 count 50 | tint"""),
    "palm": ("tint #4f8f45", "sway", """
        tube .3 .17: 0 0 0, .5 2.6 0, .7 5.4 0, .4 8 0 | #8a6d4b
        tube .32 .03: .4 8 0, 1.9 8.6 .3, 3.4 7.2 .5 | tint
        tube .32 .03: .4 8 0, -1.1 8.7 .4, -2.6 7.3 .6 | tint
        tube .32 .03: .4 8 0, .6 8.7 1.6, .9 7.3 3 | tint
        tube .32 .03: .4 8 0, .2 8.7 -1.6, .1 7.2 -3 | tint
        tube .32 .03: .4 8 0, 1.5 8.7 -1.1, 2.6 7.3 -2.2 | tint
        tube .32 .03: .4 8 0, -.8 8.6 -1.1, -1.8 7.2 -2 | tint
        ball .4 7.7 0 size .4 .3 .4 | #6d4a2c"""),
    "bare tree": ("tint #4a403a", "sway", """
        tube .34 .16: 0 0 0, .2 2 0, -.1 4.4 .1 | tint
        tube .15 .03: .1 2.6 0, 1.4 4.3 .5, 1.8 6 .3 | tint
        tube .15 .03: 0 3.2 0, -1.3 4.7 -.4, -1.7 6.4 -.8 | tint
        tube .13 .02: -.1 4.3 .1, .2 6 .6, .7 7.4 .5 | tint
        tube .1 .02: -.1 4.3 .1, -.5 6 .9, -.2 7 1.5 | tint"""),
    "cactus": ("tint #5b8a4e", "still", """
        smooth lathe y at 0 0 0: 0 .4, 2 .5, 4 .45, 4.5 0 | tint
        tube .27: .3 1.6 0, 1.2 1.8 0, 1.3 3.2 0 | tint
        tube .24: -.3 2.2 0, -1.1 2.4 0, -1.2 3.4 0 | tint"""),
    "grass": ("tint #6d9a4a", "sway", """
        blades y at 0 .25 0 count 7 from .02 to .35 wide .5 twist 70 | tint
        cloud 0 .3 0 size .45 .35 .45 count 16 | tint"""),
    "flowers": ("tint #e8b23c", "sway", """
        cloud 0 .18 0 size .5 .2 .5 count 22 | #5d8a44
        ball .2 .55 .1 size .12 .08 .12 | tint
        ball -.25 .5 .2 size .11 .08 .11 | tint
        ball .05 .6 -.25 size .12 .08 .12 | tint
        ball -.1 .45 -.05 size .1 .07 .1 | tint"""),
    "reeds": ("tint #8c9a55", "sway", """
        tube .04 .01: 0 0 0, .1 1.2 0, .35 2 .1 | tint
        tube .04 .01: .2 0 .1, .2 1.3 .2, .1 2.3 .4 | tint
        tube .04 .01: -.2 0 .1, -.3 1.1 .1, -.6 1.9 0 | tint
        tube .04 .01: 0 0 -.2, 0 1.4 -.3, -.1 2.4 -.6 | tint"""),
    "mushroom": ("tint #d8553f", "sway", """
        smooth lathe y at 0 0 0: 0 .9, 1.5 .55, 4.4 .5 | #e9dcc4
        smooth lathe y at 0 0 0: 4 2.9, 4.3 3, 5.4 2, 6.1 0 | tint
        lathe y at 0 0 0: 4.02 2.9, 4.3 .5 | #f1e4cb
        ball 1.5 5.2 .8 size .35 .2 .35 | #fff6e4
        ball -1.2 5.4 1 size .4 .22 .4 | #fff6e4
        ball -.3 5.8 -.9 size .3 .2 .3 | #fff6e4"""),
    "glowing mushroom": ("tint #48d9c8", "sway", """
        smooth lathe y at 0 0 0: 0 .7, 1.5 .4, 4.6 .36 | #7f8fb0 glow .12
        smooth lathe y at 0 0 0: 4.2 2.6, 4.5 2.7, 5.6 1.7, 6.2 0 | tint glow .55
        cloud 0 3.6 0 size 2 .8 2 count 18 | tint glow .8"""),
    "vines": ("tint #4d7f46", "sway", """
        tube .09 .03: 0 0 0, .1 -3 .1, 0 -7 0 | tint
        tube .08 .03: .6 0 .2, .6 -2 .2, .8 -5 .3 | tint
        cloud .2 -3 .1 size .5 3 .4 count 46 | tint"""),
    # of stone
    "rock": ("tint #8a8781", "still", "ball 0 .7 0 size 1.6 1.2 1.3 | tint rough .8"),
    "boulders": ("tint #8a8781", "still", """
        ball 0 1.3 0 size 2.3 2 2 | tint rough .8
        ball 2.2 .5 1 size 1.1 .9 1 | tint rough .8
        ball -1.7 .4 1.5 size .9 .7 .8 | tint rough .8"""),
    "crystal": ("tint #86b8ff", "still", """
        lathe y at 0 0 0: -.3 .7, 4.4 .8, 6 0 | tint glow .3 rough .15
        box 1.1 1.5 .3 size .7 3.4 .7 turn 8 20 -22 | tint glow .3
        box -1 1.2 -.2 size .6 2.9 .6 turn -6 40 24 | tint glow .3
        box .2 1 1.1 size .5 2.4 .5 turn 26 10 0 | tint glow .3"""),
    "stone arch": ("tint #a08366", "still", """
        tube 3 2.2: -11 -1 0, -9.5 9 0, -3 16 .5, 4 16 0, 9.5 9 -.5, 11 -1 0 | tint rough .35"""),
    "standing stones": ("tint #8d8f8c", "still", """
        box 6 2.6 0 size 1.3 5.4 1 repeat 9 around y | tint rough .18
        box 5.8 5.7 0 size 1.2 .9 4.4 repeat 9 around y | tint rough .18
        box 0 .5 0 size 2.6 1 1.4 | tint rough .18"""),
    "ruins": ("tint #c9bfa8", "still", """
        box 0 .3 0 size 16 .6 10 | tint
        lathe y at -6 0 4: .6 .9, 1 .7, 7 .62, 7.4 .9 repeat 4 by 4 0 0 | tint
        lathe y at -6 0 -4: .6 .9, 1 .7, 5.2 .6 repeat 2 by 4 0 0 | tint
        lathe y at 6 0 -4: .6 .9, 1 .7, 3 .6 | tint
        box 0 7.9 4 size 14 1 1.7 | tint
        lathe x at 1 1.2 -3: -2 .6, 1.6 .6 | tint"""),
    "pyramid": ("tint #d9b26a", "still", """
        lathe y at 0 0 0: 0 27, .01 27, 31 .01 | tint
        box 0 1.6 21 size 5 4 9 | tint"""),
    # lived in
    "house": ("tint #e6d7bd", "still", """
        box 0 1.7 0 size 6 3.4 5 | tint
        plate z at 0 3.4 0 thick 5.8: -3.7 -.1, 3.7 -.1, 0 2.7 | #a4553d
        box 0 1.1 2.53 size 1.1 2.2 .1 | #5b3d2a
        box -1.9 1.8 2.53 size 1 1 .1 | #ffd98a glow .8
        box 1.9 1.8 2.53 size 1 1 .1 | #ffd98a glow .8
        box 3.03 1.8 0 size .1 1 1.2 | #ffd98a glow .8
        box -1.7 5.4 -1 size .7 2 .7 | #8a7668"""),
    "hut": ("tint #c9a878", "still", """
        lathe y at 0 0 0: 0 2.2, 2.1 2.2 | tint
        lathe y at 0 0 0: 1.8 3.1, 4.6 0 | #9a7a45 rough .1
        box 0 .9 2.18 size .9 1.8 .15 | #ffcf80 glow .6"""),
    "tower": ("tint #b8b0a2", "still", """
        lathe y at 0 0 0: 0 3.4, 2 2.9, 16 2.7, 16.5 3.4, 18 3.4 | tint
        lathe y at 0 0 0: 18 3.9, 25 0 | #4a5f86
        box 2.8 7 0 size .5 1.5 .8 repeat 3 around y | #ffd98a glow .8
        box 2.8 12 0 size .5 1.5 .8 repeat 4 around y | #ffd98a glow .8"""),
    "castle": ("tint #bdb5a8", "still", """
        box 0 4 15 size 30 8 2 | tint
        box 0 4 -15 size 30 8 2 | tint
        box 15 4 0 size 2 8 30 | tint
        box -15 4 0 size 2 8 30 | tint
        lathe y at 15 0 15: 0 3.6, 13 3.2, 13.4 3.8, 15 3.8 repeat 4 around y | tint
        lathe y at 15 0 15: 15 4.2, 23 0 repeat 4 around y | #4a5f86
        box 0 9 -3 size 14 18 12 | tint
        plate z at 0 18 -3 thick 12.8: -7.5 0, 7.5 0, 0 7 | #4a5f86
        lathe y at -7 0 -8: 0 3, 26 2.7, 26.5 3.3, 28 3.3 | tint
        lathe y at -7 0 -8: 28 3.8, 38 0 | #4a5f86
        lathe y at 8 0 -7: 0 2.4, 21 2.2, 21.5 2.8 | tint
        lathe y at 8 0 -7: 21.5 3.2, 30 0 | #4a5f86
        box 0 5.5 15.2 size 8 11 3 | tint
        box 0 3 16.6 size 4 6 .5 | #4b3424
        box -4 11 3.1 size 1.2 2.4 .2 repeat 3 by 4 0 0 | #ffd98a glow .9
        box -4 6 3.1 size 1.2 2.4 .2 repeat 3 by 4 0 0 | #ffd98a glow .9
        ball -7 23 -5 size .8 1.2 .5 | #ffd98a glow .9
        ball 8 17 -4.7 size .7 1 .5 | #ffd98a glow .9"""),
    "temple": ("tint #e9e2d2", "still", """
        box 0 .5 0 size 26 1 16 | tint
        box 0 1.3 0 size 24 .8 14 | tint
        lathe y at -10.5 1.7 6: 0 1, .5 .8, 9 .66, 9.5 1 repeat 7 by 3.5 0 0 | tint
        lathe y at -10.5 1.7 -6: 0 1, .5 .8, 9 .66, 9.5 1 repeat 7 by 3.5 0 0 | tint
        box 0 6 0 size 15 9 7 | tint
        box 0 11.8 0 size 24 1.4 14 | tint
        plate z at 0 12.5 0 thick 14.6: -12.6 0, 12.6 0, 0 4.4 | tint
        box 0 4.4 3.6 size 2.6 5.4 .3 | #ffc56b glow .7"""),
    "pagoda": ("tint #a8342c", "still", """
        box 0 .5 0 size 11 1 11 | #9a958c
        box 0 3 0 size 7 4 7 | tint
        box 0 7.6 0 size 5.6 3.4 5.6 | tint
        box 0 11.8 0 size 4.2 3 4.2 | tint
        lathe y at 0 0 0: 5 6.9, 5.3 6.7, 6.4 3 | #2f3b3a
        lathe y at 0 0 0: 9.3 5.6, 9.6 5.4, 10.6 2.4 | #2f3b3a
        lathe y at 0 0 0: 13.3 4.6, 13.6 4.4, 16 .3, 19 .05 | #2f3b3a
        box 0 2.6 3.55 size 1.8 3 .1 repeat 4 around y | #ffcf80 glow .7
        box 0 7.6 2.85 size 1.6 1.4 .1 repeat 4 around y | #ffcf80 glow .7"""),
    "lighthouse": ("tint #f3efe6", "still", """
        smooth lathe y at 0 0 0: 0 3.4, 8 2.5, 19 1.8 | tint
        lathe y at 0 0 0: 6 2.86, 9.5 2.5 | #c8433a
        lathe y at 0 0 0: 13 2.3, 16 2.08 | #c8433a
        lathe y at 0 0 0: 19 2.7, 19.5 2.7 | #3a3f47
        ball 0 21 0 size 1.3 1.5 1.3 | #fff0b8 glow 1
        lathe y at 0 0 0: 22.6 1.9, 24.4 0 | #c8433a"""),
    "windmill": ("tint #efe6d6", "still", """
        lathe y at 0 0 0: 0 3.6, 10 2.4 | tint
        lathe y at 0 0 0: 10 2.8, 13 0 | #7b4b34
        blades z at 0 10 3 count 4 from .4 to 7.5 wide 1.5 twist 80 | #f4ecdc
        lathe z at 0 10 2: 0 .3, 1.3 .3 | #5b3d2a
        box 0 1.2 3.4 size 1.3 2.4 .3 | #5b3d2a"""),
    "skyscraper": ("tint #2b3346", "still", """
        box 0 32 0 size 15 64 15 | tint
        box 0 67 0 size 9 8 9 | tint
        tube .25 .05: 0 71 0, 0 84 0 | #ff5a4a glow .8
        box 7.55 6 -4.5 size .1 1.6 1.6 repeat 11 by 0 5.4 0 | #ffd27a glow .8
        box 7.55 8.5 1.5 size .1 1.6 1.6 repeat 10 by 0 5.4 0 | #8fd8ff glow .8
        box -7.55 6 3 size .1 1.6 1.6 repeat 11 by 0 5.4 0 | #ffd27a glow .8
        box -7.55 8.5 -3 size .1 1.6 1.6 repeat 10 by 0 5.4 0 | #8fd8ff glow .8
        box -4 7 7.55 size 1.6 1.6 .1 repeat 11 by 0 5.2 0 | #ffd27a glow .8
        box 2.5 9 7.55 size 4 1.2 .1 repeat 10 by 0 5.2 0 | #8fd8ff glow .8
        box 3 7 -7.55 size 4 1.4 .1 repeat 11 by 0 5.2 0 | #ffd27a glow .8"""),
    "neon tower": ("tint #ff3f9e", "still", """
        lathe y at 0 0 0: 0 9, 46 8, 46.5 5, 70 4.4, 71 0 | #1d2233
        ring y at 0 12 0 radius 9 thick .22 | tint glow 1
        ring y at 0 26 0 radius 8.7 thick .22 | tint glow 1
        ring y at 0 46 0 radius 8.3 thick .3 | tint glow 1
        ring y at 0 60 0 radius 4.8 thick .2 | tint glow 1
        box 8.4 22 0 size .3 38 .5 repeat 5 around y | #46e0ff glow .9"""),
    "bridge": ("tint #a39a8c", "still", """
        plate z at 0 0 0 thick 4: -16 0, -16 2, -8 5, 0 6, 8 5, 16 2, 16 0, 12 0, 8 2.6, 0 4.4, -8 2.6, -12 0 | tint
        tube .2: -16 3 1.9, -8 6 1.9, 0 7 1.9, 8 6 1.9, 16 3 1.9 | tint
        tube .2: -16 3 -1.9, -8 6 -1.9, 0 7 -1.9, 8 6 -1.9, 16 3 -1.9 | tint"""),
    "lantern": ("tint #ffc46b", "still", """
        tube .09: 0 0 0, 0 2.6 0 | #3a332c
        lathe y at 0 0 0: 2.6 .3, 3.4 .3 | tint glow 1
        lathe y at 0 0 0: 3.4 .5, 3.8 0 | #3a332c"""),
    "sky lantern": ("tint #ffab4f", "bob", "smooth lathe y at 0 0 0: 0 .7, 1 1.05, 2 1, 2.5 0 | tint glow .75"),
    "campfire": ("tint #ff8a2b", "sway", """
        tube .13: -.8 .1 .2, .8 .2 -.2 | #4b3526
        tube .13: .2 .1 .8, -.2 .25 -.8 | #4b3526
        smooth lathe y at 0 0 0: .1 .5, .6 .45, 1.7 0 | tint glow 1"""),
    # that go somewhere
    "boat": ("tint #8a5a3c", "bob", """
        plate y at 0 .1 0 thick .9: 0 4.2, 1.3 2, 1.4 -2.6, .9 -3.4, -.9 -3.4, -1.4 -2.6, -1.3 2 | tint
        tube .1: 0 .4 0, 0 7.6 0 | #6b4a33
        plate x at 0 0 0 thick .05: 1.2 -.3, 7.3 -.2, 1.3 -3.2 | #f4ecdc
        plate x at 0 0 0 thick .05: 1.4 .3, 6.4 .2, 1.2 3 | #f4ecdc"""),
    "airship": ("tint #c98b4a", "circle", """
        smooth lathe z at 0 7 0: -13 0, -10 3, 0 5, 9 3.6, 13 0 | tint
        box 0 .4 0 size 2.6 2 8 | #5b3d2a
        box 1.35 .8 -2 size .1 .7 .9 repeat 3 by 0 0 2 | #ffd98a glow .9
        box -1.35 .8 -2 size .1 .7 .9 repeat 3 by 0 0 2 | #ffd98a glow .9
        plate x at 0 7 -11 thick .2: -4 -2, 4 -2, 1.5 2, -1.5 2 | #8a4a35
        plate y at 0 7 -11 thick .2: -4 -2, 4 -2, 1.5 2, -1.5 2 | #8a4a35"""),
    "birds": ("tint #2b2f38", "circle", """
        plate y at 0 0 0 thick .05: 0 .5, 1.3 -.1, .2 -.1, 0 -.5, -.2 -.1, -1.3 -.1 | tint
        plate y at 2.2 .5 -1.7 thick .05: 0 .5, 1.3 -.1, .2 -.1, 0 -.5, -.2 -.1, -1.3 -.1 | tint
        plate y at -2.4 .3 -1.8 thick .05: 0 .5, 1.3 -.1, .2 -.1, 0 -.5, -.2 -.1, -1.3 -.1 | tint"""),
    "dragon": ("tint #8f2f2a", "circle", """
        tube 1 1.5: 0 .8 5, 0 .3 2.4, 0 0 -.5 | tint rough .1
        tube 1.5 .15: 0 0 -.5, 0 -.2 -4, .5 .4 -8, 0 1.6 -12 | tint
        smooth lathe z at 0 1.2 5: -.6 .8, .6 1, 2.4 .55, 3 0 | tint
        tube .25 .02: .5 1.9 5, .8 2.8 3.6 | #e9dcc4
        tube .25 .02: -.5 1.9 5, -.8 2.8 3.6 | #e9dcc4
        plate y at 0 .9 0 thick .12: 1 2.4, 5.5 3.4, 11 .2, 8 -.4, 6.5 -2.6, 4.2 -1.4, 2.4 -3, 1 -1.6 | tint
        plate y at 0 .9 0 thick .12: -1 2.4, -5.5 3.4, -11 .2, -8 -.4, -6.5 -2.6, -4.2 -1.4, -2.4 -3, -1 -1.6 | tint
        ball .6 1.6 6.3 size .16 .16 .16 | #ffd34d glow 1
        ball -.6 1.6 6.3 size .16 .16 .16 | #ffd34d glow 1"""),
    "whale": ("tint #4d6f8f", "circle", """
        smooth lathe z at 0 0 0: 9 0, 7.5 2, 3 3, -3 2.3, -8 .7, -9.5 .4 | tint
        plate y at 0 0 -10 thick .3: 0 1.4, 3.4 -1.2, .8 -.6, -.8 -.6, -3.4 -1.2 | tint
        plate y at 0 -1.2 3 thick .3: 2 1, 6 -2, 2.4 -1 | tint
        plate y at 0 -1.2 3 thick .3: -2 1, -6 -2, -2.4 -1 | tint
        ball 0 -1 3 size 2.5 2.2 4.8 | #d6e2ea"""),
    "fish": ("tint #ffb03a", "circle", """
        ball 0 0 0 size .22 .5 .9 | tint
        plate x at 0 0 -1 thick .05: 0 .2, .5 -.5, -.5 -.5 | tint
        ball .7 .6 -1.3 size .22 .5 .9 | tint
        plate x at .7 .6 -2.3 thick .05: 0 .2, .5 -.5, -.5 -.5 | tint
        ball -.8 -.4 -1.6 size .22 .5 .9 | tint
        plate x at -.8 -.4 -2.6 thick .05: 0 .2, .5 -.5, -.5 -.5 | tint"""),
    "turtle": ("tint #6d8a4e", "circle", """
        smooth lathe y at 0 0 0: -.3 0, -.1 1.4, .5 1, .8 0 | tint
        ball 0 .1 1.8 size .35 .32 .5 | #a9b884
        plate y at 0 0 .7 thick .12: 1 .3, 2.8 -.6, 1 -.5 | #a9b884
        plate y at 0 0 .7 thick .12: -1 .3, -2.8 -.6, -1 -.5 | #a9b884"""),
    "jellyfish": ("tint #c08cff", "bob", """
        smooth lathe y at 0 0 0: 0 1.3, .6 1.2, 1.4 0 | tint glow .45
        tube .06 .01: .6 0 0, .8 -1.6 .2, .5 -3.4 0 repeat 7 around y | tint glow .5"""),
    # under the sea
    "coral": ("tint #ff7d6b", "still", """
        tube .3 .12: 0 0 0, .1 1.2 0, .9 2.3 .2 | tint
        tube .3 .12: 0 .4 0, -.5 1.4 .3, -.9 2.6 0 | tint
        tube .25 .1: 0 .6 0, 0 1.7 -.4, .1 2.9 -.6 | tint
        tube .2 .1: .2 1.2 0, .5 1.7 .8, .6 2.3 1.2 | tint
        ball 0 .1 0 size .8 .3 .8 | tint rough .5"""),
    "brain coral": ("tint #d9c06a", "still", "ball 0 .6 0 size 1.7 1.2 1.6 | tint rough .3"),
    "fan coral": ("tint #b65ad1", "sway", """
        tube .12 .05: 0 0 0, 0 1.4 0, 0 3 0 | tint
        tube .09 .03: 0 .6 0, .9 1.6 .05, 1.2 2.7 .1 | tint
        tube .09 .03: 0 .6 0, -.9 1.6 .05, -1.2 2.7 .1 | tint
        tube .07 .02: 0 1.3 0, .5 2.1 0, .6 3 0 | tint
        tube .07 .02: 0 1.3 0, -.5 2.1 0, -.6 3 0 | tint"""),
    "seaweed": ("tint #3f8f5a", "sway", """
        tube .16 .03: 0 0 0, .3 2 .1, -.2 4 0, .2 6.4 .2 | tint
        tube .15 .03: .4 0 .2, .1 1.8 .4, .7 3.6 .3, .3 5.2 .5 | tint
        tube .14 .03: -.4 0 -.1, -.6 1.5 -.2, -.2 3 -.4, -.6 4.4 -.2 | tint"""),
    "shipwreck": ("tint #6b5340", "still", """
        plate y at 0 1.6 0 thick 3.4: 0 14, 3.6 8, 4 -8, 3 -12, -3 -12, -4 -8, -3.6 8 | tint rough .06
        box 0 4.6 -9 size 6 3 5 turn 0 0 6 | tint
        tube .35 .2: 0 3 2, .8 9 2.4, 1.4 15 3 | tint
        tube .2: -3.4 11 2.5, 4.6 12 2.8 | tint
        tube .35: 0 3 -5, 3.6 6.4 -6.4 | tint"""),
    # of other worlds
    "floating rock": ("tint #7c7468", "bob", """
        lathe y at 0 0 0: 0 3, -1.2 2.7, -3.4 1.3, -5.4 0 | tint rough .5
        lathe y at 0 0 0: 0 3, .4 2.6, .5 0 | #6d9a4a rough .1"""),
    "portal": ("tint #6fd6ff", "still", """
        ring z at 0 5 0 radius 4.6 thick .55 | #57607a rough .1
        ring z at 0 5 0 radius 3.9 thick .16 | tint glow 1
        lathe z at 0 5 0: -.05 3.7, .05 3.7 | tint glow .5
        box 0 .4 0 size 7 .8 3 | #57607a"""),
    "rocket": ("tint #e8e8ea", "still", """
        smooth lathe y at 0 0 0: 2 1.5, 6 2.1, 12 1.9, 17 .8, 19 0 | tint
        lathe y at 0 0 0: 13.6 1.6, 16.8 .85 | #d8483a
        plate z at 0 0 0 thick .25: 1.6 6, 4 1, 4 0, 1.4 3 repeat 3 around y | #d8483a
        ball 0 10 1.9 size .8 .8 .3 | #9fe0ff glow .4
        lathe y at 0 0 0: 1 1.3, 2.2 .9 | #4a4f58"""),
    "dome": ("tint #bfe6ff", "still", """
        smooth lathe y at 0 0 0: 0 7, 3 6.6, 5.6 4.4, 7 0 | tint glow .16
        ring y at 0 .3 0 radius 7.1 thick .4 | #e6e8ec
        box 0 1.3 7.4 size 2.6 2.6 3 | #e6e8ec
        box 0 1.2 8.95 size 1.3 2 .1 | #ffcf80 glow .8"""),
    "waterfall": ("tint #d8f0ff", "still", """
        plate z at 0 0 0 thick .5: -2.6 0, 2.6 0, 2 22, -2 22 | tint glow .22
        cloud 0 1 1 size 4 1.6 3 count 60 | #ffffff glow .2"""),
    "snowman": ("tint #ffffff", "still", """
        ball 0 .8 0 size .95 .9 .95 | tint
        ball 0 2 0 size .68 .65 .68 | tint
        ball 0 2.95 0 size .45 .45 .45 | tint
        lathe z at 0 2.95 .4: 0 .09, .6 0 | #ff8a2b
        ball .16 3.08 .4 size .06 .06 .06 | #20242c
        ball -.16 3.08 .4 size .06 .06 .06 | #20242c"""),
}
