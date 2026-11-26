#!/usr/bin/env python3
"""Date-stamped logging utilities for AutoJob (safe on Windows & Linux).

Uses filename-based rotation (`<prefix>-YYYY-MM-DD.log`) instead of live file
renaming (which raises PermissionError on Windows when another reader or
handle holds the active log).
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
BACKUP_DAYS = 30
FILE_DATE_FORMAT = "%Y-%m-%d"


class DateStampedFileHandler(logging.FileHandler):
    """Write logs to `<prefix>-YYYY-MM-DD.log` and prune files older than `backup_days`."""

    def __init__(
        self,
        log_dir: Path | str,
        prefix: str = "autojob",
        backup_days: int = BACKUP_DAYS,
        encoding: str = "utf-8",
    ) -> None:
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.prefix = re.sub(r"[^A-Za-z0-9_.-]+", "_", prefix or "autojob")
        self.backup_days = max(1, int(backup_days))
        self._current_date = self._today()
        filepath = self._path_for_date(self._current_date)
        super().__init__(str(filepath), mode="a", encoding=encoding, delay=False)
        self._prune_old_logs()

    @staticmethod
    def _today() -> date:
        return datetime.now().date()

    def _path_for_date(self, d: date) -> Path:
        return self.log_dir / f"{self.prefix}-{d.strftime(FILE_DATE_FORMAT)}.log"

    def emit(self, record: logging.LogRecord) -> None:
        try:
            today = self._today()
            if today != self._current_date:
                self._rollover_to(today)
        except Exception:
            pass
        super().emit(record)

    def _rollover_to(self, new_date: date) -> None:
        if self.stream:
            try:
                self.stream.flush()
                self.stream.close()
            except OSError:
                pass
            self.stream = None  # type: ignore[assignment]
        self._current_date = new_date
        new_path = self._path_for_date(new_date)
        self.baseFilename = str(new_path.resolve())
        self.stream = self._open()
        self._prune_old_logs()

    def _prune_old_logs(self) -> None:
        cutoff = self._current_date - timedelta(days=self.backup_days)
        pattern = re.compile(rf"^{re.escape(self.prefix)}-(\d{{4}}-\d{{2}}-\d{{2}})\.log$")
        try:
            for item in self.log_dir.iterdir():
                if not item.is_file():
                    continue
                m = pattern.match(item.name)
                if not m:
                    continue
                try:
                    file_dt = datetime.strptime(m.group(1), FILE_DATE_FORMAT).date()
                except ValueError:
                    continue
                if file_dt < cutoff:
                    try:
                        item.unlink()
                    except OSError:
                        pass
        except OSError:
            pass


def get_logger(name: str, log_dir: Path | str | None = None, prefix: str = "autojob", level: int = logging.INFO) -> logging.Logger:
    """Return a configured logger writing date-stamped files without duplicate handlers."""
    logger = logging.getLogger(name)
    logger.setLevel(level)
    if log_dir is not None:
        resolved = Path(log_dir).resolve()
        has_handler = any(
            isinstance(h, DateStampedFileHandler) and Path(h.baseFilename).parent.resolve() == resolved
            for h in logger.handlers
        )
        if not has_handler:
            handler = DateStampedFileHandler(resolved, prefix=prefix)
            handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
            logger.addHandler(handler)
    return logger
