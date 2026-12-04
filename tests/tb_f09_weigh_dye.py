"""tb_f09_weigh_dye · tannbark-09 主链路（甲路径）。

事故指纹（夹具「缺秤重仍开染色鼓」）：壬班染色已开鼓，而蓝皮秤重联检未过。

定路口径（取舍段写死，只定甲一路，不与乙路径并用）：
  秤重联检核验与正式染色开鼓写入处于同一失败边界——
  开鼓请求必须引用 pass_flag=1 的 blue_weighs（NOT NULL 外键，禁空挂）；
  联检缺失/未过即拒绝，dye_drum_opens 正式区保持无新行。

本文件先于实现编写：首次运行必须全红（端点/服务尚不存在），见红后才允许改源码。
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_JSON = ROOT / "fixtures" / "tb_f09_missing_weigh_dye.json"

import app as app_module  # noqa: E402
from backend.store import SCHEMA, connect  # noqa: E402

FIXTURE_NAME = "缺秤重仍开染色鼓"
FINGERPRINT = "壬班染色已开鼓而蓝皮秤重联检未过"
LOCK_NAME = "秤重开鼓锁"


def _login(client: TestClient, username: str = "tanner") -> dict[str, str]:
    r = client.post("/api/login", json={"username": username, "password": "bark-demo"})
    assert r.status_code == 200, r.text
    return {"X-Token": r.json()["token"]}


def build_missing_weigh_dye_fixture(conn, *, rogue_open: bool = True) -> dict:
    """夹具「缺秤重仍开染色鼓」落库构造（与 fixtures/tb_f09_missing_weigh_dye.json 同窗）。

    - 901 / WGH-REN-0901：壬班蓝皮，秤重联检 pass_flag=0（未过）。
    - 902：完全没有秤重联检记录的蓝皮（缺秤重）。
    - 903 / WGH-REN-0903：已过秤蓝皮（正向开鼓 / 争用共用目标）。
    - rogue_open=True 时按旧无门禁链路直写一行正式开鼓 9101 挂在未过联检单上，
      用于复现事故指纹「缺联检仍增正式开鼓」的现场。
    """
    now = "2026-12-04T02:40:00+00:00"
    conn.executemany(
        "INSERT INTO blue_skins (id,skin_code,lot_id,shift,head_count,status,created_at,note)"
        " VALUES (?,?,?,?,?,?,?,?)",
        [
            (901, "BLUE-REN-0901", None, "壬班", 12, "联检未过", now, "壬班交接事故蓝皮"),
            (902, "BLUE-REN-0902", None, "壬班", 9, "待秤重", now, "缺蓝皮秤重联检记录"),
            (903, "BLUE-REN-0903", None, "壬班", 18, "已过秤", now, "已过秤待染蓝皮"),
            (904, "BLUE-REN-0904", None, "壬班", 7, "联检未过", now, "联检未过且尚无开鼓（纯门禁目标）"),
        ],
    )
    conn.executemany(
        """INSERT INTO blue_weighs
        (id,weigh_code,skin_id,skin_code,weight_kg,inspect_pass,pass_flag,verdict,
         fail_reason,weigher,inspector,shift,weighed_at,note)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [
            (9001, "WGH-REN-0901", 901, "BLUE-REN-0901", 86.5, 0, 0, "未过",
             "联检色差不合格", "周秤", "吴检", "壬班", now, "事故指纹：联检未过"),
            (9003, "WGH-REN-0903", 903, "BLUE-REN-0903", 92.0, 1, 1, "通过",
             "", "周秤", "吴检", "壬班", now, "已过秤联检"),
            (9004, "WGH-REN-0904", 904, "BLUE-REN-0904", 612.0, 0, 0, "未过",
             "秤重 612kg 超出联检带 [20,500]kg", "周秤", "吴检", "壬班", now,
             "未过且无开鼓行：专测门禁本身"),
        ],
    )
    rogue_id = None
    if rogue_open:
        conn.execute(
            """INSERT INTO dye_drum_opens
            (id,drum_code,drum_no,weigh_id,skin_id,skin_code,shift,operator,status,opened_at,note)
            VALUES (9101,'DRM-REN-0901-ROGUE','DYE-DRUM-03',9001,901,'BLUE-REN-0901',
                    '壬班','工段长','已开鼓',?,'事故行：缺秤重联检仍开染色鼓（旧链路直写）')""",
            (now,),
        )
        rogue_id = 9101
    conn.commit()
    return {
        "failed_skin": 901, "failed_weigh": 9001,
        "missing_skin": 902,
        "passed_skin": 903, "passed_weigh": 9003,
        "gate_only_skin": 904, "gate_only_weigh": 9004,
        "rogue_drum": rogue_id,
    }


