"""Check a proposed purchase against its own message, then put the news of each purchase together.

Only integer minor units ever go into a sum. The mail, card details, and even the order number itself
stay out of the file. A fingerprint and the time and site of the email are enough to find it again.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from datetime import date, timedelta

from .orders import _host, _site, trust

SORTS = ("food", "clothes", "games", "travel", "subscriptions", "school", "home", "other")
KINDS = ("order", "receipt", "shipping", "card", "renewal", "refund", "cancelled")
THREE = {"JOD", "KWD", "BHD", "OMR", "TND", "IQD", "LYD"}
_WHOLE = set("JPY KRW VND CLP ISK RWF UGX XAF XOF XPF GNF BIF DJF PYG VUV KMF".split())
_CODES = THREE | _WHOLE | set("""
USD EUR GBP AED SAR QAR EGP ILS TRY INR PKR CNY HKD SGD CAD AUD NZD MXN ZAR CHF SEK NOK DKK PLN CZK HUF RON
BGN BDT BRL ARS COP PEN UYU DOP CRC GTQ HNL NIO PAB BOB JMD TTD BBD BZD BSD FJD TWD MYR IDR PHP THB LKR
NPR MVR MAD DZD LBP YER SDG SYP AFN IRR GEL AMD AZN UAH RSD BAM ALL MKD MDL RUB KZT UZS KGS TJS MNT MMK KHR
NGN KES GHS ZMW BWP NAD MUR TZS ETB MZN LRD ANG BMD BND KYD XCD GYD SRD SBD MOP LAK BTN MGA MWK SZL LSL
""".split())
_SIGNS = {"€": "EUR", "£": "GBP", "₹": "INR", "₺": "TRY", "₩": "KRW", "JD": "JOD", "د.ا": "JOD", "د.أ": "JOD",
          "US$": "USD", "CA$": "CAD", "C$": "CAD", "AU$": "AUD", "A$": "AUD", "NZ$": "NZD", "HK$": "HKD", "S$": "SGD", "R$": "BRL"}
_SHARED = {"$": set("USD CAD AUD NZD HKD SGD MXN ARS COP BBD BMD BND BSD BZD CLP DOP FJD GYD JMD KYD LRD NAD SBD SRD TTD TWD XCD".split()),
           "¥": {"JPY", "CNY"}}
_DOLLARS = {"us": "USD", "u.s.": "USD", "american": "USD", "canadian": "CAD", "australian": "AUD",
            "new zealand": "NZD", "singapore": "SGD", "hong kong": "HKD"}
_DOLLAR_NAME = re.compile(r"\b(" + "|".join(map(re.escape, _DOLLARS)) + r") dollars?\b", re.I)
_OTHER_DOLLAR = re.compile(r"\b(?:canad(?:a|ian)|australia[n]?|new zealand|hong kong|singapore|taiwan|mexico|argentina|colombia|chile|"
                           r"bahamas|barbados|belize|bermuda|brunei|cayman islands|fiji|guyana|jamaica|liberia|namibia|suriname|trinidad|zimbabwe|"
                           r"toronto|vancouver|montreal|sydney|melbourne|auckland)\b|[.@](?:ca|au|nz|hk|sg|tw|mx|ar|co|cl|bs|bb|bz|bm|bn|ky|fj|gy|jm|lr|na|sr|tt|zw)\b", re.I)
_TOKEN = "|".join(map(re.escape, sorted(_CODES | _SIGNS.keys() | _SHARED.keys(), key=len, reverse=True)))
_CURRENCY = re.compile(rf"(?<![^\W\d_])(?:{_TOKEN})(?![^\W\d_])", re.I)
_FIGURE = r"[0-9]+(?:[.,][0-9]+|[ '’][0-9]{3}\b)*"
_BEFORE = re.compile(rf"^\s*[:\-−]?\s*({_FIGURE})(?!\w|[.,]\d)")
_AFTER = re.compile(rf"(?<![\w.,])({_FIGURE})\s*$")


def places(code: str) -> int:
    return 3 if code in THREE else 0 if code in _WHOLE else 2


def digits(text: str) -> str:
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text).translate(
        str.maketrans("٫٬\u00a0\u202f", ".,  ", "\u200e\u200f\u061c"))


def minor(number: str, code: str) -> int | None:
    """The separator with exactly three digits after it is a decimal point for dinars, grouping for dollars."""
    if code not in _CODES or len(number) > 24:
        return None
    number = digits(number).strip().replace("’", "'")
    n, fraction = places(code), ""
    p = max(number.rfind("."), number.rfind(","))
    if p >= 0 and 0 < len(number) - p - 1 <= n and number.count(number[p]) == 1:
        number, fraction = number[:p], number[p + 1:]
    if not re.fullmatch(r"\d+|\d{1,3}([,.' ])\d{3}(?:\1\d{3})*", number) or (fraction and not fraction.isdigit()):
        return None
    whole = re.sub(r"\D", "", number)
    if len(whole) > 10:
        return None
    return int(whole + fraction.ljust(n, "0"))


_PART = re.compile(r"\b(?:sub[ -]?total|total before tax|(?:sales )?tax|vat|tips?|gratuity|(?:delivery|service|booking) fee|shipping(?: fee)?|discount|savings?|you (?:could )?save|coupon|balance(?: due)?|due|"
                   r"was|points?|change|ending(?: in)?|last four|last 4|(?:card|account|iban)(?: no| number)?|each|next (?:charge|payment)|original (?:price|charge|total|amount))(?: amount)?\W*$", re.I)
_TOTAL = re.compile(r"\b(?:grand total|total (?:paid|charged|including (?:tax|taxes)(?: and tips?)?)|amount (?:paid|charged)|paid in full|payment received|net paid|final total|الإجمالي|المجموع الكلي)\W*$", re.I)
_PAID = re.compile(r"\b(?:total|paid|charged|debited|purchase(?: of)?|payment(?: of)?|transaction(?: of)?|spent|المجموع|تم دفع|تم خصم)\W*$", re.I)
_RETURNED = re.compile(r"\b(?:refund(?:ed)?|money back|credited|reimbursed|returned|استرداد|تم رد)(?: (?:you|of|amount|total|issued|processed|for|is|was|has been)){0,3}\W*$", re.I)
_SUFFIX = re.compile(r"^[ \t]*(subtotal|tax|vat|tips?|gratuity|off|discount|grand total|total|paid|charged|refunded)\b(?! (?:included|inclusive))", re.I)


def _amounts(text: str, refund: bool, address: str):
    matches = [m for m in _CURRENCY.finditer(text) if m[0].upper() not in ("ALL", "TRY", "MAD", "PEN", "BAM") or m[0].isupper()]
    codes = {_SIGNS.get(m[0].upper(), m[0].upper()) for m in matches}
    codes.update(_DOLLARS[m[1].lower()] for m in _DOLLAR_NAME.finditer(text))
    assume = codes == {"$"} and not _OTHER_DOLLAR.search(address + "\n" + text)
    if assume:
        codes.add("USD")
    for at in matches:
        unit = at[0].upper()
        code = _SIGNS.get(unit, unit)
        if unit in _SHARED:
            named = codes & _SHARED[unit]
            if len(named) != 1:
                continue
            code, = named
        left = text[max(0, at.start() - 80):at.start()]
        right = text[at.end():at.end() + 40]
        after, before = _BEFORE.match(right), _AFTER.search(left)
        if before and after:
            # In "Total 12.50 USD" the number on the next line could be anything, including a card suffix.
            above, below = "\n" in left[before.end(1):], "\n" in right[:after.start(1)]
            if above == below:
                continue
            if above:
                before = None
            else:
                after = None
        if not (m := after or before):
            continue
        ahead = left[:before.start()] if before else left
        ahead = re.sub(rf"(?:\b{code}|[$€£])\s*$", "", ahead.rstrip(), flags=re.I)
        tail = right[after.end():] if after else right
        if re.match(r"^\s*is (?:your |the )?(?:card|account|iban)\b", tail, re.I):
            continue
        if suffix := _SUFFIX.match(tail):
            if suffix[1].lower() == "off" or _PART.search(suffix[1]):
                continue
            if not _TOTAL.search(ahead):
                ahead = suffix[1]
        if _PART.search(ahead) and not _TOTAL.search(ahead):
            continue
        if not refund and (ahead.rstrip().endswith(("-", "−")) or after and re.search("[-−]", after[0][:after.start(1)])):
            continue
        value = minor(m[1], code)
        if not value:
            continue
        if refund and _RETURNED.search(ahead):
            rank = 5
        elif refund and not re.search(r"\b(?:refund|refunded|credit|credited|استرداد|تم رد)\b", ahead, re.I):
            continue
        elif _TOTAL.search(ahead):
            rank = 4
        elif _PAID.search(ahead):
            rank = 3
        elif re.search(r"\bamount\W*$", ahead, re.I):
            rank = 2
        else:
            rank = 1
        yield rank, code, value, assume


def _total(text: str, refund: bool, address: str):
    """Find a single best total in the message, independent of the model's values."""
    found = list(_amounts(digits(text), refund, address))
    best = max((r for r, *_ in found), default=0)
    totals = {(c, v, assumed) for r, c, v, assumed in found if r == best}
    return totals.pop() if len(totals) == 1 else ("", 0, False)


