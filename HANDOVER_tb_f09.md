# 交接第二联 · tannbark-09 夜班处置记录

- 工单编号：**tannbark-09**
- 主链路（钉死）：**染色开鼓缺蓝皮秤重联检**
- 事故指纹（口头交接）：**壬班染色已开鼓而蓝皮秤重联检未过**
- 复现夹具（唯一认账）：`fixtures/tb_f09_missing_weigh_dye.json`，夹具名 **「缺秤重仍开染色鼓」**
  - 同窗数据：`blue_weighs#9001 WGH-REN-0901`（pass_flag=0 未过，原因「联检色差不合格」）
    与 `dye_drum_opens#9101 DRM-REN-0901-ROGUE`（挂 weigh_id=9001 的正式开鼓事故行）共存；
    `blue_skins#902 BLUE-REN-0902` 为完全缺秤重联检的蓝皮；`#903/WGH-REN-0903` 为已过秤正向目标。
- 鉴权令牌与库文件：沿用既有配置（`POST /api/login` → `X-Token`；tanner/bark-demo 工段长可写、
  viewer/bark-demo 只读；`TANNBARK_DB` 或默认 `data/tannbark.db`）。
- 收工时间：2026-12-04（夜班）。

---

## 一、取舍段（正确性口径写死，只定一路）

**择甲路径，禁止两路并用；乙路径仅作记录，不实施。**

- **甲路径（本单采用）**：秤重联检核验与正式开鼓写入进入同一调用失败边界
  （`backend/dye_flow.py::open_dye_drum`）：
  1. 校验开鼓号/班次/单号重复；
  2. `weigh_flow.require_passed_weigh(conn, weigh_id)`——联检单不存在或 `pass_flag=0` 即抛
     `policy.RuleError`（HTTP 400），**此时尚未写任何正式行**；
  3. 占争用锁 **「秤重开鼓锁」**（`mutex.LOCK_WEIGH_DYE = policy.WEIGH_DYE_LOCK_KIND = "秤重开鼓锁"`，
     按蓝皮 `skin_id` 分槽；`mutex.claim_lock` 以 `mutex_locks` 的 `UNIQUE(kind,ref_id)` 做严格原子仲裁，
     异主锁不抢占，败者抛 `policy.LockContention` → HTTP 409）；
  4. 锁内复查同一 `weigh_id` 已有开鼓即拒；
  5. 插入 `dye_drum_opens`——`weigh_id INTEGER NOT NULL UNIQUE REFERENCES blue_weighs(id)`
     （**开鼓号必须挂已过秤蓝皮外键，禁空挂**），同步蓝皮状态 `已开鼓`，提交；
  6. `finally` 释放锁。插入若撞 `UNIQUE` 回滚并转业务拒绝。
  - 口径断言：**败则正式区保持无新行**（测试直接计数 + 回查开鼓号 + `PRAGMA foreign_key_check`）。
- **乙路径（弃用，未落地）**：沉入影子开鼓匣、正式染色开鼓栏升正前静默、再原子迁入。
  本仓**没有**影子表、没有静默升正迁移；不得在后续改动中与甲路径混用。
- **假绿属独立服务面**：染色页「可开」绿灯不由页面猜测，而由工序总览读模型
  `dye_flow.dye_overview()` 按「存在 pass_flag=1 且未被开鼓占用的联检单」实时计算 `openable`；
  `frontend/js/views/dye.js`、`dashboard.js` 只渲染服务端结论。这是读模型/页面修复，**不是乙写路径**。
- **争用段另起**：唯一锁名「秤重开鼓锁」；三红分属秤重服务、染色开鼓服务、锁/页面不同落点，
  未做单点救齐。

---

## 二、TDD 红线（pytest 先红，见红后才改源码）

红阶段先只新增三个测试文件、并发脚本与夹具，**未动任何服务源码**：

```
$ .venv/bin/python -m pytest tests/tb_f09_weigh_dye.py \
      tests/tb_f09_mirage_dye.py tests/tb_f09_race_weigh.py -q
16 failed, 2 passed in 7.29s        # 退出码 1
```

- 两个先行绿：`test_named_fixture_file_matches_fingerprint`（夹具 JSON 指纹内容）、
  `test_race_script_artifact_present_and_compiles`（脚本存在且可编译）。
