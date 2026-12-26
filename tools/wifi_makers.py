"""Makes jarvis/wifi_makers.txt: who made a device, by the first half of its hardware address, from the public list the IEEE keeps.

    curl -o oui.csv https://standards-oui.ieee.org/oui/oui.csv
    python tools/wifi_makers.py oui.csv

Only makers found in homes are kept. A line is: name | what it surely is, or nothing | the first halves, six digits each, in a row.
"""
import csv
import re
import sys
from pathlib import Path

# (the name to say, what it is if that is all they make, how the IEEE's list has it). The first that fits counts.
MAKERS = (
    ("Sony", "PlayStation", r"sony interactive"), ("Nintendo", "Nintendo console", r"nintendo"), ("Valve", "games computer", r"valve corp"),
    ("Apple", "", r"apple,? inc"), ("Samsung", "", r"samsung electronics"), ("Google", "", r"google"), ("Amazon", "", r"amazon technologies"), ("Microsoft", "", r"microsoft"),
    ("Huawei", "", r"huawei"), ("Honor", "phone", r"honor device"), ("Xiaomi", "", r"xiaomi"), ("Oppo", "phone", r"oppo mobile"), ("Vivo", "phone", r"vivo mobile"), ("OnePlus", "phone", r"oneplus"),
    ("Realme", "phone", r"realme"), ("Motorola", "phone", r"motorola mobility"), ("Nokia", "phone", r"hmd global"), ("Tecno", "phone", r"tecno mobile"), ("Infinix", "phone", r"infinix"), ("Itel", "phone", r"itel mobile"),
    ("Nothing", "phone", r"nothing technology"), ("Fairphone", "phone", r"fairphone"), ("HTC", "phone", r"htc corp"), ("TCL", "", r"^tcl |^tct mobile"),
    ("LG", "", r"^lg (?:electronics|innotek)"), ("Sony", "", r"^sony"), ("Panasonic", "", r"^panasonic"), ("Philips", "", r"^philips"), ("Sharp", "", r"^sharp corp"), ("Toshiba", "", r"^toshiba"),
    ("Hisense", "", r"hisense"), ("Vizio", "TV", r"^vizio"), ("Skyworth", "", r"skyworth"), ("Roku", "TV player", r"^roku"),
    ("Sonos", "speaker", r"^sonos"), ("Bose", "speaker", r"^bose"), ("Harman", "speaker", r"^harman"), ("Bang & Olufsen", "speaker", r"bang (?:&|and) olufsen"), ("Denon", "speaker", r"^denon|^d&m holdings"),
    ("Epson", "printer", r"seiko epson"), ("Canon", "printer", r"^canon inc"), ("Brother", "printer", r"^brother indust"), ("HP", "", r"^hp inc|^hewlett packard$"), ("Lexmark", "printer", r"^lexmark"),
    ("Dell", "computer", r"^dell"), ("Lenovo", "computer", r"^lenovo|^lcfc"), ("Acer", "computer", r"^acer"), ("MSI", "computer", r"^micro-star"), ("Gigabyte", "computer", r"^giga-?byte"), ("ASRock", "computer", r"^asrock"),
    ("Intel", "computer", r"^intel corp"), ("Asus", "", r"^asustek"), ("Raspberry Pi", "Raspberry Pi", r"^raspberry pi"), ("Synology", "storage box", r"^synology"), ("QNAP", "storage box", r"^qnap"),
    ("Meta", "headset", r"^oculus|^meta platforms|^facebook"), ("Garmin", "watch", r"^garmin"), ("Fitbit", "watch", r"^fitbit"),
    ("Philips Hue", "smart light", r"^signify"), ("Tuya", "smart home gadget", r"^tuya"), ("Espressif", "smart home gadget", r"^espressif"), ("Shelly", "smart home gadget", r"^shelly|^allterco"),
    ("Broadlink", "smart home gadget", r"broadlink"), ("Ecobee", "thermostat", r"^ecobee"), ("Nest", "smart home gadget", r"^nest labs"), ("Midea", "smart home gadget", r"midea"), ("Gree", "air conditioner", r"^gree "), ("Haier", "smart home gadget", r"haier"),
    ("iRobot", "robot vacuum", r"^irobot"), ("Roborock", "robot vacuum", r"roborock"), ("Dreame", "robot vacuum", r"^dreame"),
    ("Hikvision", "camera", r"hikvision"), ("Dahua", "camera", r"dahua tech"), ("Ring", "camera", r"^ring llc"), ("Arlo", "camera", r"^arlo"), ("Wyze", "camera", r"^wyze"), ("Ezviz", "camera", r"ezviz"), ("Reolink", "camera", r"reolink"),
    ("TP-Link", "", r"^tp-link"), ("Netgear", "", r"^netgear"), ("D-Link", "", r"^d-?link"), ("Linksys", "", r"^linksys|^cisco-linksys"), ("Belkin", "", r"^belkin"), ("Eero", "Wi-Fi box", r"^eero"), ("Ubiquiti", "Wi-Fi box", r"^ubiquiti"),
    ("Zyxel", "Wi-Fi box", r"^zyxel"), ("AVM", "Wi-Fi box", r"^avm "), ("ZTE", "", r"^zte corp"), ("MikroTik", "Wi-Fi box", r"^mikrotik|^routerboard"), ("Tenda", "Wi-Fi box", r"^tenda"),
)


def main(source: str):
    found: dict[int, set[str]] = {}
    with open(source, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            name = row["Organization Name"].strip()
            n = next((n for n, m in enumerate(MAKERS) if re.search(m[2], name, re.I)), None)
            if n is not None:
                found.setdefault(n, set()).add(row["Assignment"].strip().lower())
    for n, m in enumerate(MAKERS):
        if n not in found:
            print("nobody is called", m[2])
    out = Path(__file__).parents[1] / "jarvis" / "wifi_makers.txt"
    out.write_text("".join(f"{MAKERS[n][0]}|{MAKERS[n][1]}|{''.join(sorted(found[n]))}\n" for n in sorted(found)), encoding="utf-8", newline="\n")
    print(sum(map(len, found.values())), "in", out.stat().st_size, "bytes")


if __name__ == "__main__":
    main(sys.argv[1])
