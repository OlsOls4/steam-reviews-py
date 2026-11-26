"""Steam user reviews via Valve's IUserReviewsService/GetAppReviews Web API."""
from .client import (
    REVIEWS_API,
    SteamReviewsError,
    flatten,
    iter_reviews,
    parse_app,
    query_summary,
    resolve_app,
)

__all__ = [
    "REVIEWS_API",
    "SteamReviewsError",
    "flatten",
    "iter_reviews",
    "parse_app",
    "query_summary",
    "resolve_app",
]
__version__ = "0.1.0"
