"""Phase 1: supported assets, provenance, watchlist and planning preferences."""

import sqlalchemy as sa
from alembic import op

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("ticker", sa.String(32), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("asset_type", sa.String(16), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("exchange", sa.String(32), nullable=False),
        sa.Column("country", sa.String(64), nullable=False),
    )
    op.create_index("ix_assets_ticker", "assets", ["ticker"], unique=True)
    op.create_index("ix_assets_name", "assets", ["name"])
    op.create_table(
        "app_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("monthly_budget_gbp", sa.Numeric(18, 2), nullable=False),
        sa.Column("allocation", sa.JSON, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "financial_goals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("target_gbp", sa.Numeric(18, 2), nullable=False),
        sa.Column("target_date", sa.Date, nullable=False),
        sa.Column("current_value_gbp", sa.Numeric(18, 2), nullable=False),
        sa.Column("annual_return", sa.Numeric(8, 6), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "watchlist",
        sa.Column("asset_id", sa.String(64), sa.ForeignKey("assets.id"), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "market_snapshots",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("asset_id", sa.String(64), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("period", sa.String(8), nullable=False),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("asset_id", "period", "mode"),
    )
    op.create_index("ix_market_snapshots_asset_id", "market_snapshots", ["asset_id"])
    op.create_table(
        "historical_prices",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("asset_id", sa.String(64), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("open", sa.Numeric(28, 10)),
        sa.Column("high", sa.Numeric(28, 10)),
        sa.Column("low", sa.Numeric(28, 10)),
        sa.Column("close", sa.Numeric(28, 10), nullable=False),
        sa.Column("volume", sa.Numeric(28, 0)),
        sa.Column("source", sa.String(80), nullable=False),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("asset_id", "date", "source", "mode"),
    )
    op.create_index("ix_historical_prices_asset_id", "historical_prices", ["asset_id"])
    op.create_index("ix_historical_prices_date", "historical_prices", ["date"])


def downgrade() -> None:
    for table in (
        "historical_prices",
        "market_snapshots",
        "watchlist",
        "financial_goals",
        "app_settings",
        "assets",
    ):
        op.drop_table(table)
