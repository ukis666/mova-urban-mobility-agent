"""Thinking-output sanitiser tests."""

import pytest

from mova.llm.sanitize import sanitize_content


@pytest.mark.parametrize("raw,expected,removed", [
    ("Hello!", "Hello!", False),
    ("<think>secret plan</think>\n\nHello!", "Hello!", True),
    ("Okay, the user wants... let me think.\n</think>\n\nHello!", "Hello!", True),
    ("Answer first <think>dangling reasoning", "Answer first", True),
    ("", "", False),
    (None, "", False),
])
def test_sanitize(raw, expected, removed):
    text, was_removed = sanitize_content(raw)
    assert text == expected
    assert was_removed is removed
    assert "think>" not in text
