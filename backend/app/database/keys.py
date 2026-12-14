import hashlib
from datetime import date


def snapshot_key(asset_id: str, period: str, mode: str) -> str:
    return f"{mode}:{asset_id}:{period}"


def history_key(asset_id: str, observation_date: date | str, source: str, mode: str) -> str:
    text = f"{asset_id}|{observation_date}|{source}|{mode}"
    return hashlib.sha256(text.encode()).hexdigest()
