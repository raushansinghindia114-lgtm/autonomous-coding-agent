from google import genai
from google.genai import types

from src.config import Config
from src.llm.base import BaseLLM
from src.observability.tracing import observe
from src.observability.usage import measure_request


class GeminiClient(BaseLLM):

    def __init__(self):

        Config.validate()

        self.client = genai.Client(
            api_key=Config.GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=60_000)
        )

        self.model = Config.GEMINI_MODEL

    def generate(self, prompt: str) -> str:

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        with observe("gemini", model=self.model), measure_request(self.model) as record:
            return self._request(prompt, record)

    def _request(self, prompt: str, record: dict) -> str:
        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=Config.TEMPERATURE
            )
        )

        record["usage"] = getattr(response, "usage_metadata", None)
        if not response.text:
            raise RuntimeError("Empty response from Gemini")

        return response.text
