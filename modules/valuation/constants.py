"""Fixed values for daily valuations."""

from modules.portfolio.constants import PriceSource

# Values in PLN are stored rounded half-up to grosze.
VALUE_DECIMALS = 2
# Rows inserted per INSERT when a range is rebuilt.
BULK_BATCH_SIZE = 2000

# A forward-filled price older than this many days (by the day it is used on) is stale.
# Weekends and holidays fit inside the limit; crypto trades every day. Manual prices and
# the bond formula have no limit.
STALE_PRICE_DAYS: dict[str, int] = {
    PriceSource.YAHOO: 7,
    PriceSource.NBP_GOLD: 7,
    PriceSource.NBP_FX: 7,
    PriceSource.COINGECKO: 2,
}
# The same limit for the NBP FX rate a foreign-currency value uses.
STALE_FX_RATE_DAYS = STALE_PRICE_DAYS[PriceSource.NBP_FX]
