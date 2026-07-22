import json
import os
import re
import socket
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

DB_PATH = os.environ.get("DB_PATH", "/data/rack.db")

app = FastAPI(title="Rack Orquestator API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Default catalog (seeded into the DB the first time). "nodes" is the number
# of independent sub-nodes a piece of this kind gets by default (e.g. the RPi
# cluster ships with 4 independent nodes, each with its own IP).
# ---------------------------------------------------------------------------
CATALOG_DEFAULTS = [
    # kind, name, u_size, color, icon, ports, nodes
    ("pdu", "Regleta de rack (PDU)", 1, "#334155", "plug", 8, 0),
    ("minipc", "MiniPC", 1, "#2563eb", "cpu", 0, 0),
    ("switch", "Switch", 1, "#16a34a", "switch", 24, 0),
    ("rpi-cluster", "4x Raspberry Pi 4 (2U)", 2, "#be123c", "rpi", 0, 4),
    ("server", "Servidor (2U)", 2, "#7c3aed", "server", 0, 0),
    ("patch", "Panel de parcheo", 1, "#0891b2", "patch", 24, 0),
    ("blank", "Pieza genérica", 1, "#64748b", "box", 0, 0),
    ("shelf", "Bandeja", 1, "#a16207", "shelf", 0, 0),
]

DEFAULT_UNITS = 10


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS rack (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT NOT NULL,
                units INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pieces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                u_size INTEGER NOT NULL,
                position INTEGER NOT NULL,
                color TEXT NOT NULL DEFAULT '#64748b',
                ip TEXT,
                status TEXT NOT NULL DEFAULT 'unknown',
                ports INTEGER NOT NULL DEFAULT 0,
                notes TEXT,
                nodes TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS catalog (
                kind TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                u_size INTEGER NOT NULL,
                color TEXT NOT NULL,
                icon TEXT NOT NULL DEFAULT 'box',
                ports INTEGER NOT NULL DEFAULT 0,
                nodes INTEGER NOT NULL DEFAULT 0,
                builtin INTEGER NOT NULL DEFAULT 0
            );
            """
        )

        # --- lightweight migration for DBs created by v1 (no nodes column) ---
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(pieces)")]
        if "nodes" not in cols:
            conn.execute("ALTER TABLE pieces ADD COLUMN nodes TEXT NOT NULL DEFAULT '[]'")

        # Seed the rack row.
        if conn.execute("SELECT id FROM rack WHERE id = 1").fetchone() is None:
            conn.execute(
                "INSERT INTO rack (id, name, units) VALUES (1, ?, ?)",
                ("Mi Rack 10U", DEFAULT_UNITS),
            )

        # Seed the catalog with the built-in parts (only missing ones).
        for kind, name, u_size, color, icon, ports, nodes in CATALOG_DEFAULTS:
            conn.execute(
                """INSERT OR IGNORE INTO catalog
                   (kind, name, u_size, color, icon, ports, nodes, builtin)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
                (kind, name, u_size, color, icon, ports, nodes),
            )


def seed_defaults():
    """Populate the rack with the parts described by the user, including a
    4-node RPi cluster where each node has its own IP."""
    with get_db() as conn:
        conn.execute("DELETE FROM pieces")
        rpi_nodes = json.dumps([
            {"id": 1, "name": "RPi 1", "ip": "192.168.1.20", "status": "online"},
            {"id": 2, "name": "RPi 2", "ip": "192.168.1.21", "status": "online"},
            {"id": 3, "name": "RPi 3", "ip": "192.168.1.22", "status": "online"},
            {"id": 4, "name": "RPi 4", "ip": "192.168.1.23", "status": "online"},
        ])
        rows = [
            # name, kind, u_size, position, color, ip, status, ports, nodes
            ("Regleta de rack", "pdu", 1, 1, "#334155", None, "online", 8, "[]"),
            ("Switch principal", "switch", 1, 2, "#16a34a", "192.168.1.2", "online", 24, "[]"),
            ("MiniPC", "minipc", 1, 3, "#2563eb", "192.168.1.10", "online", 0, "[]"),
            ("Cluster 4x RPi 4", "rpi-cluster", 2, 4, "#be123c", None, "online", 0, rpi_nodes),
        ]
        for r in rows:
            conn.execute(
                """INSERT INTO pieces (name, kind, u_size, position, color, ip, status, ports, nodes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                r,
            )


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class Node(BaseModel):
    id: Optional[int] = None
    name: str = "Nodo"
    ip: Optional[str] = None
    status: str = "unknown"


class RackUpdate(BaseModel):
    name: Optional[str] = None
    units: Optional[int] = Field(default=None, ge=1, le=48)


class PieceIn(BaseModel):
    name: str
    kind: str
    u_size: int = Field(ge=1, le=48)
    position: int = Field(ge=1)
    color: str = "#64748b"
    ip: Optional[str] = None
    status: str = "unknown"
    ports: int = 0
    notes: Optional[str] = None
    nodes: List[Node] = []


class PieceUpdate(BaseModel):
    name: Optional[str] = None
    u_size: Optional[int] = Field(default=None, ge=1, le=48)
    position: Optional[int] = Field(default=None, ge=1)
    color: Optional[str] = None
    ip: Optional[str] = None
    status: Optional[str] = None
    ports: Optional[int] = None
    notes: Optional[str] = None
    nodes: Optional[List[Node]] = None


class CatalogIn(BaseModel):
    name: str
    u_size: int = Field(ge=1, le=48)
    color: str = "#64748b"
    icon: str = "box"
    ports: int = 0
    nodes: int = Field(default=0, ge=0, le=64)


class ImportConfig(BaseModel):
    rack: Optional[dict] = None
    pieces: Optional[List[dict]] = None
    catalog_custom: Optional[List[dict]] = None


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------
def piece_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    try:
        d["nodes"] = json.loads(d.get("nodes") or "[]")
    except (json.JSONDecodeError, TypeError):
        d["nodes"] = []
    return d


def normalize_nodes(nodes: List[Node]) -> str:
    out = []
    for i, n in enumerate(nodes, start=1):
        out.append({"id": i, "name": n.name, "ip": n.ip, "status": n.status})
    return json.dumps(out)


def read_rack(conn) -> dict:
    return dict(conn.execute("SELECT * FROM rack WHERE id = 1").fetchone())


def read_pieces(conn) -> List[dict]:
    return [
        piece_to_dict(r)
        for r in conn.execute("SELECT * FROM pieces ORDER BY position").fetchall()
    ]


# ---------------------------------------------------------------------------
# Placement validation
# ---------------------------------------------------------------------------
def occupied_range(position: int, u_size: int):
    return set(range(position, position + u_size))


def validate_placement(conn, position: int, u_size: int, units: int,
                       ignore_id: Optional[int] = None):
    top = position + u_size - 1
    if position < 1 or top > units:
        raise HTTPException(
            status_code=400,
            detail=f"La pieza no cabe: ocuparía U{position}-U{top} en un rack de {units}U.",
        )
    wanted = occupied_range(position, u_size)
    for r in conn.execute("SELECT id, position, u_size FROM pieces").fetchall():
        if ignore_id is not None and r["id"] == ignore_id:
            continue
        if wanted & occupied_range(r["position"], r["u_size"]):
            raise HTTPException(
                status_code=409,
                detail=f"Colisión: el espacio U{position}-U{top} ya está ocupado.",
            )


# ---------------------------------------------------------------------------
# Ping / monitoring
# ---------------------------------------------------------------------------
def _icmp_ping(ip: str, timeout: int = 1) -> bool:
    try:
        return subprocess.run(
            ["ping", "-c", "1", "-W", str(timeout), ip],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=timeout + 2,
        ).returncode == 0
    except Exception:
        return False


def _tcp_ping(ip: str, timeout: float = 1.0) -> bool:
    for port in (22, 80, 443, 8080, 5000, 3389, 445, 53):
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def check_host(ip: Optional[str]) -> str:
    """Return 'online' / 'offline' / 'unknown' for an IP or hostname."""
    if not ip:
        return "unknown"
    if _icmp_ping(ip) or _tcp_ping(ip):
        return "online"
    return "offline"


def aggregate_status(nodes: List[dict]) -> str:
    have = [n for n in nodes if n.get("ip")]
    if not have:
        return "unknown"
    statuses = [n.get("status", "unknown") for n in have]
    if all(s == "online" for s in statuses):
        return "online"
    if all(s != "online" for s in statuses):
        return "offline"
    return "warning"


def ping_all():
    with get_db() as conn:
        pieces = read_pieces(conn)

    # Collect the unique set of targets and probe them concurrently.
    targets = set()
    for p in pieces:
        if p["nodes"]:
            targets.update(n["ip"] for n in p["nodes"] if n.get("ip"))
        elif p.get("ip"):
            targets.add(p["ip"])

    results = {}
    if targets:
        with ThreadPoolExecutor(max_workers=16) as ex:
            for ip, status in zip(targets, ex.map(check_host, targets)):
                results[ip] = status

    with get_db() as conn:
        for p in pieces:
            if p["nodes"]:
                for n in p["nodes"]:
                    n["status"] = results.get(n.get("ip"), "unknown")
                status = aggregate_status(p["nodes"])
                conn.execute(
                    "UPDATE pieces SET status = ?, nodes = ? WHERE id = ?",
                    (status, json.dumps(p["nodes"]), p["id"]),
                )
            elif p.get("ip"):
                conn.execute(
                    "UPDATE pieces SET status = ? WHERE id = ?",
                    (results.get(p["ip"], "unknown"), p["id"]),
                )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.on_event("startup")
def startup():
    init_db()


@app.get("/api/health")
def health():
    return {"status": "ok"}


# --- catalog ----------------------------------------------------------------
@app.get("/api/catalog")
def get_catalog():
    with get_db() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM catalog ORDER BY builtin DESC, name"
        ).fetchall()]


def slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "pieza"
    return "custom-" + base


@app.post("/api/catalog", status_code=201)
def create_catalog(payload: CatalogIn):
    with get_db() as conn:
        kind = slugify(payload.name)
        # Guarantee uniqueness by suffixing if needed.
        existing = {r["kind"] for r in conn.execute("SELECT kind FROM catalog")}
        candidate, i = kind, 2
        while candidate in existing:
            candidate = f"{kind}-{i}"
            i += 1
        conn.execute(
            """INSERT INTO catalog (kind, name, u_size, color, icon, ports, nodes, builtin)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (candidate, payload.name, payload.u_size, payload.color,
             payload.icon, payload.ports, payload.nodes),
        )
        row = conn.execute("SELECT * FROM catalog WHERE kind = ?", (candidate,)).fetchone()
    return dict(row)


@app.delete("/api/catalog/{kind}", status_code=204)
def delete_catalog(kind: str):
    with get_db() as conn:
        row = conn.execute("SELECT builtin FROM catalog WHERE kind = ?", (kind,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Tipo de pieza no encontrado.")
        if row["builtin"]:
            raise HTTPException(status_code=400, detail="No se pueden borrar piezas integradas.")
        conn.execute("DELETE FROM catalog WHERE kind = ?", (kind,))
    return None


# --- rack + pieces ----------------------------------------------------------
@app.get("/api/rack")
def get_rack():
    with get_db() as conn:
        rack = read_rack(conn)
        rack["pieces"] = read_pieces(conn)
    return rack


@app.put("/api/rack")
def update_rack(payload: RackUpdate):
    with get_db() as conn:
        rack = read_rack(conn)
        name = payload.name if payload.name is not None else rack["name"]
        units = payload.units if payload.units is not None else rack["units"]
        for r in conn.execute("SELECT position, u_size FROM pieces").fetchall():
            if r["position"] + r["u_size"] - 1 > units:
                raise HTTPException(
                    status_code=400,
                    detail="No se puede reducir el rack: hay piezas fuera del nuevo tamaño.",
                )
        conn.execute("UPDATE rack SET name = ?, units = ? WHERE id = 1", (name, units))
        rack = read_rack(conn)
    return rack


@app.post("/api/pieces", status_code=201)
def create_piece(payload: PieceIn):
    with get_db() as conn:
        rack = read_rack(conn)
        validate_placement(conn, payload.position, payload.u_size, rack["units"])
        cur = conn.execute(
            """INSERT INTO pieces (name, kind, u_size, position, color, ip, status, ports, notes, nodes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (payload.name, payload.kind, payload.u_size, payload.position,
             payload.color, payload.ip, payload.status, payload.ports,
             payload.notes, normalize_nodes(payload.nodes)),
        )
        row = conn.execute("SELECT * FROM pieces WHERE id = ?", (cur.lastrowid,)).fetchone()
    return piece_to_dict(row)


@app.put("/api/pieces/{piece_id}")
def update_piece(piece_id: int, payload: PieceUpdate):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Pieza no encontrada.")
        current = dict(row)
        data = payload.model_dump(exclude_none=True)
        nodes_json = current["nodes"]
        if "nodes" in data:
            nodes_json = normalize_nodes(payload.nodes)
            data.pop("nodes")
        new = {**current, **data}
        rack = read_rack(conn)
        validate_placement(conn, new["position"], new["u_size"], rack["units"],
                           ignore_id=piece_id)
        conn.execute(
            """UPDATE pieces SET name=?, u_size=?, position=?, color=?, ip=?,
               status=?, ports=?, notes=?, nodes=? WHERE id=?""",
            (new["name"], new["u_size"], new["position"], new["color"], new["ip"],
             new["status"], new["ports"], new["notes"], nodes_json, piece_id),
        )
        row = conn.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
    return piece_to_dict(row)


@app.delete("/api/pieces/{piece_id}", status_code=204)
def delete_piece(piece_id: int):
    with get_db() as conn:
        cur = conn.execute("DELETE FROM pieces WHERE id = ?", (piece_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pieza no encontrada.")
    return None


# --- monitoring -------------------------------------------------------------
@app.post("/api/ping")
def ping():
    ping_all()
    return get_rack()


@app.post("/api/pieces/{piece_id}/ping")
def ping_piece(piece_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Pieza no encontrada.")
        piece = piece_to_dict(row)
    if piece["nodes"]:
        for n in piece["nodes"]:
            n["status"] = check_host(n.get("ip"))
        status = aggregate_status(piece["nodes"])
        with get_db() as conn:
            conn.execute("UPDATE pieces SET status=?, nodes=? WHERE id=?",
                         (status, json.dumps(piece["nodes"]), piece_id))
    elif piece.get("ip"):
        status = check_host(piece["ip"])
        with get_db() as conn:
            conn.execute("UPDATE pieces SET status=? WHERE id=?", (status, piece_id))
    with get_db() as conn:
        row = conn.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
    return piece_to_dict(row)


# --- seed / export / import -------------------------------------------------
@app.post("/api/seed")
def seed():
    seed_defaults()
    return get_rack()


@app.get("/api/export")
def export_config():
    with get_db() as conn:
        rack = read_rack(conn)
        pieces = read_pieces(conn)
        custom = [dict(r) for r in conn.execute(
            "SELECT * FROM catalog WHERE builtin = 0"
        ).fetchall()]
    return {
        "version": 2,
        "rack": {"name": rack["name"], "units": rack["units"]},
        "pieces": pieces,
        "catalog_custom": custom,
    }


@app.post("/api/import")
def import_config(cfg: ImportConfig):
    with get_db() as conn:
        # Rack
        if cfg.rack:
            name = cfg.rack.get("name", "Mi Rack")
            units = int(cfg.rack.get("units", DEFAULT_UNITS))
            conn.execute("UPDATE rack SET name=?, units=? WHERE id=1", (name, units))

        # Custom catalog (replace all non-builtin)
        if cfg.catalog_custom is not None:
            conn.execute("DELETE FROM catalog WHERE builtin = 0")
            for c in cfg.catalog_custom:
                conn.execute(
                    """INSERT OR REPLACE INTO catalog
                       (kind, name, u_size, color, icon, ports, nodes, builtin)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
                    (c.get("kind") or slugify(c.get("name", "pieza")),
                     c.get("name", "Pieza"), int(c.get("u_size", 1)),
                     c.get("color", "#64748b"), c.get("icon", "box"),
                     int(c.get("ports", 0)), int(c.get("nodes", 0))),
                )

        # Pieces (replace all)
        if cfg.pieces is not None:
            conn.execute("DELETE FROM pieces")
            for p in cfg.pieces:
                nodes = p.get("nodes", [])
                nodes_json = json.dumps(nodes) if isinstance(nodes, list) else "[]"
                conn.execute(
                    """INSERT INTO pieces (name, kind, u_size, position, color, ip, status, ports, notes, nodes)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (p.get("name", "Pieza"), p.get("kind", "blank"),
                     int(p.get("u_size", 1)), int(p.get("position", 1)),
                     p.get("color", "#64748b"), p.get("ip"),
                     p.get("status", "unknown"), int(p.get("ports", 0)),
                     p.get("notes"), nodes_json),
                )
    return get_rack()
