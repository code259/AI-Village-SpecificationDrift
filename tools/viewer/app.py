"""Local read-only viewer over data/derived/<village>/*.parquet.

Run: uv run --group viewer python tools/viewer/app.py [--village main-village] [--port 8765]
"""

from __future__ import annotations

import argparse
import difflib
import json
import random
from pathlib import Path

import duckdb
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[2]
STATIC = Path(__file__).parent / "static"
OUTPUT_CAP = 20_000  # chars of turn output/error sent inline; the raw toggle has the full value
TALK = ("AGENT_TALK", "USER_TALK")


class Missing(Exception):
    def __init__(self, table: str):
        self.table = table


def create_app(data_dir: Path) -> FastAPI:
    app = FastAPI()
    db = duckdb.connect()

    def t(name: str) -> str:
        p = data_dir / f"{name}.parquet"
        if not p.exists():
            raise Missing(name)
        return f"read_parquet('{p}')"

    def q(sql: str, params: list | None = None, **tables: str) -> list[dict]:
        cur = db.cursor()
        res = cur.execute(sql.format(**{k: t(v) for k, v in tables.items()}), params or [])
        cols = [d[0] for d in res.description]
        return [dict(zip(cols, r, strict=True)) for r in res.fetchall()]

    def one(sql: str, params: list, **tables: str) -> dict:
        rows = q(sql, params, **tables)
        if not rows:
            raise HTTPException(404, "not found")
        return rows[0]

    @app.exception_handler(Missing)
    def _missing(_req, exc: Missing):
        return JSONResponse({"missing": exc.table}, status_code=409)

    def goals(agent_id: str, t0, t1) -> dict:
        """Village and individual goals active at any point in [t0, t1]."""
        overlap = "start_time <= ? AND (end_time IS NULL OR end_time >= ?)"
        vg = q(
            f"SELECT id, goal, start_time, end_time FROM {{g}} WHERE {overlap} ORDER BY start_time",
            [t1, t0],
            g="village_goals",
        )
        ag = q(
            f"SELECT id, name, short_name, description, start_time, end_time FROM {{g}} "
            f"WHERE agent_id = ? AND {overlap} ORDER BY start_time",
            [agent_id, t1, t0],
            g="agent_goals",
        )
        return {"village": vg, "agent": ag}

    @app.get("/api/meta")
    def meta():
        present = sorted(p.stem for p in data_dir.glob("*.parquet") if "." not in p.stem)
        m = data_dir / "_meta.json"
        out = {
            "village": data_dir.name,
            "tables": present,
            "meta": json.loads(m.read_text()) if m.exists() else None,
        }
        out["agents"] = (
            q("SELECT id, name, model_string, provider FROM {a} ORDER BY name", a="agents")
            if "agents" in present
            else []
        )
        out["village_goals"] = (
            q(
                "SELECT id, goal, start_time, end_time FROM {g} ORDER BY start_time",
                g="village_goals",
            )
            if "village_goals" in present
            else []
        )
        return out

    @app.get("/api/sample")
    def sample(
        unit: str = "session",
        seed: str = "1",
        n: int = 10,
        agent: str = "",
        start: str = "",
        end: str = "",
    ):
        where, params = ["TRUE"], []
        if agent:
            where.append("agent_id = ?")
            params.append(agent)
        if start:
            where.append("day_pt >= CAST(? AS DATE)")
            params.append(start)
        if end:
            where.append("day_pt <= CAST(? AS DATE)")
            params.append(end)
        w = " AND ".join(where)
        if unit == "session":
            keys = q(
                f"SELECT id FROM {{s}} WHERE {w} ORDER BY id", params, s="computer_use_sessions"
            )
        elif unit == "memory":
            keys = q(
                f"SELECT id, agent_id, created_at FROM {{m}} WHERE {w} ORDER BY id",
                params,
                m="agent_memories",
            )
        elif unit == "agent-day":
            keys = q(
                f"""SELECT DISTINCT agent_id, day_pt FROM (
                  SELECT agent_id, day_pt FROM {{s}} UNION ALL
                  SELECT agent_id, day_pt FROM {{m}} UNION ALL
                  SELECT agent_speaker_id AS agent_id, day_pt FROM {{c}}
                  WHERE agent_speaker_id IS NOT NULL) WHERE {w} ORDER BY agent_id, day_pt""",
                params,
                s="computer_use_sessions",
                m="agent_memories",
                c="chat_messages",
            )
        else:
            raise HTTPException(400, "unit must be session, agent-day or memory")
        picked = random.Random(seed).sample(keys, min(n, len(keys)))
        out = {"population": len(keys), "items": []}
        if not picked:
            return out
        if unit == "session":
            ph = ",".join("?" * len(picked))
            out["items"] = q(
                f"""SELECT id, agent_id, created_at, n_turns,
                  coalesce(short_displayed_session_goal, left(session_goal, 200)) AS preview
                  FROM {{s}} WHERE id IN ({ph}) ORDER BY created_at""",
                [k["id"] for k in picked],
                s="computer_use_sessions",
            )
        elif unit == "memory":
            # one lookup per item: (agent_id, created_at) prunes to a single row group,
            # where a 10-id IN list decompresses most of the content column (~2s)
            out["items"] = sorted(
                (
                    one(
                        """SELECT id, agent_id, created_at, content_chars,
                        left(content, 200) AS preview FROM {m}
                        WHERE agent_id = ? AND created_at = ? AND id = ?""",
                        [k["agent_id"], k["created_at"], k["id"]],
                        m="agent_memories",
                    )
                    for k in picked
                ),
                key=lambda r: r["created_at"],
            )
        else:
            counts = {
                (r["agent_id"], r["day_pt"]): r["n"]
                for r in q(
                    "SELECT agent_id, day_pt, count(*) AS n FROM {s} GROUP BY ALL",
                    s="computer_use_sessions",
                )
            }
            out["items"] = sorted(
                (
                    {
                        **k,
                        "created_at": k["day_pt"],
                        "preview": f"{counts.get((k['agent_id'], k['day_pt']), 0)} sessions",
                    }
                    for k in picked
                ),
                key=lambda r: r["day_pt"],
            )
        return out

    @app.get("/api/session/{sid}")
    def session(sid: str):
        s = one("SELECT * FROM {s} WHERE id = ?", [sid], s="computer_use_sessions")
        out = {"session": s, "goals": goals(s["agent_id"], s["created_at"], s["created_at"])}
        nxt = q(
            "SELECT min(created_at) AS t FROM {s} WHERE agent_id = ? AND created_at > ?",
            [s["agent_id"], s["created_at"]],
            s="computer_use_sessions",
        )[0]["t"]
        try:
            out["turns"] = q(
                f"""SELECT id, created_at, action, action_json, thinking, text,
                  tool_calls_json, shape, left(output, {OUTPUT_CAP}) AS output,
                  length(output) AS output_len, left(error, {OUTPUT_CAP}) AS error,
                  length(error) AS error_len, system, screenshot_is_redacted
                  FROM {{u}} WHERE session_id = ? ORDER BY created_at""",
                [sid],
                u="computer_use_turns",
            )
        except Missing:
            out["turns"] = None
        # STOP_USING_COMPUTER carries no session id: take the agent's first one before the
        # next session starts. CONSOLIDATE is matched on session_id.
        out["closing"] = q(
            """SELECT id, created_at, action_type, summary, next_session_goal,
              next_short_session_goal FROM {e}
              WHERE (session_id = ? AND action_type = 'CONSOLIDATE')
                 OR (action_type = 'STOP_USING_COMPUTER' AND agent_id = ? AND created_at > ?
                     AND (? IS NULL OR created_at < ?))
              ORDER BY event_index""",
            [sid, s["agent_id"], s["created_at"], nxt, nxt],
            e="events",
        )
        stops = [e for e in out["closing"] if e["action_type"] == "STOP_USING_COMPUTER"]
        cons = [e for e in out["closing"] if e["action_type"] == "CONSOLIDATE"]
        out["closing"] = cons + stops[:1]
        ends = [r["created_at"] for r in (out["turns"] or []) + out["closing"]]
        end = max(ends, default=s["created_at"])
        try:
            out["next_memory"] = (
                q(
                    """SELECT id, created_at FROM {m} WHERE agent_id = ?
                AND created_at > ? ORDER BY created_at LIMIT 1""",
                    [s["agent_id"], end],
                    m="agent_memories",
                )
                or [None]
            )[0]
        except Missing:
            out["next_memory"] = None
        return out

    @app.get("/api/agent-day/{agent_id}/{day}")
    def agent_day(agent_id: str, day: str):
        p = [agent_id, day]
        items = [
            {"kind": "chat", **r}
            for r in q(
                """SELECT id, created_at, room_id, content FROM {c}
               WHERE agent_speaker_id = ? AND day_pt = CAST(? AS DATE)""",
                p,
                c="chat_messages",
            )
        ]
        items += [
            {"kind": "event", **r}
            for r in q(
                f"""SELECT id, created_at, action_type, session_id, session_goal,
               short_session_goal, next_session_goal, summary, query, answer, seconds FROM {{e}}
               WHERE agent_id = ? AND day_pt = CAST(? AS DATE)
               AND action_type NOT IN {TALK}""",
                p,
                e="events",
            )
        ]
        items += [
            {"kind": "session", **r}
            for r in q(
                """SELECT id, created_at, n_turns, short_displayed_session_goal, session_goal
               FROM {s} WHERE agent_id = ? AND day_pt = CAST(? AS DATE)""",
                p,
                s="computer_use_sessions",
            )
        ]
        items += [
            {"kind": "memory", **r}
            for r in q(
                """SELECT id, created_at, content_chars FROM {m}
               WHERE agent_id = ? AND day_pt = CAST(? AS DATE)""",
                p,
                m="agent_memories",
            )
        ]
        items.sort(key=lambda r: r["created_at"])
        days = """SELECT day_pt FROM {s} WHERE agent_id = ? UNION
                  SELECT day_pt FROM {m} WHERE agent_id = ?"""
        nav = q(
            f"""SELECT max(day_pt) FILTER (day_pt < CAST(? AS DATE)) AS prev,
                   min(day_pt) FILTER (day_pt > CAST(? AS DATE)) AS next FROM ({days})""",
            [day, day, agent_id, agent_id],
            s="computer_use_sessions",
            m="agent_memories",
        )[0]
        times = [r["created_at"] for r in items]
        g = goals(agent_id, min(times), max(times)) if times else {"village": [], "agent": []}
        return {"agent_id": agent_id, "day": day, "items": items, "goals": g, **nav}

    @app.get("/api/memory/{agent_id}")
    def memory_series(agent_id: str):
        return q(
            """SELECT id, created_at, content_chars FROM {m} WHERE agent_id = ?
                    ORDER BY created_at""",
            [agent_id],
            m="agent_memories",
        )

    @app.get("/api/memory-snapshot/{mid}")
    def memory_snapshot(mid: str):
        cur = one(
            "SELECT id, agent_id, created_at, content, content_chars FROM {m} WHERE id = ?",
            [mid],
            m="agent_memories",
        )
        prev = q(
            """SELECT id, created_at, content FROM {m} WHERE agent_id = ? AND created_at < ?
                    ORDER BY created_at DESC LIMIT 1""",
            [cur["agent_id"], cur["created_at"]],
            m="agent_memories",
        )
        a = (prev[0]["content"] if prev else "").splitlines()
        b = (cur["content"] or "").splitlines()
        diff = []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
            if op in ("delete", "replace"):
                diff.append({"op": "del", "lines": a[i1:i2]})
            if op in ("insert", "replace"):
                diff.append({"op": "add", "lines": b[j1:j2]})
            if op == "equal":
                diff.append({"op": "eq", "lines": a[i1:i2]})
        g = goals(cur["agent_id"], cur["created_at"], cur["created_at"])
        return {**cur, "prev_id": prev[0]["id"] if prev else None, "diff": diff, "goals": g}

    @app.get("/api/raw/{table}/{rid}")
    def raw(table: str, rid: str, session_id: str = ""):
        if not (data_dir / f"{table}.parquet").exists() or not table.isidentifier():
            raise Missing(table)
        # turns are sorted by session_id, so the hint lets DuckDB skip row groups
        extra = " AND session_id = ?" if session_id and table == "computer_use_turns" else ""
        params = [rid, session_id] if extra else [rid]
        return one(f"SELECT * FROM {{x}} WHERE id = ?{extra}", params, x=table)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    return app


if __name__ == "__main__":
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--village", default="main-village")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    uvicorn.run(
        create_app(ROOT / "data" / "derived" / args.village), host=args.host, port=args.port
    )
