"""风险汇总依据专用端点。

通用查询/登记/动作仍走资源路由 /api/risk_basis，这里只提供资源路由无法表达的
跨模块动作：
- 编制页读取当前风险分级版本指纹，判断是否存在新版本；
- 数据汇总受理资料时关联一份可用依据（已撤回的依据不得关联/核销）。
"""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.schemas import ActionResult
from app.services import service_for
from app.store import store

router = APIRouter(prefix="/api/risk-basis", tags=["风险汇总依据"])


class LinkSummaryPayload(BaseModel):
    summary_id: int
    remark: str | None = None


@router.get("/current-version", summary="当前风险分级版本指纹")
def current_version() -> dict[str, str]:
    service = service_for("risk_basis")
    return {"fingerprint": service.current_fingerprint()}


@router.post("/{basis_id}/link-summary", response_model=ActionResult,
             summary="数据汇总受理资料时关联风险汇总依据")
def link_summary(basis_id: int, payload: LinkSummaryPayload) -> ActionResult:
    summary_service = service_for("data_summary")

    # 单事务内同时改写两张模块表，避免嵌套事务在 SQLite 上互相等锁。
    with store.edit("risk_basis"):
        basis_rows = store.rows("risk_basis")
        basis = next((row for row in basis_rows if row.get("id") == basis_id), None)
        if basis is None:
            raise HTTPException(status_code=404, detail=f"风险汇总依据 {basis_id} 不存在")
        if basis.get("status") == "已撤回":
            # 审批员手里的原号只能核验撤回原因，不能拿它核销另一次试算。
            raise HTTPException(
                status_code=409,
                detail=f"依据 {basis.get('依据编号')} 已撤回（{basis.get('撤回原因') or '未填写原因'}），不能用于本次汇总",
            )

        db = store.active_connection()
        summary_rows = store.read(db, "data_summary")
        summary = next((row for row in summary_rows if row.get("id") == payload.summary_id), None)
        if summary is None:
            raise HTTPException(status_code=404, detail=f"汇总报表 {payload.summary_id} 不存在")
        # 已归档旧资料保持原样，不回写关联。
        if summary.get("status") == "已归档":
            raise HTTPException(status_code=409, detail="已归档的旧汇总不允许改写关联依据")

        basis_code = basis["依据编号"]
        summary["风险依据编号"] = basis_code
        summary["风险依据版本"] = basis.get("版本指纹", "")
        if payload.remark:
            summary["风险依据备注"] = payload.remark
        basis["关联汇总"] = str(payload.summary_id)

        db.execute(
            "UPDATE modules SET records=? WHERE name=?",
            (json.dumps(summary_rows, ensure_ascii=False), "data_summary"),
        )

    return ActionResult(
        ok=True,
        message=f"汇总报表 {payload.summary_id} 已关联风险汇总依据 {basis_code}",
        entry=summary_service.get_entry(payload.summary_id),
    )
