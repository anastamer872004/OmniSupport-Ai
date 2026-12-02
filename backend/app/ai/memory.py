"""Tenant-isolated conversation memory window manager."""

from app.ai.protocols import LLMMessage
from app.core.constants import MAX_HISTORY_MESSAGES, MEMORY_CHAR_BUDGET, MessageRole
from app.models.conversation import Message


class ConversationMemoryManager:
    """Builds bounded conversation context windows from persisted messages."""

    def __init__(
        self,
        max_messages: int = MAX_HISTORY_MESSAGES,
        char_budget: int = MEMORY_CHAR_BUDGET,
    ) -> None:
        self._max_messages = max_messages
        self._char_budget = char_budget

    def build_history(self, messages: list[Message]) -> list[LLMMessage]:
        """Select most recent messages fitting within count and character budgets."""
        recent = messages[-self._max_messages :]
        selected: list[LLMMessage] = []
        used_chars = 0

        for msg in reversed(recent):
            role = "user" if msg.role == MessageRole.CUSTOMER.value else "assistant"
            msg_len = len(msg.content)
            if selected and used_chars + msg_len > self._char_budget:
                break
            selected.append(LLMMessage(role=role, content=msg.content))
            used_chars += msg_len

        selected.reverse()
        return selected
