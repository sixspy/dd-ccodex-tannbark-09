"""tb_f09_mirage_dye · tannbark-09 乙侧指纹：染色页把缺秤重刷成可开假绿。

注意：本文件测的是「读模型 + 染色页」这一独立服务面的假绿（mirage），
不是乙路径的影子开鼓匣写架构。写链路取舍已定甲路径（见 tb_f09_weigh_dye），
不建影子匣、不做静默升正迁移；假绿由服务端总览闸口按真实已过秤联检单计算
openable，染色页只许渲染服务端结论，禁止把缺秤重蓝皮刷成可开绿。

先于实现编写：首次运行必须红（/api/dye/overview 与 dye.js 尚不存在）。
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
DYE_JS = ROOT / "frontend" / "js" / "views" / "dye.js"
WEIGH_JS = ROOT / "frontend" / "js" / "views" / "weigh.js"
API_JS = ROOT / "frontend" / "js" / "api.js"
INDEX_HTML = ROOT / "frontend" / "index.html"
APP_JS = ROOT / "frontend" / "js" / "app.js"

import app as app_module  # noqa: E402
from backend.store import SCHEMA, connect  # noqa: E402

MIRAGE_FINGERPRINT = "染色页把缺秤重刷成可开假绿"


def _login(client: TestClient) -> dict[str, str]:
    r = client.post("/api/login", json={"username": "tanner", "password": "bark-demo"})
    assert r.status_code == 200, r.text
    return {"X-Token": r.json()["token"]}


def build_scenario(conn) -> dict:
    """三类蓝皮同窗：901 联检未过且已有事故开鼓；902 完全缺秤重；903 已过秤。"""
    now = "2026-12-04T02:40:00+00:00"
    conn.executemany(
        "INSERT INTO blue_skins (id,skin_code,lot_id,shift,head_count,status,created_at,note)"
        " VALUES (?,?,?,?,?,?,?,?)",
        [
            (901, "BLUE-REN-0901", None, "壬班", 12, "联检未过", now, "事故蓝皮"),
            (902, "BLUE-REN-0902", None, "壬班", 9, "待秤重", now, "缺秤重"),
            (903, "BLUE-REN-0903", None, "壬班", 18, "已过秤", now, "已过秤"),
        ],
    )
    conn.executemany(
        """INSERT INTO blue_weighs
        (id,weigh_code,skin_id,skin_code,weight_kg,inspect_pass,pass_flag,verdict,
         fail_reason,weigher,inspector,shift,weighed_at,note)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [
            (9001, "WGH-REN-0901", 901, "BLUE-REN-0901", 86.5, 0, 0, "未过",
             "联检色差不合格", "周秤", "吴检", "壬班", now, ""),
            (9003, "WGH-REN-0903", 903, "BLUE-REN-0903", 92.0, 1, 1, "通过",
             "", "周秤", "吴检", "壬班", now, ""),
        ],
    )
    # 事故行：未过联检却已写入正式染色开鼓栏
    conn.execute(
        """INSERT INTO dye_drum_opens
        (id,drum_code,drum_no,weigh_id,skin_id,skin_code,shift,operator,status,opened_at,note)
        VALUES (9101,'DRM-REN-0901-ROGUE','DYE-DRUM-03',9001,901,'BLUE-REN-0901',
                '壬班','工段长','已开鼓',?,'事故行')""",
        (now,),
    )
    conn.commit()
    return {"failed": "BLUE-REN-0901", "missing": "BLUE-REN-0902", "passed": "BLUE-REN-0903"}


@pytest.fixture()
def ctx(tmp_path):
    db = tmp_path / "tb_f09_mirage.db"
    conn = connect(db)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.execute(
        "INSERT INTO users (id,username,password,display_name,role) VALUES "
        "(1,'tanner','bark-demo','工段长','工段长')"
    )
    conn.commit()
    app_module._conn = conn
    with TestClient(app_module.app) as client:
        yield SimpleNamespace(conn=conn, client=client)
    app_module._conn = None
    conn.close()