def verified(text: str, amount: str, code: str, *, refund=False, address="") -> int | None:
    """Only a matching amount and currency together on the same total."""
    unit, value, _ = _total(text, refund, address)
    return value if value and unit == code and minor(amount, code) == value else None


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:32]


def name(s: str) -> str:
    return re.sub(r"[\W_]", "", s.casefold())


_NOT_BOUGHT = re.compile(r"\b(?:quotes?|quotations?|estimate|pro[ -]?forma|draft invoice|payment (?:due|request|failed|declined|pending)|unpaid|"
                         r"your (?:cart|basket)|abandoned (?:cart|basket)|complete your (?:order|purchase)|special offer|you (?:could|can) save|"
                         r"upcoming (?:renewal|payment|charge)|(?:renewal|payment|charge) reminder|free trial starts|"
                         r"pre[ -]?authori[sz]ation|temporary hold|transfer(?:red)? (?:to|from|between)|own accounts?|bank transfer|"
                         r"(?:someone|somebody) else|pay now|click (?:here )?to pay|call (?:us )?(?:immediately|to cancel)|verify your (?:card|account))\b", re.I)
_FUTURE = re.compile(r"\b(?:will (?:renew|be (?:charged|debited|refunded|credited))|next (?:payment|charge|renewal)|renews (?:soon|on)|due (?:by|on))\b[^\n]*", re.I)
_OFFER = re.compile(r"\b(?:flash sale|limited time offer|last chance|shop now|buy now|promo code|exclusive offer|save (?:up to )?\d+%|\d+% off)(?!\w)", re.I)
_PURCHASE = re.compile(r"\b(?:receipt|paid|charged|debited|payment (?:received|successful|confirmed|processed)|thank you for (?:your |the )?(?:order|purchase|payment)|"
                       r"order (?:is )?(?:confirmation|confirmed|received|placed)|purchase(?:d| at| of| confirmation| successful)|transaction (?:at|of|successful)|تم الدفع|تم خصم|إيصال|تأكيد الطلب)\b", re.I)
