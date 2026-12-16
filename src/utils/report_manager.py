
import json

from pathlib import Path
from uuid import UUID, uuid4
from datetime import datetime, timezone


class ReportManager:

    def __init__(
        self,
        base_dir: str = "outputs"
    ):

        self.base_dir = Path(base_dir).resolve()

        self.base_dir.mkdir(
            parents=True,
            exist_ok=True
        )

    def save_report(self, report: dict, run_id: UUID | None = None) -> Path:

        report_id = str(run_id) if run_id is not None else uuid4().hex

        path = self.base_dir / f"{report_id}.json"

        payload = {
            "run_id": report_id,

            "created_at": datetime.now(
                timezone.utc
            ).isoformat(),

            "result": report
        }

        with path.open("x", encoding="utf-8") as file:

            json.dump(
                payload,
                file,
                indent=4,
                ensure_ascii=False
            )

        return path
