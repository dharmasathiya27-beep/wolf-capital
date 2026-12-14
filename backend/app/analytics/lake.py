"""Atomic Parquet observation partitions and parameterized DuckDB range queries.

Prices are exact decimal strings in Parquet, avoiding implicit float conversion.
Partition names hash asset/source/mode; caller-controlled paths and SQL are never used.
The scheduler must serialize writes across processes sharing the same lake directory.
"""

import hashlib
import json
import os
import tempfile
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from backend.app.integrations.schemas import Snapshot


class ParquetLake:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()

    def _path(self, asset_id: str, source: str, mode: str) -> Path:
        if not asset_id or not source or mode not in {"live", "fixture"}:
            raise ValueError("Asset, source and explicit data mode are required")
        key = json.dumps([asset_id, source, mode], ensure_ascii=True)
        path = self.root / f"{hashlib.sha256(key.encode()).hexdigest()}.parquet"
        # Reject preexisting symlinks escaping the managed dataset directory.
        if path.resolve().parent != self.root:
            raise ValueError("Dataset path escapes the configured lake")
        return path

    def upsert(self, asset_id: str, snapshot: Snapshot) -> dict[str, Any]:
        source, mode = snapshot.quote.source, snapshot.mode
        path = self._path(asset_id, source, mode)
        records = []
        for bar in snapshot.history:
            records.append(
                {
                    "asset_id": asset_id,
                    "source": source,
                    "mode": mode,
                    "date": bar.date,
                    "currency": snapshot.quote.currency,
                    "retrieved_at": snapshot.quote.retrieved_at.isoformat(),
                    "history_basis": snapshot.history_basis,
                    **{
                        field: str(getattr(bar, field)) if getattr(bar, field) is not None else None
                        for field in ("open", "high", "low", "close", "volume")
                    },
                }
            )
        frame = pl.DataFrame(
            records,
            schema_overrides={
                "date": pl.Date,
                **{field: pl.String for field in ("open", "high", "low", "close", "volume")},
            },
        )
        with self._write_lock:
            if path.exists():
                frame = pl.concat([pl.read_parquet(path), frame], how="vertical_relaxed")
            frame = frame.unique(subset=["asset_id", "source", "mode", "date"], keep="last").sort(
                "date"
            )
            fd, temporary_name = tempfile.mkstemp(prefix=".wolf-", suffix=".parquet", dir=self.root)
            os.close(fd)
            try:
                frame.write_parquet(temporary_name, compression="zstd", row_group_size=2048)
                os.replace(temporary_name, path)
            finally:
                Path(temporary_name).unlink(missing_ok=True)
        return {
            "rows": frame.height,
            "path": str(path),
            "mode": mode,
            "price_representation": "exact decimal strings",
        }

    def query(
        self,
        asset_id: str,
        source: str,
        mode: str,
        start: date | None = None,
        end: date | None = None,
    ) -> list[dict[str, Any]]:
        path = self._path(asset_id, source, mode)
        if start and end and start > end:
            raise ValueError("Start date must not follow end date")
        if not path.exists():
            return []
        sql = "SELECT * FROM read_parquet(?) WHERE date >= ? AND date <= ? ORDER BY date"
        with duckdb.connect(":memory:") as connection:
            cursor = connection.execute(sql, [str(path), start or date.min, end or date.max])
            columns = [item[0] for item in cursor.description]
            return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]

    def diagnostics(
        self, asset_id: str, source: str, mode: str, start: date, end: date
    ) -> dict[str, Any]:
        """Measure an actual filtered scan; timings describe this run, not promised speedups."""
        path = self._path(asset_id, source, mode)
        if not path.exists():
            raise ValueError("Dataset has not been written")
        with duckdb.connect(":memory:") as connection:
            total = connection.execute(
                "SELECT count(*) FROM read_parquet(?)", [str(path)]
            ).fetchone()
            params = [str(path), start, end]
            sql = "SELECT date, close FROM read_parquet(?) WHERE date >= ? AND date <= ?"
            plan = connection.execute("EXPLAIN " + sql, params).fetchall()
            began = time.perf_counter()
            rows = connection.execute(sql, params).fetchall()
            elapsed = (time.perf_counter() - began) * 1000
        return {
            "stored_rows": total[0] if total else 0,
            "matched_rows": len(rows),
            "query_milliseconds": round(elapsed, 3),
            "projected_columns": ["date", "close"],
            "query_plan": "\n".join(str(item[-1]) for item in plan),
            "limitations": "Local measured scan only; no universal performance claim.",
        }
