from app import engine
from app.db import Database
from app.engine import Shop


def test_chatter_only_keeps_pending_price_and_skips_the_command_log(monkeypatch):
    shop = Shop(Database(":memory:"))
    noise = "chhotu thaili le aa"
    original_split = engine.split_chatter
    monkeypatch.setattr(engine, "split_chatter",
                        lambda heard: ("", [noise], True) if heard == noise else original_split(heard))
    before = shop.db.one("SELECT COUNT(*) FROM voice_commands")[0]
    ignored = shop.handle(noise)
    assert ignored["reply"]["text"] == "Yeh baat-cheet lagi, kuch nahi likha."
    assert ignored["state"]["pending"] is None
    assert shop.db.one("SELECT COUNT(*) FROM voice_commands")[0] == before

    price = shop.handle("do kilo aloo")
    before = shop.db.one("SELECT COUNT(*) FROM voice_commands")[0]
    ignored = shop.handle(noise)
    assert ignored["filtered"] == [noise] and ignored["events"] == []
    assert ignored["state"]["pending"] == price["state"]["pending"]
    assert shop.db.one("SELECT COUNT(*) FROM voice_commands")[0] == before
    assert shop.handle("30 rupaye kilo")["state"]["pending"]["kind"] == "confirm"


def test_filtered_command_keeps_original_heard_and_replays_fragments(monkeypatch):
    shop = Shop(Database(":memory:"))
    noise, command = "chhotu thaili le aa", "ek Maggi"
    heard = f"{noise}, {command}"
    original_split = engine.split_chatter
    monkeypatch.setattr(engine, "split_chatter",
                        lambda text: (command, [noise], False) if text == heard else original_split(text))
    result = shop.handle(heard, request_id="chatter-review")
    assert result["heard"] == heard and result["filtered"] == [noise]
    assert result["state"]["bill"]["total_paise"] == 1400
    assert shop.handle(heard, request_id="chatter-review") == result
    assert shop.handle("kitna hua")["filtered"] == []
