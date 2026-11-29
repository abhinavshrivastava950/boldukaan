from urllib.parse import parse_qs, urlsplit

import pytest

from app.features.upi import IncomingPayment, normalize_vpa, parse_incoming_payment, upi_pay_url


@pytest.mark.parametrize(("text", "expected"), [
    ("Rs.150.00 credited to a/c XX1234 by RAMESH KUMAR (UPI Ref No 432100000001)",
     IncomingPayment(15000, "RAMESH KUMAR", reference="432100000001")),
    ("You received ₹150 from Ramesh Kumar", IncomingPayment(15000, "Ramesh Kumar")),
    ("PhonePe: You received ₹1,200.50 from Demo Payer (demopayer@example). UTR: 000000000001",
     IncomingPayment(120050, "Demo Payer", "demopayer@example", "000000000001")),
    ("Google Pay: You received INR 1,20,000.01 from Demo Payer via UPI.",
     IncomingPayment(12000001, "Demo Payer")),
    ("Rs.42.50 received from demo-payer@example to Paytm wallet. UPI Ref: DEMO1000",
     IncomingPayment(4250, vpa="demo-payer@example", reference="DEMO1000")),
    ("BHIM: INR 7 credited to a/c XX1234. Avl Bal: INR 571.10. UPI RRN: 000000000042",
     IncomingPayment(700, reference="000000000042")),
    ("Ramesh ne 150 UPI kiye", IncomingPayment(15000, "Ramesh")),
    ("Ramesh ne ₹12.35 UPI diye", IncomingPayment(1235, "Ramesh")),
    ("रमेश ने डेढ़ सौ यूपीआई किए", IncomingPayment(15000, "रमेश")),
])
def test_incoming_notifications_and_voice(text, expected):
    assert parse_incoming_payment(text) == expected


@pytest.mark.parametrize("text", [
    "Account credited INR 150 by Demo Payer",
    "You received a request for ₹150 from Demo Payer",
    "₹150 debited by UPI",
    "Paytm: ₹150 credited by Demo Payer, payment reversed",
    "You received ₹150 from Demo Payer and ₹200 from Another Payer",
    "You received ₹-150 from Demo Payer",
    "You received ₹0 from Demo Payer",
    "You received ₹1,20 from Demo Payer",
    "You received ₹150.005 from Demo Payer",
    "Ramesh ne -150 UPI kiye",
    "Ramesh ne 100 150 UPI kiye",
])
def test_rejects_non_credits_and_unclear_amounts(text):
    assert parse_incoming_payment(text) is None


def test_vpa_and_exact_payment_uri():
    assert normalize_vpa(" DemoStore@EXAMPLE ") == "demostore@example"
    for invalid in ("store", "store@@example", "store name@example", "store@example?am=1", "store@example."):
        assert normalize_vpa(invalid) is None
    url = urlsplit(upi_pay_url("demostore@example", "Demo & Sons", 10501, "Bill #1"))
    assert (url.scheme, url.netloc) == ("upi", "pay")
    assert parse_qs(url.query) == {
        "pa": ["demostore@example"], "pn": ["Demo & Sons"], "am": ["105.01"],
        "cu": ["INR"], "tn": ["Bill #1"],
    }
    assert "am" not in parse_qs(urlsplit(upi_pay_url("demostore@example", "Demo Store")).query)
    with pytest.raises(ValueError):
        upi_pay_url("demostore@example", "Demo Store", 0)
