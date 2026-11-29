from uuid import UUID

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat_thread.exceptions import ChatThreadNotFoundError
from app.modules.chat_thread.models import ChatThread
from app.modules.chat_thread.repository import ChatThreadRepository
from app.modules.chat_thread.schemas import (
    ChatHistoryResponse,
    ChatMessageResponse,
)


def _message_text(message) -> str:
    text = getattr(message, "text", None)
    if isinstance(text, str):
        return text
    content = getattr(message, "content", "")
    return content if isinstance(content, str) else ""


class ChatThreadService:
    def __init__(self, session: AsyncSession, agent: CompiledStateGraph):
        self.session = session
        self.repository = ChatThreadRepository(session)
        self.agent = agent

    async def add(
        self,
        user_id: int,
        title: str,
    ) -> ChatThread:
        # 1.构造会话记录
        thread = ChatThread(user_id=user_id, title=title)

        # 2.写入数据库
        await self.repository.add(thread)
        await self.session.commit()
        # 3.refresh 一次，把数据库生成的 created_at/updated_at 回填到对象上
        await self.session.refresh(thread)

        return thread

    async def list_by_user(
        self,
        user_id: int,
    ) -> list[ChatThread]:
        return await self.repository.list_by_user(user_id)

    async def rename(
        self,
        thread_id: UUID,
        user_id: int,
        title: str,
    ) -> ChatThread:
        # 1.校验会话归属
        thread = await self.repository.find_owned(thread_id, user_id)
        if thread is None:
            raise ChatThreadNotFoundError

        # 2.修改标题，updated_at 由 onupdate 自动刷新
        thread.title = title
        await self.session.commit()
        await self.session.refresh(thread)

        return thread

    async def get_history(
        self,
        thread_id: UUID,
        user_id: int,
    ) -> ChatHistoryResponse:
        # 1.校验会话归属
        thread = await self.repository.find_owned(thread_id, user_id)
        if thread is None:
            raise ChatThreadNotFoundError

        # 2.读取 Agent 最新状态
        config = {"configurable": {"thread_id": str(thread_id)}}
        snapshot = await self.agent.aget_state(config)
        state_values = snapshot.values or {}

        # 3.只保留用户消息和 AI 消息
        messages = []
        for message in state_values.get("messages", []):
            if isinstance(message, HumanMessage):
                role = "user"
            elif isinstance(message, AIMessage):
                role = "assistant"
            else:
                continue
            # 工具调用轮次没有可见正文，不作为聊天记录返回
            if role == "assistant" and message.tool_calls:
                continue

            text = _message_text(message)
            if text:
                messages.append(ChatMessageResponse(role=role, content=text))

        # 4.把附加卡片挂到最后一条助手消息，刷新页面后仍可复现产品/条款卡片
        additional_info = [
            item for item in state_values.get("additional_info", []) if isinstance(item, dict)
        ]
        if messages and additional_info:
            messages[-1] = messages[-1].model_copy(
                update={"additional_info": additional_info}
            )

        # 5.当前是否存在待确认中断
        interrupt_payload = None
        for item in getattr(snapshot, "interrupts", ()) or ():
            value = getattr(item, "value", None)
            if isinstance(value, dict):
                interrupt_payload = value
                break

        return ChatHistoryResponse(
            thread_id=thread_id,
            messages=messages,
            interrupt=interrupt_payload,
        )

    async def delete(
        self,
        thread_id: UUID,
        user_id: int,
    ) -> None:
        # 1.校验会话归属
        thread = await self.repository.find_owned(thread_id, user_id)
        if thread is None:
            raise ChatThreadNotFoundError

        # 2.删除 Checkpointer 中的会话状态
        checkpointer = getattr(self.agent, "checkpointer", None)
        if checkpointer is not None:
            await checkpointer.adelete_thread(str(thread_id))

        # 3.删除会话元数据
        try:
            await self.session.delete(thread)
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise
