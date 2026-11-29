from fastapi import APIRouter, Depends, Header, Request
from fastapi.sse import EventSourceResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.chat.schemas import ChatRequest
from app.modules.chat.service import ChatService

router = APIRouter(prefix="/api/v1/chat", tags=["与AI对话接口"])


def get_chat_service(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> ChatService:
    agent = request.app.state.agent
    return ChatService(session, agent)


@router.post("", response_class=EventSourceResponse)
async def chat(
    request: ChatRequest,
    user_id: int = Header(alias="x-user-id"),
    service: ChatService = Depends(get_chat_service),
):
    """以 SSE 流式返回 Agent 回复，事件类型为 message / interrupt / additional_info / done。"""

    async for sse in service.stream_chat(user_id, request):
        yield sse
