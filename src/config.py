import os
from dotenv import load_dotenv

load_dotenv()


class Config:

    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

    GEMINI_MODEL = os.getenv(
        "GEMINI_MODEL", "gemini-3.5-flash-lite"
    )

    TEMPERATURE = float(
        os.getenv("TEMPERATURE", "0.2")
    )

    @classmethod
    def validate(cls):

        if not cls.GEMINI_API_KEY:
            raise ValueError("Gemini API key is missing")

        if not 0 <= cls.TEMPERATURE <= 2:
            raise ValueError("Invalid temperature")