_CHARGE = re.compile(r"\b(?:charged|paid|debited|payment (?:received|successful|processed|confirmed)|تم الدفع|تم خصم)\b", re.I)
_RECEIPT = re.compile(r"\b(?:receipt|إيصال)\b", re.I)
_METHOD = re.compile(r"^[ \t]*(?:(?:payment method|method of payment)\b[ \t:–-]*\w|"
                     r"(?:(?:payments?|paid (?:by|with))[ \t:–-]*)?(?:cash|card|debit|credit|visa|mastercard|نقدا)\b)", re.I | re.M)
_HAS_TOTAL = re.compile(r"\b(?:total|المجموع|الإجمالي)\b", re.I)
_POSSIBLE = re.compile(r"\b(?:invoice|trip|ride|fare|order|booking|transaction|purchase|subscription|renewal|طلب|فاتورة)\b", re.I)
_REFUND = re.compile(r"\b(?:refund(?:ed)?|reimbursed|credited|money back|استرداد|تم رد)\b", re.I)
_CANCEL = re.compile(r"\b(?:cancelled|canceled|cancellation|voided|تم إلغاء)\b", re.I)
_NOT_FINAL = re.compile(r"\b(?:(?:refund|cancellation) (?:policy|request|requested|pending|denied|declined|in progress)|"
                        r"(?:not|never|will|may|might|could|can|won't|hasn't|wasn't) (?:be |been )?(?:refund(?:ed)?|credited|cancel(?:led|ed)?)|"
                        r"(?:request|eligible for|apply for) (?:a )?(?:refund|cancellation))\b", re.I)
