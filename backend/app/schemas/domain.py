"""Storage-independent planning records; legacy SQL entities stay migration-only."""

from pydantic import ConfigDict

from backend.app.schemas.planning import GoalCreate


class GoalRecord(GoalCreate):
    model_config = ConfigDict(extra="ignore")
    id: int
