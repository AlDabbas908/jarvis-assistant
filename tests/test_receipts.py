"""All purchases and messages here are invented."""
from datetime import datetime, timedelta

import pytest

from jarvis.receipts import check, fingerprint, minor, purchases, verified


@pytest.mark.parametrize("text,number,unit,cents", [
    ("Grand total USD 1,234.50", "1234.50", "USD", 123450), ("Total 1.234,50 EUR", "1234.50", "EUR", 123450),
    ("Paid 1 234,50 €", "1234.5", "EUR", 123450), ("Total €1.234,50", "1234.50", "EUR", 123450),
    ("Amount paid JOD 1,234.501", "1234.501", "JOD", 1234501), ("Total 4,059 JD", "4.059", "JOD", 4059),
    ("المجموع ١٬٢٣٤٫٥٠١ د.أ", "1234.501", "JOD", 1234501), ("تم دفع د.ا ٠٫٠٠١", "0.001", "JOD", 1),
    ("Total AED ۱۰٫۵۰", "10.50", "AED", 1050), ("Paid ٢٣٫٩٩ USD", "٢٣٫٩٩", "USD", 2399),
    ("Paid US$42", "42", "USD", 4200), ("Total $9.32 CAD", "9.32", "CAD", 932), ("Total $12.30", "12.30", "USD", 1230),
    ("Total $12.30\nAll amounts in Canadian dollars", "12.30", "CAD", 1230),
    ("Total $7.05\nCurrency: AUD", "7.05", "AUD", 705), ("Paid £1,234", "1234", "GBP", 123400),
    ("Paid 995 JPY", "995", "JPY", 995), ("Total CHF 1’234.90", "1234.90", "CHF", 123490),
    ("Subtotal USD 10.00\nTax USD 1\nTip USD 1.50\nTotal charged USD 12.50", "12.5", "USD", 1250),
    ("Amount paid: 4.001 JOD\nTax: 0.01 JOD", "4.001", "JOD", 4001),
    ("Tip USD 2.15\nTotal including taxes and tips: USD 18.22", "18.22", "USD", 1822),
    ("Amount USD 10\nTax USD 1.50\nTip USD 2\nTotal USD 13.50", "13.50", "USD", 1350),
    ("USD 2.40 tax\nUSD 10 tip\nUSD 20.40 total", "20.40", "USD", 2040),
    ("12.40 USD total\n2.40 USD tax", "12.40", "USD", 1240),
    ("Total 12.40 USD\n4827 is your card", "12.40", "USD", 1240),
])
def test_money_as_it_is_printed(text, number, unit, cents):
    assert verified(text, number, unit) == cents


@pytest.mark.parametrize("text,number,unit", [
    ("Total $12.30\nDelivered to Canada", "12.30", "USD"), ("Total $12.30", "12.30", "CAD"), ("Total ¥100", "100", "JPY"),
    ("Total $12.30\nCurrency: AUD", "12.30", "USD"), ("Paid $15 in Singapore", "15", "USD"),
    ("Total $12.30\nOther amount EUR 10", "12.30", "USD"), ("Total ¥100", "100", "CNY"),
    ("Total $12.30 USD", "12.30", "CAD"), ("Total EUR 9.00", "9", "USD"), ("Paid USD 23.49", "3.49", "USD"),
    ("Total USD 12.34", "12.35", "USD"), ("Total USD 12.34", "12.34", "ZZZ"), ("Total 123.00", "123", "USD"),
    ("Tax USD 3.00\nTip USD 2.00\nTotal USD 20.00", "3", "USD"), ("Subtotal EUR 7.50\nTotal €8", "7.50", "EUR"),
    ("Total USD 10.99\nTotal USD 18.70", "10.99", "USD"), ("Total USD 1.23.456", "123456", "USD"),
    ("You could save USD 20.00", "20.00", "USD"), ("USD 12.00 off\nTotal GBP 7", "12", "USD"),
    ("USD 1.2345", "1.23", "USD"), ("USD 1234.9999", "1234", "USD"), ("Subtotal: 3.14 EUR", "3.14", "EUR"),
    ("Card ending in USD 1234", "1234", "USD"), ("Account number USD 7788", "7788", "USD"), ("Paid USD -3.00", "3.00", "USD"),
    ("Tax amount USD 2.50", "2.50", "USD"), ("You bought all 30", "30", "ALL"), ("Try 12.50", "12.50", "TRY"),
    ("Total 12.40 USD\n4827 is your card", "4827", "USD"), ("USD 3.00 off", "3", "USD"),
    ("Paid 12.40 USD 4827", "4827", "USD"), ("12.40 USD total\n2.40 USD tax", "2.40", "USD"),
    ("Booking fee USD 2", "2", "USD"), ("Available balance USD 10.20", "10.20", "USD"), ("Total before tax USD 3", "3", "USD"),
])
def test_unclear_or_the_wrong_number(text, number, unit):
    assert verified(text, number, unit) is None


