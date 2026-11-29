from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.insurance_plan.schemas import InsurancePlanResponse
from app.modules.insurance_plan.service import InsurancePlanService

router = APIRouter(prefix="/api/v1/insurance-plans", tags=["保险方案接口"])


def get_plan_service(
    session: AsyncSession = Depends(get_session),
) -> InsurancePlanService:
    return InsurancePlanService(session)


@router.get("/{plan_id}", response_model=InsurancePlanResponse)
async def get_insurance_plan(
    plan_id: UUID,
    user_id: Annotated[int, Header(alias="x-user-id")],
    service: InsurancePlanService = Depends(get_plan_service),
):
    """查询当前用户的保险方案详情"""

    return await service.get_plan_detail(user_id, plan_id)


@router.patch("/{plan_id}/items/{item_id}/insured")
async def mark_plan_item_insured(
    plan_id: UUID,
    item_id: UUID,
    user_id: Annotated[int, Header(alias="x-user-id")],
    service: InsurancePlanService = Depends(get_plan_service),
) -> dict:
    """投保完成后把方案项标记为已投保"""

    return await service.mark_item_insured(user_id, plan_id, item_id)
