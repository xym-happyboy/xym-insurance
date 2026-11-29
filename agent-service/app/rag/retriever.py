from uuid import UUID

from langchain_milvus import Milvus

from app.infra.database import AsyncSessionFactory
from app.core.logging import get_logger
from app.rag.models import ParentChunk
from app.rag.repository import ParentChunkRepository

logger = get_logger(__name__)


class ParentChunkRetriever:
    def __init__(self, vector_store: Milvus):
        self.vector_store = vector_store
        logger.info("RAG Retriever 初始化完成✅️")

    async def retrieve(self, query: str, k: int, product_id: int) -> list[ParentChunk]:
        # 1.在指定产品内混合检索，得到子块
        child_chunks = await self.vector_store.asimilarity_search(
            query=query,
            k=k,
            expr=f"product_id == {int(product_id)}",
        )

        # 2.提取 parent_id，并按照召回顺序去重
        parent_ids = list(
            dict.fromkeys(
                str(child.metadata.get("parent_id"))
                for child in child_chunks
                if child.metadata.get("parent_id")
            )
        )
        if not parent_ids:
            return []

        # 3.根据 parent_id 批量查询父块
        try:
            uuids = [UUID(parent_id) for parent_id in parent_ids]
        except ValueError:
            logger.error("检索结果包含非法 parent_id", parent_ids=parent_ids)
            return []

        async with AsyncSessionFactory() as session:
            repository = ParentChunkRepository(session)
            parent_chunks = await repository.list_by_ids(uuids)

        # 4.按照子块召回顺序组装父文档
        parent_chunk_map = {str(parent.id): parent for parent in parent_chunks}
        return [
            parent_chunk_map[parent_id]
            for parent_id in parent_ids
            if parent_id in parent_chunk_map
        ]
