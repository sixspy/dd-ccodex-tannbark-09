"""蓝皮秤重联检服务（tannbark-09 主链路前闸）。

领域口径：壬班（及各班）蓝皮先过秤、做秤重+皮面联检，生成
blue_weighs 联检单；pass_flag=1（重量在带内且联检结论合格）才是
染色开鼓可挂的「已过秤蓝皮」。

正确性口径（取舍段定甲路径，写死）：
  - 秤重联检记录本身如实落库（未过也留痕，verdict=未过 + fail_reason）；
  - 染色开鼓只允许引用 pass_flag=1 的联检单，门禁函数 require_passed_weigh
    由染色开鼓服务在同一失败边界内调用；
  - 本服务不提供任何「跳过联检直接开鼓」的写口。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from backend import identity, policy


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def evaluate_weigh(weight_kg: float, inspect_pass: bool) -> tuple[int, str, str]:
    """秤重联检判定：重量带 + 联检结论双条件，返回 (pass_flag, verdict, fail_reason)。"""
    reasons: list[str] = []
    w = float(weight_kg)
    if not (policy.WEIGH_WEIGHT_MIN_KG <= w <= policy.WEIGH_WEIGHT_MAX_KG):
        reasons.append(
            f"秤重 {w:g}kg 超出联检带 "
            f"[{policy.WEIGH_WEIGHT_MIN_KG:g},{policy.WEIGH_WEIGHT_MAX_KG:g}]kg"
        )
    if not inspect_pass:
        reasons.append("皮面/联检项判定不合格")
    if reasons:
        return 0, "未过", "；".join(reasons)
    return 1, "通过", ""


def ensure_skin(
    conn: sqlite3.Connection,
    skin_code: str,
    *,
    shift: str = "壬班",
    lot_id: int | None = None,
    note: str = "",
) -> sqlite3.Row:
    """按蓝皮号取台账；不存在则自动建档（秤重页/脚本可直接开秤）。"""
    row = conn.execute(
        "SELECT * FROM blue_skins WHERE skin_code=?", (skin_code,)
    ).fetchone()
    if row:
        return row
    cur = conn.execute(
        """
        INSERT INTO blue_skins (skin_code, lot_id, shift, head_count, status, created_at, note)
        VALUES (?, ?, ?, 1, '待秤重', ?, ?)
        """,
        (skin_code, lot_id, (shift or "壬班").strip(), _now(), note or ""),
    )
    conn.commit()
    return conn.execute("SELECT * FROM blue_skins WHERE id=?", (cur.lastrowid,)).fetchone()


def record_weigh(
    conn: sqlite3.Connection,
    user: dict,
    *,
    weigh_code: str,
    skin_code: str,
    weight_kg: float,
    shift: str = "壬班",
    inspect_pass: bool = True,
    lot_id: int | None = None,
    weigher: str = "",
    inspector: str = "",
    note: str = "",
) -> dict[str, Any]:
    """登记一张蓝皮秤重联检单（过/未过均留痕）。"""
    weigh_code = policy.require_text(weigh_code, "秤重联检单号")
    skin_code = policy.require_text(skin_code, "蓝皮号")
    shift = policy.require_text(shift or "壬班", "班次")
    weight_kg = policy.require_positive(weight_kg, "秤重公斤")
    if conn.execute(
        "SELECT id FROM blue_weighs WHERE weigh_code=?", (weigh_code,)
    ).fetchone():
        raise policy.RuleError("蓝皮秤重联检单号重复")
    skin = ensure_skin(conn, skin_code, shift=shift, lot_id=lot_id)
    flag, verdict, fail_reason = evaluate_weigh(weight_kg, bool(inspect_pass))
    conn.execute(
        """
        INSERT INTO blue_weighs
        (weigh_code, skin_id, skin_code, weight_kg, inspect_pass, pass_flag, verdict,
         fail_reason, weigher, inspector, shift, weighed_at, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            weigh_code,
            int(skin["id"]),
            skin_code,
            round(float(weight_kg), 2),
            1 if inspect_pass else 0,
            flag,
            verdict,
            fail_reason,
            weigher or user.get("display_name", ""),
            inspector or user.get("display_name", ""),
            shift,
            _now(),
            note or "",
        ),
    )
    conn.execute(
        "UPDATE blue_skins SET status=? WHERE id=?",
        ("已过秤" if flag else "联检未过", int(skin["id"])),
    )
    conn.commit()
    identity.audit(
        conn,
        user["username"],
        "蓝皮秤重联检",
        f"{weigh_code} {skin_code} {verdict}" + (f"（{fail_reason}）" if fail_reason else ""),
    )
    wid = conn.execute(
        "SELECT id FROM blue_weighs WHERE weigh_code=?", (weigh_code,)
    ).fetchone()["id"]
    return dict(conn.execute("SELECT * FROM blue_weighs WHERE id=?", (wid,)).fetchone())


def list_records(
    conn: sqlite3.Connection,
    skin_code: str | None = None,
    pass_flag: int | None = None,
) -> list[dict]:
    sql = """
        SELECT w.*, s.shift AS skin_shift, s.status AS skin_status
        FROM blue_weighs w
        JOIN blue_skins s ON s.id = w.skin_id
        WHERE 1=1
    """
    params: list[Any] = []
    if skin_code:
        sql += " AND w.skin_code=?"
        params.append(skin_code)
    if pass_flag is not None:
        sql += " AND w.pass_flag=?"
        params.append(int(pass_flag))
    sql += " ORDER BY w.id DESC"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def list_skins(conn: sqlite3.Connection) -> list[dict]:
    """蓝皮台账（秤重页起手视图）：每皮最新联检结论 + 最新正式开鼓号。"""
    rows = conn.execute(
        """
        SELECT
          s.id, s.skin_code, s.lot_id, s.shift, s.head_count, s.status,
          s.created_at, s.note,
          w.id AS weigh_id, w.weigh_code AS latest_weigh_code,
          w.weight_kg AS latest_weight_kg, w.pass_flag AS latest_pass_flag,
          w.verdict AS latest_verdict, w.fail_reason AS latest_fail_reason,
          w.weighed_at AS latest_weighed_at,
          (SELECT d.drum_code FROM dye_drum_opens d
             WHERE d.skin_id = s.id ORDER BY d.id DESC LIMIT 1) AS drum_code
        FROM blue_skins s
        LEFT JOIN (
          SELECT w1.* FROM blue_weighs w1
          JOIN (SELECT skin_id, MAX(id) AS mid FROM blue_weighs GROUP BY skin_id) m
            ON m.mid = w1.id
        ) w ON w.skin_id = s.id
        ORDER BY s.id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def require_passed_weigh(conn: sqlite3.Connection, weigh_id: int) -> sqlite3.Row:
    """染色开鼓前闸：联检单必须存在且 pass_flag=1，否则业务拒绝。"""
    try:
        wid = int(weigh_id)
    except (TypeError, ValueError) as exc:
        raise policy.RuleError("蓝皮秤重联检单ID无效，禁止染色开鼓") from exc
    row = conn.execute("SELECT * FROM blue_weighs WHERE id=?", (wid,)).fetchone()
    if not row:
        raise policy.RuleError("蓝皮秤重联检记录不存在，禁止染色开鼓（开鼓号禁空挂）")
    if policy.WEIGH_JOINT_MUST_PASS_FOR_DYE and not int(row["pass_flag"]):
        reason = row["fail_reason"] or row["verdict"] or "联检未过"
        raise policy.RuleError(
            f"蓝皮秤重联检未过（{row['weigh_code']}：{reason}），禁止染色开鼓"
        )
    return row
