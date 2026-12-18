import openai

from app.providers.openai import OpenAIProvider


class GroqProvider(OpenAIProvider):
    name = "groq"
    stream_usage = False  # not relied on here; the gateway estimates Groq stream tokens

    def __init__(self, api_key: str, timeout: float):
        self.client = openai.AsyncOpenAI(
            api_key=api_key, base_url="https://api.groq.com/openai/v1",
            timeout=timeout, max_retries=0)
