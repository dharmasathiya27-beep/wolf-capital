from typing import cast

from fastapi import Request

from backend.app.database.store import Store


def get_store(request: Request) -> Store:
    return cast(Store, request.app.state.store)
