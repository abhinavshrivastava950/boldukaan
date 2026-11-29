from app.db import Database, iso
from app.engine import Shop


def test_score_reads_bill_and_khata_payments_and_drops_voids_and_reversals():
    shop = Shop(Database(":memory:"))
    for _ in range(2):
        shop.handle("ek Maggi")
        shop.handle("UPI se aa gaye")
        shop.handle("haan")
    assert shop.handle("Ramesh ko reminder bhej diya")["status"] == "done"
    assert shop.handle("Ramesh Kumar ne 150 UPI kiye")["status"] == "asked"
    shop.handle("haan")
    state = shop.state()["features"]["score"]
    assert state["today_points"] == 40
    card = shop.handle("aaj ka score")["card"]
    assert card["type"] == "score.summary" and card["today_points"] == 40 and card["current_streak"] == 1
    shop.handle("galat ho gaya")
    assert shop.state()["features"]["score"]["today_points"] == 0
    shop.handle("galat ho gaya")
    shop.handle("galat ho gaya")
    assert shop.state()["features"]["score"]["today"][1]["progress"] == 1


def test_score_consumes_shop_events_once_and_keeps_ambiguous_reminders_pending():
    shop = Shop(Database(":memory:"))
    first = shop.handle("Sunil ko reminder bhej diya")
    assert first["status"] == "asked" and len(first["actions"]) == 2
    assert not shop.db.q("SELECT id FROM score_events WHERE kind = 'reminder_sent'")
    shop.handle(first["actions"][0]["send"])
    assert len(shop.db.q("SELECT id FROM score_events WHERE kind = 'reminder_sent'")) == 1

    with shop.db.transaction():
        shop.emit("drawer_counted", count_id=1)
        shop.emit("drawer_counted", count_id=1)
        shop.emit("supplier_followed_up", event_id=2)
    assert len(shop.db.q("SELECT id FROM score_events WHERE kind = 'drawer_counted'")) == 1
    assert shop.state()["features"]["score"]["today_points"] == 40
    with shop.db.transaction():
        shop.emit("drawer_counted", count_id=1, reverses_id=1)
    assert shop.state()["features"]["score"]["today_points"] == 20


def test_score_uses_stock_movement_history_and_its_undo():
    shop = Shop(Database(":memory:"))
    pid = shop.products()[0]["id"]
    at = iso(shop.ctx.now())
    movement_id = shop.db.run("INSERT INTO stock_movements (shop_id, product_id, type, qty, created_at)"
                              " VALUES (?, ?, 'stock_in', 3, ?)", (shop.shop_id, pid, at))
    assert shop.state()["features"]["score"]["today_points"] == 20
    shop.db.run("INSERT INTO stock_movements (shop_id, product_id, type, qty, ref_type, ref_id, created_at)"
                " VALUES (?, ?, 'reversal', -3, 'stock_movement', ?, ?)", (shop.shop_id, pid, movement_id, at))
    assert shop.state()["features"]["score"]["today_points"] == 0


def test_confirmed_drawer_count_and_undo_update_score():
    shop = Shop(Database(":memory:"))
    assert shop.handle("galle mein 900 rupaye hai, hisaab milao")["status"] == "asked"
    assert shop.state()["features"]["score"]["today_points"] == 0
    assert shop.handle("haan")["status"] == "done"
    assert shop.state()["features"]["score"]["today_points"] == 20
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.state()["features"]["score"]["today_points"] == 0


def test_score_hindi_summary_and_no_supplier_bridge():
    shop = Shop(Database(":memory:"))
    assert shop.handle("आज का स्कोर।")["card"]["type"] == "score.summary"
    assert shop.handle("supplier ko follow up kar diya")["intent"] != "score.supplier"
    assert not shop.db.q("SELECT id FROM score_events WHERE kind = 'supplier_followed_up'")
