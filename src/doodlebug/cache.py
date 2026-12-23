"""The per-user keyword cache: one SQLite file, content-addressed, outside every project (DD5).

Vector entries (float16 chunk vectors, a "done" row per (blob, member path)) are keyed by the model
and chunking settings in ``vec_key``; they are written one (blob, path) per transaction, so a
half-written blob never reads as done.

Keyword entries are keyed by (blob id, tokenizer version). BM25's corpus statistics are computed per
query in SQL over the current set of tests, so there is no stored snapshot to go stale. A cache
that cannot be written (read-only directory, locked, unwritable location) never blocks a query:
new entries go to a connection-local overlay and the answer says so.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
import time
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from doodlebug import versions

BUSY_TIMEOUT = 0.2  # seconds; a lock not had in this time means "answer without writing"
CHILD_BUSY_TIMEOUT = 30.0  # seconds a background build or a training waits for a lock
_busy_floor = 0.0  # the least any open waits, set for the length of a training (``busy_floor``)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS blob_terms (
    tokver INTEGER NOT NULL, term TEXT NOT NULL, blob TEXT NOT NULL, tf INTEGER NOT NULL,
    PRIMARY KEY (tokver, term, blob)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS blob_len (
    blob TEXT NOT NULL, tokver INTEGER NOT NULL, len INTEGER NOT NULL,
    PRIMARY KEY (blob, tokver)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS vec_key (
    id INTEGER PRIMARY KEY, repo TEXT NOT NULL, revision TEXT NOT NULL, chunking TEXT NOT NULL,
    device TEXT NOT NULL, dtype TEXT NOT NULL, vformat INTEGER NOT NULL,
    UNIQUE (repo, revision, chunking, device, dtype, vformat));
CREATE TABLE IF NOT EXISTS vec_done (
    key INTEGER NOT NULL, blob TEXT NOT NULL, path TEXT NOT NULL, n INTEGER NOT NULL,
    PRIMARY KEY (key, blob, path)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS vec_chunk (
    key INTEGER NOT NULL, blob TEXT NOT NULL, path TEXT NOT NULL, idx INTEGER NOT NULL,
    start INTEGER NOT NULL, "end" INTEGER NOT NULL, vec BLOB NOT NULL,
    PRIMARY KEY (key, blob, path, idx)) WITHOUT ROWID;
"""

VectorSpec = tuple[str, str, str, str, str, int]  # repo, revision, chunking, device, dtype, format
Member = tuple[str, str]  # (blob, member path)


@contextlib.contextmanager
def busy_floor(seconds: float) -> Iterator[None]:
    """Make every cache opened in this process wait at least ``seconds`` for a lock, whatever its
    caller asks for, until the block ends. A training must not lose vectors to a search's lock."""
    global _busy_floor
    before = _busy_floor
    _busy_floor = max(before, seconds)
    try:
        yield
    finally:
        _busy_floor = before


def cache_dir() -> Path:
    env = os.environ.get("DOODLEBUG_CACHE")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CACHE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".cache") / "doodlebug"


def models_dir() -> Path:
    """Where trained models live: ``<cache root>/models/<project>/<revision>/`` (``models.py``)."""
    return cache_dir() / "models"


def cache_filename() -> str:
    return f"doodlebug-cache-v{versions.CACHE_FORMAT}.sqlite"


def cache_path() -> Path:
    return cache_dir() / cache_filename()


