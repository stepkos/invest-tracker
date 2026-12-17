"""Price repositories, one per external source. `default_repositories()` builds the set
fetch_prices uses."""

from modules.portfolio.constants import PriceSource
from modules.pricing.repositories.base import PriceRepository
from modules.pricing.repositories.coingecko import CoinGeckoRepository
from modules.pricing.repositories.nbp import NbpFxRepository, NbpGoldRepository
from modules.pricing.repositories.yahoo import YahooRepository


def default_repositories() -> dict[PriceSource, PriceRepository]:
    repositories: list[PriceRepository] = [
        NbpFxRepository(),
        NbpGoldRepository(),
        YahooRepository(),
        CoinGeckoRepository(),
    ]
    return {repository.source: repository for repository in repositories}
