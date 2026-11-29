import re
from typing import Literal

from langchain.chat_models import init_chat_model
from langchain.messages import HumanMessage, SystemMessage

from app.agents.schemas import RouteResult
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


SYSTEM_PROMPT = """
你是保险商城智能客服的意图识别节点，请判断用户消息应该交给哪个工作流。

intent 只能从以下选项中选择：
- recommendation_plan：保险产品咨询、产品条款、保险推荐、方案管理和投保咨询
- claim：报案、理赔责任、理赔材料、理赔流程和理赔进度
- human_handoff：投诉、高风险问题或用户明确要求人工服务
- chitchat：与保险业务无关的普通聊天
- fallback：无法判断用户意图

判断规则：
1. 只输出 intent 和 reason，不要回答用户。
2. 用户问“我的保单/我的方案/之前推荐的方案”也属于 recommendation_plan。
3. 抱怨、要求赔偿、要求转人工、涉及纠纷时优先 human_handoff。
""".strip()


class IntentRouter:
    def __init__(self) -> None:
        model = init_chat_model(
            model=settings.llm.chat_model,
            model_provider="deepseek",
            api_key=settings.llm.api_key,
            extra_body={"thinking": {"type": "disabled"}},
        )
        self.model = model.with_structured_output(RouteResult)

    async def route(
        self,
        message: str,
        context: str,
    ) -> RouteResult | str:
        # 1. 简单寒暄优先使用规则处理，避免每次都调用模型
        social_intent = match_social_intent(message)
        if social_intent:
            return response_by_social_intent(social_intent)

        # 2. 非寒暄消息交给模型识别
        try:
            result = await self.model.ainvoke(
                [
                    SystemMessage(content=SYSTEM_PROMPT),
                    HumanMessage(
                        content=(
                            f"历史对话信息：\n{context}\n\n"
                            f"用户本轮消息：{message}"
                        )
                    ),
                ]
            )
            if isinstance(result, RouteResult):
                logger.info("模型意图识别完成", intent=result.intent, reason=result.reason)
                return result
            logger.warning("意图识别返回了非预期结构", result=repr(result))
        except Exception:
            logger.exception("模型意图识别失败")
        return RouteResult(intent="fallback", reason="模型意图识别失败")


# 基于规则的识别是否为寒暄

SocialIntent = Literal["greeting", "thanks", "goodbye"]

SOCIAL_PATTERNS = {
    "greeting": (
        r"(你|您)?好(呀|啊|哦)?",
        r"嗨",
        r"哈喽",
        r"hello",
        r"hi",
        r"在吗",
        r"你是谁",
        r"你能做什么",
    ),
    "thanks": (
        r"谢谢(你|您)?",
        r"多谢(你|您)?",
        r"感谢(你|您)?",
        r"辛苦了",
    ),
    "goodbye": (
        r"再见",
        r"拜拜",
        r"先这样",
        r"没事了",
    ),
}

SOCIAL_RESPONSES = {
    "greeting": "您好，我是您的保险顾问，可以帮您咨询产品、推荐方案或办理理赔。",
    "thanks": "不客气，后续有保险问题可以随时问我。",
    "goodbye": "好的，后续需要帮助时随时联系我。",
}


def normalize_message(message: str) -> str:
    """去掉空白和标点，便于整句匹配寒暄。"""

    return re.sub(r"[\s，。！？、,.!?~～]", "", message).lower()


def match_social_intent(message: str) -> SocialIntent | None:
    """基于规则匹配寒暄意图。"""

    normalized = normalize_message(message)
    for intent, patterns in SOCIAL_PATTERNS.items():
        if any(re.fullmatch(pattern, normalized) for pattern in patterns):
            return intent
    return None


def response_by_social_intent(intent: SocialIntent) -> str:
    return SOCIAL_RESPONSES[intent]


intent_router = IntentRouter()
