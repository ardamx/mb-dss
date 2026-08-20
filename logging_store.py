import json
from datetime import datetime
from pathlib import Path
from typing import Union

def append_jsonl(path: Union[str, Path], entry: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    entry = dict(entry)
    entry["timestamp"] = datetime.utcnow().isoformat() + "Z"

    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")