@pytest.fixture()
def ctx(tmp_path):
    db = tmp_path / "tb_f09_weigh_dye.db"
    conn = connect(db)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.execute(
        "INSERT INTO users (id,username,password,display_name,role) VALUES "
        "(1,'tanner','bark-demo','工段长','工段长'),(2,'viewer','bark-demo','参观员','只读')"
    )
    conn.commit()
    app_module._conn = conn
    with TestClient(app_module.app) as client:
        yield SimpleNamespace(conn=conn, client=client, db=db)
    app_module._conn = None
    conn.close()


def _formal_count(conn, weigh_id: int | None = None) -> int:
    if weigh_id is None:
        return int(conn.execute("SELECT COUNT(*) FROM dye_drum_opens").fetchone()[0])
    return int(
        conn.execute("SELECT COUNT(*) FROM dye_drum_opens WHERE weigh_id=?", (weigh_id,)).fetchone()[0]
    )


# ---------------------------------------------------------------------------
# 0. 夹具本身：事故指纹必须与「缺秤重仍开染色鼓」夹具同窗对读
# ---------------------------------------------------------------------------

def test_named_fixture_file_matches_fingerprint():
    raw = json.loads(FIXTURE_JSON.read_text(encoding="utf-8"))
    assert raw["_fixture_name"] == FIXTURE_NAME
    assert raw["_fingerprint"] == FINGERPRINT
    failed = [w for w in raw["blue_weighs"] if w[0] == 9001][0]
    rogue = [d for d in raw["dye_drum_opens"] if d[0] == 9101][0]
    # 未过联检单 pass_flag 在第 7 列（索引 6）
    assert failed[6] == 0 and failed[7] == "未过"
    # 事故开鼓行挂在未过联检单上（weigh_id 在第 3 列，索引 3）
    assert rogue[3] == 9001


def test_fixture_reproduces_accident_window(ctx):
    """先用夹具复现事故：未过联检单 + 正式开鼓行同库共存。"""
    ids = build_missing_weigh_dye_fixture(ctx.conn, rogue_open=True)
    row = ctx.conn.execute(
        """
        SELECT d.id AS drum_id, d.drum_code, w.id AS weigh_id, w.pass_flag, w.verdict
        FROM dye_drum_opens d JOIN blue_weighs w ON w.id = d.weigh_id
        WHERE d.id = ?
        """,
        (ids["rogue_drum"],),
    ).fetchone()
    assert row is not None
    assert row["pass_flag"] == 0 and row["verdict"] == "未过"
    assert row["drum_code"] == "DRM-REN-0901-ROGUE"
    # 缺秤重蓝皮确实没有任何联检记录
    assert ctx.conn.execute(
        "SELECT COUNT(*) FROM blue_weighs WHERE skin_id=?", (ids["missing_skin"],)
    ).fetchone()[0] == 0


# ---------------------------------------------------------------------------
# 甲路径 · 失败测甲：缺联检仍增正式开鼓 —— 必须被事务边界断言为红（拒绝且无新行）
# ---------------------------------------------------------------------------

