from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel


def public(value: Any) -> Any:
    """JSON boundary: never round authoritative decimal money to float."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {key: public(item) for key, item in value.items() if key != "_id"}
    if isinstance(value, (list, tuple)):
        return [public(item) for item in value]
    return value
