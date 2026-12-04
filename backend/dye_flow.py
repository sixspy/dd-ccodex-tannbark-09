"""染色开鼓服务（tannbark-09 主链路落点之二）。

取舍段 · 定路（只此一路，禁止与乙路径并用）：
  【甲路径 · 同事务失败边界】秤重联检核验（weigh_flow.require_passed_weigh）
  与正式开鼓写入 dye_drum_opens 走同一调用边界：
    1. 校验开鼓号；
    2. 核验 weigh_id 指向 pass_flag=1 的 blue_weighs（不存在/未过即拒，零写入）；
    3. 占争用锁「秤重开鼓锁」（mutex.LOCK_WEIGH_DYE，按蓝皮 skin_id 分槽）；
    4. 锁内复查 + 写入正式开鼓行（weigh_id NOT NULL UNIQUE 外键，禁空挂）+ 皮态闭环；
    5. 提交后释放锁。
  任一步失败：不产生正式开鼓新行（失败边界可被 tests/tb_f09_weigh_dye 断言）。

  明确不采用乙路径：不建影子开鼓匣、不做「正式栏升正前静默 + 原子迁入」。
  染色页假绿由 dye_overview() 读模型按真实联检单计算 openable 消除（见 mirage 测试）。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from backend import identity, mutex, policy, weigh_flow


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def list_drums(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """正式染色开鼓栏（联表回挂秤重联检结论，便于同窗对读事故行）。"""
    rows = conn.execute(
        """
        SELECT d.*, w.weigh_code, w.pass_flag AS weigh_pass_flag,
               w.verdict AS weigh_verdict, w.weight_kg AS weigh_weight_kg,
               w.shift AS weigh_shift
        FROM dye_drum_opens d
        JOIN blue_weighs w ON w.id = d.weigh_id
        ORDER BY d.id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def open_dye_drum(
    conn: sqlite3.Connection,
    user: dict,
    *,
    drum_code: str,
    weigh_id: int,
    drum_no: str = "",
    shift: str = "壬班",
    note: str = "",
) -> dict[str, Any]:
    """甲路径：缺已过秤联检即拒；成功则正式区新增一行并挂已过秤蓝皮外键。"""
    drum_code = policy.require_text(drum_code, "开鼓号")
    shift = policy.require_text(shift or "壬班", "班次")
    drum_no = (drum_no or "").strip()
    holder = user.get("username") or user.get("display_name") or "unknown"

    if conn.execute(
        "SELECT id FROM dye_drum_opens WHERE drum_code=?", (drum_code,)
    ).fetchone():
        raise policy.RuleError("染色开鼓号重复")

    # 门禁一（甲路径失败边界的前闸）：联检必须存在且通过；失败时本函数尚未写任何正式行。
    weigh = weigh_flow.require_passed_weigh(conn, weigh_id)
    skin = conn.execute(
        "SELECT * FROM blue_skins WHERE id=?", (int(weigh["skin_id"]),)
    ).fetchone()
    if not skin:
        raise policy.RuleError("蓝皮台账缺失，禁止染色开鼓")

    if conn.execute(
        "SELECT id FROM dye_drum_opens WHERE weigh_id=?", (int(weigh_id),)
    ).fetchone():
        raise policy.RuleError("该已过秤蓝皮秤重联检单已挂染色开鼓，禁止重复开鼓")

    # 门禁二（争用段）：钉死「秤重开鼓锁」，按蓝皮分槽仲裁并发双请求。
    mutex.claim_lock(conn, mutex.LOCK_WEIGH_DYE, int(skin["id"]), holder)
    try:
        # 锁内复查，堵住 claim 与写入之间的窗口；UNIQUE(weigh_id) 是最终落库边界。
        if conn.execute(
            "SELECT id FROM dye_drum_opens WHERE weigh_id=?", (int(weigh_id),)
        ).fetchone():
            raise policy.RuleError("该已过秤蓝皮秤重联检单已挂染色开鼓，禁止重复开鼓")
        try:
            conn.execute(
                """
                INSERT INTO dye_drum_opens
                (drum_code, drum_no, weigh_id, skin_id, skin_code, shift,
                 operator, status, opened_at, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, '已开鼓', ?, ?)
                """,
                (
                    drum_code,
                    drum_no,
                    int(weigh_id),
                    int(skin["id"]),
                    weigh["skin_code"] or skin["skin_code"],
                    shift,
                    user.get("display_name", ""),
                    _now(),
                    note or "",
                ),
            )
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            raise policy.RuleError(
                "秤重开鼓并发冲突：同一蓝皮联检单已有正式开鼓行（秤重开鼓锁仲裁）"
            ) from exc
        conn.execute(
            "UPDATE blue_skins SET status='已开鼓' WHERE id=?", (int(skin["id"]),)
        )
        conn.commit()
        identity.audit(
            conn,
            user["username"],
            "染色开鼓",
            f"{drum_code} 挂 {weigh['weigh_code']}（{skin['skin_code']} {shift}）",
        )
    finally:
        mutex.release(conn, mutex.LOCK_WEIGH_DYE, int(skin["id"]), holder)

    did = conn.execute(
        "SELECT id FROM dye_drum_opens WHERE drum_code=?", (drum_code,)
    ).fetchone()["id"]
    return dict(
        conn.execute(
            """
            SELECT d.*, w.weigh_code, w.pass_flag AS weigh_pass_flag,
                   w.verdict AS weigh_verdict
            FROM dye_drum_opens d JOIN blue_weighs w ON w.id = d.weigh_id
            WHERE d.id=?
            """,
            (did,),
        ).fetchone()
    )