@pytest.mark.parametrize("number", ["", "nan", "inf", "-3", "0,0,4", "2.23.3", "12345 67", "2e3", "1.00%", "3" * 1000])
def test_bad_amounts(number):
    assert minor(number, "JOD") is None


def proposal(mid="msg", **kw):
    return {"id": mid, "kind": "receipt", "mine": True, "suspicious": False, "asks": "nothing", "shop": "Example Store",
            "amount": "12.50", "currency": "USD", "order_number": "EX-17", "category": "food", "date": "", **kw}


def layout(n, sender, address, subject, body, shop, amount, currency, kind="receipt", category="other", order=""):
    mid = f"m{n}"
    mail = {"id": mid, "at": datetime(2026, 12, 10, 12), "sender": sender, "address": address, "subject": subject, "body": body}
    return mail, proposal(mid, shop=shop, amount=amount, currency=currency, kind=kind, category=category, order_number=order)


LAYOUTS = [
    layout(1, "Saffron Bites", "orders@saffronbites.test", "Your order is confirmed",
           "Order #A1829\nChicken wrap  JOD 3.500\nFries  JOD 1.250\nSubtotal  JOD 4.750\nDelivery fee  JOD 1.000\nService fee JOD 0.250\nTotal  JOD 6.000\nPaid with card ending in 4471",
           "Saffron Bites", "6.000", "JOD", "order", "food", "A1829"),
    layout(2, "Maplebox", "no-reply@maplebox.test", 'Your Maplebox order of "Desk lamp"',
           "Thank you for your order.\nOrder Total: $34.99\nItem Subtotal: $29.99\nShipping & Handling: $5.00\nTotal Before Tax: $34.99\nEstimated Tax: $0.00\nGrand Total: USD 34.99",
           "Maplebox", "34.99", "USD", "order", "home"),
    layout(3, "Maplebox", "no-reply@maplebox.test", "Your Maplebox order", "Thank you for your order.\nGrand Total: $34.99",
           "Maplebox", "34.99", "USD", "order", "home"),
    layout(4, "Tunely", "no-reply@tunely.test", "Your receipt from Tunely",
           "Tunely Premium Student\n$2.99\nTotal\n$2.99\nDate Dec 10, 2026\nNext charge: Jan 10, 2027\nPayment method Visa ****1111\nAll amounts in USD",
           "Tunely", "2.99", "USD", "renewal", "subscriptions"),
    layout(5, "Pebble Store", "no_reply@email.pebble.test", "Your receipt from Pebble.",
           "RECEIPT\nPebble ID\nBILLED TO Visa .... 4471\nORDER ID MX7H2\nPuzzle Game Coins  USD 4.99\nSubtotal USD 4.99\nTAX USD 0.80\nTOTAL USD 5.79",
           "Pebble Store", "5.79", "USD", "receipt", "games", "MX7H2"),
    layout(6, "Vapour Games", "noreply@vapour.test", "Thank you for your Vapour purchase!",
           "Thank you for your purchase\nStar Farmer: 7.49 USD\nSubtotal (excl. VAT): 7.49 USD\nTax: 0,00 USD\nTotal: 7.49 USD\nConfirmation Number: 28838",
           "Vapour Games", "7.49", "USD", "receipt", "games"),
    layout(7, "Zipp Receipts", "noreply@zipp.test", "Your Thursday morning trip with Zipp",
           "Total JOD 2.85\nThanks for riding\nTrip fare JOD 2.60\nBooking fee JOD 0.25\nPayments\nCash JOD 2.85",
           "Zipp", "2.85", "JOD", "receipt", "travel"),
    layout(8, "Olive Bank", "alerts@olivebank.test", "Card transaction",
           "Your card ending 4471 was used for a purchase of JOD 12.750 at CEDAR MARKET on 10/12/2026. Available balance JOD 210.300",
           "Cedar Market", "12.750", "JOD", "card", "food"),
    layout(9, "Clothly", "hello@clothly.test", "Order confirmation 55821",
           "Thanks for your order\nHoodie £35.00\nDiscount -£5.00\nDelivery Free\nTotal £30.00\nIncl. VAT £5.00", "Clothly", "30.00", "GBP", "order", "clothes", "55821"),
    layout(10, "Clothly", "hello@clothly.test", "Your refund", "We have refunded £30.00 to your original payment method for order 55821.",
           "Clothly", "30.00", "GBP", "refund", "clothes", "55821"),
    layout(11, "مطعم الزيتون", "orders@zaytoun.test", "إيصال طلبك",
           "شكرا لطلبك\nالمجموع الفرعي 5.500 د.أ\nالتوصيل 1.000 د.أ\nالمجموع 6.500 د.أ", "مطعم الزيتون", "6.500", "JOD", "receipt", "food"),
    layout(12, "Hatch 24", "receipts@hatch24.test", "Receipt from Hatch 24",
           "Receipt #1029-3321\nAmount paid $20.00\nDate paid Dec 10, 2026\nPro plan USD 20.00\nTotal $20.00\nAmount paid $20.00",
           "Hatch 24", "20.00", "USD", "receipt", "subscriptions"),
    layout(20, "Clothly", "hello@clothly.test", "50% off everything", "You could save £20.00 this weekend", "Clothly", "20.00", "GBP"),
    layout(21, "Tunely", "no-reply@tunely.test", "Your plan renews soon", "Your plan will renew on 12 Jan for USD 2.99", "Tunely", "2.99", "USD", "renewal"),
    layout(22, "Olive Bank", "alerts@olivebank.test", "Transfer", "Transfer to your own account JOD 100.000", "Olive Bank", "100.000", "JOD", "card"),
    layout(23, "Saffron Bites", "orders@saffronbites.test", "Order", "Total JOD 6.000 paid", "Saffron Bites", "60.000", "JOD"),
]


