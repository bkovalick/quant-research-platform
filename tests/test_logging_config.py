import logging
from datetime import date

import utils.logging_config as logging_config
from utils.logging_config import DailyFileHandler


def _record(message):
    return logging.LogRecord("test", logging.INFO, __file__, 1, message, None, None)


def test_same_date_appends_to_one_file(tmp_path):
    for message in ("first run", "second run"):
        handler = DailyFileHandler(tmp_path)
        handler.emit(_record(message))
        handler.close()
    files = list(tmp_path.iterdir())
    assert [f.name for f in files] == [f"{date.today().isoformat()}.log"]
    assert files[0].read_text().splitlines() == ["first run", "second run"]


def test_a_new_date_starts_a_new_file(tmp_path, monkeypatch):
    class FakeDate(date):
        current = date(2026, 12, 23)

        @classmethod
        def today(cls):
            return cls.current

    monkeypatch.setattr(logging_config, "date", FakeDate)
    handler = DailyFileHandler(tmp_path)
    handler.emit(_record("before midnight"))
    FakeDate.current = date(2026, 12, 24)
    handler.emit(_record("after midnight"))
    handler.close()

    assert (tmp_path / "2026-12-23.log").read_text().strip() == "before midnight"
    assert (tmp_path / "2026-12-24.log").read_text().strip() == "after midnight"
