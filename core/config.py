"""Every setting in one place, declared and validated at startup.

Reading os.getenv wherever a value happens to be needed spreads defaults across
the codebase and makes it impossible to see what the application runs with.
Everything is a typed field here instead, so a wrong value stops the
application at import rather than on the first request that needs it.
"""
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# BaseSettings reads .env on its own, but LiteLLM reads os.environ directly: it
# finds ANTHROPIC_API_KEY by convention from the anthropic/ model prefix. This
# puts the file into the environment as well, so that lookup keeps working.
load_dotenv()

# Which variable holds the key for each provider. LiteLLM finds these itself
# from the model prefix, so the application never passes a key to it; the map
# exists so /health can report what is configured without printing any value.
PROVIDER_KEYS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}

# The repository root, so the corpus is found whatever the working directory.
ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    openrouter_api_key: str | None = Field(default=None, alias="OPENROUTER_API_KEY")

    default_model: str = Field(
        default="anthropic/claude-haiku-5-5", alias="MODEL_DEFAULT"
    )
    local_model: str | None = Field(default=None, alias="MODEL_LOCAL")

    # Where the notices and the company profile live, relative to the root.
    notices_dir: Path = Field(default=ROOT / "corpus" / "notices")
    profile_path: Path = Field(default=ROOT / "profile.json")

    def api_key(self, provider: str) -> str | None:
        """The configured key for a provider, or None. Never logged."""
        return getattr(self, f"{provider}_api_key", None)

    def configured_providers(self) -> list[str]:
        """Which providers have a key. The names only, never the values."""
        return [p for p in PROVIDER_KEYS if self.api_key(p)]


settings = Settings()
