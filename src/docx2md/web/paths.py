from datetime import datetime
from pathlib import Path


def sanitize_filename(name: str) -> str:
    safe = "".join(c for c in name if c.isalnum() or c in ("_", "-"))
    return safe or "file"


def default_output_dir(input_path: Path, output_root: Path) -> Path:
    name = sanitize_filename(input_path.stem)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = output_root / f"{name}_{timestamp}"
    counter = 2
    while out_dir.exists():
        out_dir = output_root / f"{name}_{timestamp}_{counter}"
        counter += 1
    return out_dir
