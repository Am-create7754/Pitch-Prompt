"""The API's handle on the published all-format database. `combine` publishes a new
`cricket_<stamp>.duckdb` and swaps the CURRENT pointer; this reopens on the next request
after a swap, so a daily sync never needs a server restart (and never has to replace a
file the server holds open)."""

from __future__ import annotations

from pathlib import Path

import duckdb

from ipl_intelligence.matchcentre.build import current_db


class WorldDataNotReady(RuntimeError):
    pass


class WorldDatabase:
    def __init__(self, out_root: Path) -> None:
        self.out_root = out_root
        self._path: Path | None = None
        self._con: duckdb.DuckDBPyConnection | None = None

    def connection(self) -> duckdb.DuckDBPyConnection:
        path = current_db(self.out_root)
        if not path.exists():
            raise WorldDataNotReady(
                "The international match dataset isn't built yet -- run `python -m ipl_intelligence.matchcentre build --download`.")
        if self._con is None or path != self._path:
            if self._con is not None:
                self._con.close()
            self._con = duckdb.connect(str(path), read_only=True)
            self._con.execute("SET enable_progress_bar = false")
            self._path = path
        return self._con

    def close(self) -> None:
        if self._con is not None:
            self._con.close()
            self._con = None
