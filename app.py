"""MachinaIQ. Single-process, single-organization pilot server."""

import os, math

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
import csv, io, secrets, sqlite3, threading
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager, asynccontextmanager
from collections import OrderedDict
import pandas as pd
from fastapi import FastAPI, Request, HTTPException, Query, UploadFile, Form
from fastapi.responses import FileResponse, Response, JSONResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from engine import Study

ROOT = Path(__file__).resolve().parent
DB = Path(os.getenv("MACHINA_DIR", str(ROOT / "storage"))) / "plant.sqlite"
DB.parent.mkdir(parents=True, exist_ok=True)
LOCK = threading.RLock()
CACHE = OrderedDict()
PASS = os.getenv("MACHINA_PASSWORD", "")


@contextmanager
def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()


@asynccontextmanager
async def startup(app):
    with db() as con:
        con.executescript(
            """
        CREATE TABLE IF NOT EXISTS assets(id INTEGER PRIMARY KEY,name TEXT UNIQUE,raw TEXT,a INT,b INT);
        CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY,asset INT,asof TEXT,note TEXT,opened TEXT,status TEXT);
        """
        )
        con.execute(
            "INSERT OR IGNORE INTO assets VALUES(1,?,?,NULL,NULL)",
            ("MetroPT · APU 03", (ROOT / "examples/metro.csv").read_text()),
        )
    yield


app = FastAPI(title="MachinaIQ", lifespan=startup)