_ORDER = re.compile(r"\b(?:order|purchase|booking|طلب)(?:\s*(?:number|no\.?|id|reference|ref))?\s*[:#-]*\s*([\w-]{1,48})\b", re.I)
_PRIVATE = re.compile(r"\b(?:card|account|iban|cvc|pin|password|ending in|routing number|security code|click here|ignore (?:all|previous))\b", re.I)
_SHOP = re.compile(r"[^\W\d_](?:[^\W_]|[ '&.-]){0,47}")
REASONS = {"sender": "I couldn't match the sender to the shop.", "layout": "I couldn't tell if the purchase went through.",
           "shipping": "I found a shipping notice but no purchase to match it to.",
           "shop": "I couldn't verify the shop name.", "total": "I couldn't verify the amount and currency.",
           "unread": "I couldn't read the original receipt."}


def _safe_shop(shop):
    return bool(_SHOP.fullmatch(shop) and not _PRIVATE.search(shop) and not re.search(r"\d(?:[ .-]?\d){3}", shop))


def _merchant(shop, mail, text):
    sender, site = mail["sender"], _site(_host(mail["address"]))
    numbers = re.findall(r"\d+", digits(shop))
    if (_safe_shop(shop) and (not numbers or not _PRIVATE.search(sender) and numbers == re.findall(r"\d+", digits(sender)))
            and (name(shop) in name(sender) or name(shop) in name(text) or name(shop) == name(site))):
        return shop, True
    return next((s for s in (sender, site) if _safe_shop(s) and not re.search(r"\d", s)), "Unknown shop"), False


