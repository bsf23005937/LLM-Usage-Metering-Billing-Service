from app.features.billing.pricing import API_CALL_PRICE_MICRO_USD, calculate_generation_cost


def test_cached_input_is_cheaper_and_reasoning_counts_as_output() -> None:
    result = calculate_generation_cost(
        api_calls=1,
        input_tokens=1_000_000,
        cached_input_tokens=1_000_000,
        output_tokens=1_000_000,
        reasoning_tokens=1_000_000,
    )

    assert result.input_cost_micro_usd == 100_000
    assert result.cached_input_cost_micro_usd == 25_000
    assert result.output_cost_micro_usd == 400_000
    assert result.reasoning_cost_micro_usd == 400_000
    assert result.total_cost_micro_usd == 925_000 + API_CALL_PRICE_MICRO_USD
