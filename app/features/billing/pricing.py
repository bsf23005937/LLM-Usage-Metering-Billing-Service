from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_HALF_UP

MICRO_USD_PER_USD = Decimal("1000000")
TOKENS_PER_PRICING_UNIT = Decimal("1000000")

API_CALL_PRICE_MICRO_USD = 100
INPUT_TOKEN_PRICE_PER_1M_MICRO_USD = 100_000
CACHED_INPUT_TOKEN_PRICE_PER_1M_MICRO_USD = 25_000
OUTPUT_TOKEN_PRICE_PER_1M_MICRO_USD = 400_000


@dataclass(frozen=True)
class PricingBreakdown:
    api_call_cost_micro_usd: int
    input_cost_micro_usd: int
    cached_input_cost_micro_usd: int
    output_cost_micro_usd: int
    reasoning_cost_micro_usd: int

    @property
    def token_cost_micro_usd(self) -> int:
        return (
            self.input_cost_micro_usd
            + self.cached_input_cost_micro_usd
            + self.output_cost_micro_usd
            + self.reasoning_cost_micro_usd
        )

    @property
    def total_cost_micro_usd(self) -> int:
        return self.api_call_cost_micro_usd + self.token_cost_micro_usd

    def as_response(self) -> dict[str, int | str]:
        data = asdict(self)
        data["token_cost_micro_usd"] = self.token_cost_micro_usd
        data["total_cost_micro_usd"] = self.total_cost_micro_usd
        data["total_usd"] = micro_usd_to_usd(self.total_cost_micro_usd)
        return data


def micro_usd_to_usd(amount_micro_usd: int) -> str:
    amount = Decimal(amount_micro_usd) / MICRO_USD_PER_USD
    return str(amount.quantize(Decimal("0.000001")))


def _token_cost(tokens: int, price_per_1m_micro_usd: int) -> int:
    raw = Decimal(tokens) * Decimal(price_per_1m_micro_usd) / TOKENS_PER_PRICING_UNIT
    return int(raw.to_integral_value(rounding=ROUND_HALF_UP))


def calculate_generation_cost(
    *,
    api_calls: int,
    input_tokens: int,
    cached_input_tokens: int,
    output_tokens: int,
    reasoning_tokens: int,
) -> PricingBreakdown:
    return PricingBreakdown(
        api_call_cost_micro_usd=api_calls * API_CALL_PRICE_MICRO_USD,
        input_cost_micro_usd=_token_cost(input_tokens, INPUT_TOKEN_PRICE_PER_1M_MICRO_USD),
        cached_input_cost_micro_usd=_token_cost(
            cached_input_tokens, CACHED_INPUT_TOKEN_PRICE_PER_1M_MICRO_USD
        ),
        output_cost_micro_usd=_token_cost(output_tokens, OUTPUT_TOKEN_PRICE_PER_1M_MICRO_USD),
        reasoning_cost_micro_usd=_token_cost(reasoning_tokens, OUTPUT_TOKEN_PRICE_PER_1M_MICRO_USD),
    )
