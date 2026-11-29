from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from app.agents.chitchat import MAX_CHITCHAT_COUNT, generate_chitchat_reply
from app.agents.insurance_advisor import init_insurance_advisor
from app.agents.intent_router import intent_router
from app.agents.schemas import (
    InsuranceAgentContext,
    InsuranceAgentState,
    Intent,
)

MAX_CONTEXT_CHARS = 500


def message_text(message: BaseMessage) -> str:
    """统一提取消息文本，兼容多模态 content。"""
    text = getattr(message, "text", None)
    if isinstance(text, str):
        return text
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
    return str(content or "")


def find_previous_ai_message(messages: list[BaseMessage]) -> str:
    """查找本轮用户消息之前最近一条可展示的 AI 回复。"""

    for message in reversed(messages[:-1]):
        if not isinstance(message, AIMessage):
            continue
        # 跳过带工具调用、但没有正文的 AI 消息
        if message.tool_calls and not message_text(message):
            continue
        text = message_text(message).strip()
        if text:
            return text
    return ""


def build_round_context(state: InsuranceAgentState) -> str:
    """组装意图识别所需的轻量上下文。"""

    messages = state.get("messages", [])
    previous_workflow = state.get("active_workflow", "")
    previous_ai_message = find_previous_ai_message(messages)
    history_lines = [
        f"{'用户' if not isinstance(item, AIMessage) else 'AI'}: "
        f"{message_text(item)[:MAX_CONTEXT_CHARS]}"
        for item in messages[-4:]
        if message_text(item).strip()
    ]
    return (
        f"上一轮工作流：{previous_workflow or '无'}\n"
        f"上一轮 AI 回复：{previous_ai_message[:MAX_CONTEXT_CHARS] or '无'}\n"
        f"最近对话：\n" + ("\n".join(history_lines) or "无")
    )


async def route_node(
    state: InsuranceAgentState,
) -> Command[Intent]:
    """意图识别节点：决定本轮进入哪个工作流。"""

    messages = state.get("messages", [])
    if not messages:
        return Command(
            update={"active_workflow": "fallback"},
            goto="fallback",
        )

    user_text = message_text(messages[-1]).strip()
    if not user_text:
        return Command(
            update={
                "active_workflow": "fallback",
                "messages": [AIMessage(content="请描述你想咨询的保险问题。")],
            },
            goto=END,
        )

    result = await intent_router.route(user_text, build_round_context(state))

    # 规则命中的寒暄，直接返回固定回复并结束本轮
    if isinstance(result, str):
        return Command(
            update={
                "previous_workflow": state.get("active_workflow"),
                "active_workflow": "chitchat",
                "additional_info": [],
                "messages": [AIMessage(content=result)],
            },
            goto=END,
        )

    return Command(
        update={
            "previous_workflow": state.get("active_workflow"),
            "active_workflow": result.intent,
            # 每轮开始时清空上一轮附加信息，避免前端重复渲染卡片
            "additional_info": [],
        },
        goto=result.intent,
    )


async def chitchat_node(state: InsuranceAgentState) -> dict[str, Any]:
    """闲聊节点：限制连续闲聊轮次，并引导回保险业务。"""

    count = state.get("chitchat_count", 0)
    # 上一轮不是闲聊，重新开始计数
    if state.get("previous_workflow") != "chitchat":
        count = 0

    if count >= MAX_CHITCHAT_COUNT:
        return {
            "messages": [
                AIMessage(
                    content="我主要协助处理保险产品、投保和理赔咨询，请告诉我想办理或了解的事项。"
                )
            ],
            "chitchat_count": count,
        }

    reply = await generate_chitchat_reply(state.get("messages", []))
    return {
        "messages": [reply],
        "chitchat_count": count + 1,
    }


async def claim_node(state: InsuranceAgentState) -> dict[str, Any]:
    return {"messages": [AIMessage(content="理赔工作流暂未接入，可先联系人工客服。")]}


async def human_handoff_node(state: InsuranceAgentState) -> dict[str, Any]:
    return {
        "messages": [
            AIMessage(content="已记录转人工请求，请留下联系方式，客服会尽快联系你。")
        ]
    }


async def fallback_node(state: InsuranceAgentState) -> dict[str, Any]:
    return {
        "messages": [
            AIMessage(
                content="我还不能确定你的需求，请说明是想咨询保险产品、推荐方案还是办理理赔。"
            )
        ]
    }


def init_insurance_orchestrator(
    checkpointer: AsyncPostgresSaver,
):
    """初始化保险顾问主 Graph。"""

    builder = StateGraph(InsuranceAgentState, context_schema=InsuranceAgentContext)
    builder.add_node("route", route_node)
    builder.add_node("chitchat", chitchat_node)
    builder.add_node("recommendation_plan", init_insurance_advisor())
    builder.add_node("claim", claim_node)
    builder.add_node("human_handoff", human_handoff_node)
    builder.add_node("fallback", fallback_node)

    builder.add_edge(START, "route")
    builder.add_edge("chitchat", END)
    builder.add_edge("recommendation_plan", END)
    builder.add_edge("claim", END)
    builder.add_edge("human_handoff", END)
    builder.add_edge("fallback", END)

    return builder.compile(checkpointer=checkpointer)
