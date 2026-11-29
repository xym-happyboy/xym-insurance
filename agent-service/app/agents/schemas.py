from dataclasses import dataclass
from operator import add
from typing import Annotated, Any, Literal, NotRequired

from langchain.agents import AgentState
from langgraph.graph import MessagesState
from pydantic import BaseModel, Field


@dataclass(frozen=True)
class InsuranceAgentContext:
    """保险顾问 Agent 运行时上下文"""

    user_id: int


# 路由意图常量
Intent = Literal[
    "chitchat",
    "recommendation_plan",
    "claim",
    "human_handoff",
    "fallback",
]


class RouteResult(BaseModel):
    """意图识别结果"""

    intent: Intent = Field(description="本轮消息应该进入的工作流")
    reason: str = Field(default="", description="判断该意图的理由")


class InsuranceAgentState(MessagesState):
    """保险顾问主 Graph 状态"""

    previous_workflow: NotRequired[Intent]
    active_workflow: NotRequired[Intent]
    chitchat_count: NotRequired[int]
    # 本轮对话需要在前端展示的附加信息（条款来源、推荐产品、保单等）
    additional_info: NotRequired[list[dict[str, Any]]]


class InsuranceAdviceState(AgentState):
    """保险咨询子 Agent 状态"""

    # 工具通过 Command 追加写入，父图读取后推送给前端
    additional_info: NotRequired[Annotated[list[dict[str, Any]], add]]


__all__ = [
    "InsuranceAgentContext",
    "Intent",
    "RouteResult",
    "InsuranceAgentState",
    "InsuranceAdviceState",
]
