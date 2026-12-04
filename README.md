# 制革鞣制台（tannbark）

**所属领域**：其它垂类 · 制革·鞣液封存与成革检选发运

主骨：生皮入池 → 浸酸测值 → 鞣液配方封存 → 鞣制场次结批 → 厚度检选 → 成革库位 → 裁样发运扣皮面积。

## 一键起栈

```bash
cd projects/28-tannbark
docker compose up -d --build
```

浏览器访问：`http://localhost:13240`

- 工段长：`tanner` / `bark-demo`
- 只读：`viewer` / `bark-demo`

## 本地开发

```bash
cd projects/28-tannbark
pip install -r requirements.txt
set TANNBARK_DB=data/tannbark.db
uvicorn app:app --port 13240 --reload
pytest -q
```

## 不变量

1. 未封存鞣液配方禁止开**正式**鞣制结批。
2. 未合格厚度检禁止裁样发运扣皮面积。
3. 外置 pH 计 / 浴温探头为具名空桩（`backend/ph_stub.py`、`backend/bath_temp_stub.py`）。
4. **tannbark-09（壬班支线）**：缺 `pass_flag=1` 的蓝皮秤重联检，禁止染色开鼓；
   `dye_drum_opens.weigh_id` 为 NOT NULL UNIQUE 外键，必须挂已过秤蓝皮联检单，禁空挂。
5. **秤重开鼓锁**（`backend/mutex.py::LOCK_WEIGH_DYE = "秤重开鼓锁"`，按蓝皮分槽）
   仲裁并发双请求：同一已过秤蓝皮只许一成一拒、正式区仅一行。

## tannbark-09 · 染色开鼓缺蓝皮秤重联检（夜班处置）

- 事故指纹：**壬班染色已开鼓而蓝皮秤重联检未过**；夹具 `fixtures/tb_f09_missing_weigh_dye.json`
  （夹具名「缺秤重仍开染色鼓」）同窗构造未过联检 `WGH-REN-0901` + 事故开鼓行 `DRM-REN-0901-ROGUE`。
- **定路（取舍段，只走甲一路，不与乙路径并用）**：甲路径——秤重联检核验与正式开鼓写入在
  `backend/dye_flow.py::open_dye_drum` 同一失败边界内完成；门禁失败即拒、`dye_drum_opens` 无新行。
  不建影子开鼓匣、不做静默升正迁移（乙路径弃用）。染色页假绿由 `dye_flow.dye_overview()`
  读模型按真实联检计算 `openable` 消除（独立于写链路的页面/总览服务面）。
- 落点双侧：`backend/weigh_flow.py`（蓝皮秤重服务：登记/判定/`require_passed_weigh`）
  与 `backend/dye_flow.py`（染色开鼓服务：甲路径失败边界 + 秤重开鼓锁 + 闸口读模型）；
  锁争用落 `backend/mutex.py`；总览统计落 `backend/store.py::stats` 与 `frontend/js/views/dashboard.js`；
  页面为 `frontend/js/views/weigh.js`（秤重页，核验起手）与 `frontend/js/views/dye.js`（染色页）。
- TDD 红线证据：先写 `tests/tb_f09_weigh_dye.py`、`tests/tb_f09_mirage_dye.py`、
  `tests/tb_f09_race_weigh.py`，首跑 **16 failed / 2 passed**（服务与页面尚不存在），见红后才改源码。
- 测试：`pytest -q`（26 passed）。
- 并发双请求脚本（打真实 HTTP）：

  ```bash
  /workspace/.venv/bin/uvicorn app:app --app-dir /workspace --port 13240
  /workspace/.venv/bin/python race_tb_f09_weigh.py --base-url http://127.0.0.1:13240
  ```

  脚本自建一张已过秤联检单，屏障对齐并发两个开鼓请求；恰一成一拒且正式区一行挂已过秤外键时退出码 0，
  双成则退出码 1（事故指纹「秤重开鼓锁双成」复现）。
- 把事故夹具装入既有库（幂等）：`/workspace/.venv/bin/python scripts/tb_f09_fixture.py`
- 五页核验页序：**秤重页（蓝皮秤重）起手 → 染色页（染色开鼓）→ 库位页 → 总览页 → 登录页收工核销**。