from langchain_milvus import BM25BuiltInFunction, Milvus
from langchain_ollama import OllamaEmbeddings
from pymilvus import DataType

from app.core.config import settings
from app.rag.pipeline import RAGPipeline
from app.rag.retriever import ParentChunkRetriever

EMBEDDING_MODEL = "qwen3-embedding:0.6b"
EMBEDDING_DIMENSIONS = 1024
COLLECTION_NAME = "insurance_collection"


def create_embeddings() -> OllamaEmbeddings:
    """初始化向量模型（Ollama 需提前拉取对应模型）。"""

    return OllamaEmbeddings(
        model=EMBEDDING_MODEL,
        dimensions=EMBEDDING_DIMENSIONS,
    )


def create_vector_store(embeddings: OllamaEmbeddings | None = None) -> Milvus:
    """创建 Milvus 向量库；metadata_schema 决定 product_id 可被 expr 过滤。"""

    return Milvus(
        embedding_function=embeddings or create_embeddings(),
        collection_name=COLLECTION_NAME,
        builtin_function=BM25BuiltInFunction(
            analyzer_params={"type": "chinese"}
        ),
        vector_field=["dense", "sparse"],
        metadata_schema={
            "product_id": {"dtype": DataType.INT64},
            "parent_id": {
                "dtype": DataType.VARCHAR,
                "kwargs": {"max_length": 64},
            },
        },
        connection_args={"uri": settings.rag.milvus_url},
        auto_id=True,
    )


# 1.初始化向量模型与 VectorStore（构造阶段不会建立连接）
_embeddings = create_embeddings()
_vector_store = create_vector_store(_embeddings)

# 2.创建模块级 Pipeline 和 Retriever
pipeline = RAGPipeline(_vector_store)
retriever = ParentChunkRetriever(_vector_store)


def close_rag() -> None:
    """关闭 RAG 组件，允许在未初始化成功时安全调用。"""

    try:
        pipeline.close()
    finally:
        client = getattr(_vector_store, "client", None)
        if client is not None:
            client.close()


__all__ = ["pipeline", "retriever", "close_rag", "create_vector_store"]