- 红因即事故缺口本身：
  - `sqlite3.OperationalError: no such table: blue_skins`（秤重/染色域表、服务、路由、页面均不存在）；
  - `AssertionError: assert False`（`backend.mutex.LOCK_WEIGH_DYE` 尚不存在，锁名未钉死）；
  - `/api/dye/overview`、`/api/dye/drums` 为 404；`frontend/js/views/dye.js|weigh.js` 不存在。
- **变异验牙**：实现完成后临时把 `weigh_flow.require_passed_weigh` 的 pass 门禁置空，
  专测 `test_甲_未过联检单且无开鼓_门禁单独拦截_零新增` 立即变红：
  `assert 200 in (400, 409)`——即「缺联检仍增正式开鼓」被测试真实捕获；还原门禁后全绿。

---

## 三、交接第二联 · 三分屏抄录（红指纹 → 绿证据同窗对读）

### 屏甲｜甲侧：「缺联检仍增正式开鼓」

- 红窗口：首跑甲系测试因无表/无端点失败；门禁变异后，未过联检 9004（名下无开鼓行、
  无唯一重复兜底）的强开请求返回 **200 并新增正式行**，专测红。
- 绿证据（当前）：
  - `tests/tb_f09_weigh_dye.py` 9 项全过，含
    `test_甲_缺联检仍增正式开鼓_必须拒绝且正式区无新行`、
    `test_甲_未过联检单且无开鼓_门禁单独拦截_零新增`、
    `test_甲_已过秤蓝皮开鼓成功_开鼓号挂已过秤蓝皮外键禁空挂`。
  - 真实 HTTP（13240，clean 夹具库）对 `weigh_id=9001`（未过）强开：
    `HTTP 400 {"ok":false,"error":"蓝皮秤重联检未过（WGH-REN-0901：联检色差不合格），禁止染色开鼓"}`；
    拒绝后 `dye_drum_opens` 计数仍为 **1**（仅事故行 `DRM-REN-0901-ROGUE`），
    `DRM-FINAL-REJECT` / `DRM-F09-JIA-GATEONLY` 均无行，`mutex_locks` 中「秤重开鼓锁」残留 0。
  - 正向：对已过秤 `weigh_id=9003` 开鼓 200，回查 `JOIN blue_weighs` 得 `pass_flag=1/verdict=通过`，
    `PRAGMA foreign_key_check` 无违例，蓝皮状态转 `已开鼓`。

### 屏乙｜乙侧（页面假绿）：「染色页把缺秤重刷成可开假绿」

- 红窗口：`test_乙侧_缺秤重蓝皮在总览闸口不得为可开` 首跑因 `/api/dye/overview` 不存在而失败；
  `test_染色页源码_绿灯与开鼓按钮必须由服务端openable闸口驱动` 因 `dye.js` 缺失失败。
- 绿证据（线上 `/api/dye/overview` 实测）：

  | 蓝皮 | 联检 | openable | anomaly | 闸口结论原因（摘） |
  |---|---|---|---|---|
  | BLUE-REN-0901 | WGH-REN-0901 未过(pass=0) | **false** | **true** | 事故挂账：开鼓 DRM-REN-0901-ROGUE 已入正式栏，但联检未过……假绿已摘除，须夜班复核 |
  | BLUE-REN-0902 | 无联检单 | **false**（weigh_id=null） | false | 缺蓝皮秤重联检记录，禁止染色开鼓 |
  | BLUE-REN-0903 | WGH-REN-0903 通过(pass=1) | **true**（gate_weigh_id=9003） | false | 联检已通过，可开染色鼓（唯一真绿） |

  - `frontend/js/views/dye.js` 开鼓按钮 `:disabled="!row.openable"`，绿/红/黄图例与
    `tag ok / tag bad / tag wait` 绑定服务端状态；`dashboard.js` 总览同读该闸口并新增
    「事故挂账(缺联检开鼓)」统计卡（实测 `rogue_dye_opens=1`）。
  - `tests/tb_f09_mirage_dye.py` 6 项全过（含 node `--check` 全部 JS）；
    用 Vue 3 官方编译器离线编译 weigh/dye/dashboard/bins/gauge 模板全部 OK。

### 屏争用｜「秤重开鼓锁双成」

- 红窗口：`test_锁名钉死_秤重开鼓锁` 首跑 `AssertionError: assert False`
  （`mutex.LOCK_WEIGH_DYE` 不存在）；并发测试因 `backend.dye_flow` 不存在而 error。