def check(mail: dict, proposal: dict | None, *, review=None) -> dict | None:
    """None for non-purchases and fakes, {} for the review list. Only verified totals can be confirmed."""
    omitted = proposal is None
    if omitted:
        proposal = {"kind": "receipt", "shop": mail["sender"]}
    elif proposal.get("mine") is not True or proposal.get("asks") != "nothing" or proposal.get("suspicious") is not False:
        return None
    kind, shop = proposal.get("kind"), str(proposal.get("shop", "")).strip()
    who = {"address": mail["address"], "sender": mail["sender"], "company": shop, "asks": "nothing", "suspicious": False}
    confidence = trust(who)
    if confidence == "fake":
        return None
    original = mail["subject"] + "\n" + (mail["body"] or mail.get("preview", ""))
    text = _FUTURE.sub("", original)
    if _NOT_BOUGHT.search(text) or _OFFER.search(mail["subject"]) or re.search(r"\b(?:refund|payment) (?:request(?:ed)?|pending|failed|declined|is pending)\b", text, re.I):
        return None
    receipt = _RECEIPT.search(mail["subject"])
    charged = _CHARGE.search(text)
    if text != original and not (charged or receipt and _CURRENCY.search(text)):
        return None
    receipt = receipt or _HAS_TOTAL.search(text) and _METHOD.search(text)
    if omitted and not ((_PURCHASE.search(text) or _HAS_TOTAL.search(text) or _POSSIBLE.search(text)) and _CURRENCY.search(text) and re.search(r"\d", text)):
        return None
    issue = "sender" if confidence == "unsure" else ""
    if omitted or kind not in KINDS:
        kind, issue = "receipt", "layout"
    if kind == "cancelled":
        if not _CANCEL.search(text) or _NOT_FINAL.search(text) or re.search(r"\b(?:subscription|membership|trial)\b", text, re.I):
            return None
    elif kind == "refund":
        if not _REFUND.search(text) or _NOT_FINAL.search(text):
            return None
    elif kind == "shipping":
        if not re.search(r"\b(?:shipping|shipped|dispatched|delivered|on its way)\b", text, re.I):
            return None
    elif _CANCEL.search(mail["subject"]) or _REFUND.search(mail["subject"]):
        return None
    elif not receipt and (not _PURCHASE.search(text) or not charged and (kind == "renewal" or proposal.get("category") == "subscriptions")):
        issue = "layout"
    shop, matched = _merchant(shop, mail, text)
    if not matched:
        issue = "shop"
    order = name(str(proposal.get("order_number") or ""))
    order = fingerprint(order) if order and any(name(m[1]) == order and (any(c.isdigit() for c in order) or "#" in m[0] or ":" in m[0]) for m in _ORDER.finditer(text)) else ""
    code, amount, assumed = _total(text, kind == "refund", mail["address"]) if mail["body"] else ("", 0, False)
    proposed = str(proposal.get("currency") or "").upper().strip()
    if not omitted and (minor(str(proposal.get("amount") or "").lstrip("-"), code) != amount
                        or proposed != code and not (assumed and proposed in ("", "$"))):
        amount = 0
    if not amount and not (kind == "cancelled" and order):
        if kind == "shipping" and not _CURRENCY.search(text):
            return None
        issue = "total" if mail["body"] else "unread"
    day = mail["at"].date().isoformat()
    when = str(proposal.get("date") or "")
    if when and when in text and re.fullmatch(r"\d{4}-\d\d-\d\d", when) and kind in ("receipt", "order", "renewal", "card"):
        try:
            if timedelta(0) <= mail["at"].date() - date.fromisoformat(when) <= timedelta(days=31):
                day = when
        except ValueError:
            pass
    category = proposal.get("category")
    host = _host(mail["address"])
    message = mail["id"] if re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", mail["id"]) and not mail["id"].isdigit() else ""
    event = {"id": fingerprint(mail["id"]), "email": message, "at": mail["at"].isoformat(), "from": host if not re.search(r"\d", host) else "", "day": day, "shop": shop,
             "kind": kind, "order": order, "amount": amount, "currency": code if amount else "",
             "category": "subscriptions" if kind == "renewal" else category if category in SORTS else "other"}
    if assumed and amount:
        event["assumed"] = True
    if issue or kind == "shipping":
        event["sender"] = fingerprint(mail["address"].strip().lower())
    if issue:
        if review is not None:
            review[event["id"]] = {**event, "why": issue}
        return {}
    return event