def test_甲_缺联检仍增正式开鼓_必须拒绝且正式区无新行(ctx):
    ids = build_missing_weigh_dye_fixture(ctx.conn, rogue_open=True)
    headers = _login(ctx.client)
    before_total = _formal_count(ctx.conn)
    before_failed = _formal_count(ctx.conn, ids["failed_weigh"])

    r = ctx.client.post(
        "/api/dye/drums",
        headers=headers,
        json={
            "drum_code": "DRM-F09-JIA-REJECT-1",
            "weigh_id": ids["failed_weigh"],
            "drum_no": "DYE-DRUM-03",
            "shift": "壬班",
            "note": "甲路径失败测：缺联检开鼓",
        },
    )

    # 见红口径：旧链路会 200 并新增正式行（指纹「缺联检仍增正式开鼓」）；
    # 定路甲后必须 400/409 拒绝，错误文案点名蓝皮秤重联检。
    assert r.status_code in (400, 409), (
        f"甲路径指纹「缺联检仍增正式开鼓」未被拦住：status={r.status_code} body={r.text}"
    )
    body = r.json()
    assert body["ok"] is False
    assert "秤重" in body["error"] and ("联检" in body["error"] or "未过" in body["error"])

    # 落库边界可断言：败则正式区保持无新行（事故行 9101 仍在，本次请求零新增）
    assert _formal_count(ctx.conn) == before_total == 1
    assert _formal_count(ctx.conn, ids["failed_weigh"]) == before_failed == 1
    assert ctx.conn.execute(
        "SELECT id FROM dye_drum_opens WHERE drum_code=?", ("DRM-F09-JIA-REJECT-1",)
    ).fetchone() is None
    # 门禁失败不得残留「秤重开鼓锁」
    assert ctx.conn.execute(
        "SELECT COUNT(*) FROM mutex_locks WHERE kind=?", (LOCK_NAME,)
    ).fetchone()[0] == 0


def test_甲_完全缺秤重的蓝皮_引用不存在联检单亦禁开(ctx):
    build_missing_weigh_dye_fixture(ctx.conn, rogue_open=False)
    headers = _login(ctx.client)
    r = ctx.client.post(
        "/api/dye/drums",
        headers=headers,
        json={"drum_code": "DRM-F09-JIA-NOWEIGH", "weigh_id": 999999, "shift": "壬班"},
    )
    assert r.status_code in (400, 409), r.text
    assert "秤重" in r.json()["error"]
    assert _formal_count(ctx.conn) == 0


def test_甲_未过联检单且无开鼓_门禁单独拦截_零新增(ctx):
    """专测门禁本身：9004 联检未过且名下没有任何开鼓行（无唯一重复兜底）。

    若把 require_passed_weigh 门禁摘掉，旧链路会在此新增正式开鼓行——
    即事故指纹「缺联检仍增正式开鼓」。
    """
    ids = build_missing_weigh_dye_fixture(ctx.conn, rogue_open=True)
    headers = _login(ctx.client)
    assert _formal_count(ctx.conn) == 1  # 仅事故行 9101
    r = ctx.client.post(
        "/api/dye/drums",
        headers=headers,
        json={
            "drum_code": "DRM-F09-JIA-GATEONLY",
            "weigh_id": ids["gate_only_weigh"],
            "drum_no": "DYE-DRUM-09",
            "shift": "壬班",
        },
    )
    assert r.status_code in (400, 409), f"门禁未拦住未过联检: {r.status_code} {r.text}"
    err = r.json()["error"]
    assert "秤重联检未过" in err and "禁止染色开鼓" in err
    assert _formal_count(ctx.conn) == 1
    assert ctx.conn.execute(
        "SELECT id FROM dye_drum_opens WHERE drum_code=?", ("DRM-F09-JIA-GATEONLY",)
    ).fetchone() is None
    assert ctx.conn.execute(
        "SELECT COUNT(*) FROM mutex_locks WHERE kind=?", (LOCK_NAME,)
    ).fetchone()[0] == 0


