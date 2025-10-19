"""Model client behind a tiny interface, so the API never depends on one vendor and tests need no network.

Production: Google Gemini (`gemini-2.5-flash`, as in v1) with a request timeout. Tests: a fake.
"""

from __future__ import annotations

import os


class LLMError(RuntimeError):
    pass


class GeminiLLM:
    def __init__(self, api_key: str, model: str = "gemini-2.5-flash", timeout_s: float = 30.0):
        import google.generativeai as genai

        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel(model)
        self.timeout_s = timeout_s

    def generate(self, prompt: str) -> str:
        try:
            r = self.model.generate_content(prompt, request_options={"timeout": self.timeout_s})
            return r.text
        except Exception as e:  # network, quota, safety block: the API turns this into a 502
            raise LLMError(str(e)) from e


def make_llm():
    key = os.getenv("GEMINI_API_KEY")
    return GeminiLLM(key) if key else None
