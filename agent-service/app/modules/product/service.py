from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.product.models import Product
from app.modules.product.repository import ProductRepository


class ProductService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = ProductRepository(session)

    async def list_products(
        self,
        category: str | None = None,
    ) -> list[Product]:
        return await self.repository.find_by_category(category)

    async def list_candidates(
        self,
        categories: list[str],
        premium_max: Decimal | None,
        limit_per_category: int,
    ) -> list[Product]:
        candidate_products: list[Product] = []

        # 1.dict.fromkeys() 去重，同时保留传入顺序
        for category in dict.fromkeys(categories):
            # 2.按险种分别查询，每个险种最多 limit_per_category 条
            products = await self.repository.find_limited_by_category(
                category=category,
                premium_max=premium_max,
                limit=limit_per_category,
            )
            # 3.把各险种的结果汇总到同一个列表
            candidate_products.extend(products)

        return candidate_products
