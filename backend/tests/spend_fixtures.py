import yaml

from app.config.limits import LimitsConfig
from app.config.loader import CONFIG_DIR
from app.spend.ledger import SpendLedger


def repository_limits(**overrides) -> LimitsConfig:
    data = yaml.safe_load((CONFIG_DIR / "limits.yaml").read_text(encoding="utf-8"))
    return LimitsConfig.model_validate({**data, **overrides})


def make_ledger(factory, **overrides) -> SpendLedger:
    return SpendLedger(factory, repository_limits(**overrides))