@pytest.mark.parametrize("mail,p", LAYOUTS, ids=[m["id"] for m, _ in LAYOUTS])
def test_ordinary_layouts(mail, p):
    review = {}
    result = check(mail, p, review=review)
    mid = mail["id"]
    if mid in ("m20", "m21", "m22"):
        assert result is None and not review
    elif mid == "m23":
        assert result == {} and review[fingerprint(mid)]["why"] == "total" and not review[fingerprint(mid)]["amount"]
    else:
        if mid in ("m6", "m11"):
            assert result == {} and review[fingerprint(mid)]["why"] == "sender"
            result = review[fingerprint(mid)]
        else:
            assert not review
        assert result["amount"] == minor(p["amount"], p["currency"]) and result["currency"] == p["currency"]
        assert result["shop"] == p["shop"] and result["day"] == "2026-12-10"
        assert bool(result.get("assumed")) == (mid == "m3")


def event(mid="msg", body="Order #EX-17\nTotal USD 12.50", subject="Your receipt", sender="Example Store", address="receipts@example.com", days=0, **kw):
    mail = {"id": mid, "at": datetime(2026, 12, 5, 10, 50) + timedelta(days=days), "sender": sender, "address": address, "subject": subject, "body": body}
    return check(mail, proposal(mid, **kw))