def dye_overview(conn: sqlite3.Connection) -> dict[str, Any]:
    """工序总览/染色页共用的闸口读模型。

    openable 只由真实数据推导：存在 pass_flag=1 且尚未被正式开鼓占用的联检单
    才为 True。事故行（正式鼓挂未过联检）标 anomaly=True 并给红因，
    绝不在页面上刷成可开假绿。
    """
    skins = weigh_flow.list_skins(conn)
    items: list[dict[str, Any]] = []
    for s in skins:
        drum = None
        if s.get("drum_code"):
            drum_row = conn.execute(
                "SELECT * FROM dye_drum_opens WHERE drum_code=?", (s["drum_code"],)
            ).fetchone()
            drum = dict(drum_row) if drum_row else None

        latest_pass = s.get("latest_pass_flag")
        latest_weigh_id = s.get("weigh_id")
        anomaly = bool(
            drum is not None and latest_weigh_id is not None and int(latest_pass or 0) == 0
        )

        usable = conn.execute(
            """
            SELECT w.* FROM blue_weighs w
            WHERE w.skin_id = ? AND w.pass_flag = 1
              AND NOT EXISTS (SELECT 1 FROM dye_drum_opens d WHERE d.weigh_id = w.id)
            ORDER BY w.id DESC LIMIT 1
            """,
            (s["id"],),
        ).fetchone()

        if drum is not None:
            if anomaly:
                reason = (
                    f"事故挂账：开鼓 {drum['drum_code']} 已入正式栏，"
                    f"但蓝皮秤重联检 {s.get('latest_weigh_code')} 未过"
                    f"（{s.get('latest_fail_reason') or '联检不合格'}）；假绿已摘除，须夜班复核"
                )
                openable = False
                gate_weigh_id = None
            else:
                reason = (
                    f"已开染色鼓 {drum['drum_code']}"
                    f"（挂已过秤联检 {s.get('latest_weigh_code')}）"
                )
                openable = False
                gate_weigh_id = None
        elif usable is not None:
            openable = True
            gate_weigh_id = int(usable["id"])
            reason = f"蓝皮秤重联检 {usable['weigh_code']} 已通过，可开染色鼓"
        elif latest_weigh_id is not None and int(latest_pass or 0) == 0:
            openable = False
            gate_weigh_id = None
            reason = (
                f"蓝皮秤重联检未过（{s.get('latest_weigh_code')}："
                f"{s.get('latest_fail_reason') or '联检不合格'}），禁止染色开鼓"
            )
        else:
            openable = False
            gate_weigh_id = None
            reason = "缺蓝皮秤重联检记录，禁止染色开鼓"

        items.append(
            {
                "skin_id": s["id"],
                "skin_code": s["skin_code"],
                "shift": s["shift"],
                "skin_status": s["status"],
                "head_count": s["head_count"],
                "weigh_id": latest_weigh_id,
                "weigh_code": s.get("latest_weigh_code"),
                "weight_kg": s.get("latest_weight_kg"),
                "pass_flag": int(latest_pass) if latest_pass is not None else None,
                "verdict": s.get("latest_verdict"),
                "fail_reason": s.get("latest_fail_reason") or "",
                "openable": bool(openable),
                "gate_weigh_id": gate_weigh_id,
                "reason": reason,
                "anomaly": anomaly,
                "drum": drum,
            }
        )
    return {"items": items, "drums": list_drums(conn)}