- 脚本真实抓出并修复一个联调缺陷（如实记录）：首版 `app.conn()` 返回**进程级单 sqlite 连接**，
  被两个 HTTP 请求线程共享，`race_tb_f09_weigh.py` 前两跑均 `exit=1`——
  一侧收到 409 锁拒绝，另一侧 500
  （`sqlite3.OperationalError: cannot commit - no transaction is active` /
  `SystemError: <method 'commit'> returned NULL`），正式区 0 行。
  修复：`app.py::conn()` 改为**线程局部连接**（测试显式注入 `app._conn` 的优先路径不变），
  并新增回归 `test_app连接按线程隔离_并发请求不得共享sqlite事务`。
- 绿证据：
  - `tests/tb_f09_race_weigh.py` 5 项全过；争用测试连跑 5 次稳定 `4 passed`；
    另做 20 轮双线程独立连接压测，**每轮恰 1 成功 1 拒绝、目标 weigh 正式行恒为 1**。
  - `race_tb_f09_weigh.py` 对真实 uvicorn（127.0.0.1:13240/13241）修复后共 **7 次运行全部
    `exit=0`**（含连续 5 次连跑与最终隔离库终验），服务日志 `500 Internal` 计数为 0。
    每次分屏结果：恰一个 `HTTP 200`（胜者 drum 挂 `weigh_pass=1`）、另一个
    `HTTP 400/409` 被重复边界或「秤重开鼓锁」拒绝；正式区对该 weigh **恰好 1 行**；
    `/api/mutex/locks` 中「秤重开鼓锁」残留 0；脚本结论打印
    `绿 —— 秤重开鼓锁下单赢一成一拒，正式区仅一行且挂已过秤蓝皮外键。`
  - 锁服务单测：持锁期间 `/api/mutex/locks` 台账可见 `kind=秤重开鼓锁, ref_id=skin_id`，
    异主第二连接 `claim_lock` 抛 `RuleError` 且文案含锁名。

---

## 四、收工对照：tb_f09_weigh_dye ↔ race_tb_f09_weigh（双侧分属救绿）

| 落点 | 文件 | 职责 | 对应绿测/脚本 |
|---|---|---|---|
| 蓝皮秤重服务（新增） | `backend/weigh_flow.py` | 蓝皮台账、秤重联检登记与过/未过判定、`require_passed_weigh` 前闸、台账读模型 | `tb_f09_weigh_dye.py`（9）、`tb_f09_mirage_dye.py` |
| 染色开鼓服务（新增） | `backend/dye_flow.py` | 甲路径失败边界、调锁、FK 正式写入、`dye_overview` 假绿读模型 | `tb_f09_weigh_dye.py`、`tb_f09_mirage_dye.py`、`race_tb_f09_weigh.py` |
| 锁争用服务（联改） | `backend/mutex.py` | `LOCK_WEIGH_DYE="秤重开鼓锁"`、严格 `claim_lock`、`weigh_dye_lock` | `tb_f09_race_weigh.py`（5）、`race_tb_f09_weigh.py` |
| 工序总览服务（联改） | `backend/store.py`（SCHEMA 三表 + `stats` f09 计数）、`app.py`（路由/409 处理器/meta 不变量/线程局部连接） | 落库边界与总览计数 | 全部测试 + `/api/dashboard` 23 项核对 |
| 秤重页（新增） | `frontend/js/views/weigh.js` + `api.js::blueSkins/weighRecords/weighRecord` | 页序起手：先核蓝皮台账与联检 | mirage 接线/语法测试 + live ① |
| 染色页（新增） | `frontend/js/views/dye.js` + `api.js::dyeOverview/dyeDrums/dyeOpen` | openable 闸口渲染、禁开按钮、正式栏 | mirage 源码断言 + live ② |
| 总览页（联改） | `frontend/js/views/dashboard.js`、`app.js` 导航/注册、`index.html` 脚本 | f09 闸口面板与统计卡 | live ④ |
| 库位页/登录页（回归核销） | `bins.js` 未改逻辑；`app.js` 登录壳沿用 | 回归与收工核销 | live ③⑤ + `test_smoke.py` 6 项 |

