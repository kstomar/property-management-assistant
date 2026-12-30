import logging
from typing import Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.config import get_settings

logger = logging.getLogger(__name__)

AgentName = Literal[
    "guest_communication", "booking_assistant", "check_in", "housekeeping",
    "maintenance", "inventory", "revenue_analysis", "review_response",
]  # fmt: skip


class Understanding(BaseModel):
    """What a message asks for."""

    agent: AgentName = Field(description="The agent that should handle the message")
    check_in: str | None = Field(description="Requested arrival date as YYYY-MM-DD, or null")
    check_out: str | None = Field(description="Requested departure date as YYYY-MM-DD, or null")
    guests: int | None = Field(description="Number of guests, or null")
    wants_action: bool = Field(
        description="True when the sender asks to make a booking, schedule a task, report a fault or change prices, "
        "false when they only ask a question"
    )


def get_chat_model() -> BaseChatModel | None:
    """Return the configured model, or None to use the built-in templates.

    Sampling parameters are not set: current Claude models reject them.
    """
    settings = get_settings()
    if not settings.llm_configured:
        return None
    if settings.llm_provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=settings.llm_model, api_key=settings.anthropic_api_key, max_tokens=4096, timeout=60, max_retries=2
        )
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=settings.llm_model, api_key=settings.openai_api_key, timeout=60, max_retries=2)


def understand(model: BaseChatModel, instructions: str, message: str) -> Understanding | None:
    try:
        # JSON schema output, because current Claude models reject forced tool calls.
        structured = model.with_structured_output(Understanding, method="json_schema")
        return structured.invoke([SystemMessage(instructions), HumanMessage(message)])
    except Exception as error:  # The keyword rules take over when the provider fails.
        logger.warning("Language model classification failed: %s", type(error).__name__)
        return None


def write(model: BaseChatModel, instructions: str, content: str) -> str | None:
    try:
        response = model.invoke([SystemMessage(instructions), HumanMessage(content)])
        return response.text.strip() or None
    except Exception as error:  # The template reply is used when the provider fails.
        logger.warning("Language model reply failed: %s", type(error).__name__)
        return None
