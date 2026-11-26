from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

ZERO = Decimal(0)
ONE = Decimal(1)
HALF = Decimal("0.5")
SEVERE_HF = Decimal("0.95")
MINUTE = timedelta(minutes=1)
DECAY_MINUTES = 20


@dataclass(frozen=True)
class Position:
    account: str
    collateral: Decimal
    debt: Decimal
    threshold: Decimal

    def __post_init__(self):
        if not self.account or self.collateral < 0 or self.debt < 0 or not ZERO < self.threshold <= ONE:
            raise ValueError("Invalid position balances or threshold.")


@dataclass(frozen=True)
class Config:
    bonus: Decimal
    cost_usdc: Decimal
    impact_per_weth: Decimal
    execution: str

    def __post_init__(self):
        if self.bonus < 0 or self.cost_usdc < 0 or self.impact_per_weth < 0:
            raise ValueError("Bonus, cost, and impact must be non-negative.")
        if self.execution != "once_per_minute":
            raise ValueError("Expected the approved once_per_minute execution rule.")


@dataclass(frozen=True)
class Bar:
    start: datetime
    low: Decimal
    close: Decimal

    def __post_init__(self):
        if self.start.utcoffset() != timedelta(0) or self.start.second or self.start.microsecond:
            raise ValueError("Bar start must be aligned to a UTC minute.")
        if not ZERO < self.low <= self.close:
            raise ValueError("Expected 0 < low <= close.")


@dataclass(frozen=True)
class Liquidation:
    position: Position
    debt_repaid: Decimal
    weth_received: Decimal
    expected_profit: Decimal


@dataclass(frozen=True)
class Minute:
    start: datetime
    base_low: Decimal
    base_close: Decimal
    low: Decimal
    close: Decimal
    oracle: Decimal
    liquidations: int
    debt_repaid: Decimal
    weth_sold: Decimal
    impact: Decimal


@dataclass(frozen=True)
class Simulation:
    minutes: list[Minute]
    transactions: list[tuple[datetime, Liquidation]]


class PriceImpactLimitError(ValueError):
    def __init__(self, minute: datetime, partial: Simulation):
        super().__init__(f"Impact is at least 100% at {minute.isoformat()}; revise the scenario coefficient.")
        self.partial = partial


def health_factor(position: Position, oracle: Decimal) -> Decimal | None:
    if not position.debt:
        return None
    return position.collateral * oracle * position.threshold / position.debt


def liquidate(position: Position, reference_close: Decimal, config: Config) -> Liquidation | None:
    # For this model both the oracle and the bot read the same previous close.
    if reference_close <= ZERO:
        raise ValueError("Reference close must be positive.")
    hf = health_factor(position, reference_close)
    if hf is None or hf >= ONE or not position.collateral:
        return None
    close_factor = ONE if hf <= SEVERE_HF else HALF
    maximum_debt = position.debt * close_factor
    bonus_multiplier = ONE + config.bonus
    collateral_for_maximum = maximum_debt * bonus_multiplier / reference_close
    if collateral_for_maximum >= position.collateral:
        weth = position.collateral
        debt = weth * reference_close / bonus_multiplier
    else:
        weth = collateral_for_maximum
        debt = maximum_debt
    profit = weth * reference_close - debt - config.cost_usdc
    if profit <= ZERO:
        return None
    return Liquidation(
        Position(position.account, position.collateral - weth, position.debt - debt, position.threshold),
        debt, weth, profit,
    )


def liquidation_batch(positions, reference_close, config):
    receipts = []
    for position in positions:
        receipt = liquidate(position, reference_close, config)
        if receipt is not None:
            receipts.append(receipt)
    return receipts


def simulate(positions: list[Position], bars: list[Bar], initial_close: Decimal, config: Config) -> Simulation:
    if initial_close <= ZERO or not bars or not positions:
        raise ValueError("Expected a positive initial close and nonempty positions and scenario.")
    book = {position.account: position for position in positions}
    if len(book) != len(positions):
        raise ValueError("The snapshot contains duplicate accounts.")
    if any(right.start - left.start != MINUTE for left, right in zip(bars, bars[1:])):
        raise ValueError("Scenario minutes must be contiguous and ordered.")

    minutes = []
    transactions = []
    previous_close = initial_close
    sales = deque()
    for minute_index, bar in enumerate(bars):
        batch = liquidation_batch(book.values(), previous_close, config)
        for receipt in batch:
            book[receipt.position.account] = receipt.position
            transactions.append((bar.start, receipt))
        weth_sold = sum((receipt.weth_received for receipt in batch), ZERO)
        debt_repaid = sum((receipt.debt_repaid for receipt in batch), ZERO)
        while sales and minute_index - sales[0][0] >= DECAY_MINUTES:
            sales.popleft()
        if weth_sold and config.impact_per_weth:
            sales.append((minute_index, weth_sold * config.impact_per_weth))
        impact = sum(
            (initial * (DECAY_MINUTES - (minute_index - sold_at)) / DECAY_MINUTES
             for sold_at, initial in sales),
            ZERO,
        )
        if impact >= ONE:
            valid_transactions = [(stamp, event) for stamp, event in transactions if stamp < bar.start]
            raise PriceImpactLimitError(bar.start, Simulation(minutes, valid_transactions))
        multiplier = ONE - impact
        close = bar.close * multiplier
        minutes.append(Minute(
            bar.start, bar.low, bar.close, bar.low * multiplier, close,
            previous_close, len(batch), debt_repaid, weth_sold, impact,
        ))
        previous_close = close
    return Simulation(minutes, transactions)