- 机器断言双侧落笔：`test_收工落点_秤重服务与染色开鼓服务双侧落笔` 检查
  `weigh_flow.py` 含 `record_weigh/require_passed_weigh`、`dye_flow.py` 含 `open_dye_drum`
  且引用 `require_passed_weigh` 与锁名、`app.py` 含 `/api/weigh/records` 与 `/api/dye/drums`。
- 结论：**蓝皮秤重服务与染色开鼓服务分属两个模块、各自被 `tb_f09_weigh_dye` 与
  `race_tb_f09_weigh` 救绿；锁争用服务与染色页亦已联改，非一处绿灯收口。**

## 五、五页核销页序（实测 23 项全 PASS，脚本 `/tmp/vuecheck_scripts/verify_pages_f09.py`）

1. **秤重页起手**：`/assets/js/views/weigh.js` 200；`/api/weigh/skins` 三皮状态正确
   （901 联检未过+事故鼓号 / 902 缺秤重 / 903 已过秤）；`/api/weigh/records` 过/未过各一。
2. **再核染色页**：`dye.js` 200；overview 三闸口如屏乙；未过强开 400 且零新增。
3. **库位页**：`bins.js` 200；`/api/bins` 三库位（BIN-A-01 在库 / BIN-A-02 空置 / BIN-B-01 在库）无回归。
4. **总览页**：`dashboard.js` 200；f09 统计 `blue_skins=3 / passed_weighs=1 / dye_drums=1 /
   rogue_dye_opens=1`；既有统计 `hide_lots=3 / sealed_recipes=2 / cut_orders=1` 无回归；
   `/api/meta` 不变量含 tannbark-09 甲路径与秤重开鼓锁两条。
5. **登录页末张收工核销**：`GET /` 200 且含 weigh/dye 脚本引用；错误口令 401
   （`账号或密码错误`）；viewer 对 `/api/dye/drums` 写 → 401（`只读账号无写权限`）；
   `/api/me` 核销 tanner = 鞣制工/工段长。

## 六、测试与静态检查总览

- `pytest -q`：**26 passed**（`tests/test_smoke.py` 6 项既有冒烟 + `tb_f09_*` 20 项），连跑两次稳定；
  三个指定文件单独 `-v` 为 **20 passed**。
- `node --check`：`frontend/js` 下 14 个 JS 全部通过；`race_tb_f09_weigh.py`、`scripts/tb_f09_fixture.py`
  `py_compile` 通过。
- 既有冒烟全绿：封存配方门禁、厚度门禁、viewer 禁锁、空桩等未受影响（未借邻题夹具代过）。

## 七、环境与复跑说明

- 依赖装在新建虚拟环境 `/workspace/.venv`（`requirements.txt`：fastapi 0.115.5 / pytest 8.3.4 /
  httpx 0.28.1 等）；系统 Python 无依赖，所有命令用 `/workspace/.venv/bin/python`。
- 本容器 shell 以 `node(uid 1000)` 运行，而镜像内 `data/tannbark.db` 原为 root 所有 `644` 只读；
  已在**同一路径**替换为 node 可写副本（原始副本备份 `/tmp/tannbark.base.db`），配置路径与
  `TANNBARK_DB` 约定不变。收工时库状态：既有种子（users=tanner/viewer 及全部原业务表）
  + 事故夹具 3 蓝皮 / 2 联检 / 1 事故开鼓行；`mutex_locks=0`、`sessions` 已清。
- 复跑：

  ```bash
  cd /workspace
  .venv/bin/python -m pytest -q                      # 26 passed
  .venv/bin/python scripts/tb_f09_fixture.py         # 幂等重装「缺秤重仍开染色鼓」夹具
  .venv/bin/uvicorn app:app --app-dir /workspace --port 13240
  .venv/bin/python race_tb_f09_weigh.py              # 并发双请求；绿=exit 0
  # 浏览器 http://127.0.0.1:13240  tanner/bark-demo
  # 页序：蓝皮秤重(6) → 染色开鼓(7) → 成革库位(8) → 总览(0) → 退出/登录核销
  ```

- 改动均在工作区，**未执行 git commit**（按惯例待工段长/巡检确认后提交）。
- 事故历史行 `DRM-REN-0901-ROGUE` 作为事故证据保留并在总览/染色页标 `事故挂账` 红账，
  不删除、不洗白；新链路保证此后任何缺联检开鼓都落不了正式区。
