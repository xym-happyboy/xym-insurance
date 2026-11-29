import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.logging import configure_logging, get_logger
from app.core.config import settings
from app.infra.database import AsyncSessionFactory, close_database
from app.modules.product.models import Product
from app.modules.product.repository import ProductRepository
from app.rag import close_rag, create_vector_store
from app.rag.pipeline import RAGPipeline

configure_logging(settings.logging.level)
logger = get_logger(__name__)


async def find_all_products() -> list[Product]:
    async with AsyncSessionFactory() as session:
        repository = ProductRepository(session)
        return await repository.find_by_category()


async def main() -> None:
    # 与线上检索共用同一套 collection schema，避免 metadata 字段不一致
    vector_store = create_vector_store()
    pipeline = RAGPipeline(vector_store)

    try:
        products = await find_all_products()
        if not products:
            logger.warning("没有查询到在售产品，请先初始化 products 表")
            return

        logger.info("开始构建 RAG 知识库", product_count=len(products))
        failed = 0
        for index, product in enumerate(products, start=1):
            logger.info(
                "开始处理保险产品",
                progress=f"{index}/{len(products)}",
                product_id=product.id,
                product_name=product.name,
            )
            try:
                await pipeline.ingest(product)
            except Exception:
                failed += 1
                logger.exception("保险产品条款入库失败", product_id=product.id)
        logger.info("RAG 知识库构建完成", product_count=len(products), failed=failed)
    finally:
        close_rag()
        await close_database()


if __name__ == "__main__":
    asyncio.run(main())
