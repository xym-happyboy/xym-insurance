from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

SYSTEM_MESSAGE = """
你是保险智能客服，负责处理与保险业务无关的普通聊天。

要求：
1. 回复友好、自然，最多两句话。
2. 不假装有个人经历、情感、实时信息或外部能力。
3. 不回答医疗、法律、投资等高风险专业建议。
4. 每次回复都自然引导用户回到保险产品、投保或理赔业务。
5. 超出能力范围时，如实说明无法提供。
""".strip()

MAX_CHITCHAT_COUNT = 3


def _build_model():
    return init_chat_model(
        model=settings.llm.chat_model,
        model_provider="deepseek",
        api_key=settings.llm.api_key,
        extra_body={"thinking": {"type": "disabled"}},
    )


async def generate_chitchat_reply(messages: list[BaseMessage]) -> AIMessage:
    """生成一轮闲聊回复；模型异常时退回固定话术。"""

    model = _build_model()
    try:
        # 只保留最近几条消息，避免无关上下文干扰；过滤掉带工具调用的 AI 消息
        recent = [
            message
            for message in (messages[-6:] if messages else [])
            if not (isinstance(message, AIMessage) and message.tool_calls)
        ]
        response = await model.ainvoke([SystemMessage(content=SYSTEM_MESSAGE), *recent])
        if isinstance(response, AIMessage) and response.text:
            return response
        return AIMessage(content="我在，有保险产品、投保或理赔问题可以随时问我。")
    except Exception:
        logger.exception("闲聊回复生成失败")
        return AIMessage(content="我在，有保险产品、投保或理赔问题可以随时问我。")
