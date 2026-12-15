class UnknownTicker(Exception):
    """The source has no prices for this ticker."""


class SourceUnavailable(Exception):
    """The source failed or is rate limiting us."""
