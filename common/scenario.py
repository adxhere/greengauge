"""Find a scenario's data files: plain CSV or gzip-compressed CSV."""
from pathlib import Path


def data_file(folder: Path, name: str) -> Path | None:
    for ext in (".csv", ".csv.gz"):
        p = Path(folder) / (name + ext)
        if p.exists():
            return p
    return None


def is_scenario(folder: Path) -> bool:
    return data_file(folder, "incomer") is not None and data_file(folder, "machines") is not None
