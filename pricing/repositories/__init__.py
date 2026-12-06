"""Price repositories, one per external source. `default_repositories()` builds the set
fetch_prices uses."""

from portfolio.constants import PriceSource
from pricing.repositories.base import PriceRepository
from pricing.repositories.coingecko import CoinGeckoRepository
from pricing.repositories.nbp import NbpFxRepository, NbpGoldRepository
from pricing.repositories.yahoo import YahooRepository


def default_repositories() -> dict[PriceSource, PriceRepository]:
    repositories: list[PriceRepository] = [
        NbpFxRepository(),
        NbpGoldRepository(),
        YahooRepository(),
        CoinGeckoRepository(),
    ]
    return {repository.source: repository for repository in repositories}
