"""Stage the files used by the public news site."""

import argparse
import json
import re
import shutil
from pathlib import Path


def stage(root: Path, destination: Path, revision: str) -> int:
    index = Path("data/index.json")
    days = json.loads((root / index).read_text(encoding="utf-8"))
    if not isinstance(days, list) or not days or any(
        not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)
        for day in days
    ):
        raise ValueError("News index must contain a nonempty list of dates")
    reports = [Path(f"data/{day}.json") for day in dict.fromkeys(days)]
    periods = [Path(f"data/periods/{days}.json") for days in (7, 30, 365)]
    for report in [*reports, *periods]:
        payload = json.loads((root / report).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ValueError(f"{report} must contain an items array")

    for relative in [Path("index.html"), index, *reports, *periods]:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / relative, target)
    (destination / "release.json").write_text(
        json.dumps({"commit": revision}) + "\n", encoding="utf-8"
    )
    return len(reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("revision")
    args = parser.parse_args()
    count = stage(Path(__file__).resolve().parents[1], args.destination, args.revision)
    print(f"Staged {count} indexed reports and the three period views")
