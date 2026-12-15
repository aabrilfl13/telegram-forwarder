class RateLimited(Exception):
    """Telegram asked us to wait `seconds` before the next call (FloodWait)."""

    def __init__(self, seconds: int) -> None:
        super().__init__(f"rate limited for {seconds}s")
        self.seconds = seconds


class MessageGone(Exception):
    """The source message no longer exists."""
