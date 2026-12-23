import logging
import sys
from datetime import date
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parents[2] / "logs"   # <repo>/logs, wherever the process starts
LOG_FORMAT = "%(asctime)s  %(name)-30s  %(levelname)-8s  %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class DailyFileHandler(logging.FileHandler):
    """Appends to logs/<YYYY-MM-DD>.log: one file per date, every run that day adds to it.

    A process that runs past midnight (the API server) moves on to the next date's file.
    """

    def __init__(self, log_dir: Path = LOG_DIR, encoding: str = "utf-8"):
        self._log_dir = Path(log_dir)
        self._log_dir.mkdir(parents=True, exist_ok=True)
        self._date = date.today()
        super().__init__(self._path(self._date), mode="a", encoding=encoding)

    def _path(self, day: date) -> Path:
        return self._log_dir / f"{day.isoformat()}.log"

    def emit(self, record: logging.LogRecord) -> None:
        today = date.today()
        if today != self._date:
            self.acquire()
            try:
                self.close()  # reopens lazily on the next write, at the new path
                self._date = today
                self.baseFilename = str(self._path(today))
            finally:
                self.release()
        super().emit(record)


def setup_logging(level: int = logging.INFO, log_dir: Path = LOG_DIR) -> None:
    """
    Configures the root logger with a daily file handler (INFO+, logs/<date>.log) and a
    console handler (WARNING+). Call once at application startup.
    """
    root = logging.getLogger()
    if root.handlers:
        return  # already configured; avoid duplicate handlers on reload

    root.setLevel(level)

    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

    file_handler = DailyFileHandler(log_dir)
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.WARNING)
    console_handler.setFormatter(formatter)

    root.addHandler(file_handler)
    root.addHandler(console_handler)
