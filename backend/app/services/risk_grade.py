"""风险分级领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

风险分级统计口径在此收拢，跨模块仪表板总览、按地块链路详情和风险汇总依据
都通过本服务读取，避免多处各自内联计数造成口径漂移。
高风险等分级统计一律依据记录的「风险等级」字段，不看 status。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 参与风险分级统计的等级口径：高风险统计仍严格依据「风险等级」字段。
RISK_LEVELS = ("高风险", "中风险", "低风险")


class RiskGradeService(BaseModuleService):
    MODULE = "risk_grade"
    ENTITY = "分级结果"
    OPERATION_TERM = "风险评估"
    ACTION_HOLD = None
    LIST_FIELDS = ["关联地块", "污染物种类", "污染程度", "风险等级", "管控建议", "评级人", "评级日期", "备注说明"]
    REQUIRED_FIELDS = ["关联地块", "污染物种类", "污染程度"]
    STATUS_ORDER = ["待评级", "已评级", "低风险", "中风险", "高风险"]
    ACTION_RULES = {"风险评估": "已评级", "等级划分": "低风险", "管控建议": "中风险", "复核确认": "高风险"}
    NEGATIVE_ACTIONS = []

    # ---------- 收拢后的风险统计读取 ----------

    def risk_rows(self) -> list[dict[str, Any]]:
        """读取全部风险分级记录，统计口径的唯一数据入口。"""
        return list(store.rows(self.MODULE))

    def risk_level_counts(self, rows: list[dict[str, Any]] | None = None) -> dict[str, int]:
        """按「风险等级」字段统计各等级记录数（保持原有计数口径）。"""
        if rows is None:
            rows = self.risk_rows()
        return {
            level: sum(1 for row in rows if row.get("风险等级") == level)
            for level in RISK_LEVELS
        }

    def plot_risk_breakdown(self) -> dict[str, dict[str, Any]]:
        """按地块编号汇总风险分级：同一地块的多次评级各自计数、明细全部保留。

        复核期间同一地块两次评级结果交错时，两条记录都纳入统计，
        不做去重或“取最新”处理，保持与仪表板原有逐条计数口径一致。
        """
        breakdown: dict[str, dict[str, Any]] = {}
        for row in self.risk_rows():
            plot = str(row.get("关联地块", "")).strip()
            if not plot:
                continue
            bucket = breakdown.setdefault(
                plot,
                {"关联地块": plot, "评级记录数": 0, "高风险": 0, "中风险": 0, "低风险": 0, "明细": []},
            )
            bucket["评级记录数"] += 1
            level = row.get("风险等级")
            if level in RISK_LEVELS:
                bucket[level] += 1
            bucket["明细"].append(self.snapshot_row(row))
        return breakdown

    def plot_risk_detail(self, plot_number: str) -> list[dict[str, Any]]:
        """按地块编号读取风险分级完整记录，供按地块链路详情使用（返回格式不变）。"""
        wanted = plot_number.casefold()
        return [
            row
            for row in self.risk_rows()
            if str(row.get("关联地块", "")).casefold() == wanted
        ]

    def plot_high_risk_count(self, plot_number: str) -> int:
        """单个地块的高风险计数，严格依据「风险等级」字段。"""
        return sum(1 for row in self.plot_risk_detail(plot_number) if row.get("风险等级") == "高风险")
    def version_fingerprint(self) -> str:
        """当前风险分级数据的版本指纹；任一条评级变化都会产生新指纹。"""
        payload = json.dumps(self.risk_rows(), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @staticmethod
    def snapshot_row(row: dict[str, Any]) -> dict[str, Any]:
        """快照明细只保留评级单业务字段与 id，不夹带运行态标记。"""
        return {"id": row.get("id")} | {
            field: row.get(field, "") for field in RiskGradeService.LIST_FIELDS
        }
