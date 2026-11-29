from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class InsurancePlanItemCreate(BaseModel):
    """保险方案项（由模型生成）"""

    product_id: int
    product_name: str = Field(description="产品的名称")  # 用于方案展示
    category: str = Field(description="产品的险种类型")  # 用于方案展示
    priority: int = Field(default=1, ge=1)
    recommendation_reason: str | None = None
    annual_premium_budget: Decimal | None = Field(
        default=None,
        ge=0,
        description="该产品的年缴保费参考",
    )


class InsurancePlanCreate(BaseModel):
    """保险方案（由模型生成）"""

    plan_name: str = Field(min_length=1, max_length=120)
    summary: str | None = None
    insured_profile: dict[str, Any] = Field(default_factory=dict)
    items: list[InsurancePlanItemCreate] = Field(min_length=1)


class InsurancePlanItemResponse(BaseModel):
    """保险方案项（返回给前端）"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    plan_id: UUID
    product_id: int
    name: str = "保险产品"
    category: str
    image_url: str | None = None
    description: str | None = None
    highlights: list[str] = Field(default_factory=list)
    annual_premium_budget: Decimal | None = None
    recommendation_reason: str | None = None
    status: str


class InsurancePlanResponse(BaseModel):
    """保险方案响应"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    plan_name: str
    summary: str | None = None
    insured_profile: dict[str, Any] = Field(default_factory=dict)
    annual_premium_budget: Decimal | None = None
    status: str
    items: list[InsurancePlanItemResponse] = Field(default_factory=list)
