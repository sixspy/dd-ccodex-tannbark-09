"""实体级互斥，防止并发结批与重复扣面积。"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from backend import policy


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# tannbark-09 争用面钉死的唯一锁名：秤重开鼓锁（按蓝皮 skin_id 分槽）。
LOCK_WEIGH_DYE = policy.WEIGH_DYE_LOCK_KIND


def acquire(conn: sqlite3.Connection, kind: str, ref_id: int, holder: str, ttl_sec: int = 900) -> None:
    kind = kind.strip()
    conn.execute(
        """
        INSERT INTO mutex_locks (kind, ref_id, holder, acquired_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(kind, ref_id) DO UPDATE SET
          holder=excluded.holder,
          acquired_at=excluded.acquired_at
        WHERE mutex_locks.holder = excluded.holder
        """,
        (kind, ref_id, holder, _now()),
    )
    row = conn.execute(
        "SELECT holder FROM mutex_locks WHERE kind=? AND ref_id=?",
        (kind, ref_id),
    ).fetchone()
    if row and row["holder"] != holder:
        raise PermissionError(f"资源被 {row['holder']} 占用")
    conn.commit()


def release(conn: sqlite3.Connection, kind: str, ref_id: int, holder: str) -> None:
    conn.execute(
        "DELETE FROM mutex_locks WHERE kind=? AND ref_id=? AND holder=?",
        (kind, ref_id, holder),
    )
    conn.commit()


def claim_lock(conn: sqlite3.Connection, kind: str, ref_id: int, holder: str) -> None:
    """严格占锁：以 mutex_locks 的 UNIQUE(kind, ref_id) 为仲裁，INSERT 即占。

    与旧 acquire 的同持有者 upsert 不同，这里绝不抢占异主锁：
    并发双请求只有一个 INSERT 成功，败者抛 policy.LockContention
    （文案钉死锁名「秤重开鼓锁」），由染色开鼓服务转成业务拒绝。
    """
    kind = (kind or "").strip()
    ref_id = int(ref_id)
    try:
        conn.execute(
            """
            INSERT INTO mutex_locks (kind, ref_id, holder, acquired_at)
            VALUES (?, ?, ?, ?)
            """,
            (kind, ref_id, holder, _now()),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        row = conn.execute(
            "SELECT holder FROM mutex_locks WHERE kind=? AND ref_id=?",
            (kind, ref_id),
        ).fetchone()
        who = row["holder"] if row and row["holder"] else "其他并发请求"
        raise policy.LockContention(
            f"争用锁「{kind}」已被 {who} 持有；秤重开鼓并发双成禁止，本请求拒绝"
        ) from exc


@contextmanager
def weigh_dye_lock(conn: sqlite3.Connection, skin_id: int, holder: str):
    """「秤重开鼓锁」上下文：进入占锁，退出（含异常）释放。"""
    claim_lock(conn, LOCK_WEIGH_DYE, int(skin_id), holder)
    try:
        yield
    finally:
        release(conn, LOCK_WEIGH_DYE, int(skin_id), holder)


def list_locks(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT id, kind, ref_id, holder, acquired_at FROM mutex_locks ORDER BY acquired_at DESC"
    ).fetchall()
    return [dict(r) for r in rows]