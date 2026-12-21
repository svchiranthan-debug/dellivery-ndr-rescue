"""Runtime configuration, read once from environment variables."""
import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    # TMS
    tms_base_url: str = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")
    tms_api_key: str = os.getenv("TMS_API_KEY", "")
    tms_rate_per_min: int = int(os.getenv("TMS_RATE_PER_MIN", "30"))
    tms_max_attempts: int = int(os.getenv("TMS_MAX_ATTEMPTS", "6"))
    tms_timeout_s: float = float(os.getenv("TMS_TIMEOUT_S", "10"))
    poll_interval_s: int = int(os.getenv("POLL_INTERVAL_S", "60"))
    enable_poller: bool = _bool("ENABLE_POLLER", False)

    # Conversation behaviour
    reminder_after_s: int = int(os.getenv("REMINDER_AFTER_S", "1800"))      # 30 min
    handoff_after_reminder_s: int = int(os.getenv("HANDOFF_AFTER_S", "3600"))
    ops_contact: str = os.getenv("OPS_CONTACT", "support@dellivery.example / 1800-000-0000")
    # "shipment" (default): STOP silences that shipment and is written to the TMS opt-out endpoint.
    # "phone": also silence every future NDR for the same phone number.
    opt_out_scope: str = os.getenv("OPT_OUT_SCOPE", "shipment").lower()

    # Optional LLM fallback for understanding (never for writing customer replies)
    llm_provider: str = os.getenv("LLM_PROVIDER", "none").lower()   # none | gemini | anthropic
    llm_model: str = os.getenv("LLM_MODEL", "")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")

    # Cost model (INR) used for "cost per rescued shipment" and "₹ saved"
    rto_cost_inr: float = float(os.getenv("RTO_COST_INR", "175"))   # brief: ₹150-200 two-way freight
    cost_per_conversation_inr: float = float(os.getenv("COST_PER_CONVERSATION_INR", "0.35"))
    cost_per_1k_llm_tokens_inr: float = float(os.getenv("COST_PER_1K_LLM_TOKENS_INR", "0.05"))

    enable_voice: bool = _bool("ENABLE_VOICE", True)

    # Test hooks
    enable_eval_hooks: bool = _bool("ENABLE_EVAL_HOOKS", True)
    db_path: str = os.getenv("DB_PATH", "dellivery.db")
    ops_token: str = os.getenv("OPS_TOKEN", "")   # optional bearer for ops console APIs


settings = Settings()