def test_甲_已过秤蓝皮开鼓成功_开鼓号挂已过秤蓝皮外键禁空挂(ctx):
    ids = build_missing_weigh_dye_fixture(ctx.conn, rogue_open=False)
    headers = _login(ctx.client)
    r = ctx.client.post(
        "/api/dye/drums",
        headers=headers,
        json={
            "drum_code": "DRM-F09-JIA-OK-1",
            "weigh_id": ids["passed_weigh"],
            "drum_no": "DYE-DRUM-07",
            "shift": "壬班",
            "note": "甲路径正向",
        },
    )
    assert r.status_code == 200, r.text
    item = r.json()["item"]
    assert item["drum_code"] == "DRM-F09-JIA-OK-1"
    assert item["weigh_id"] == ids["passed_weigh"]
    assert item["status"] == "已开鼓"

    # 外键必须挂到 pass_flag=1 的已过秤联检单
    row = ctx.conn.execute(
        """
        SELECT d.id, d.weigh_id, d.skin_id, w.pass_flag, w.verdict, w.weigh_code
        FROM dye_drum_opens d JOIN blue_weighs w ON w.id = d.weigh_id
        WHERE d.drum_code = ?
        """,
        ("DRM-F09-JIA-OK-1",),
    ).fetchone()
    assert row is not None
    assert row["weigh_id"] is not None and row["pass_flag"] == 1 and row["verdict"] == "通过"
    # SQLite 外键完整性：无孤儿/违例
    assert ctx.conn.execute("PRAGMA foreign_key_check").fetchall() == []
    # 蓝皮台账状态随开鼓闭环
    skin = ctx.conn.execute("SELECT status FROM blue_skins WHERE id=?", (ids["passed_skin"],)).fetchone()
    assert skin["status"] == "已开鼓"
    # 锁已释放
    assert ctx.conn.execute(
        "SELECT COUNT(*) FROM mutex_locks WHERE kind=?", (LOCK_NAME,)
    ).fetchone()[0] == 0


def test_甲_同一已过秤联检单重复开鼓_唯一边界只许一行(ctx):
    ids = build_missing_weigh_dye_fixture(ctx.conn, rogue_open=False)
    headers = _login(ctx.client)
    payload = {"weigh_id": ids["passed_weigh"], "drum_no": "DYE-DRUM-07", "shift": "壬班"}
    r1 = ctx.client.post("/api/dye/drums", headers=headers, json={**payload, "drum_code": "DRM-F09-DUP-A"})
    assert r1.status_code == 200, r1.text
    r2 = ctx.client.post("/api/dye/drums", headers=headers, json={**payload, "drum_code": "DRM-F09-DUP-B"})
    assert r2.status_code in (400, 409), r2.text
    assert _formal_count(ctx.conn, ids["passed_weigh"]) == 1


def test_甲_只读账号与匿名均不得开鼓_令牌沿用既有配置(ctx):
    build_missing_weigh_dye_fixture(ctx.conn, rogue_open=False)
    viewer = _login(ctx.client, "viewer")
    r_viewer = ctx.client.post(
        "/api/dye/drums",
        headers=viewer,
        json={"drum_code": "DRM-F09-VIEWER", "weigh_id": 9003, "shift": "壬班"},
    )
    assert r_viewer.status_code == 401
    r_anon = ctx.client.post(
        "/api/dye/drums",
        json={"drum_code": "DRM-F09-ANON", "weigh_id": 9003, "shift": "壬班"},
    )
    assert r_anon.status_code == 401
    assert _formal_count(ctx.conn) == 0

    me = ctx.client.get("/api/me", headers=_login(ctx.client))
    assert me.status_code == 200 and me.json()["user"]["username"] == "tanner"


# ---------------------------------------------------------------------------
# 双侧落笔：蓝皮秤重服务与染色开鼓服务必须同时存在且接线（禁止单点救齐）
# ---------------------------------------------------------------------------

def test_收工落点_秤重服务与染色开鼓服务双侧落笔(ctx):
    weigh_src = (ROOT / "backend" / "weigh_flow.py").read_text(encoding="utf-8")
    dye_src = (ROOT / "backend" / "dye_flow.py").read_text(encoding="utf-8")
    app_src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "def record_weigh" in weigh_src
    assert "def require_passed_weigh" in weigh_src
    assert "def open_dye_drum" in dye_src
    # 甲路径口径在染色服务内写死：同一失败边界 + 外键门禁
    assert "require_passed_weigh" in dye_src
    assert LOCK_NAME in dye_src
    assert "/api/weigh/records" in app_src
    assert "/api/dye/drums" in app_src
