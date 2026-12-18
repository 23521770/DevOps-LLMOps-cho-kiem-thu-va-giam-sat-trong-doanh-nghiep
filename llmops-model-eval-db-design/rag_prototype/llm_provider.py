import os

PROFILES = {
    "local": "ollama",
    "cloud-openai": "openai",
    "cloud-claude": "bedrock",
    "mock": "mock",
}


def resolve_provider():
    profile = os.getenv("LLM_PROFILE", "").strip()

    if not profile:
        return os.getenv("LLM_PROVIDER", "mock")

    if profile not in PROFILES:
        raise ValueError("LLM_PROFILE không hợp lệ")

    if profile.startswith("cloud-"):
        if os.getenv("ALLOW_PAID_LLM") != "true":
            raise PermissionError("Chưa cho phép sử dụng API trả phí")

    return PROFILES[profile]


def chat_ollama(url, model, system, prompt,
                max_tokens=1024, timeout=300):
    import requests

    if model.endswith("-cloud") or ":cloud" in model:
        raise ValueError("Không cho phép model Ollama Cloud")

    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "options": {
            "temperature": 0,
            "num_predict": max_tokens,
            "num_ctx": 8192,
        }
    }

    if model.startswith("qwen3"):
        payload["think"] = False

    response = requests.post(
        f"{url.rstrip('/')}/api/chat",
        json=payload,
        timeout=timeout,
        allow_redirects=False,
        proxies={"http": "", "https": "", "all": ""}
    )

    if response.status_code != 200:
        raise RuntimeError(f"Ollama HTTP {response.status_code}")

    body = response.json()

    if not body.get("done") or body.get("done_reason") != "stop":
        raise RuntimeError("Ollama response chưa hoàn tất")

    content = body["message"]["content"]

    if not content.strip():
        raise RuntimeError("Ollama response rỗng")

    return content, {
        "input": body.get("prompt_eval_count"),
        "output": body.get("eval_count"),
    }
