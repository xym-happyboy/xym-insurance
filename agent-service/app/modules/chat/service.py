import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi.sse import ServerSentEvent
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.schemas import InsuranceAgentContext
from app.core.logging import get_logger
from app.modules.chat.schemas import ChatRequest
from app.modules.chat_thread.exceptions import ChatThreadNotFoundError
from app.modules.chat_thread.repository import ChatThreadRepository

logger = get_logger(__name__)


def _event_text(data: Any) -> str:
    """从 v3 messages 事件中提取增量文本。"""

    payload = data[0] if isinstance(data, (list, tuple)) and data else data
    if isinstance(payload, AIMessage):
        return (payload.text or "").strip()
    if isinstance(payload, str):
        return payload
    if isinstance(payload, dict):
        if payload.get("event") == "content-block-delta":
            delta = payload.get("delta") or {}
            if isinstance(delta, dict) and delta.get("type") in ("text-delta", "text"):
                return delta.get("text") or ""
            return delta.get("text") or ""
        if payload.get("event") == "message-finish":
            return ""
        # 兼容部分模型直接给出的 {"text": ...}
        if isinstance(payload.get("text"), str):
            return payload["text"]
    return ""


def _info_key(item: dict) -> str:
    """生成附加信息的内容指纹，用于 resume 时排除已推送过的卡片。"""

    return json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)


class ChatService:
    def __init__(self, session: AsyncSession, agent: CompiledStateGraph):
        self.repository = ChatThreadRepository(session)
        self.agent = agent

    async def _additional_info(self, config: dict) -> list[dict]:
        try:
            snapshot = await self.agent.aget_state(config)
        except Exception:
            logger.exception("读取 Agent 附加信息失败")
            return []
        info = (snapshot.values or {}).get("additional_info") or []
        return info if isinstance(info, list) else []

    async def stream_chat(
        self,
        user_id: int,
        request: ChatRequest,
    ) -> AsyncIterator[ServerSentEvent]:
        # 1.校验会话是否属于当前用户
        thread = await self.repository.find_owned(request.thread_id, user_id)
        if thread is None:
            raise ChatThreadNotFoundError

        # 2.准备 Agent 输入：新消息 / 恢复中断
        config = {"configurable": {"thread_id": str(thread.id)}}
        context = InsuranceAgentContext(user_id=user_id)
        if request.decision is not None:
            agent_input: Any = Command(resume=request.decision)
        else:
            agent_input = {"messages": [HumanMessage(content=request.message or "")]}

        # 3.记录本轮开始前的附加信息，只推送本轮新增内容。
        # 普通新消息会由 route 节点清空 additional_info，直接推送当前全部即可；
        # resume（确认/拒绝）不会清空，需要用内容指纹排除中断前已推送的卡片。
        is_resume = request.decision is not None
        baseline_info_keys = (
            {_info_key(item) for item in await self._additional_info(config)}
            if is_resume
            else set()
        )
        sent_interrupt_ids: set[str] = set()
        sent_info_keys: set[str] = set()

        async def take_new_info() -> list[dict]:
            """取出尚未推送的附加信息，保证中断确认前先送达卡片数据。"""

            infos = await self._additional_info(config)
            new_items = []
            for item in infos:
                if not isinstance(item, dict):
                    continue
                key = _info_key(item)
                if key in sent_info_keys:
                    continue
                if is_resume and key in baseline_info_keys:
                    continue
                sent_info_keys.add(key)
                new_items.append(item)
            return new_items

        try:
            stream = await self.agent.astream_events(
                agent_input,
                config,
                version="v3",
                context=context,
            )
            async for event in stream:
                method = event.get("method")
                params = event.get("params") or {}

                # 3.1.模型增量文本
                if method == "messages":
                    text = _event_text(params.get("data"))
                    if text:
                        yield ServerSentEvent(raw_data=text, event="message")

                # 3.2.人工确认中断：先推送本轮的条款/产品卡片，再推送确认事件
                elif method == "values":
                    interrupts = params.get("interrupts") or ()
                    if interrupts:
                        for item in await take_new_info():
                            yield ServerSentEvent(data=item, event="additional_info")
                    for item in interrupts:
                        interrupt_id = str(getattr(item, "id", ""))
                        value = getattr(item, "value", None)
                        if not isinstance(value, dict) or interrupt_id in sent_interrupt_ids:
                            continue
                        sent_interrupt_ids.add(interrupt_id)
                        yield ServerSentEvent(data=value, event="interrupt")

            # 4.流结束后推送本轮新增的附加信息（条款来源 / 推荐产品 / 已保存方案）
            for item in await take_new_info():
                yield ServerSentEvent(data=item, event="additional_info")

        except Exception:
            logger.exception("对话流处理失败", thread_id=str(thread.id))
            yield ServerSentEvent(
                raw_data="服务暂时不可用，请稍后重试。",
                event="message",
            )

        # 5.结束标识
        yield ServerSentEvent(raw_data="[DONE]", event="done")
