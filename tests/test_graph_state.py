from __future__ import annotations

from typing import get_type_hints

from langgraph.graph.message import add_messages

from nonoclaw.graph.state import NonoGraphState


def test_graph_state_uses_message_reducer() -> None:
    messages_type = get_type_hints(NonoGraphState, include_extras=True)["messages"]

    assert messages_type.__metadata__ == (add_messages,)
