"""Pydantic schemas for request/response validation."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Priority = Literal["baja", "media", "alta"]


class ItemBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = Field(None, max_length=5000)
    price: float = Field(0.0, ge=0)
    currency: str = Field("EUR", max_length=8)
    url: Optional[str] = Field(None, max_length=1000)
    image_url: Optional[str] = Field(None, max_length=1000)
    category: str = Field("General", max_length=60)
    priority: Priority = "media"
    purchased: bool = False


class ItemCreate(ItemBase):
    pass


class ItemUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = Field(None, max_length=5000)
    price: Optional[float] = Field(None, ge=0)
    currency: Optional[str] = Field(None, max_length=8)
    url: Optional[str] = Field(None, max_length=1000)
    image_url: Optional[str] = Field(None, max_length=1000)
    category: Optional[str] = Field(None, max_length=60)
    priority: Optional[Priority] = None
    purchased: Optional[bool] = None


class ItemOut(ItemBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class Stats(BaseModel):
    total_items: int
    purchased_items: int
    pending_items: int
    total_value: float
    pending_value: float
    purchased_value: float
    categories: dict[str, int]
