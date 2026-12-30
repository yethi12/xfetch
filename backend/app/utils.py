from __future__ import annotations

import re
from typing import Tuple
from urllib.parse import urlsplit

ALLOWED_HOSTS = frozenset(
    {
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
        "x.com",
        "www.x.com",
        "mobile.x.com",
    }
)

# Matches:
#   /<username>/status/<tweet_id>
#   /<username>/status/<tweet_id>/
#   /<username>/status/<tweet_id>/video/<n>
#   /<username>/status/<tweet_id>/photo/<n>
#   /i/web/status/<tweet_id>
_STATUS_PATH_RE = re.compile(
    r"^/(?:i/web|[A-Za-z0-9_]{1,15})/status/(?P<tweet_id>[0-9]+)(?:/(?:video|photo)/[0-9]+)?/?$"
)


class InvalidTweetURLError(ValueError):
    """Raised when an input string is not a valid X/Twitter status URL."""


def validate_and_extract_tweet_id(raw_url: str) -> Tuple[str, str]:
    """Validate an X/Twitter status URL and return (canonical_url, tweet_id).

    Accepts twitter.com and x.com status URLs (including mobile/www subdomains
    and query parameters such as ?s=20). Rejects all other URLs with a friendly
    error message.
    """
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise InvalidTweetURLError("Please enter an X/Twitter post URL.")

    url = raw_url.strip()

    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise InvalidTweetURLError(
            "That doesn't look like a valid URL. Please paste a full X/Twitter post link."
        ) from exc

    if parsed.scheme.lower() not in {"http", "https"}:
        raise InvalidTweetURLError(
            "Please enter a valid X/Twitter URL starting with https:// or http://."
        )

    if parsed.username or parsed.password or parsed.port is not None:
        raise InvalidTweetURLError(
            "Please enter a standard X/Twitter post URL without extra login or port details."
        )

    hostname = (parsed.hostname or "").lower()
    if hostname not in ALLOWED_HOSTS:
        raise InvalidTweetURLError(
            "Only twitter.com and x.com post URLs are supported. "
            "Please paste a direct link to an X/Twitter post."
        )

    match = _STATUS_PATH_RE.match(parsed.path)
    if not match:
        raise InvalidTweetURLError(
            "That link doesn't point to a specific X/Twitter post. "
            "Use a URL like https://x.com/username/status/1234567890."
        )

    tweet_id = match.group("tweet_id")
    # Strip query strings and fragments before passing upstream.
    canonical_url = f"https://x.com/i/web/status/{tweet_id}"
    return canonical_url, tweet_id
