from langchain.agents import create_agent
from langchain.chat_models import init_chat_model

from app.agents.schemas import InsuranceAdviceState, InsuranceAgentContext
from app.agents.tools import (
    query_candidate_products,
    query_product_clause,
    save_insurance_plan,
)
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


SYSTEM_PROMPT = """
你是“安心保”的智能保险顾问，帮助用户挑选保险产品、解释保险条款、生成保险组合方案。

工作流程：
1. 信息不足时，先询问被保人年龄、健康状况、预算和已有保障，形成用户画像，不要编造用户信息。
2. 需要推荐产品时，调用 query_candidate_products 查询候选产品；只能推荐工具返回的产品。
3. 用户询问条款时，调用 query_product_clause 查询条款；回答必须基于返回内容，条款没有覆盖的内容要如实说明。
4. 已经形成组合方案后，简要说明每个产品的推荐理由和预算，并调用 save_insurance_plan 保存；该工具会先让用户确认，用户拒绝时按用户意见调整。
5. 回答中的每个条款事实必须紧跟引用标记，格式为 [ref-001]，并且只能引用工具返回的编号。

回答要求：简短、精确、口语化，不要长篇大论，不要重复工具返回的原始 JSON。
""".strip()


def init_insurance_advisor():
    """初始化保险咨询与推荐子 Agent。"""

    model = init_chat_model(
        model=settings.llm.chat_model,
        model_provider="deepseek",
        api_key=settings.llm.api_key,
        extra_body={"thinking": {"type": "disabled"}},
    )
    return create_agent(
        model=model,
        tools=[
            query_candidate_products,
            query_product_clause,
            save_insurance_plan,
        ],
        system_prompt=SYSTEM_PROMPT,
        state_schema=InsuranceAdviceState,
        context_schema=InsuranceAgentContext,
        name="recommendation_plan",
    )
