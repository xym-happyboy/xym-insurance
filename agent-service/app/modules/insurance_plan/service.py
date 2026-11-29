from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.insurance_plan.exceptions import (
    InsurancePlanItemNotFoundError,
    InsurancePlanNotFoundError,
)
from app.modules.insurance_plan.models import InsurancePlan
from app.modules.insurance_plan.repository import InsurancePlanRepository
from app.modules.insurance_plan.schemas import InsurancePlanCreate


def _money(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


class InsurancePlanService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = InsurancePlanRepository(session)

    async def _build_detail(self, plan: InsurancePlan) -> dict:
        """组装方案及其产品信息，供接口和 Agent 工具共用。"""

        items = await self.repository.list_items(plan.id)
        products = await self.repository.load_products([item.product_id for item in items])
        item_payloads = []
        for item in items:
            product = products.get(item.product_id)
            item_payloads.append(
                {
                    "id": str(item.id),
                    "plan_id": str(item.plan_id),
                    "product_id": item.product_id,
                    "name": product.name if product else "保险产品",
                    "category": product.category if product else "unknown",
                    "image_url": product.image_url if product else None,
                    "description": product.description if product else None,
                    "highlights": list(product.highlights or []) if product else [],
                    "annual_premium_budget": _money(item.annual_premium_budget),
                    "recommendation_reason": item.recommendation_reason,
                    "status": item.status,
                }
            )
        return {
            "id": str(plan.id),
            "plan_name": plan.plan_name,
            "summary": plan.summary,
            "insured_profile": plan.insured_profile or {},
            "annual_premium_budget": _money(plan.annual_premium_budget),
            "status": plan.status,
            "items": item_payloads,
        }

    async def create_plan_detail(
        self,
        user_id: int,
        data: InsurancePlanCreate,
    ) -> dict:
        try:
            plan = await self.repository.create(user_id=user_id, data=data)
            await self.session.commit()
            await self.session.refresh(plan)
            return await self._build_detail(plan)
        except Exception:
            await self.session.rollback()
            raise

    async def get_plan_detail(
        self,
        user_id: int,
        plan_id: UUID,
    ) -> dict:
        plan = await self.repository.find_owned(plan_id, user_id)
        if plan is None:
            raise InsurancePlanNotFoundError
        return await self._build_detail(plan)

    async def mark_item_insured(
        self,
        user_id: int,
        plan_id: UUID,
        item_id: UUID,
    ) -> dict:
        try:
            plan = await self.repository.find_owned(plan_id, user_id)
            if plan is None:
                raise InsurancePlanNotFoundError

            item = await self.repository.find_owned_item(plan_id, item_id, user_id)
            if item is None:
                raise InsurancePlanItemNotFoundError

            item.status = "insured"

            statuses = await self.repository.count_items_by_status(plan_id)
            total = sum(statuses.values())
            insured = statuses.get("insured", 0)
            if total and insured >= total:
                plan.status = "insured"
            elif insured > 0:
                plan.status = "applying"
            else:
                plan.status = "uninsured"

            await self.session.commit()
            await self.session.refresh(item)
            return {
                "plan_id": str(plan_id),
                "item_id": str(item_id),
                "item_status": item.status,
                "plan_status": plan.status,
            }
        except Exception:
            await self.session.rollback()
            raise
