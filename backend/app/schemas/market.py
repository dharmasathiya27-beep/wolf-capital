from pydantic import BaseModel

from backend.app.integrations import AssetDefinition, Snapshot
from backend.app.integrations.schemas import DataMode
from backend.app.schemas.planning import GoalResponse


class AssetSnapshotResponse(Snapshot):
    asset: AssetDefinition
    stale: bool
    indicators: dict[str, object] = {}


class DashboardResponse(BaseModel):
    monthly_budget_gbp: str
    market_mode: DataMode
    ai_enabled: bool
    watchlist_count: int
    goals: list[GoalResponse]
    portfolio_tracking_available: bool
