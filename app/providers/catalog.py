from app.providers.anthropic import AnthropicProvider
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider
from app.providers.openai import OpenAIProvider

# (adapter class, name of its key in Settings)
PROVIDERS = [
    (OpenAIProvider, "openai_api_key"),
    (GeminiProvider, "gemini_api_key"),
    (AnthropicProvider, "anthropic_api_key"),
    (GroqProvider, "groq_api_key"),
]