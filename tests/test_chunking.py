import pytest

from rag_app.chunking import split_words


def test_splits_text_and_keeps_remaining_words():
    result = split_words("một hai ba bốn năm", chunk_size=2)

    assert result == ["một hai", "ba bốn", "năm"]


def test_empty_text_returns_no_chunks():
    assert split_words("   ", chunk_size=2) == []


@pytest.mark.parametrize("chunk_size", [0, -1])
def test_rejects_invalid_chunk_size(chunk_size):
    with pytest.raises(ValueError):
        split_words("nội dung tài liệu", chunk_size=chunk_size)