from decimal import Decimal

from app.config.limits import LimitsConfig
from app.config.loader import CONFIG_DIR
from app.config.yaml_files import load_yaml_files
from app.journal.pricing import cached_share, llm_cost, ml_call_cost
from app.llm.types import Usage
from tests.agent_fixtures import LIMITS


def test_repository_limits_file_is_valid():
    files, errors = load_yaml_files(CONFIG_DIR, {"limits.yaml": LimitsConfig})

    assert not errors
    assert files["limits.yaml"].llm_price.cached_input_per_1m == Decimal("0.10")


def test_usage_cost_wins_over_price_list():
    usage = Usage(prompt_tokens=1000, completion_tokens=500, cost_usd=0.0042)

    assert llm_cost(usage, LIMITS) == Decimal("0.0042")


def test_without_usage_cost_price_list_is_used():
    usage = Usage(prompt_tokens=1_000_000, completion_tokens=100_000, cached_tokens=400_000)

    # 600k свежего входа по 1, 400k из кэша по 0.10, 100k выхода по 5
    assert llm_cost(usage, LIMITS) == Decimal("0.6") + Decimal("0.04") + Decimal("0.5")


def test_cached_tokens_never_make_fresh_input_negative():
    usage = Usage(prompt_tokens=100, cached_tokens=300)

    assert llm_cost(usage, LIMITS) == Decimal("300") * Decimal("0.10") / Decimal(1_000_000)


def test_ml_call_price_comes_from_config():
    assert ml_call_cost(LIMITS) == Decimal("0.01")


def test_cached_share_by_step_tokens():
    assert cached_share(Usage(prompt_tokens=200, cached_tokens=50)) == 0.25
    assert cached_share(Usage()) == 0.0
