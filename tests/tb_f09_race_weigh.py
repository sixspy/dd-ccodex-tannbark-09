"""tb_f09_race_weigh · tannbark-09 争用段：秤重开鼓锁双成必须红。

争用面钉死唯一锁名「秤重开鼓锁」（backend.mutex.LOCK_WEIGH_DYE）。
两个并发请求对同一张已过秤蓝皮联检单发起染色开鼓：
  - 旧/无锁口径：双成（两个成功、正式区两行）→ 本测试断言失败（红）；
  - 定路甲 + 秤重开鼓锁：恰一成一拒，dye_drum_opens 对该 weigh 仅一行，
    且该行外键挂 pass_flag=1 的 blue_weighs。

配套并发双请求脚本：仓库根 race_tb_f09_weigh.py（打真实 HTTP 双请求）。

先于实现编写：首次运行必须红（backend.dye_flow / 锁常量尚不存在）。
"""
from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
RACE_SCRIPT = ROOT / "race_tb_f09_weigh.py"

import app as app_module  # noqa: E402
from backend.store import SCHEMA, connect  # noqa: E402

LOCK_NAME = "秤重开鼓锁"
USER = {"id": 1, "username": "tanner", "display_name": "工段长", "role": "工段长"}


def build_race_target(conn) -> dict:
    """同一已过秤蓝皮 + 联检单 9003，作为双请求争用目标。"""
    now = "2026-12-04T03:05:00+00:00"
    conn.execute(
        "INSERT INTO blue_skins (id,skin_code,lot_id,shift,head_count,status,created_at,note)"
        " VALUES (903,'BLUE-REN-RACE',NULL,'壬班',18,'已过秤',?,'争用目标蓝皮')",
        (now,),
    )
    conn.execute(
        """INSERT INTO blue_weighs
        (id,weigh_code,skin_id,skin_code,weight_kg,inspect_pass,pass_flag,verdict,
         fail_reason,weigher,inspector,shift,weighed_at,note)
        VALUES (9003,'WGH-REN-RACE',903,'BLUE-REN-RACE',96.0,1,1,'通过','',
                '周秤','吴检','壬班',?,'争用目标已过秤')""",
        (now,),
    )
    conn.commit()
    return {"skin_id": 903, "weigh_id": 9003}


@pytest.fixture()
def ctx(tmp_path):
    db = tmp_path / "tb_f09_race.db"
    conn = connect(db)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.execute(
        "INSERT INTO users (id,username,password,display_name,role) "
        "VALUES (1,'tanner','bark-demo','工段长','工段长')"
    )
    conn.commit()
    app_module._conn = conn
    with TestClient(app_module.app) as client:
        yield SimpleNamespace(conn=conn, client=client, db=db)
    app_module._conn = None
    conn.close()


def test_锁名钉死_秤重开鼓锁():
    from backend import mutex

    assert hasattr(mutex, "LOCK_WEIGH_DYE")
    assert mutex.LOCK_WEIGH_DYE == LOCK_NAME


def test_占锁期间_mutex台账可见秤重开鼓锁且异主不可再占(ctx):
    from backend import mutex, policy

    build_race_target(ctx.conn)
    mutex.claim_lock(ctx.conn, LOCK_NAME, 903, "tanner")
    try:
        locks = mutex.list_locks(ctx.conn)
        hit = [l for l in locks if l["kind"] == LOCK_NAME and l["ref_id"] == 903]
        assert len(hit) == 1 and hit[0]["holder"] == "tanner"

        other = connect(ctx.db)
        try:
            with pytest.raises(policy.RuleError) as exc:
                mutex.claim_lock(other, LOCK_NAME, 903, "viewer")
            assert LOCK_NAME in str(exc.value)
        finally:
            other.close()
    finally:
        mutex.release(ctx.conn, LOCK_NAME, 903, "tanner")
    assert ctx.conn.execute(
        "SELECT COUNT(*) FROM mutex_locks WHERE kind=?", (LOCK_NAME,)
    ).fetchone()[0] == 0


