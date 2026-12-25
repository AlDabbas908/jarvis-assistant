"""Designs the workshop (workshop.py) has ready, so that they come up at once. All drawn for him, in the lines of workshop_shapes.py.

Each: how it is asked for, and the design. `takes` is what may be written on it, and is only offered it when there is a place for it.
"""
from __future__ import annotations


def _s(name, value, side="", unit="mm"):
    return {"name": name, "value": value, "unit": unit, "side": side}


def _p(name, shapes, piece="", tone="gold"):
    return {"name": name, "piece": piece, "tone": tone, "shapes": shapes}


READY = [
    {
        "says": r"(?:(?:mobile |cell |smart ?|i)?phones?|iphone) (?:stand|holder|dock|rest)",
        "design": {
            "name": "Phone stand", "about": "It holds a phone leaning back, with a gap for the cable.", "stands": True,
            "sizes": [_s("width", 76, "width"), _s("back height", 92, "height"), _s("lean", 66, unit="degrees"), _s("phone thickness", 13), _s("foot length", 88, "depth"), _s("wall thickness", 5)],
            "parts": [
                _p("Foot", ["box 0 wall_thickness/2 0 size width wall_thickness foot_length corners 12"]),
                _p("Back", ["box 0 1+back_height/2*sin(lean)+wall_thickness/2*cos(lean) foot_length/2-wall_thickness-phone_thickness-4-back_height/2*cos(lean) size width back_height wall_thickness corners 14 around z turn lean-90 0 0"]),
                _p("Brace", ["plate x at 0 0 0 thick wall_thickness*1.6: wall_thickness-1 foot_length/2-wall_thickness-phone_thickness-5, wall_thickness-1 6-foot_length/2, wall_thickness+3 6-foot_length/2, back_height*0.62*sin(lean) foot_length/2-wall_thickness-phone_thickness-4-back_height*0.62*cos(lean)"], tone="pale"),
                _p("Lip", ["box 0 7+wall_thickness/2 foot_length/2-wall_thickness/2 size width-20 12+wall_thickness wall_thickness corners 2.4 around x"], tone="pale"),
                _p("Cable gap", ["cut box 0 wall_thickness+8 foot_length/2-wall_thickness/2 size 15 14 wall_thickness*4 corners 4 around z"], tone="cool"),
            ]}},
    {
        "says": r"(?:(?:coffee|tea|big|small|simple) )?mug(?: with a handle)?",
        "design": {
            "name": "Mug", "about": "A mug with a handle, for pens or a plant. Printed plastic isn't safe for drinks.", "stands": True,
            "sizes": [_s("width", 82), _s("height", 95, "height"), _s("wall thickness", 3), _s("handle size", 30), _s("handle thickness", 11)],
            "parts": [
                _p("Cup", ["smooth lathe y at 0 0 0: 0 width/2-5, 1.5 width/2-2.2, 5 width/2-0.6, 12 width/2, height/2 width/2, height-3 width/2, height-0.8 width/2-0.5, height width/2-1.5",
                           "cut smooth lathe y at 0 0 0: wall_thickness+1 width/2-wall_thickness-7, wall_thickness+2.6 width/2-wall_thickness-2.6, wall_thickness+8 width/2-wall_thickness, height/2 width/2-wall_thickness, height+2 width/2-wall_thickness"]),
                _p("Handle", ["tube handle_thickness/2: width/2-2 height*0.8 0, width/2+handle_size*0.55 height*0.83 0, width/2+handle_size height*0.62 0, width/2+handle_size*0.8 height*0.36 0, width/2-2 height*0.2 0"], tone="pale"),
            ]}},
    {
        "says": r"(?:(?:pens?|pencils?|desk|brush|toothbrush|simple|small|big) )*(?:cup|(?:pens?|pencils?|brush|toothbrush) (?:holder|pot|stand|cup))",
        "design": {
            "name": "Pen cup", "about": "A plain round cup for pens.", "stands": True,
            "sizes": [_s("width", 82, "width"), _s("height", 95, "height"), _s("wall thickness", 3)],
            "parts": [
                _p("Cup", ["smooth lathe y at 0 0 0: 0 width/2-5, 1.5 width/2-2.2, 5 width/2-0.6, 12 width/2, height/2 width/2, height-3 width/2, height-0.8 width/2-0.5, height width/2-1.5",
                           "cut smooth lathe y at 0 0 0: wall_thickness+1 width/2-wall_thickness-7, wall_thickness+2.6 width/2-wall_thickness-2.6, wall_thickness+8 width/2-wall_thickness, height/2 width/2-wall_thickness, height+2 width/2-wall_thickness"]),
            ]}},
    {
        "says": r"(?:(?:small|little|simple|storage|trinket|jewell?ery) )?box(?: with (?:a |its )?lid)?",
        "design": {
            "name": "Box with a lid", "about": "A small box, and a lid that drops in and lifts off.", "stands": True,
            "sizes": [_s("width", 90, "width"), _s("depth", 60, "depth"), _s("height", 45, "height"), _s("wall thickness", 2.4), _s("gap", 0.3)],
            "parts": [
                _p("Box", ["box 0 height/2 0 size width height depth corners 9", "cut box 0 height/2+wall_thickness 0 size width-2*wall_thickness height depth-2*wall_thickness corners 9-wall_thickness"], "Box"),
                _p("Finger notches", ["cut lathe x at 0 height+5 0: -width 13, width 13"], "Box", "cool"),
                _p("Lid", ["box 0 height+wall_thickness/2 0 size width wall_thickness depth corners 9",
                           "box 0 height-2.5 0 size width-2*wall_thickness-2*gap 5.4 depth-2*wall_thickness-2*gap corners 9-wall_thickness-gap",
                           "cut box 0 height-3 0 size width-4*wall_thickness-2*gap 6 depth-4*wall_thickness-2*gap corners 9-2*wall_thickness"], "Lid", "pale"),
            ]}},
    {
        "says": r"(?:(?:small|little|plant|flower|succulent|cactus) )*(?:plant ?pot|flower ?pot|pot|planter)(?: with (?:a |its )?(?:saucer|tray))?",
        "design": {
            "name": "Plant pot", "about": "A ribbed pot with holes in the bottom, and a saucer to catch the water.", "stands": True,
            "sizes": [_s("width", 96, "width"), _s("height", 84, "height"), _s("wall thickness", 3), _s("ribs", 36, unit="count")],
            "parts": [
                _p("Pot", ["lathe y at 0 5 0: 0 width*0.34, height width/2-2", "cut lathe y at 0 5 0: wall_thickness width*0.34-wall_thickness, height+1 width/2-2-wall_thickness",
                           "ring y at 0 5+height-2.5 0 radius width/2-3 thick 2.5"], "Pot"),
                _p("Ribs", ["rod 1.6: width*0.34-0.4 6.6 0, width/2-2.4 height+2 0 repeat ribs around y"], "Pot", "pale"),
                _p("Drain holes", ["cut lathe y at 13 0 0: 0 3.5, 20 3.5 repeat 5 around y"], "Pot", "cool"),
                _p("Saucer", ["lathe y at 0 0 0: 0 width*0.44, 14 width*0.49", "cut lathe y at 0 0 0: 4.7 width*0.44-2.6, 15 width*0.49-2.6"], "Saucer", "cool"),
            ]}},
    {
        "says": r"(?:(?:key|coat|wall|bag|headphones?|headset|towel) )+(?:hook|hanger|holder)|hook(?: for (?:my |the )?(?:wall|keys|coat|bag|headphones?|headset|towel))?",
        "design": {
            "name": "Wall hook", "about": "It goes on the wall with two screws, and holds a coat, a bag or headphones.", "stands": False,
            "sizes": [_s("width", 30, "width"), _s("height", 84, "height"), _s("reach", 46, "depth"), _s("thickness", 8), _s("screw hole", 4.6)],
            "parts": [
                _p("Plate", ["box 0 height/2 2.5 size width height 5 corners 9 around z"]),
                _p("Hook", ["tube thickness/2+1 thickness/2: 0 height*0.52 2, 0 height*0.4 reach*0.3, 0 height*0.22 reach*0.62, 0 height*0.2 reach*0.88, 0 height*0.36 reach-thickness/2"], tone="pale"),
                _p("Screw holes", ["cut lathe z at 0 height*0.86 0: -1 screw_hole/2, 2.2 screw_hole/2, 5.1 screw_hole, 9 screw_hole", "cut lathe z at 0 height*0.13 0: -1 screw_hole/2, 2.2 screw_hole/2, 5.1 screw_hole, 60 screw_hole"], tone="cool"),
            ]}},
    {
        "says": r"(?:name ?(?:tag|plate)|key ?(?:ring|chain)|key ?fob|luggage tag|bag tag)(?: with .+| that says .+| saying .+| for .+)?",
        "takes": "NAME",
        "design": {
            "name": "Name tag", "about": "A tag with raised letters, and a hole for a ring.", "stands": False,
            "sizes": [_s("width", 72, "width"), _s("height", 24, "height"), _s("thickness", 3, "depth"), _s("letter height", 11)],
            "parts": [
                _p("Tag", ["box 0 height/2 0 size width height thickness corners height/2-1 around z", "cut lathe z at height/2-width/2 height/2 0: -thickness 2.8, thickness 2.8"]),
                _p("Letters", ["text front at height/5 height/2 thickness/2 high letter_height thick 2.4: NAME"], tone="pale"),
            ]}},
]
