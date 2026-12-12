"""Support agent configuration and execution budgets."""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Limits:
    rounds: int = 8
    tool_calls: int = 15
    seconds: float = 120
    context_tokens: int = 20_000
    total_input_tokens: int = 100_000
    round_output_tokens: int = 1_024
    total_output_tokens: int = 8_192

    @classmethod
    def from_env(cls, prefix="SUPPORT"):
        names = {
            "rounds": "SUPPORT_MAX_ROUNDS",
            "tool_calls": "SUPPORT_MAX_TOOL_CALLS",
            "seconds": "SUPPORT_TIMEOUT_SECONDS",
            "context_tokens": "SUPPORT_MAX_CONTEXT_TOKENS",
            "total_input_tokens": "SUPPORT_TOTAL_INPUT_TOKENS",
            "round_output_tokens": "SUPPORT_MAX_OUTPUT_TOKENS",
            "total_output_tokens": "SUPPORT_TOTAL_OUTPUT_TOKENS",
        }
        defaults = cls()
        try:
            values = {field: int(os.getenv(name.replace("SUPPORT", prefix, 1)) or getattr(defaults, field))
                      for field, name in names.items()}
        except ValueError:
            values = {}
        if not values or any(value <= 0 for value in values.values()):
            raise ValueError("Support budgets must be positive integers.")
        return cls(**values)
