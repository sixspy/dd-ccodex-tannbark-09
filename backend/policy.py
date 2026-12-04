"""业务不变量与校验。"""
from __future__ import annotations


class RuleError(Exception):
    """可预期业务拒绝。"""


class LockContention(RuleError):
    """争用锁冲突（tannbark-09「秤重开鼓锁」双请求仲裁失败）。

    继承 RuleError 以沿用既有 {"ok": false, "error": ...} 响应体约定，
    app 层额外注册 409 状态码处理器。
    """


class PermError(PermissionError):
  pass


def require_text(value: str, label: str, min_len: int = 1, max_len: int = 120) -> str:
    v = (value or "").strip()
    if len(v) < min_len:
        raise RuleError(f"{label}不能为空")
    if len(v) > max_len:
        raise RuleError(f"{label}过长")
    return v


def require_positive(n: float, label: str) -> float:
    try:
        x = float(n)
    except (TypeError, ValueError) as exc:
        raise RuleError(f"{label}须为数字") from exc
    if x <= 0:
        raise RuleError(f"{label}须大于零")
    return x


def require_non_negative(n: float, label: str) -> float:
    try:
        x = float(n)
    except (TypeError, ValueError) as exc:
        raise RuleError(f"{label}须为数字") from exc
    if x < 0:
        raise RuleError(f"{label}不能为负")
    return x


# 浸酸 pH 合理区间（演示口径）
PICKLE_PH_MIN = 1.8
PICKLE_PH_MAX = 3.2

# 厚度检选合格带（毫米）
GAUGE_THICK_MIN = 0.9
GAUGE_THICK_MAX = 1.6

# 未封存鞣液禁止正式结批
LIQUOR_MUST_SEAL_FOR_FORMAL = True

# 厚度不合格禁止裁样发运扣面积
GAUGE_MUST_PASS_FOR_CUT = True

# ===========================================================================
# tannbark-09 · 染色开鼓缺蓝皮秤重联检
# 正确性口径（取舍段写死，只定甲路径一路，禁止与乙路径影子匣并用）：
#   蓝皮秤重联检 pass_flag=1 是染色开鼓的唯一前置；开鼓号外键必须挂
#   已过秤蓝皮联检单，禁空挂；联检缺失/未过 → 拒绝写入，正式开鼓区无新行。
# ===========================================================================

# 蓝皮秤重合理重量带（公斤/单张蓝皮联检演示口径）
WEIGH_WEIGHT_MIN_KG = 20.0
WEIGH_WEIGHT_MAX_KG = 500.0

# 秤重联检必须通过才允许染色开鼓
WEIGH_JOINT_MUST_PASS_FOR_DYE = True

# 争用面唯一锁名（钉死，不得另起锁名/另建单点）
WEIGH_DYE_LOCK_KIND = "秤重开鼓锁"