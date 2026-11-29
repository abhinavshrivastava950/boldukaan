from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.features.upi import (
    IncomingPayment, OpenBill, PaymentTargets, StatementEntry, find_payment_targets,
    is_duplicate_reference, parse_incoming_payment, parse_statement_csv, reconcile_statement,
)


def test_payer_and_bill_candidates_keep_ambiguity_visible():
    customers = [
        {"id": 1, "name": "Sunil Sharma"},
        {"id": 2, "name": "Sunil Verma", "name_hi": "सुनील वर्मा"},
    ]
    bills = [OpenBill("b1", 15000, 1), OpenBill("b2", 14000, 2), OpenBill("b3", 15000)]
    assert find_payment_targets(IncomingPayment(15000, "Sunil"), customers, bills) == PaymentTargets(
        (1, 2), ("b1", "b3"),
    )
    assert find_payment_targets(IncomingPayment(15000, "Suniil Sharama"), customers, bills) == PaymentTargets(
        (1,), ("b1", "b3"),
    )
    assert find_payment_targets(IncomingPayment(14000, "सुनील वर्मा"), customers, bills) == PaymentTargets(
        (2,), ("b2",), (2,),
    )
    assert find_payment_targets(IncomingPayment(14000, "Sunil Patel"), customers, bills) == PaymentTargets((), ())
    assert find_payment_targets(IncomingPayment(14000), customers, bills) == PaymentTargets((), ("b2",))


def test_only_full_saved_identity_is_exact_and_conflicting_identifiers_require_choice():
    customers = [{"id": 1, "name": "Ramesh Kumar", "upi_id": "demo-payer@example"},
                 {"id": 2, "name": "Sunil Verma", "phone": "+919000000000"}]
    assert find_payment_targets(IncomingPayment(14000, "Ramesh"), customers, []).exact_customer_ids == ()
    assert find_payment_targets(IncomingPayment(14000, "Ramesh Kumaar"), customers, []).exact_customer_ids == ()
    assert find_payment_targets(IncomingPayment(14000, "  ramesh KUMAR "), customers, []).exact_customer_ids == (1,)
    assert find_payment_targets(IncomingPayment(14000, vpa="Demo-Payer@Example"), customers, []).exact_customer_ids == (1,)
    assert find_payment_targets(IncomingPayment(14000, "Ramesh Kumar", phone="9000000000"), customers, []).exact_customer_ids == (1, 2)


def test_duplicate_sms_reference_is_detected_even_if_text_changes():
    first = parse_incoming_payment("You received ₹150 from Demo Payer. UPI Ref: DEMO0001")
    retried = parse_incoming_payment("Paytm: ₹150 received from Demo. UPI Ref: demo0001")
    assert first is not None and retried is not None
    assert is_duplicate_reference(retried, [first.reference])
    assert not is_duplicate_reference(retried, ["DEMO0002"])
    assert not is_duplicate_reference(IncomingPayment(15000, "Demo"), [""])


def test_sample_statement_matches_book_entries_and_reports_both_missing_sides():
    sample = Path(__file__).resolve().parents[2] / "samples" / "upi_statement_sample.csv"
    statement = parse_statement_csv(sample.read_text(encoding="utf-8"))
    assert [row.amount_paise for row in statement] == [15000, 4250, 9125]
    books = [
        StatementEntry("ledger:1", 15000, datetime.fromisoformat("2026-11-29T04:30:00Z"), "demo0001"),
        StatementEntry("bill:2", 4250, datetime.fromisoformat("2026-11-29T11:00:00")),
        StatementEntry("bill:3", 1625, datetime.fromisoformat("2026-11-29T12:00:00")),
    ]
    result = reconcile_statement(statement, books)
    assert result.matched == ((statement[0], books[0]), (statement[1], books[1]))
    assert result.statement_only == (statement[2],)
    assert result.books_only == (books[2],)


@pytest.mark.parametrize("row", [
    "2026-11-29T10:00:00,0,DEMO0001",
    "2026-11-29T10:00:00,12.005,DEMO0001",
    "2026-11-29,12,DEMO0001",
    "2026-11-29T10:00:00,12",
])
def test_statement_reports_bad_row_number(row):
    with pytest.raises(ValueError, match="CSV line 2"):
        parse_statement_csv(f"\ufefftimestamp,amount,reference\n{row}\n")


def test_reconciliation_requires_one_to_one_and_never_overrides_conflicting_references():
    now = datetime.fromisoformat("2026-11-29T10:00:00+05:30")
    statement = [
        StatementEntry("s1", 15000, now),
        StatementEntry("s2", 15000, now),
        StatementEntry("s3", 4250, now, "DEMO0003"),
        StatementEntry("s4", 9100, now, "DEMO0004"),
        StatementEntry("s5", 9100, now, "DEMO0004"),
        StatementEntry("s6", 1234, now),
        StatementEntry("s7", 1200, now, "DEMO0007"),
    ]
    books = [
        StatementEntry("ledger:1", 15000, now),
        StatementEntry("ledger:2", 4500, now, "DEMO0003"),
        StatementEntry("ledger:3", 4250, now),
        StatementEntry("ledger:4", 9100, now, "DEMO0004"),
        StatementEntry("ledger:5", 1234, now + timedelta(minutes=20)),
        StatementEntry("ledger:6", 1200, now, "DEMO0008"),
    ]
    result = reconcile_statement(statement, books, window=timedelta(minutes=10))
    assert result.matched == ()
    assert result.statement_only == tuple(statement)
    assert result.books_only == tuple(books)
