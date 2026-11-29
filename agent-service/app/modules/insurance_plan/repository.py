from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.insurance_plan.models import InsurancePlan, InsurancePlanItem
from app.modules.insurance_plan.schemas import InsurancePlanCreate
from app.modules.product.models import Product


class InsurancePlanRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        user_id: int,
        data: InsurancePlanCreate,
    ) -> InsurancePlan:
        # 1.计算方案年缴总预算
        item_budgets = [
            item.annual_premium_budget
            for item in data.items
            if item.annual_premium_budget is not None
        ]
        annual_premium_budget = sum(item_budgets, Decimal("0")) if item_budgets else None

        # 2.保存保险方案
        plan = InsurancePlan(
            user_id=user_id,
            plan_name=data.plan_name,
            summary=data.summary,
            insured_profile=data.insured_profile,
            annual_premium_budget=annual_premium_budget,
        )
        self.session.add(plan)
        await self.session.flush()

        # 3.保存方案项（product_id 已在 Pydantic 层校验为整数）
        plan_items = [
            InsurancePlanItem(
                plan_id=plan.id,
                product_id=item.product_id,
                priority=item.priority,
                recommendation_reason=item.recommendation_reason,
                annual_premium_budget=item.annual_premium_budget,
            )
            for item in data.items
        ]
        self.session.add_all(plan_items)
        await self.session.flush()
        return plan

    async def find_owned(
        self,
        plan_id: UUID,
        user_id: int,
    ) -> InsurancePlan | None:
        return await self.session.scalar(
            select(InsurancePlan).where(
                InsurancePlan.id == plan_id,
                InsurancePlan.user_id == user_id,
            )
        )

    async def list_items(
        self,
        plan_id: UUID,
    ) -> list[InsurancePlanItem]:
        result = await self.session.scalars(
            select(InsurancePlanItem)
            .where(InsurancePlanItem.plan_id == plan_id)
            .order_by(InsurancePlanItem.priority.asc(), InsurancePlanItem.created_at.asc())
        )
        return list(result.all())

    async def find_owned_item(
        self,
        plan_id: UUID,
        item_id: UUID,
        user_id: int,
    ) -> InsurancePlanItem | None:
        return await self.session.scalar(
            select(InsurancePlanItem)
            .join(InsurancePlan, InsurancePlan.id == InsurancePlanItem.plan_id)
            .where(
                InsurancePlanItem.id == item_id,
                InsurancePlanItem.plan_id == plan_id,
                InsurancePlan.user_id == user_id,
            )
        )

    async def load_products(
        self,
        product_ids: list[int],
    ) -> dict[int, Product]:
        if not product_ids:
            return {}
        result = await self.session.scalars(
            select(Product).where(Product.id.in_(list(dict.fromkeys(product_ids))))
        )
        return {product.id: product for product in result.all()}

    async def count_items_by_status(self, plan_id: UUID) -> dict[str, int]:
        items = await self.list_items(plan_id)
        statuses: dict[str, int] = {}
        for item in items:
            statuses[item.status] = statuses.get(item.status, 0) + 1
        return statuses
