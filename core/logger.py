from datetime import datetime
from pathlib import Path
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

        print(line)

        with self.lock:
            with self.log_file.open(
                "a",
                encoding="utf-8",
            ) as file:
                file.write(line + "\n")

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

    def log_execution_completed(
        self,
        total_requests: int,
    ):
        self.info(
            f"All {total_requests} requests "
            f"completed successfully"
        )

        self.info(
            f"Execution completed: "
            f"{total_requests}/{total_requests} requests"
        )

    def log_execution_failed(
        self,
        executed: int,
        total_requests: int,
        successful: int,
        failed: int,
        remaining: int,
    ):
        self.error(
            f"Execution stopped after "
            f"{executed}/{total_requests} requests"
        )

        self.error(
            f"Successful: {successful} | "
            f"Failed: {failed} | "
            f"Remaining: {remaining}"
        )