class Cache:
    """An open cache. ``degraded`` is None, "readonly" (not saved), or "memory" (no file)."""

    def __init__(self, conn: sqlite3.Connection, path: Path | None, degraded: str | None):
        self.conn = conn
        self.path = path
        self.degraded = degraded
        self._terms = "main.blob_terms"
        self._lens = "main.blob_len"
        self._vdone = "main.vec_done"
        self._vchunk = "main.vec_chunk"
        if degraded == "readonly":
            self._overlay()

    # --- opening -----------------------------------------------------------------------------
    @classmethod
    def open(cls, create: bool = True, busy_timeout: float = BUSY_TIMEOUT) -> Cache | None:
        """Open for reading and writing. With ``create=False``: read-only, None if there is no file
        (nothing is created or written). ``busy_timeout`` is how long a locked write waits (the
        background build waits long instead of degrading; queries keep the short default)."""
        path = cache_path()
        busy_timeout = max(busy_timeout, _busy_floor)
        if not create:
            return cls._open_readonly(path) if path.is_file() else None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            return cls._memory()
        for attempt in (1, 2):
            try:
                return cls._open_rw(path, busy_timeout)
            except sqlite3.OperationalError:
                break  # locked, read-only or not creatable: fall back below
            except sqlite3.DatabaseError:  # corrupt: set it aside, start fresh
                if attempt == 2:
                    break
                _set_aside(path)
        return cls._open_readonly(path) or cls._memory()

    @classmethod
    def _connect(
        cls, target: str, uri: bool = False, timeout: float = BUSY_TIMEOUT
    ) -> sqlite3.Connection:
        return sqlite3.connect(target, uri=uri, timeout=timeout, isolation_level=None)

    @classmethod
    def _open_rw(cls, path: Path, busy_timeout: float = BUSY_TIMEOUT) -> Cache:
        conn = cls._connect(str(path), timeout=busy_timeout)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA cache_size=-65536")
            conn.executescript(_SCHEMA)
            conn.execute("SELECT 1 FROM blob_len LIMIT 1").fetchall()
        except sqlite3.Error:
            conn.close()
            raise
        return cls(conn, path, None)

    @classmethod
    def _open_readonly(cls, path: Path) -> Cache | None:
        for flags in ("mode=ro", "mode=ro&immutable=1"):
            try:
                conn = cls._connect(f"file:{path}?{flags}", uri=True)
                conn.execute("SELECT 1 FROM blob_len LIMIT 1").fetchall()
                return cls(conn, path, "readonly")
            except sqlite3.Error:
                continue
        return None

    @classmethod
    def _memory(cls) -> Cache:
        conn = cls._connect(":memory:")
        conn.executescript(_SCHEMA)
        return cls(conn, None, "memory")

    def close(self) -> None:
        self.conn.close()

    # --- writing -----------------------------------------------------------------------------
    def _overlay(self) -> None:
        """Route new entries to connection-local tables, read together with the file's."""
        if self._terms != "main.blob_terms":
            return
        self.conn.executescript(
            """
            CREATE TEMP TABLE ov_terms (tokver INTEGER, term TEXT, blob TEXT, tf INTEGER,
                PRIMARY KEY (tokver, term, blob)) WITHOUT ROWID;
            CREATE TEMP TABLE ov_len (blob TEXT, tokver INTEGER, len INTEGER,
                PRIMARY KEY (blob, tokver)) WITHOUT ROWID;
            CREATE TEMP TABLE ov_vdone (key INTEGER, blob TEXT, path TEXT, n INTEGER,
                PRIMARY KEY (key, blob, path)) WITHOUT ROWID;
            CREATE TEMP TABLE ov_vchunk (key INTEGER, blob TEXT, path TEXT, idx INTEGER,
                start INTEGER, "end" INTEGER, vec BLOB,
                PRIMARY KEY (key, blob, path, idx)) WITHOUT ROWID;
            CREATE TEMP VIEW v_terms AS
                SELECT tokver, term, blob, tf FROM main.blob_terms
                UNION ALL SELECT tokver, term, blob, tf FROM temp.ov_terms;
            CREATE TEMP VIEW v_len AS
                SELECT blob, tokver, len FROM main.blob_len
                UNION ALL SELECT blob, tokver, len FROM temp.ov_len;
            CREATE TEMP VIEW v_vdone AS
                SELECT key, blob, path, n FROM main.vec_done
                UNION ALL SELECT key, blob, path, n FROM temp.ov_vdone;
            CREATE TEMP VIEW v_vchunk AS
                SELECT key, blob, path, idx, start, "end", vec FROM main.vec_chunk
                UNION ALL SELECT key, blob, path, idx, start, "end", vec FROM temp.ov_vchunk;
            """
        )
        self._terms, self._lens = "v_terms", "v_len"
        self._vdone, self._vchunk = "v_vdone", "v_vchunk"

    def _degrade(self) -> None:
        if self.degraded is None:
            self.degraded = "readonly"
        self._overlay()

    def store(self, entries: Sequence[tuple[str, Counter]]) -> None:
        """Save term counts per blob, in one short transaction. Never raises on a lock or a
        read-only file: the entries are kept for this query only and ``degraded`` says so."""
        if not entries:
            return
        tokver = versions.TOKENIZER_VERSION
        term_rows = sorted((tokver, t, b, n) for b, c in entries for t, n in c.items())
        len_rows = [(b, tokver, sum(c.values())) for b, c in entries]
        if self._terms == "main.blob_terms":
            try:
                self._write("main.blob_terms", "main.blob_len", term_rows, len_rows)
                return
            except sqlite3.OperationalError:  # read-only or locked: keep them for this query
                self._degrade()
        self._write("temp.ov_terms", "temp.ov_len", term_rows, len_rows)

    def _write(self, terms: str, lens: str, term_rows: list, len_rows: list) -> None:
        conn = self.conn
        conn.execute("BEGIN IMMEDIATE" if terms.startswith("main") else "BEGIN")
        try:
            conn.executemany(f"INSERT OR IGNORE INTO {terms} VALUES (?,?,?,?)", term_rows)
            conn.executemany(f"INSERT OR IGNORE INTO {lens} VALUES (?,?,?)", len_rows)
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        conn.execute("COMMIT")

    # --- vectors -----------------------------------------------------------------------------
    def vector_key(self, spec: VectorSpec, create: bool = False) -> int | None:
        """The id of a vector key; None when it has no entries yet (and ``create`` is false).
        When the file cannot be written the key is -1: its entries live in the overlay only."""
        sql = (
            "SELECT id FROM vec_key WHERE repo=? AND revision=? AND chunking=? AND device=? "
            "AND dtype=? AND vformat=?"
        )
        try:
            row = self.conn.execute(sql, spec).fetchone()
        except sqlite3.OperationalError:  # a file without the vector tables
            row = None
        if row or not create:
            return row[0] if row else None
        try:
            self.conn.execute("INSERT OR IGNORE INTO main.vec_key VALUES (NULL,?,?,?,?,?,?)", spec)
            return self.conn.execute(sql, spec).fetchone()[0]
        except sqlite3.OperationalError:
            self._degrade()
            return -1

    def drop_vectors(self, spec: VectorSpec) -> int | None:
        """Delete a vector key's rows (chunks, done rows, then the key: ids are reused) in one
        transaction; the number of rows deleted. None, touching nothing, when the cache is
        degraded, the key is absent or the file is locked past the busy timeout (never degrades)."""
        if self.degraded or self._vdone != "main.vec_done":
            return None
        conn = self.conn
        try:
            key = self.vector_key(spec)
            if key is None:
                return None
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.Error:
            return None
        try:
            n = 0
            for table in ("main.vec_chunk", "main.vec_done", "main.vec_key"):
                col = "id" if table.endswith("vec_key") else "key"
                n += conn.execute(f"DELETE FROM {table} WHERE {col} = ?", (key,)).rowcount
            conn.execute("COMMIT")
            return n
        except sqlite3.Error:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            return None

    def vector_scope(self, members: Iterable[Member]) -> None:
        """Set the (blob, path) members the next vector reads are about."""
        conn = self.conn
        conn.execute("DROP TABLE IF EXISTS temp.q_members")
        conn.execute(
            "CREATE TEMP TABLE q_members (blob TEXT NOT NULL, path TEXT NOT NULL, "
            "PRIMARY KEY (blob, path)) WITHOUT ROWID"
        )
        conn.executemany("INSERT OR IGNORE INTO q_members VALUES (?, ?)", members)

    def vector_done(self, key: int | None) -> set[Member]:
        """The scope's members that have all their vectors under ``key``."""
        if key is None:
            return set()
        try:
            rows = self.conn.execute(
                f"SELECT q.blob, q.path FROM q_members q JOIN {self._vdone} d "
                "ON d.key = ? AND d.blob = q.blob AND d.path = q.path",
                (key,),
            )
            return {(b, p) for b, p in rows}
        except sqlite3.OperationalError:
            return set()

    def vectors_under_other_keys(self, key: int | None) -> bool:
        """Does any scope member have vectors under a different key (another model or settings)?"""
        try:
            row = self.conn.execute(
                f"SELECT 1 FROM q_members q JOIN {self._vdone} d ON d.blob = q.blob "
                "AND d.path = q.path WHERE d.key IS NOT ? LIMIT 1",
                (key,),
            ).fetchone()
        except sqlite3.OperationalError:
            return False
        return row is not None

    def store_vectors(self, key: int, blob: str, path: str, chunks: Sequence[tuple]) -> None:
        """Save one (blob, path)'s chunks, ``(start, end, float16 bytes)`` each, and its done row in
        one transaction. Never raises on a lock or a read-only file (see ``store``)."""
        chunk_rows = [(key, blob, path, i, a, b, v) for i, (a, b, v) in enumerate(chunks)]
        done_row = (key, blob, path, len(chunks))
        if self._vdone == "main.vec_done" and key != -1:
            try:
                self._write_vectors("main.vec_chunk", "main.vec_done", chunk_rows, done_row)
                return
            except sqlite3.OperationalError:
                self._degrade()
        self._write_vectors("temp.ov_vchunk", "temp.ov_vdone", chunk_rows, done_row)

    def _write_vectors(self, chunk_table: str, done_table: str, rows: list, done: tuple) -> None:
        conn = self.conn
        conn.execute("BEGIN IMMEDIATE" if chunk_table.startswith("main") else "BEGIN")
        try:
            conn.executemany(f"INSERT OR IGNORE INTO {chunk_table} VALUES (?,?,?,?,?,?,?)", rows)
            conn.execute(f"INSERT OR IGNORE INTO {done_table} VALUES (?,?,?,?)", done)
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        conn.execute("COMMIT")

    def load_vectors(self, key: int) -> list[tuple]:
        """Every chunk of the scope's members under ``key``: (blob, path, idx, start, end, vec),
        in a canonical order (so the matrix never depends on insertion order)."""
        rows = self.conn.execute(
            f'SELECT c.blob, c.path, c.idx, c.start, c."end", c.vec FROM q_members q '
            f"JOIN {self._vchunk} c ON c.key = ? AND c.blob = q.blob AND c.path = q.path",
            (key,),
        ).fetchall()
        rows.sort(key=lambda r: (r[0], r[1], r[2]))
        return rows

    # --- reading -----------------------------------------------------------------------------
    def _blob_table(self, blobs: Iterable[str]) -> None:
        self.conn.execute("DROP TABLE IF EXISTS temp.q_blobs")
        self.conn.execute("CREATE TEMP TABLE q_blobs (blob TEXT PRIMARY KEY) WITHOUT ROWID")
        self.conn.executemany("INSERT OR IGNORE INTO q_blobs VALUES (?)", ((b,) for b in blobs))

    def have(self, blobs: Iterable[str]) -> set[str]:
        """The blobs that already have keyword entries (including a zero-term blob)."""
        self._blob_table(blobs)
        rows = self.conn.execute(
            f"SELECT q.blob FROM q_blobs q JOIN {self._lens} l ON l.blob = q.blob AND l.tokver = ?",
            (versions.TOKENIZER_VERSION,),
        )
        return {r[0] for r in rows}

    def load_documents(self, docs: Sequence[Sequence[str]]) -> None:
        """Set the current documents: each is a multiset of member blobs, never keyed by blob."""
        conn = self.conn
        conn.execute("DROP TABLE IF EXISTS temp.members")
        conn.execute("CREATE TEMP TABLE members (doc INTEGER NOT NULL, blob TEXT NOT NULL)")
        conn.executemany(
            "INSERT INTO members VALUES (?, ?)",
            ((d, b) for d, blobs in enumerate(docs) for b in blobs),
        )
        conn.execute("CREATE INDEX temp.members_blob ON members (blob)")

    def document_lengths(self, n_docs: int) -> list[int]:
        """Each document's length: the sum of its members' lengths, at least 1."""
        lengths = [1] * n_docs
        rows = self.conn.execute(
            f"SELECT m.doc, SUM(l.len) FROM members m JOIN {self._lens} l "
            "ON l.blob = m.blob AND l.tokver = ? GROUP BY m.doc",
            (versions.TOKENIZER_VERSION,),
        )
        for doc, total in rows:
            lengths[doc] = max(1, total)
        return lengths

    def postings(self, terms: Sequence[str]) -> list[tuple[str, int, int]]:
        """(term, document, tf) for the given terms, tf summed over a document's members."""
        conn = self.conn
        conn.execute("DROP TABLE IF EXISTS temp.q_terms")
        conn.execute("CREATE TEMP TABLE q_terms (term TEXT PRIMARY KEY) WITHOUT ROWID")
        conn.executemany("INSERT OR IGNORE INTO q_terms VALUES (?)", ((t,) for t in terms))
        rows = conn.execute(
            f"SELECT t.term, m.doc, SUM(t.tf) FROM q_terms q "
            f"JOIN {self._terms} t ON t.tokver = ? AND t.term = q.term "
            "JOIN members m ON m.blob = t.blob GROUP BY t.term, m.doc ORDER BY t.term, m.doc",
            (versions.TOKENIZER_VERSION,),
        )
        return rows.fetchall()


def _set_aside(path: Path) -> None:
    try:  # another process may have replaced it with a good file since we failed to read it
        probe = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=BUSY_TIMEOUT)
        try:
            probe.execute("SELECT count(*) FROM sqlite_master").fetchall()
            probe.execute("SELECT 1 FROM blob_len LIMIT 1").fetchall()
            return  # readable now: leave it
        finally:
            probe.close()
    except sqlite3.OperationalError:
        return  # locked or busy, not provably corrupt: leave it
    except sqlite3.Error:
        pass
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        os.replace(path, path.with_name(f"{path.name}.corrupt-{stamp}"))
    except FileNotFoundError:
        pass  # another process already moved it
    except OSError:
        return
    for suffix in ("-wal", "-shm"):
        try:
            os.unlink(str(path) + suffix)
        except OSError:
            pass
