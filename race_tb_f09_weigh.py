#!/usr/bin/env python3
"""race_tb_f09_weigh · tannbark-09「秤重开鼓锁」并发双请求脚本。

夜班交接第二联·争用段驱动器：对同一张【已过秤】蓝皮秤重联检单，
用屏障对齐后并发发出两个染色开鼓 HTTP 请求（A/B，不同开鼓号）。

正确口径（定路甲 + 秤重开鼓锁）：
  - 恰一个请求 200 成功，另一个被「秤重开鼓锁」/唯一边界拒绝；
  - 正式染色开鼓栏 dye_drum_opens 对该 weigh_id 恰好一行，且外键挂 pass_flag=1；
  - 若双成（两个 200 或两行正式记录），即事故指纹「秤重开鼓锁双成」复现，退出码 1。

用法：
  /workspace/.venv/bin/python race_tb_f09_weigh.py \
      [--base-url http://127.0.0.1:13240] [--user tanner] [--password bark-demo]

鉴权令牌与库文件沿用既有配置：/api/login 换 X-Token，服务端用 TANNBARK_DB。
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from datetime import datetime, timezone

try:
    import httpx
except ImportError:  # pragma: no cover
    print("缺少 httpx，请先在项目 venv 中 pip install -r requirements.txt", file=sys.stderr)
    sys.exit(2)

LOCK_NAME = "秤重开鼓锁"


def _ts() -> str:
    return datetime.now(timezone.utc).strftime("%m%d%H%M%S")


def _login(base_url: str, user: str, password: str) -> str:
    with httpx.Client(base_url=base_url, timeout=15.0) as cli:
        r = cli.post("/api/login", json={"username": user, "password": password})
        r.raise_for_status()
        return r.json()["token"]


def _create_passed_weigh(base_url: str, token: str, ts: str) -> tuple[int, str]:
    """先在秤重页服务侧造一张真实『通过』的蓝皮秤重联检单（争用前置）。"""
    skin_code = f"BLUE-RACE-{ts}"
    weigh_code = f"WGH-RACE-{ts}"
    with httpx.Client(base_url=base_url, timeout=15.0) as cli:
        r = cli.post(
            "/api/weigh/records",
            headers={"X-Token": token},
            json={
                "weigh_code": weigh_code,
                "skin_code": skin_code,
                "weight_kg": 96.0,
                "shift": "壬班",
                "inspect_pass": True,
                "weigher": "周秤",
                "inspector": "吴检",
                "note": "race_tb_f09_weigh 争用前置过秤",
            },
        )
        if r.status_code != 200:
            raise RuntimeError(f"前置秤重联检创建失败: {r.status_code} {r.text}")
        return int(r.json()["item"]["id"]), skin_code


def _fire(base_url: str, token: str, tag: str, drum_code: str, weigh_id: int,
          barrier: threading.Barrier, out: dict) -> None:
    """每个请求独立 Client/线程；屏障保证双请求近乎同时出手。"""
    try:
        barrier.wait(timeout=20)
    except threading.BrokenBarrierError:
        out[tag] = ("BARRIER", "屏障破裂")
        return
    try:
        with httpx.Client(base_url=base_url, timeout=20.0) as cli:
            resp = cli.post(
                "/api/dye/drums",
                headers={"X-Token": token},
                json={
                    "drum_code": drum_code,
                    "weigh_id": weigh_id,
                    "drum_no": "DYE-RACE-01",
                    "shift": "壬班",
                    "note": "race_tb_f09_weigh 并发双请求",
                },
            )
            try:
                body = resp.json()
            except Exception:
                body = {"raw": resp.text[:300]}
            out[tag] = (resp.status_code, body)
    except Exception as exc:  # 网络/服务异常也算该侧未成
        out[tag] = ("EXC", repr(exc))


def main() -> int:
    ap = argparse.ArgumentParser(description="tannbark-09 秤重开鼓锁并发双请求")
    ap.add_argument("--base-url", default="http://127.0.0.1:13240")
    ap.add_argument("--user", default="tanner")
    ap.add_argument("--password", default="bark-demo")
    args = ap.parse_args()

    ts = _ts() + f"-{threading.get_ident() % 10000}"
    print("=" * 72)
    print(f"race_tb_f09_weigh · tannbark-09 · 锁名「{LOCK_NAME}」· {args.base_url}")
    print("=" * 72)

    try:
        token = _login(args.base_url, args.user, args.password)
        weigh_id, skin_code = _create_passed_weigh(args.base_url, token, ts)
    except Exception as exc:
        print(f"[SETUP-FAIL] {exc}")
        print("请确认服务已起：/workspace/.venv/bin/uvicorn app:app --port 13240")
        return 2

    code_a = f"DRM-RACE-A-{ts}"
    code_b = f"DRM-RACE-B-{ts}"
    print(f"争用目标: skin={skin_code} weigh_id={weigh_id}（已过秤 pass_flag=1）")
    print(f"双请求: A={code_a} | B={code_b}")

    out: dict = {}
    barrier = threading.Barrier(2)
    t_a = threading.Thread(target=_fire, args=(args.base_url, token, "A", code_a, weigh_id, barrier, out))
    t_b = threading.Thread(target=_fire, args=(args.base_url, token, "B", code_b, weigh_id, barrier, out))
    t_a.start(); t_b.start()
    t_a.join(timeout=40); t_b.join(timeout=40)

    time.sleep(0.3)  # 让服务端释放锁/落库可见

    print("-" * 72)
    for tag in ("A", "B"):
        status, body = out.get(tag, ("MISSING", {}))
        if isinstance(body, dict):
            err = body.get("error", "")
            item = body.get("item") or {}
            extra = f" drum_id={item.get('id')} drum={item.get('drum_code')}" if item else ""
            print(f"请求{tag}: HTTP {status} {err}{extra}")
        else:
            print(f"请求{tag}: {status} {body}")

    # 落库边界回读
    with httpx.Client(base_url=args.base_url, timeout=15.0) as cli:
        h = {"X-Token": token}
        drums = cli.get("/api/dye/drums", headers=h).json().get("items", [])
        overview = cli.get("/api/dye/overview", headers=h).json().get("items", [])
        locks = cli.get("/api/mutex/locks", headers=h).json().get("items", [])

    rows = [d for d in drums if int(d.get("weigh_id") or 0) == weigh_id]
    gate = next((g for g in overview if g.get("skin_code") == skin_code), None)
    lock_hits = [l for l in locks if l.get("kind") == LOCK_NAME]

    print("-" * 72)
    print(f"正式区 dye_drum_opens 挂 weigh_id={weigh_id} 的行数: {len(rows)}")
    for d in rows:
        print(f"  - drum_code={d['drum_code']} id={d['id']} weigh_pass={d.get('weigh_pass_flag')} "
              f"verdict={d.get('weigh_verdict')} operator={d.get('operator')}")
    if gate:
        print(f"染色页闸口: openable={gate.get('openable')} anomaly={gate.get('anomaly')} reason={gate.get('reason')}")
    print(f"当前「{LOCK_NAME}」台账残留锁: {len(lock_hits)}（成功路径应已释放）")
    print("=" * 72)

    ok_tags = [t for t, v in out.items() if isinstance(v, tuple) and v[0] == 200]
    double_success = len(ok_tags) == 2
    boundary_ok = len(rows) == 1 and all(int(r.get("weigh_pass_flag") or 0) == 1 for r in rows)
    race_ok = len(ok_tags) == 1 and boundary_ok

    if double_success:
        print("结论: 红 —— 秤重开鼓锁双成（两个并发开鼓都成功），事故指纹复现！")
        return 1
    if not race_ok:
        print(f"结论: 异常 —— 成功数={len(ok_tags)} 正式行数={len(rows)}（期望恰一成且一行挂已过秤外键）")
        return 1
    print("结论: 绿 —— 秤重开鼓锁下单赢一成一拒，正式区仅一行且挂已过秤蓝皮外键。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
