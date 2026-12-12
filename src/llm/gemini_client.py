from google import genai
from google.genai import types

from src.config import Config
from src.llm.base import BaseLLM


class GeminiClient(BaseLLM):

    def __init__(self):

        Config.validate()

        self.client = genai.Client(
            api_key=Config.GEMINI_API_KEY
        )

        self.model = Config.GEMINI_MODEL

    def generate(self, prompt: str) -> str:

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=Config.TEMPERATURE
            )
        )

        if not response.text:
            raise RuntimeError("Empty response from Gemini")

        return response.text