@pytest.mark.parametrize("subject", ["Your quote", "Pro forma invoice", "Estimated price, see your cart", "Your basket", "You could save 20.00", "20% off everything",
                                     "Special offer", "Complete your purchase", "Transfer between your own accounts", "Upcoming renewal",
                                     "Payment failed", "Trial ending, you will be charged", "Payment due", "Verify your card", "Refund requested"])
def test_not_a_purchase_even_if_the_model_thinks_so(subject):
    assert event(subject=subject, body="Receipt. Total USD 12.50") is None


def test_other_people_fake_and_uncertain_mail_stay_out():
    assert event(mine=False) is None and event(asks="pay") is None and event(suspicious=True) is None
    assert event(address="not-an-address") is None
    assert event(sender="Other Shop", shop="Other Shop") == {}
    assert event(shop="Example Store card 1234") == {}
    assert event(shop="open https://example.com") == {}
    assert event(body="Receipt only in attachment") == {}
    assert event(body="Your receipt. Card ending 4321. Total USD 12.50", order_number="4321")["order"] == ""
    assert event(body="Order #EX-18 Total USD 12.50")["order"] == ""
    assert event()["order"] == fingerprint("ex17")


def test_only_a_charged_renewal():
    assert event(kind="renewal", subject="Subscription renewal") == {}  # inconclusive, never in the total
    assert event(kind="renewal", subject="Receipt", body="Next payment USD 12.50") is None
    assert event(kind="renewal", subject="Your next charge", body="Total USD 12.50\nPayment method: card") is None
    assert event(kind="renewal", subject="Subscription receipt", body="Total USD 12.50\nNext charge USD 20.00")["amount"] == 1250
    assert event(kind="renewal", subject="Subscription receipt", body="Total USD 12.50\nNext charge USD 20.00", amount="20.00") == {}
    paid = event(kind="renewal", subject="Your renewal", body="We charged USD 12.50")
    assert paid["category"] == "subscriptions"
    again = event("again", kind="renewal", days=30, body="Order #EX-17. Paid USD 12.50.\nNext payment USD 14.50.")
    first = event("first", kind="renewal", body="Order #EX-17. Paid USD 12.50.")
    assert len(purchases([first, again])) == 2
    assert not event("trial", kind="renewal", body="You will be charged USD 12.50 when your trial ends.")


@pytest.mark.parametrize("currency", ["", "$", "USD"])
def test_bare_dollars_are_taken_as_us_only_without_a_conflicting_clue(currency):
    got = event(body="Grand total $12.50", currency=currency)
    assert got["currency"] == "USD" and got["amount"] == 1250 and got["assumed"]
    assert event(body="Grand total $12.50\nToronto, Canada", currency=currency) == {}
    assert event(body="Grand total $12.50", currency=currency, address="receipts@ca.example.com") == {}
    assert event(body="Grand total $12.50", currency=currency, address="receipts@example.au.test") == {}
    assert event(body="Grand total $12.50", currency=currency, amount="120.50") == {}


def test_digits_in_a_shop_must_be_in_the_senders_name_and_never_payment_details():
    assert event(shop="Hatch 24", sender="Hatch 24", address="orders@hatch24.test")["shop"] == "Hatch 24"
    assert event(shop="Hatch 24", sender="Hatch", address="orders@hatch24.test", body="Hatch 24. Total USD 12.50") == {}
    assert event(shop="Hatch 24", sender="Hatch 25", address="orders@hatch24.test", body="Hatch 24. Total USD 12.50") == {}
    assert event(shop="Example 4471", sender="Example 4471", body="Card ending 4471. Total USD 12.50") == {}
    assert event(shop="Example 24", sender="Card ending 24", body="Example 24. Total USD 12.50") == {}


