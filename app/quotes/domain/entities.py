import enum
from dataclasses import dataclass, replace


class Currency(enum.Enum):
    USD = "USD"
    EUR = "EUR"


@dataclass(frozen=True)
class Series:
    """A ticker's latest session of prices, oldest first, in `currency`."""

    ticker: str
    currency: str  # what the source quotes it in, e.g. "USD"; not always one of `Currency`
    points: list[tuple[str, float]]  # (exchange local time "YYYY-MM-DD HH:MM:SS", close)
    previous_close: float | None = None  # the session before, if the source gives it

    @property
    def last(self) -> float:
        return self.points[-1][1]

    @property
    def change_pct(self) -> float:
        """Change from the previous close, or else from the first price of the series."""
        base = self.previous_close or self.points[0][1]
        return (self.last - base) / base * 100 if base else 0.0

    def converted(self, rate: float, currency: Currency) -> "Series":
        prev = self.previous_close * rate if self.previous_close else None
        return replace(
            self, currency=currency.value, points=[(t, p * rate) for t, p in self.points], previous_close=prev
        )
