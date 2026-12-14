"""Pydantic request and response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class URLCreateRequest(BaseModel):
    """Payload to shorten an HTTP/HTTPS URL."""

    original_url: HttpUrl

    @field_validator("original_url")
    @classmethod
    def validate_url_length(cls, value: HttpUrl) -> HttpUrl:
        """Reject excessively long URLs to protect storage and redirect headers."""
        if len(str(value)) > 2048:
            raise ValueError("URL must not exceed 2048 characters.")
        return value


class URLCreateResponse(BaseModel):
    """Response returned when a new short URL is created."""

    short_code: str
    short_url: str
    original_url: str


class URLListItem(BaseModel):
    """Single shortened URL record returned in paginated listings."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    short_code: str
    short_url: str
    original_url: str
    click_count: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime


class URLListResponse(BaseModel):
    """Paginated response containing shortened URLs and pagination metadata."""

    items: list[URLListItem]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class HealthResponse(BaseModel):
    """Health check payload reporting application and database status."""

    status: Literal["healthy", "unhealthy"]
    database: Literal["connected", "disconnected"]
