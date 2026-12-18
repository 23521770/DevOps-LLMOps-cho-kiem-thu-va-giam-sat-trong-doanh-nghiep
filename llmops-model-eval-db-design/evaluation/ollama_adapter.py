from rag_prototype.llm_provider import chat_ollama
from .judge import SYSTEM


class OllamaEvaluator:
    def __init__(self, url, model, max_tokens=1024):
        self.url = url
        self.model = model
        self.max_tokens = max_tokens
        self.phase = "judge"
        self.calls = []

    def text(self, prompt):
        answer, usage = chat_ollama(
            self.url,
            self.model,
            SYSTEM,
            prompt,
            max_tokens=self.max_tokens
        )

        self.calls.append({
            "phase": self.phase,
            "model": self.model,
            "usage": usage
        })

        return answer

    def summary(self):
        return {
            "provider": "ollama",
            "paid_api_calls": 0,
            "calls": self.calls
        }
