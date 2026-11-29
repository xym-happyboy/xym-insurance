from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.product.models import Product


class ProductRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def find_by_category(
        self,
        category: str | None = None,
    ) -> list[Product]:
        # 1.组装查询条件
        # 1.1.默认只查询 active 状态的产品
        conditions = [Product.status == "active"]
        # 1.2.如果有 category，则添加 category 过滤
        if category:
            conditions.append(Product.category == category)

        # 2.查询产品列表
        products = await self.session.scalars(
            select(Product)
            .where(*conditions)
            .order_by(Product.id.asc())
        )
        return list(products.all())

    async def find_limited_by_category(
        self,
        category: str,
        premium_max: Decimal | None,
        limit: int,
    ) -> list[Product]:
        # 1.组装查询条件
        # 1.1.只查询 active 状态的产品
        conditions = [
            Product.status == "active",
            Product.category == category,
        ]
        # 1.2.如果指定了保费上限，则只保留最低保费低于该值的产品
        if premium_max is not None:
            conditions.append(Product.min_premium < premium_max)

        # 2.查询产品列表：最低保费升序，空值排最后，同价按 id 升序保证结果稳定
        products = await self.session.scalars(
            select(Product)
            .where(*conditions)
            .order_by(
                Product.min_premium.asc().nullslast(),
                Product.id.asc(),
            )
            .limit(limit)
        )
        return list(products.all())
