import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL")

if not api_key:
    raise ValueError("API key not found")

client = genai.Client(api_key=api_key)

response = client.models.generate_content(
    model=model,
    contents="Write a Python function to check if a number is prime."
)

print(response.text)