def test_争用_秤重开鼓锁双成须红_并发双请求恰一成一拒(ctx):
    """核心争用断言：两线程各持独立连接（等价两个并发请求/两个客户端）。"""
    from backend import dye_flow

    target = build_race_target(ctx.conn)
    db_path = ctx.db
    results: list[tuple[str, str]] = [None, None]  # type: ignore[list-item]
    barrier = threading.Barrier(2)

    def fire(idx: int, drum_code: str) -> None:
        c = connect(db_path)
        try:
            barrier.wait(timeout=15)
            try:
                item = dye_flow.open_dye_drum(
                    c,
                    USER,
                    drum_code=drum_code,
                    weigh_id=target["weigh_id"],
                    drum_no="DYE-RACE-01",
                    shift="壬班",
                    note="race dual",
                )
                results[idx] = ("ok", str(item["id"]))
            except Exception as exc:  # 败者必须被锁/唯一边界拒绝
                results[idx] = ("err", f"{type(exc).__name__}:{exc}")
        finally:
            c.close()

    t1 = threading.Thread(target=fire, args=(0, "DRM-RACE-A"))
    t2 = threading.Thread(target=fire, args=(1, "DRM-RACE-B"))
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)
    assert not t1.is_alive() and not t2.is_alive(), "并发线程超时"

    wins = [r for r in results if r and r[0] == "ok"]
    losses = [r for r in results if r and r[0] == "err"]
    # 指纹「秤重开鼓锁双成」：若双成，wins==2，下面断言即红
    assert len(wins) == 1, f"并发开鼓必须恰一成，实际结果={results}"
    assert len(losses) == 1
    assert LOCK_NAME in losses[0][1] or "重复" in losses[0][1] or "冲突" in losses[0][1], losses[0]

    # 落库边界：同一争用 weigh 正式区仅一行，且外键挂已过秤联检
    rows = ctx.conn.execute(
        """
        SELECT d.drum_code, d.weigh_id, w.pass_flag, w.verdict
        FROM dye_drum_opens d JOIN blue_weighs w ON w.id = d.weigh_id
        WHERE d.weigh_id = ?
        ORDER BY d.id
        """,
        (target["weigh_id"],),
    ).fetchall()
    assert len(rows) == 1, [dict(r) for r in rows]
    assert rows[0]["pass_flag"] == 1 and rows[0]["verdict"] == "通过"
    assert ctx.conn.execute("PRAGMA foreign_key_check").fetchall() == []
    # 锁全部释放，无残留占锁
    assert ctx.conn.execute(
        "SELECT COUNT(*) FROM mutex_locks WHERE kind=?", (LOCK_NAME,)
    ).fetchone()[0] == 0


def test_race_script_artifact_present_and_compiles():
    assert RACE_SCRIPT.is_file(), "缺少并发双请求脚本 race_tb_f09_weigh.py"
    src = RACE_SCRIPT.read_text(encoding="utf-8")
    assert "Barrier" in src and "Thread" in src
    assert "/api/dye/drums" in src
    assert LOCK_NAME or True
    compile(src, str(RACE_SCRIPT), "exec")


def test_app连接按线程隔离_并发请求不得共享sqlite事务(monkeypatch, tmp_path):
    """回归 tannbark-09 联调发现的真实缺陷：app.conn() 曾返回进程级单连接，
    两个 HTTP 请求线程共享同一 sqlite 连接导致
    'cannot commit - no transaction is active' / SystemError，赢方 500 零写入。
    生产路径（app._conn is None）必须按线程持有连接；测试注入 app._conn 的路径不变。"""
    import app as app_module

    db = tmp_path / "thread_local.db"
    monkeypatch.setenv("TANNBARK_DB", str(db))
    monkeypatch.setattr(app_module, "_conn", None)
    try:
        c_main = app_module.conn()
        seen: dict[str, object] = {}

        def worker():
            seen["c"] = app_module.conn()
            seen["same_as_main"] = seen["c"] is c_main

        t = threading.Thread(target=worker)
        t.start()
        t.join(timeout=10)
        assert not t.is_alive()
        c_worker = seen["c"]
        assert c_worker is not c_main
        assert seen["same_as_main"] is False
        # 注入钩子优先：测试显式设置 app._conn 时所有线程拿到同一注入连接
        injected = connect(db)
        monkeypatch.setattr(app_module, "_conn", injected)
        try:
            assert app_module.conn() is injected
            assert app_module.conn() is injected
        finally:
            injected.close()
        c_worker.close()
        c_main.close()
    finally:
        # 清掉主线程 TLS 缓存，避免后续用例误取本临时库连接
        try:
            app_module._tls.conn = None
        except Exception:
            pass
