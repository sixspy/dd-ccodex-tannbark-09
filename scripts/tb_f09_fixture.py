#!/usr/bin/env python3
"""把夹具「缺秤重仍开染色鼓」(fixtures/tb_f09_missing_weigh_dye.json) 装入库。

用途：夜班同窗对读——在真实 TANNBARK_DB（默认 data/tannbark.db）中复现
事故指纹「壬班染色已开鼓而蓝皮秤重联检未过」：
  blue_weighs#9001 pass_flag=0 + dye_drum_opens#9101 挂该单的事故行。
幂等：INSERT OR IGNORE，可重复执行。

用法：
  /workspace/.venv/bin/python scripts/tb_f09_fixture.py
  /workspace/.venv/bin/python scripts/tb_f09_fixture.py --db /path/to.db
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.store import bootstrap, connect  # noqa: E402

FIXTURE = ROOT / "fixtures" / "tb_f09_missing_weigh_dye.json"
TABLES = ("blue_skins", "blue_weighs", "dye_drum_opens")


def load(db_path: Path) -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    conn = connect(db_path)
    try:
        bootstrap(conn)  # 建新表（IF NOT EXISTS），不动既有种子
        for table in TABLES:
            rows = raw.get(table, [])
            if not rows:
                continue
            cols = len(rows[0])
            placeholders = ",".join("?" * cols)
            conn.executemany(
                f"INSERT OR IGNORE INTO {table} VALUES ({placeholders})", rows
            )
            conn.commit()
            print(f"  {table}: {len(rows)} 行（INSERT OR IGNORE）")
        print(f"夹具「{raw['_fixture_name']}」已装入 {db_path}")
        print(f"事故指纹：{raw['_fingerprint']}")
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.environ.get("TANNBARK_DB") or str(ROOT / "data" / "tannbark.db"))
    args = ap.parse_args()
    load(Path(args.db))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
