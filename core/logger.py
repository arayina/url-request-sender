from datetime import datetime
from pathlib import Path


class Logger:

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = Path(log_dir)

        self.log_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

    def _write(
        self,
        instance_name: str,
        message: str,
    ):
        timestamp = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        line = (
            f"[{timestamp}] "
            f"[{instance_name}] "
            f"{message}"
        )

        print(line)

        log_file = (
            self.log_dir
            / f"{instance_name}.log"
        )

        with log_file.open(
            "a",
            encoding="utf-8",
        ) as file:
            file.write(line + "\n")

    def info(
        self,
        instance_name: str,
        message: str,
    ):
        self._write(
            instance_name,
            f"INFO: {message}",
        )

    def error(
        self,
        instance_name: str,
        message: str,
    ):
        self._write(
            instance_name,
            f"ERROR: {message}",
        )