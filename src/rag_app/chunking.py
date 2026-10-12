def split_words(text: str, chunk_size: int = 100) -> list[str]:
    """Chia văn bản thành các đoạn theo số từ."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    words = text.split()

    return [
        " ".join(words[i:i + chunk_size])
        for i in range(0, len(words), chunk_size)
    ]