def _gate_map(client: TestClient, headers: dict) -> dict[str, dict]:
    r = client.get("/api/dye/overview", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True
    return {item["skin_code"]: item for item in data["items"]}


def test_乙侧_缺秤重蓝皮在总览闸口不得为可开(ctx):
    build_scenario(ctx.conn)
    headers = _login(ctx.client)
    gates = _gate_map(ctx.client, headers)

    failed = gates["BLUE-REN-0901"]
    missing = gates["BLUE-REN-0902"]
    passed = gates["BLUE-REN-0903"]

    # 事故蓝皮：联检未过 → openable 必须为 False，且事故挂账要显式标红
    assert failed["pass_flag"] == 0
    assert failed["openable"] is False, MIRAGE_FINGERPRINT
    assert failed.get("anomaly") is True
    assert "秤重" in failed["reason"] and ("未过" in failed["reason"] or "联检" in failed["reason"])
    assert failed["drum"] is not None and failed["drum"]["drum_code"] == "DRM-REN-0901-ROGUE"

    # 完全缺秤重的蓝皮：不得被刷成可开
    assert missing["weigh_id"] is None
    assert missing["openable"] is False, MIRAGE_FINGERPRINT
    assert "缺" in missing["reason"] and "秤重" in missing["reason"]

    # 真·已过秤蓝皮才允许可开（绿灯只能挂在 pass_flag=1 的联检单上）
    assert passed["openable"] is True
    assert passed["gate_weigh_id"] == 9003
    assert passed["pass_flag"] == 1

    # 全量口径：任何 openable=true 的行都必须能追溯到已过秤联检单
    for code, g in gates.items():
        if g["openable"]:
            assert g["pass_flag"] == 1 and g["weigh_id"] is not None


def test_染色页源码_绿灯与开鼓按钮必须由服务端openable闸口驱动():
    assert DYE_JS.is_file(), "染色页 frontend/js/views/dye.js 缺失"
    src = DYE_JS.read_text(encoding="utf-8")
    # 数据来自总览闸口，而不是页面自己猜状态
    assert "BarkApi.dyeOverview" in src
    assert "BarkApi.dyeOpen" in src
    assert "row.openable" in src
    # 缺秤重/未过行的开鼓按钮必须禁用或不渲染（假绿无法点出开鼓）
    assert ':disabled="!row.openable"' in src or 'v-if="row.openable"' in src
    # 必须有显式的禁开/缺联检红色文案分支
    assert ("禁开" in src or "缺联检" in src or "联检未过" in src)
    # 红色标签必须绑定不合格/不可开状态，禁止无条件 ok 绿标
    assert "tag bad" in src


def test_秤重页与接线_按秤重页起手再核染色页():
    assert WEIGH_JS.is_file(), "秤重页 frontend/js/views/weigh.js 缺失"
    wsrc = WEIGH_JS.read_text(encoding="utf-8")
    assert "BarkApi.weighRecords" in wsrc
    assert "BarkApi.weighRecord" in wsrc
    assert "蓝皮秤重" in wsrc or "秤重联检" in wsrc

    api_src = API_JS.read_text(encoding="utf-8")
    for name in ("weighRecords", "weighRecord", "blueSkins", "dyeOverview", "dyeDrums", "dyeOpen"):
        assert name in api_src, f"api.js 缺少 {name}"

    html = INDEX_HTML.read_text(encoding="utf-8")
    assert 'js/views/weigh.js' in html and 'js/views/dye.js' in html

    app_src = APP_JS.read_text(encoding="utf-8")
    assert "ViewWeigh" in app_src and "ViewDye" in app_src
    assert "蓝皮秤重" in app_src and "染色开鼓" in app_src


def test_总览服务纳入f09闸口统计_不是只改角标(ctx):
    build_scenario(ctx.conn)
    headers = _login(ctx.client)
    r = ctx.client.get("/api/dashboard", headers=headers)
    assert r.status_code == 200, r.text
    stats = r.json()["data"]
    assert stats.get("blue_skins", 0) >= 3
    assert stats.get("blue_weighs", 0) >= 2
    assert stats.get("passed_weighs", 0) >= 1
    assert stats.get("dye_drums", 0) >= 1


def test_染色总览需登录_匿名不可读(ctx):
    build_scenario(ctx.conn)
    r = ctx.client.get("/api/dye/overview")
    assert r.status_code == 401


def test_前端JS语法检查_node_available_then_check():
    node = shutil.which("node")
    if not node:
        pytest.skip("环境无 node，跳过 JS 语法检查")
    for f in (DYE_JS, WEIGH_JS, API_JS, APP_JS):
        proc = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
        assert proc.returncode == 0, f"{f.name} 语法错误:\n{proc.stderr}"
