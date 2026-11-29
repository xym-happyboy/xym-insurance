from decimal import Decimal

from langchain.tools import ToolRuntime, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command, interrupt

from app.agents.schemas import InsuranceAgentContext
from app.core.logging import get_logger
from app.infra.database import AsyncSessionFactory
from app.modules.insurance_plan.schemas import InsurancePlanCreate
from app.modules.insurance_plan.service import InsurancePlanService
from app.modules.product.service import ProductService

logger = get_logger(__name__)

SUPPORTED_CATEGORIES = ("medical", "critical_illness", "life", "accident")

CATEGORY_LABELS = {
    "medical": "医疗险",
    "critical_illness": "重疾险",
    "life": "寿险",
    "accident": "意外险",
}


def _money(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _product_payload(product) -> dict:
    """把 ORM 产品转换成前端和模型都能直接使用的结构。"""

    return {
        "product_id": product.id,
        "name": product.name,
        "category": product.category,
        "insurer": product.insurer,
        "image_url": product.image_url,
        "description": product.description,
        "min_premium": _money(product.min_premium),
        "max_premium": _money(product.max_premium),
        "target_group": product.target_group,
        "highlights": list(product.highlights or []),
    }


def _tool_message(content: str, runtime: ToolRuntime[InsuranceAgentContext]) -> ToolMessage:
    return ToolMessage(content=content, tool_call_id=runtime.tool_call_id)


@tool
async def query_candidate_products(
    categories: list[str],
    runtime: ToolRuntime[InsuranceAgentContext],
    premium_max: Decimal | None = None,
    limit_per_category: int = 5,
) -> Command:
    """根据险种和年缴保费上限查询可用于推荐的候选保险产品。

    当用户咨询具体保险产品或需要保险产品推荐时使用。

    Args:
        categories: 产品分类列表，可选值为 medical（医疗险）、
            critical_illness（重疾险）、life（寿险）、accident（意外险）。
        premium_max: 年缴保费上限，可选参数；只返回最低保费低于该值的产品。
        limit_per_category: 每个险种最多返回的产品数量，可选参数，默认 5。
    """

    requested = [item for item in categories if item in SUPPORTED_CATEGORIES]
    if not requested:
        return Command(
            update={
                "messages": [
                    _tool_message(
                        "险种参数无效，可选值为 medical、critical_illness、life、accident。",
                        runtime,
                    )
                ]
            }
        )

    limit = max(1, min(int(limit_per_category), 10))
    try:
        async with AsyncSessionFactory() as session:
            service = ProductService(session)
            products = await service.list_candidates(
                categories=requested,
                premium_max=premium_max,
                limit_per_category=limit,
            )
    except Exception:
        logger.exception("查询候选保险产品失败")
        return Command(
            update={
                "messages": [_tool_message("查询候选产品失败，请稍后重试。", runtime)]
            }
        )

    payloads = [_product_payload(product) for product in products]
    if not payloads:
        return Command(
            update={
                "messages": [
                    _tool_message("没有查询到符合条件的在售保险产品，可以放宽险种或预算条件。", runtime)
                ]
            }
        )

    lines = []
    for index, item in enumerate(payloads, start=1):
        premium = item["min_premium"]
        premium_text = f"¥{premium:g} 起/年" if premium is not None else "保费待试算"
        highlights = "；".join(item["highlights"][:2])
        lines.append(
            f"{index}. 产品ID {item['product_id']}｜{item['name']}"
            f"（{CATEGORY_LABELS.get(item['category'], item['category'])}，"
            f"{item['insurer']}）｜{premium_text}"
            f"｜适合：{item['target_group'] or '未标注'}"
            + (f"｜亮点：{highlights}" if highlights else "")
        )

    text = "候选保险产品：\n" + "\n".join(lines) + "\n如需推荐，请结合用户画像选择产品并说明理由。"
    return Command(
        update={
            "messages": [_tool_message(text, runtime)],
            "additional_info": [{"candidate_products": payloads}],
        }
    )


@tool
async def query_product_clause(
    query: str,
    product_id: int,
    runtime: ToolRuntime[InsuranceAgentContext],
    k: int = 5,
) -> Command:
    """查询指定保险产品的条款内容。

    Args:
        query: 需要从保险条款中查询的问题，尽量包含责任、等待期、免赔额等关键词。
        product_id: 保险产品 ID，必须先通过 query_candidate_products 获取。
        k: 召回的条款片段数量，默认 5，通常无需修改。
    """

    from app.rag import retriever

    try:
        chunks = await retriever.retrieve(query, max(1, min(int(k), 10)), product_id)
    except Exception:
        logger.exception("检索保险条款失败", product_id=product_id)
        return Command(
            update={
                "messages": [_tool_message("条款检索失败，请稍后重试。", runtime)]
            }
        )

    if not chunks:
        return Command(
            update={
                "messages": [
                    _tool_message(
                        "没有查询到相关保险条款，请如实告知用户以合同条款为准。", runtime
                    )
                ]
            }
        )

    texts = []
    sources = []
    for index, chunk in enumerate(chunks, start=1):
        source_id = f"ref-{index:03d}"
        section = " > ".join(chunk.section_path) or "正文"
        texts.append(f"[{source_id}] 章节：{section}\n内容：{chunk.content}")
        sources.append(
            {
                "source_id": source_id,
                "product_id": product_id,
                "clause_name": chunk.clause_name,
                "section_path": chunk.section_path,
                "content": chunk.content,
            }
        )

    text = "保险条款检索结果（回答时请引用方括号中的编号）：\n\n" + "\n\n".join(texts)
    return Command(
        update={
            "messages": [_tool_message(text, runtime)],
            "additional_info": [{"clause_sources": sources}],
        }
    )


@tool
async def save_insurance_plan(
    plan: InsurancePlanCreate,
    runtime: ToolRuntime[InsuranceAgentContext],
) -> Command:
    """保存当前用户的保险推荐方案。

    当候选产品查询完成、用户已经看到推荐组合后使用。调用后会先让用户确认，
    用户同意才会写入数据库；用户拒绝时根据反馈继续调整方案。
    """

    item_budgets = [
        item.annual_premium_budget
        for item in plan.items
        if item.annual_premium_budget is not None
        ]
    total_budget = sum(item_budgets, Decimal("0")) if item_budgets else None

    decision = interrupt(
        {
            "plan": {
                **plan.model_dump(mode="json"),
                "annual_premium_budget": str(total_budget) if total_budget is not None else None,
            },
            "confirm_info": (
                f"方案「{plan.plan_name}」共 {len(plan.items)} 个产品"
                + (f"，预计年缴 ¥{total_budget:g}" if total_budget is not None else "")
                + "，是否保存？"
            ),
            "action": ["approve", "reject"],
        }
    )

    action = ""
    reject_reason = ""
    if isinstance(decision, dict):
        action = str(decision.get("action", "")).lower()
        reject_reason = str(decision.get("reject_reason") or "").strip()
    elif isinstance(decision, str):
        action = decision.lower()

    if action != "approve":
        reason_text = f"用户拒绝原因：{reject_reason}。" if reject_reason else ""
        return Command(
            update={
                "messages": [
                    _tool_message(
                        f"用户取消保存方案。{reason_text}请根据用户意见调整推荐，不要再次保存。",
                        runtime,
                    )
                ]
            }
        )

    if runtime.context is None:
        logger.error("保存保险方案缺少运行时上下文 user_id")
        return Command(
            update={
                "messages": [
                    _tool_message("保存方案失败：当前会话缺少用户信息。", runtime)
                ]
            }
        )

    try:
        async with AsyncSessionFactory() as session:
            service = InsurancePlanService(session)
            detail = await service.create_plan_detail(
                user_id=runtime.context.user_id,
                data=plan,
            )
    except Exception:
        logger.exception("保存保险方案失败", user_id=runtime.context.user_id)
        return Command(
            update={
                "messages": [
                    _tool_message("保存方案失败，请稍后重试或联系人工客服。", runtime)
                ]
            }
        )

    names = "；".join(
        f"{item['name']}（{item['category']}，{item['annual_premium_budget'] or '待试算'} 元/年）"
        for item in detail["items"]
    )
    text = f"方案已保存，plan_id={detail['id']}。包含：{names}。"
    return Command(
        update={
            "messages": [_tool_message(text, runtime)],
            "additional_info": [{"plan_items": detail["items"]}],
        }
    )
