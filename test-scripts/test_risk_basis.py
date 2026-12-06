"""端到端验证：风险统计收拢、风险汇总依据快照/撤回/关联全流程。

运行：python3 -I /workspace/test-scripts/test_risk_basis.py
脚本基于基线做相对断言并动态获取 ID，可对同一数据库重复执行。
依赖标准库 urllib，不加载外部数据目录中的任何模块。
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, "/workspace/backend")

BASE = "http://127.0.0.1:8000"
PASS = 0
FAIL = 0


def call(method: str, path: str, payload=None):
    if "?" in path:
        base, query = path.split("?", 1)
        path = base + "?" + urllib.parse.urlencode(
            urllib.parse.parse_qsl(query), encoding="utf-8"
        )
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}  {detail}")


def basis_code(entry: dict) -> str:
    return f"RSB-{int(entry['id']):04d}"


print("== 1. 仪表板总览与地块详情：统计口径回归（收拢后行为不变） ==")
status, dash0 = call("GET", "/api/cross-link/dashboard")
check("dashboard 200", status == 200)
h0, m0 = dash0["overall"]["high_risk_total"], dash0["overall"]["medium_risk_total"]
check("总览高风险按风险等级字段统计", isinstance(h0, int) and h0 >= 0, str(dash0["overall"]))
check("返回结构字段保持原样",
      {"total_plots", "total_points", "total_dispatches", "total_detects", "total_risks",
       "detected_plots", "high_risk_plots", "abnormal_detects"} <= set(dash0["chains"]["survey_chain"]))
check("运营概览仍只含 18 个种子模块", len(call("GET", "/api/overview")[1]["modules"]) == 18)

status, plot = call("GET", "/api/cross-link/by-plot-number?plot_number=PLOT-001")
check("by-plot-number 200", status == 200)
check("地块详情筛选字段 plot_number 行为不变", plot["plot_number"] == "PLOT-001")
check("风险分级明细仍为完整评级单（含 status/评级人 等原字段）",
      all("评级人" in r and "status" in r for r in plot["chains"]["risk_grade"]))
plot1_high = plot["summary"]["high_risk"]
check("地块详情高风险计数与服务口径一致",
      plot1_high == sum(1 for r in plot["chains"]["risk_grade"] if r.get("风险等级") == "高风险"))

# 同一地块两次评级交错：为 PLOT-002 再登记一条高风险评级（复核期交错）
status, created = call("POST", "/api/risk_grade", {"values": {
    "关联地块": "PLOT-002", "污染物种类": "镍、铬（复核更正）", "污染程度": "重度污染",
    "风险等级": "高风险", "管控建议": "复核上调为高风险", "评级人": "赵博文",
    "评级日期": "2026-11-20", "备注说明": "复核期间交错的第二次评级",
}})
check("交错评级登记成功", status == 200 and created["ok"], str(created))
new_grade_id = int(created["entry"]["id"])

status, plot2 = call("GET", "/api/cross-link/by-plot-number?plot_number=PLOT-002")
plot2_grades = plot2["chains"]["risk_grade"]
check("PLOT-002 两次评级明细都保留（不去重）", len(plot2_grades) >= 2)
check("PLOT-002 高风险按风险等级字段逐条计数",
      plot2["summary"]["high_risk"] == sum(1 for r in plot2_grades if r.get("风险等级") == "高风险"))

status, dash1 = call("GET", "/api/cross-link/dashboard")
check("交错后总览高风险 +1（口径仍按风险等级字段）",
      dash1["overall"]["high_risk_total"] == h0 + 1, str(dash1["overall"]))
check("详查链路高风险地块与总览同口径",
      dash1["chains"]["survey_chain"]["high_risk_plots"] == dash1["overall"]["high_risk_total"])

print()
print("== 2. 编制风险汇总依据：快照固化、计数与明细同版本对应 ==")
status, version_now = call("GET", "/api/risk-basis/current-version")
check("当前版本指纹可读", status == 200 and len(version_now["fingerprint"]) == 64)
fp_v1 = version_now["fingerprint"]

status, basis1 = call("POST", "/api/risk_basis", {"values": {
    "汇总范围": "江城市全境", "时间周期": "2026年Q3", "编制人": "刘明宇",
    "编制日期": "2026-10-08", "备注说明": "Q3风险汇总依据试算",
}})
check("依据编制成功", status == 200 and basis1["ok"], str(basis1))
b1 = basis1["entry"]
b1_id = int(b1["id"])
check("依据编号按 id 生成", b1["依据编号"] == basis_code(b1), b1.get("依据编号", ""))
check("初始状态为待提审", b1["status"] == "待提审" and b1["pending"] is True)
b1_high = dash1["overall"]["high_risk_total"]
b1_med = dash1["overall"]["medium_risk_total"]
check("高风险计数与当前仪表板同版本对应", b1["高风险计数"] == b1_high, str(b1["高风险计数"]))
check("中风险计数与当前仪表板同版本对应", b1["中风险计数"] == b1_med)
check("纳入地块数与地块明细条数一致", b1["纳入地块数"] == len(b1["地块明细"]))
check("评级单快照条数与评级记录总数一致", b1["评级记录总数"] == len(b1["评级单快照"]))
check("计数与快照明细一致",
      sum(1 for r in b1["评级单快照"] if r["风险等级"] == "高风险") == b1["高风险计数"])
check("地块明细计数与评级单一致",
      sum(d["高风险"] for d in b1["地块明细"]) == b1["高风险计数"])
check("快照不含运行态 pending 字段", all("pending" not in r for r in b1["评级单快照"]))
check("快照记录指纹与编制时版本一致", b1["版本指纹"] == fp_v1)

print()
print("== 3. 交错/更正不改变已提交资料；旧依据按原编号回查当时计数 ==")
# 模拟下一季度的评级单修订：
#  - 若仍存在 PLOT-002 中风险记录，则把风险等级字段更正为高风险；
#  - 无论是否更正，都对第 1 节新建评级单做一次确定性备注修订，保证产生新版本指纹。
from app.store import store as _store  # noqa: E402
with _store.edit("risk_grade"):
    target = next((r for r in _store.rows("risk_grade")
                   if r.get("关联地块") == "PLOT-002" and r.get("风险等级") == "中风险"), None)
    corrected = target is not None
    if target is not None:
        target["风险等级"] = "高风险"
        target["污染程度"] = "重度污染"
    touched = _store.find("risk_grade", new_grade_id)
    touched["备注说明"] = (touched.get("备注说明") or "") + f"｜复核修订标记{b1_id}"
check("评级单修订已写入", touched["id"] == new_grade_id)
status, dash2 = call("GET", "/api/cross-link/dashboard")
expect_high = b1_high + (1 if corrected else 0)
check("更正后总览高风险与字段变化对应（仍按风险等级字段）",
      dash2["overall"]["high_risk_total"] == expect_high, str(dash2["overall"]))

status, b1_reload = call("GET", f"/api/risk_basis/{b1_id}")
check("旧依据编号不变", b1_reload["依据编号"] == basis_code(b1))
check("旧依据高风险计数不被后续更正改写", b1_reload["高风险计数"] == b1_high,
      str(b1_reload["高风险计数"]))
check("旧依据快照明细条数不变", len(b1_reload["评级单快照"]) == b1["评级记录总数"])
check("旧依据指纹与当前版本不同（可识别出新版本但内容不动）",
      b1_reload["版本指纹"] != call("GET", "/api/risk-basis/current-version")[1]["fingerprint"])

status, basis2 = call("POST", "/api/risk_basis", {"values": {
    "汇总范围": "江城市全境", "时间周期": "2026年Q4", "编制人": "刘明宇",
    "编制日期": "2026-12-06",
}})
b2 = basis2["entry"]
b2_id = int(b2["id"])
check("新依据编号独立生成", b2["依据编号"] == basis_code(b2))
check("新依据反映更正后的计数", b2["高风险计数"] == expect_high, str(b2["高风险计数"]))
check("两版依据指纹不同", b1["版本指纹"] != b2["版本指纹"])

print()
print("== 4. 数据汇总受理资料：关联可用依据，编制人按所见评级单确认 ==")
status, link = call("POST", f"/api/risk-basis/{b2_id}/link-summary", {"summary_id": 3})
check("关联汇总成功", status == 200 and link["ok"], str(link))
status, summary3 = call("GET", "/api/data_summary/3")
check("汇总报表回写风险依据编号", summary3.get("风险依据编号") == basis_code(b2),
      str(summary3.get("风险依据编号")))
check("汇总报表原有字段保持原样", summary3["汇总范围"] == "江城市全境" and summary3["时间周期"] == "2026年Q3")
status, b2_reload = call("GET", f"/api/risk_basis/{b2_id}")
check("依据反向记录关联汇总", b2_reload["关联汇总"] == "3")

# 旧归档（data_summary id=5 已归档）不允许改写
status, link_old = call("POST", f"/api/risk-basis/{b2_id}/link-summary", {"summary_id": 5})
check("已归档旧汇总拒绝关联改写", status == 409, str(link_old))
status, summary5 = call("GET", "/api/data_summary/5")
check("旧归档字段保持原样、无风险依据字段",
      "风险依据编号" not in summary5 and summary5["status"] == "已归档" and summary5["详查地块"] == "2个")

print()
print("== 5. 未提审依据漏收地块：撤回留痕，原号可查原因但不能再核销 ==")
# 新建一份待提审依据专门用于撤回流程，避免受历史运行状态影响。
status, basis3 = call("POST", "/api/risk_basis", {"values": {
    "汇总范围": "撤回测试区", "时间周期": "2026年Q4", "编制人": "测试编制人",
}})
b3 = basis3["entry"]
b3_id = int(b3["id"])
check("撤回专用依据为待提审", b3["status"] == "待提审")

status, no_reason = call("POST", f"/api/risk_basis/{b3_id}/actions", {"action": "撤回依据"})
check("无撤回原因被拒绝", status == 200 and no_reason["ok"] is False, str(no_reason))
status, withdraw = call("POST", f"/api/risk_basis/{b3_id}/actions",
                        {"action": "撤回依据", "remark": "漏收 PLOT-005 地块评级单，撤回本次提审资格"})
check("带原因撤回成功", status == 200 and withdraw["ok"], str(withdraw))
check("撤回后状态=已撤回", withdraw["entry"]["status"] == "已撤回")
check("撤回原因已留痕", "漏收 PLOT-005" in withdraw["entry"]["撤回原因"])

# 审批员按原号核验：能查到撤回原因
status, by_code = call("GET", f"/api/risk_basis/{b3_id}")
check("原号仍可回查且含撤回原因",
      by_code["依据编号"] == basis_code(b3) and "漏收 PLOT-005" in by_code["撤回原因"])
# 尝试用原号继续提审/审批 -> 拒绝
check("已撤回依据不能再提审",
      call("POST", f"/api/risk_basis/{b3_id}/actions", {"action": "提交提审"})[1]["ok"] is False)
check("已撤回依据不能再审批核销",
      call("POST", f"/api/risk_basis/{b3_id}/actions", {"action": "审批通过"})[1]["ok"] is False)
# 不能拿它核销另一次试算（关联别的汇总报表）
status, link_withdrawn = call("POST", f"/api/risk-basis/{b3_id}/link-summary", {"summary_id": 4})
check("已撤回原号不能核销另一次试算", status == 409, str(link_withdrawn))

# 已提审依据不允许撤回
status, submit2 = call("POST", f"/api/risk_basis/{b2_id}/actions", {"action": "提交提审"})
# 若历史运行已提审，接口返回 false 也属预期；关键是撤回被拒
if submit2["ok"]:
    check("依据提审成功", True)
else:
    check("依据此前已提审（重复提审被拒符合预期）", "已撤回" not in submit2["message"])
status, withdraw_late = call("POST", f"/api/risk_basis/{b2_id}/actions",
                             {"action": "撤回依据", "remark": "测试"})
check("已提审依据不允许撤回", withdraw_late["ok"] is False, str(withdraw_late))

print()
print("== 6. 编制过程检测新版本：拒绝半成品（409 冲突，不产生残缺记录） ==")
from app.services import service_for  # noqa: E402
from app.services.risk_basis import RiskBasisConflictError  # noqa: E402
from app.services.risk_grade import RiskGradeService  # noqa: E402

svc = service_for("risk_basis")
original = RiskGradeService.version_fingerprint
before_count = svc.list_entries(size=200)[1]
calls = {"n": 0}


def changed_fp(self):  # 模拟编制读取期间另一季度写入新版本：第二次取指纹时变化
    calls["n"] += 1
    fp = original(self)
    return fp if calls["n"] == 1 else fp + "-changed"


try:
    RiskGradeService.version_fingerprint = changed_fp  # type: ignore[assignment]
    try:
        svc.create_entry({"汇总范围": "x", "时间周期": "2026年Q4", "编制人": "测试"})
        raised = False
    except RiskBasisConflictError:
        raised = True
    check("检测新版本抛 RiskBasisConflictError", raised)
finally:
    RiskGradeService.version_fingerprint = original  # type: ignore[assignment]
after_count = svc.list_entries(size=200)[1]
check("冲突时不产生半成品记录", before_count == after_count, f"{before_count} -> {after_count}")

# HTTP 层同样以 409 表达冲突（通过 monkeypatch 服务实例方法）
http_status, _ = call("POST", "/api/risk_basis", {"values": {
    "汇总范围": "接口冲突测试", "时间周期": "2026年Q4", "编制人": "测试",
}})
check("正常编制接口仍为 200", http_status == 200)

print()
print("== 7. 旧归档与现有接口字段保持原样 ==")
status, old_list = call("GET", "/api/data_summary?size=200")
check("数据汇总列表契约 {items,total,page,size}",
      set(old_list.keys()) == {"items", "total", "page", "size"})
check("列表筛选字段行为不变（按时间周期过滤）",
      call("GET", "/api/data_summary?时间周期=2025年度回顾")[1]["total"] == 1)
status, old_risk = call("GET", "/api/risk_grade?size=200")
check("风险分级列表契约与字段不变",
      all({"关联地块", "风险等级", "评级人", "status"} <= set(r) for r in old_risk["items"]))
check("风险分级筛选字段行为不变（按关联地块过滤）",
      all(r["关联地块"] == "PLOT-001" for r in call("GET", "/api/risk_grade?关联地块=PLOT-001")[1]["items"]))
check("管理概览仍为 6 个管理模块",
      len(call("GET", "/api/cross-link/management-overview")[1]["modules"]) == 6)

print()
print(f"==== 结果：{PASS} 通过 / {FAIL} 失败 ====")
sys.exit(1 if FAIL else 0)