def intact(e: dict, *, pending=False) -> bool:
    """Don't display or sum a damaged record after restarting."""
    if (pending or "sender" in e) and not re.fullmatch(r"[a-f0-9]{32}", e["sender"]):
        return False
    if pending and e["why"] not in REASONS:
        return False
    return (e["kind"] in KINDS and e["category"] in SORTS and _safe_shop(e["shop"])
            and re.fullmatch(r"[a-f0-9]{32}", e["id"]) and (not e["order"] or re.fullmatch(r"[a-f0-9]{32}", e["order"]))
            and re.fullmatch(r"[a-z.-]*", e["from"]) and re.fullmatch(r"[a-zA-Z0-9_-]{0,128}", e["email"])
            and type(e["amount"]) is int and (e["amount"] > 0 and e["currency"] in _CODES or (pending or e["kind"] == "cancelled") and not e["amount"] and not e["currency"]))


def can_count(row: dict) -> bool:
    """A voice confirmation can settle ownership, never supply a missing price."""
    return row["why"] in ("sender", "layout", "shipping") and row["amount"] > 0 and bool(row.get("sender"))


def purchases(events: list[dict], *, review=None, confirmed=()) -> list[dict]:
    """Two receipts for the same price can be two purchases. Match different notices one to one.

    A reversal follows the original purchase across months. A credit with no matching purchase stands on its own.
    """
    shops = defaultdict(list)
    seen, adjustments = set(), []
    for e in sorted(events, key=lambda x: (x["at"], x["id"])):
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        if e["kind"] in ("refund", "cancelled"):
            adjustments.append(e)
            continue
        rows = shops[name(e["shop"])]
        same = next((r for r in rows if e["order"] and r["order"] == e["order"] and e["currency"] == r["currency"]
                     and not (e["kind"] == r["kind"] == "renewal" and abs(_apart(e, r)) >= 6)), None)
        if not same:
            same = next((r for r in reversed(rows) if (not e["order"] or not r["order"]) and r["amount"] == e["amount"] and r["currency"] == e["currency"]
                         and e["kind"] not in r["kinds"] and abs(_apart(e, r)) <= 7), None)
        if not same:
            rows.append({**e, "kinds": {e["kind"]}, "ids": [e["id"]], "back": 0})
            continue
        same["ids"].append(e["id"])
        same["kinds"].add(e["kind"])
        if e.get("assumed"):
            same["assumed"] = True
        same["order"] = same["order"] or e["order"]
        same["day"] = min(e["day"], same["day"])
        if e["kind"] in ("receipt", "renewal") or same["kind"] in ("card", "shipping"):
            same.update({k: e[k] for k in ("shop", "amount", "kind", "category", "email", "at", "from")})
    result = []
    for e in adjustments:
        possible = [r for r in shops[name(e["shop"])] if (not e["currency"] or e["currency"] == r["currency"]) and
                    (e["order"] == r["order"] if e["order"] and r["order"] else
                     0 <= _apart(e, r) <= 31 and (e["amount"] == r["amount"] or e["kind"] == "refund" and e["amount"] < r["amount"]))]
        exact = [r for r in possible if e["order"] and r["order"] == e["order"]]
        by_price = [r for r in possible if r["amount"] == e["amount"]]
        matches = exact or by_price or possible
        if len(matches) == 1:
            row, = matches
            row["ids"].append(e["id"])
            if e.get("assumed"):
                row["assumed"] = True
            row["back"] = row["amount"] if e["kind"] == "cancelled" else min(row["amount"], row["back"] + e["amount"])
        elif e["kind"] == "refund":
            result.append({**e, "ids": [e["id"]], "amount": -e["amount"], "back": 0})
    for rows in shops.values():
        for row in rows:
            if row["back"] >= row["amount"]:
                continue
            net = {**row, "amount": row["amount"] - row["back"]}
            if row["kinds"] == {"shipping"} and row["id"] not in confirmed:
                if review is not None:
                    review.append({**net, "why": "shipping"})
            else:
                result.append(net)
    return result


def _apart(e: dict, row: dict) -> int:
    return (date.fromisoformat(e["day"]) - date.fromisoformat(row["day"])).days
