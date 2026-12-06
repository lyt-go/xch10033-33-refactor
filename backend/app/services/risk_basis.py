"""风险汇总依据领域服务。

数据汇总编制人在受理资料时，需要一份“风险汇总依据”：它把当时全部风险分级
评级单固化为不可变快照，计数与实际纳入的地块明细严格对应，并带版本指纹。

设计要点：
- 同一次依据内，计数与纳入的地块明细来自同一个有效版本（同一次快照）。
- 快照生成后不再随风险分级模块的后续评级/复核变化而变化；另一季度的更正
  不能改变已经提交的资料，旧依据按原编号仍可回查当时计数。
- 编制快照过程中若检测到风险分级出现新版本，整体失败，不交付半成品。
- 尚未提审（待提审）的依据发现漏收地块，可凭原因撤回；撤回后原编号保留，
  审批员可按原号核验撤回原因，但该号不能再用于核销另一次试算。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.risk_grade import RISK_LEVELS, RiskGradeService
from app.store import store


class RiskBasisConflictError(Exception):
    """编制依据期间风险分级出现新版本，快照作废，需重新编制。"""


class RiskBasisService(BaseModuleService):
    MODULE = "risk_basis"
    ENTITY = "风险汇总依据"
    OPERATION_TERM = "编制依据"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "依据编号", "汇总范围", "时间周期", "编制人", "编制日期",
        "版本指纹", "高风险计数", "中风险计数", "低风险计数", "纳入地块数",
        "撤回原因", "关联汇总", "备注说明",
    ]
    REQUIRED_FIELDS = ["汇总范围", "时间周期", "编制人"]
    STATUS_ORDER = ["待提审", "已提审", "已采用", "已撤回"]
    ACTION_RULES = {"提交提审": "已提审", "审批通过": "已采用", "撤回依据": "已撤回"}
    # 撤回属于负面动作，撤回原因随动作 remark 传入并留痕。
    NEGATIVE_ACTIONS = ["撤回依据"]

    def __init__(self) -> None:
        self.risk_grade = RiskGradeService()

    # ---------- 编制（生成不可变快照） ----------

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit(self.MODULE):
            return self._create_entry(values)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        rows = store.rows(self.MODULE)
        next_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1

        # 读取编制开始时的风险分级版本与全量评级单。
        fingerprint_before = self.risk_grade.version_fingerprint()
        risk_rows = self.risk_grade.risk_rows()
        breakdown = self.risk_grade.plot_risk_breakdown()

        # 计数必须与实际纳入的地块明细对应同一个有效版本：
        # 编制过程中若风险分级被改动（两次评级交错、复核更正等），指纹变化，
        # 本次试算整体作废，避免编制者拿到半成品依据。
        if self.risk_grade.version_fingerprint() != fingerprint_before:
            raise RiskBasisConflictError("风险分级在依据编制期间出现新版本，本次试算作废，请重新编制依据")

        counts = self.risk_grade.risk_level_counts(risk_rows)
        detail_snapshot = [self.risk_grade.snapshot_row(row) for row in risk_rows]
        plot_snapshot = list(breakdown.values())

        entry: dict[str, Any] = {
            "id": next_id,
            "依据编号": f"RSB-{next_id:04d}",
            "汇总范围": values.get("汇总范围"),
            "时间周期": values.get("时间周期"),
            "编制人": values.get("编制人"),
            "编制日期": values.get("编制日期") or "",
            "版本指纹": fingerprint_before,
            "高风险计数": counts["高风险"],
            "中风险计数": counts["中风险"],
            "低风险计数": counts["低风险"],
            "评级记录总数": len(detail_snapshot),
            "纳入地块数": len(plot_snapshot),
            "地块明细": plot_snapshot,
            "评级单快照": detail_snapshot,
            "撤回原因": "",
            "关联汇总": "",
            "备注说明": values.get("备注说明") or "",
            "status": self.STATUS_ORDER[0],
            "pending": True,
            "abnormal": False,
        }
        rows.append(entry)
        return entry, []

    # ---------- 状态流转：撤回仅限未提审，且必须留原因 ----------

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        with store.edit(self.MODULE):
            return self._run_action(entry_id, action, remark)

    def _run_action(self, entry_id: int, action: str, remark: str | None = None):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "撤回依据":
            if entry["status"] != "待提审":
                return None, "只有尚未提审的依据可以撤回，已提审或已采用的依据不允许撤回"
            reason = str(remark or "").strip()
            if not reason:
                return None, "撤回依据必须填写撤回原因（如漏收地块说明），供审批页按原号核验"
            entry["撤回原因"] = reason
            entry["status"] = target
            entry["pending"] = False
            entry["abnormal"] = True
            return entry, f"{self.ENTITY}已撤回，原编号 {entry['依据编号']} 保留并记录撤回原因"

        # 已撤回的依据原号留痕，但不能再被用于核销另一次试算。
        if entry["status"] == "已撤回":
            return None, f"依据 {entry['依据编号']} 已撤回，不能再提交或审批，请重新编制依据"

        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"

    # ---------- 只读辅助 ----------

    def find_by_code(self, basis_code: str) -> dict[str, Any] | None:
        wanted = basis_code.strip().casefold()
        return next(
            (row for row in store.rows(self.MODULE)
             if str(row.get("依据编号", "")).casefold() == wanted),
            None,
        )

    def current_fingerprint(self) -> str:
        """透传当前风险分级版本指纹，供编制页判断是否存在新版本。"""
        return self.risk_grade.version_fingerprint()

    def is_stale(self, entry: dict[str, Any]) -> bool:
        """依据快照之后风险分级是否又产生了新版本（不改变快照本身）。"""
        return entry.get("版本指纹") != self.current_fingerprint()

    def risk_levels(self) -> tuple[str, ...]:
        return RISK_LEVELS
