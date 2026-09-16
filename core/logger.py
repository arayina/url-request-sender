from datetime import datetime
from pathlib import Path
import sys
import threading


class Logger:

    def __init__(self, instance_name: str):
        self.instance_name = instance_name

        self.log_dir = Path("logs")
        self.log_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.log_file = (
            self.log_dir
            / f"{self.instance_name}.log"
        )

        self.lock = threading.Lock()

    def _write(
        self,
        level: str,
        message: str,
    ):
        timestamp = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        line = (
            f"[{timestamp}] "
            f"[{self.instance_name}] "
            f"{level}: "
            f"{message}"
        )

        self._print_safely(line)

        with self.lock:
            with self.log_file.open(
                "a",
                encoding="utf-8",
            ) as file:
                file.write(line + "\n")

    @staticmethod
    def _print_safely(line: str):
        """Print to stdout without letting the
        console encoding break a run.

        Log messages carry non-ASCII characters
        (the arrow in "started →"), and a
        Windows stdout that is redirected to a
        file or pipe falls back to a legacy
        codepage such as cp1252, which cannot
        represent them. An unencodable line is
        downgraded rather than raised: the log
        file below is always written in UTF-8
        and keeps the original text.
        """

        try:
            print(line)

        except UnicodeEncodeError:
            encoding = (
                getattr(sys.stdout, "encoding", None)
                or "utf-8"
            )

            print(
                line.encode(
                    encoding,
                    errors="replace",
                ).decode(
                    encoding,
                    errors="replace",
                )
            )

    def info(self, message: str):
        self._write(
            "INFO",
            message,
        )

    def warning(self, message: str):
        self._write(
            "WARNING",
            message,
        )

    def error(self, message: str):
        self._write(
            "ERROR",
            message,
        )

    def clear(self):
        with self.lock:
            self.log_file.write_text(
                "",
                encoding="utf-8",
            )