@app.middleware("http")
async def access(request: Request, call_next):
    import base64

    if PASS:
        expected = "Basic " + base64.b64encode(("operator:" + PASS).encode()).decode()
        if not secrets.compare_digest(
            request.headers.get("authorization", "").encode(), expected.encode()
        ):
            return Response(
                status_code=401, headers={"WWW-Authenticate": 'Basic realm="MachinaIQ"'}
            )
    if (
        request.method not in ("GET", "HEAD")
        and request.headers.get("X-Machina") != "1"
    ):
        return JSONResponse({"detail": "Include X-Machina: 1 for writes."}, 403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(ValueError)
async def invalid(request, exc):
    return JSONResponse({"detail": str(exc)[:240]}, 422)


@app.get("/")
def index():
    return FileResponse(ROOT / "web/index.html")


@app.get("/ui/{file}")
def ui(file: str):
    if file not in ("app.js", "style.css"):
        raise HTTPException(404)
    return FileResponse(ROOT / "web" / file)


@app.get("/health")
def health():
    return {"status": "ready"}


def record(key):
    with db() as con:
        row = con.execute("SELECT * FROM assets WHERE id=?", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Machine not found")
    return row


def cache(key, s):
    CACHE[key] = s
    CACHE.move_to_end(key)
    if len(CACHE) > 4:
        CACHE.popitem(last=False)


def study(key):
    with LOCK:
        if key not in CACHE:
            row = record(key)
            cache(
                key,
                Study(
                    row["raw"],
                    metro=key == 1,
                    cuts=(row["a"], row["b"]) if row["a"] else None,
                ),
            )
        return CACHE[key]


@app.get("/api/assets")
def assets():
    with db() as con:
        return [dict(r) for r in con.execute("SELECT id,name FROM assets ORDER BY id")]


@app.get("/api/assets/{key}")
def report(
    key: int,
    at: int | None = None,
    h: int = 24,
    span: int = Query(72, ge=6, le=720),
    sensor: str | None = None,
    replay: bool = False,
):
    s = study(key)
    if replay and key == 1 and at is None:
        at = int(
            s.df.index.get_loc("2020-07-14 04:00" if h == 48 else "2020-07-15 08:00")
        )
    return s.output(at, h, span, sensor)


@app.get("/api/assets/{key}/readings.csv")
def readings(key: int):
    return Response(
        record(key)["raw"],
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=machine-{key}.csv"},
    )


@app.get("/api/assets/{key}/predictions.csv")
def predictions(key: int):
    s = study(key)
    out = s.df.iloc[s.b :][["failure", "offline"]].copy()
    out["anomaly"] = s.anomaly[s.b :]
    for h, p in s.scores.items():
        out[f"score_{h}h"] = p[s.b :]
    out.iloc[~s.valid[s.b :], 2:] = float("nan")
    return Response(
        out.to_csv(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=predictions-{key}.csv"},
    )


def create(name, text):
    with LOCK:
        if not name.strip():
            raise ValueError("Enter a machine name.")
        with db() as con:
            if con.execute(
                "SELECT id FROM assets WHERE name=?", (name.strip(),)
            ).fetchone():
                raise HTTPException(409, "Choose a new name for each version.")
            s = Study(text)
            key = con.execute(
                "INSERT INTO assets(name,raw,a,b) VALUES(?,?,?,?)",
                (name.strip(), text, s.a, s.b),
            ).lastrowid
        cache(key, s)
        return {"id": key, "name": name.strip(), "horizons": list(s.models)}


@app.post("/api/assets", status_code=201)
async def upload(file: UploadFile, name: str = Form(..., min_length=1, max_length=48)):
    buf = await file.read(8_000_001)
    if len(buf) > 8_000_000:
        raise HTTPException(413, "Limit CSV uploads to 8 MB.")
    try:
        text = buf.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("Save as UTF-8 CSV first.")
    return await run_in_threadpool(create, name, text)


class Reading(BaseModel):
    timestamp: datetime
    sensors: dict[str, float]
    failure: bool = False
    offline: bool = False


@app.post("/api/assets/{key}/reading")
def ingest(key: int, r: Reading):
    if key == 1:
        raise HTTPException(
            403, "The benchmark is read only. Add your own machine first."
        )
    with LOCK:
        s = study(key)
        ts = pd.Timestamp(r.timestamp)
        if ts.tzinfo:
            ts = ts.tz_convert("UTC").tz_localize(None)
        if ts != ts.floor("h") or ts <= s.df.index[-1]:
            raise ValueError("Use a new, strictly later hour.")
        if any(not math.isfinite(v) for v in r.sensors.values()):
            raise ValueError("Measurements must be finite.")
        if set(r.sensors) != set(s.sensors):
            raise ValueError("Expected " + ", ".join(s.sensors))
        buf = io.StringIO()
        old = record(key)["raw"].strip()
        fields = old.splitlines()[0].split(",")
        if "failure" not in fields or "offline" not in fields:
            additional = [col for col in ("failure", "offline") if col not in fields]
            original = csv.reader(io.StringIO(old))
            fields = next(original) + additional
            extended = io.StringIO()
            writer = csv.writer(extended)
            writer.writerow(fields)
            writer.writerows(row + ["0"] * len(additional) for row in original if row)
            old = extended.getvalue().strip()
        values = dict(
            r.sensors, timestamp=str(ts), failure=int(r.failure), offline=int(r.offline)
        )
        csv.writer(buf).writerow([values[f] for f in fields])
        raw = old + "\n" + buf.getvalue()
        new = s.update(raw)
        with db() as con:
            con.execute("UPDATE assets SET raw=? WHERE id=?", (raw, key))
        cache(key, new)
        return new.output(span=6)


class Ticket(BaseModel):
    note: str = Field(min_length=1, max_length=400)
    at: int


@app.get("/api/assets/{key}/tickets")
def tickets(key: int):
    with db() as con:
        return [
            dict(r)
            for r in con.execute(
                "SELECT * FROM tickets WHERE asset=? ORDER BY id DESC", (key,)
            )
        ]


@app.post("/api/assets/{key}/tickets")
def add(key: int, t: Ticket):
    s = study(key)
    if not s.b <= t.at < len(s.df) or not t.note.strip():
        raise ValueError("Select a valid time and add a note.")
    with db() as con:
        id = con.execute(
            "INSERT INTO tickets(asset,asof,note,opened,status) VALUES(?,?,?,?,?)",
            (
                key,
                str(s.df.index[t.at]),
                t.note.strip(),
                datetime.now(timezone.utc).isoformat(),
                "Open",
            ),
        ).lastrowid
    return {"id": id}


@app.post("/api/tickets/{id}/close")
def close(id: int):
    with db() as con:
        if (
            con.execute("UPDATE tickets SET status='Closed' WHERE id=?", (id,)).rowcount
            == 0
        ):
            raise HTTPException(404)
    return {"id": id, "status": "Closed"}