def test_total_and_method_without_paid_or_receipt():
    assert event(subject="Your ride", body="Total USD 12.50\nPayment method: wallet")["amount"] == 1250
    assert event(subject="Your ride", body="Total USD 12.50\nCash")["amount"] == 1250
    assert event(subject="Your ride", body="Total USD 12.50") == {}


def test_the_same_purchase_four_ways_and_in_any_order():
    order = event("one", kind="order", subject="Order confirmation")
    receipt = event("two", days=1)
    card = event("three", kind="card", subject="Card purchase", body="You were charged USD 12.50 at Example Store")
    package = event("four", days=3, kind="shipping", subject="Order shipped")
    for events in ([receipt, package, order, card], [card, package, order, receipt, receipt]):
        row, = purchases(events)
        assert row["amount"] == 1250 and row["day"] == "2026-12-05" and len(row["ids"]) == 4
    assert purchases([package]) == []


def test_two_real_equal_purchases_and_two_notices_are_two():
    a, b = event("a"), event("b", body="Order #EX-18, total USD 12.50", order_number="EX-18")
    c, d = (event(mid, kind="card", body="Payment received USD 12.50") for mid in ("c", "d"))
    rows = purchases([a, b, c, d])
    assert len(rows) == 2 and sum(r["amount"] for r in rows) == 2500
    assert len(purchases([event("one", order_number=""), event("two", order_number="")])) == 2
    assert len(purchases([event("one", order_number=""), event("two", kind="card", days=15, order_number="")])) == 2
    assert len(purchases([a, event("c", kind="card", body="Order #EX-18, paid USD 12.50", order_number="EX-18")])) == 2


def test_refund_uses_the_refunded_amount_and_cancellation_is_not_another_refund():
    a = event()
    b = event("b", days=2, kind="refund", subject="Partial refund", body="Order #EX-17. Total USD 12.50. Refunded USD 4.15", amount="4.15")
    c = event("c", days=4, kind="refund", body="Order #EX-17, refunded USD 2.05", amount="2.05")
    cancelled = event("d", days=5, kind="cancelled", subject="Order cancelled", body="Order #EX-17 cancelled", currency="", amount="")
    assert purchases([c, a, b, b])[0]["amount"] == 630
    assert purchases([a, cancelled, b]) == []
    assert purchases([a, event("e", kind="refund", body="Order #EX-17, refunded USD 12.50")]) == []
    assert purchases([a, event("f", kind="refund", days=40, body="Order #EX-17, refunded USD 2.50", amount="2.50")])[0]["amount"] == 1000
    assert purchases([b])[0]["amount"] == -415


def test_orders_do_not_cross_currencies_or_shops():
    euro = event("other", body="Order #EX-17\nTotal EUR 12.50", currency="EUR")
    second = event("shop", shop="Another Shop", body="Another Shop, order #EX-17. Total USD 12.50")
    assert len(purchases([event(), euro, second])) == 3


def test_not_yet_refunded_or_the_wrong_amount():
    assert not event(kind="refund", body="You will be refunded USD 12.50.")
    assert not event(kind="refund", body="Refund pending. USD 12.50.")
    assert event(kind="refund", body="Order #EX-17. Refunded USD 3.50. Original total USD 12.50") == {}
    assert event(kind="receipt", subject="Refund issued", body="You were refunded USD 12.50") is None
    assert not event(kind="refund", subject="Refund policy", body="You can request a refund of USD 12.50.")
    assert not event(kind="refund", body="We will refund USD 12.50.")
    assert not event(kind="cancelled", subject="Order #EX-17 has not been cancelled")
    assert not event(kind="cancelled", subject="Cancellation requested")
