"""Reusable zero-coupon yield curve for P6 curve-based pricing."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from bond_engine.errors import (
    ExtrapolationError,
    UnsupportedConventionError,
    ValidationError,
)
from bond_engine.models import Compounding


class InterpolationMethod(StrEnum):
    LINEAR_ZERO = "LINEAR_ZERO"
    LOG_LINEAR_DF = "LOG_LINEAR_DF"


class ExtrapolationPolicy(StrEnum):
    ERROR = "ERROR"
    FLAT_ZERO = "FLAT_ZERO"
    FLAT_FORWARD = "FLAT_FORWARD"
    REJECT = "ERROR"
    FLAT = "FLAT_ZERO"


@dataclass(frozen=True)
class CurveNode:
    """A zero-rate curve node, identified by time or maturity date."""

    time: float | None = None
    zero_rate: float | None = None
    maturity_date: date | None = None
    maturity_time: float | None = None
    tenor_years: float | None = None
    rate: float | None = None
    maturity: float | date | None = None

    def __post_init__(self) -> None:
        values = [
            value
            for value in (
                self.time,
                self.maturity_time,
                self.tenor_years,
                self.maturity if isinstance(self.maturity, (int, float)) else None,
            )
            if value is not None
        ]
        rates = [value for value in (self.zero_rate, self.rate) if value is not None]
        if len(rates) > 1:
            raise ValidationError("zero_rate", "curve node defines more than one zero rate")
        if self.maturity_date is not None and values:
            raise ValidationError("curve_node", "curve node cannot mix date and time identifiers")
        if (
            self.maturity is not None
            and isinstance(self.maturity, date)
            and self.maturity_date is None
        ):
            object.__setattr__(self, "maturity_date", self.maturity)
        if self.maturity is not None and isinstance(self.maturity, date) and values:
            raise ValidationError("curve_node", "curve node cannot mix date and time identifiers")
        if self.maturity_date is None and not values and not isinstance(self.maturity, date):
            raise ValidationError("curve_node", "curve node requires maturity date or time")
        if not rates:
            raise ValidationError("zero_rate", "curve node requires a zero rate")

    @property
    def rate_value(self) -> float:
        return float(self.zero_rate if self.zero_rate is not None else self.rate)

    @property
    def time_value(self) -> float | None:
        candidates = (
            self.time,
            self.maturity_time,
            self.tenor_years,
            self.maturity if isinstance(self.maturity, (int, float)) else None,
        )
        return (
            float(next((value for value in candidates if value is not None), None))
            if any(value is not None for value in candidates)
            else None
        )


def _enum_value(value, enum_type):
    try:
        return value if isinstance(value, enum_type) else enum_type(value)
    except (TypeError, ValueError) as exc:
        raise UnsupportedConventionError(enum_type.__name__, str(value)) from exc


class ZeroCurve:
    """Immutable date/time zero-coupon curve with configurable interpolation."""

    def __init__(
        self,
        nodes: Iterable[CurveNode | tuple[float, float] | dict] | None = None,
        as_of_date: date | None = None,
        *,
        pillars: Iterable[CurveNode | tuple[float, float] | dict] | None = None,
        interpolation: InterpolationMethod | str = InterpolationMethod.LOG_LINEAR_DF,
        extrapolation: ExtrapolationPolicy | str = ExtrapolationPolicy.ERROR,
        compounding: Compounding | str = Compounding.CONTINUOUS,
        frequency: int | None = None,
    ) -> None:
        # Support ZeroCurve(as_of_date, nodes, ...) as a convenience.
        if isinstance(nodes, date) and isinstance(as_of_date, (list, tuple)):
            nodes, as_of_date = as_of_date, nodes

        source_nodes = pillars if pillars is not None else nodes
        if source_nodes is None:
            raise ValidationError("curve_nodes", "zero curve requires at least one node")

        try:
            convention = (
                compounding if isinstance(compounding, Compounding) else Compounding(compounding)
            )
        except ValueError as exc:
            raise UnsupportedConventionError("compounding", str(compounding)) from exc

        interpolation_value = _enum_value(interpolation, InterpolationMethod)
        extrapolation_value = _enum_value(extrapolation, ExtrapolationPolicy)

        if convention == Compounding.PERIODIC:
            if (
                frequency is None
                or isinstance(frequency, bool)
                or not isinstance(frequency, int)
                or frequency <= 0
            ):
                raise ValidationError(
                    "frequency", "periodic curve compounding requires a positive frequency"
                )
        if frequency is not None and (
            isinstance(frequency, bool) or not isinstance(frequency, int) or frequency <= 0
        ):
            raise ValidationError("frequency", "curve frequency must be positive")

        normalized: list[tuple[float, float]] = []
        for item in source_nodes:
            if isinstance(item, CurveNode):
                node = item
            elif isinstance(item, dict):
                node = CurveNode(
                    time=item.get("time"),
                    zero_rate=item.get("zero_rate", item.get("rate")),
                    maturity_date=item.get("maturity_date"),
                    maturity_time=item.get("maturity_time"),
                    tenor_years=item.get("tenor_years"),
                    maturity=item.get("maturity"),
                )
            elif isinstance(item, (tuple, list)) and len(item) == 2:
                node = CurveNode(time=float(item[0]), zero_rate=float(item[1]))
            else:
                raise ValidationError("curve_nodes", "unsupported curve node format")

            if node.maturity_date is not None:
                if as_of_date is None:
                    raise ValidationError(
                        "as_of_date", "date-based curve nodes require an as-of date"
                    )
                if node.maturity_date < as_of_date:
                    raise ValidationError(
                        "maturity_date", "curve maturity cannot precede the as-of date"
                    )
                time = (node.maturity_date - as_of_date).days / 365.0
                rate = node.rate_value
            else:
                time = node.time_value
                if time is None:
                    raise ValidationError("curve_node", "curve node time is missing")
                rate = node.rate_value

            if not isinstance(time, (int, float)) or isinstance(time, bool):
                raise ValidationError("curve_node", "curve node time must be real")
            time = float(time)
            rate = float(rate)
            if not math.isfinite(time) or time < 0:
                raise ValidationError(
                    "curve_node", "curve node time must be finite and non-negative"
                )
            if not math.isfinite(rate):
                raise ValidationError("zero_rate", "curve zero rates must be finite")
            normalized.append((time, rate))

        if not normalized:
            raise ValidationError("curve_nodes", "zero curve requires at least one node")
        normalized.sort(key=lambda pair: pair[0])
        for left, right in zip(normalized, normalized[1:], strict=False):
            if right[0] <= left[0]:
                raise ValidationError(
                    "curve_nodes", "curve node maturities must be strictly increasing"
                )

        self.nodes = tuple(CurveNode(time=time, zero_rate=rate) for time, rate in normalized)
        self.as_of_date = as_of_date
        self.interpolation = interpolation_value
        self.extrapolation = extrapolation_value
        self.compounding = convention
        self.frequency = frequency

    def time_for_date(self, value: date) -> float:
        if not isinstance(value, date):
            raise ValidationError("curve_date", "curve date must be a date")
        if self.as_of_date is None:
            raise ValidationError("as_of_date", "time conversion requires a curve as-of date")
        if value < self.as_of_date:
            raise ValidationError("curve_date", "curve date cannot precede the as-of date")
        return (value - self.as_of_date).days / 365.0

    def _validate_time(self, time: float) -> float:
        if not isinstance(time, (int, float)) or isinstance(time, bool):
            raise ValidationError("curve_time", "curve time must be real")
        value = float(time)
        if not math.isfinite(value) or value < 0:
            raise ValidationError("curve_time", "curve time must be finite and non-negative")
        return value

    def _df_from_zero(self, zero_rate: float, time: float) -> float:
        if self.compounding == Compounding.CONTINUOUS:
            value = math.exp(-zero_rate * time)
        elif self.compounding == Compounding.PERIODIC:
            base = 1.0 + zero_rate / float(self.frequency)
            if base <= 0:
                raise ValidationError("zero_rate", "periodic curve base must be positive")
            value = base ** (-float(self.frequency) * time)
        else:
            base = 1.0 + zero_rate * time
            if base <= 0:
                raise ValidationError("zero_rate", "simple curve base must be positive")
            value = 1.0 / base
        if not math.isfinite(value) or value <= 0:
            raise ValidationError("discount_factor", "discount factor must be finite and positive")
        return value

    def _zero_from_df(self, df: float, time: float) -> float:
        if time == 0:
            return float(self.nodes[0].rate_value)
        if self.compounding == Compounding.CONTINUOUS:
            return -math.log(df) / time
        if self.compounding == Compounding.PERIODIC:
            return float(self.frequency) * (df ** (-1.0 / (float(self.frequency) * time)) - 1.0)
        return (1.0 / df - 1.0) / time

    def _flat_forward_logdf(self, time: float) -> float:
        edge_index = 0 if time < self.nodes[0].time_value else len(self.nodes) - 1
        edge_time = float(self.nodes[edge_index].time_value)
        edge_df = self.discount_factor_at(edge_time)

        if len(self.nodes) == 1:
            return self._df_from_zero(float(self.nodes[0].rate_value), time)

        if time < edge_time:
            if len(self.nodes) == 1:
                slope = 0.0
            else:
                left_time = float(self.nodes[1].time_value)
                left_df = self.discount_factor_at(left_time)
                slope = (math.log(left_df) - math.log(edge_df)) / (left_time - edge_time)
        else:
            if len(self.nodes) == 1:
                slope = 0.0
            else:
                previous_index = len(self.nodes) - 2
                previous_time = float(self.nodes[previous_index].time_value)
                previous_df = self.discount_factor_at(previous_time)
                slope = (math.log(edge_df) - math.log(previous_df)) / (edge_time - previous_time)
        return edge_df * math.exp(slope * (time - edge_time)) if slope != 0 else edge_df

    def zero_rate_at(self, time: float) -> float:
        time = self._validate_time(time)
        first_time = float(self.nodes[0].time_value)
        last_time = float(self.nodes[-1].time_value)

        if time < first_time or time > last_time:
            if self.extrapolation == ExtrapolationPolicy.ERROR:
                raise ExtrapolationError(
                    "curve_time",
                    f"curve time {time:.16g} is outside [{first_time:.16g}, {last_time:.16g}]",
                )
            if self.extrapolation == ExtrapolationPolicy.FLAT_ZERO:
                edge = self.nodes[0] if time < first_time else self.nodes[-1]
                return edge.rate_value

            df = self._flat_forward_logdf(time)
            return self._zero_from_df(df, time)

        for node in self.nodes:
            node_time = float(node.time_value)
            if abs(time - node_time) <= 1e-15:
                return node.rate_value

        if time == 0:
            return float(self.nodes[0].rate_value)

        if self.interpolation == InterpolationMethod.LINEAR_ZERO:
            for left, right in zip(self.nodes, self.nodes[1:], strict=False):
                left_time = float(left.time_value)
                right_time = float(right.time_value)
                if left_time <= time <= right_time:
                    fraction = (time - left_time) / (right_time - left_time)
                    return left.rate_value + fraction * (right.rate_value - left.rate_value)
            return float(self.nodes[-1].rate_value)

        df = self.discount_factor_at(time)
        return self._zero_from_df(df, time)

    def discount_factor_at(self, time: float) -> float:
        time = self._validate_time(time)
        if time == 0:
            return 1.0
        first_time = float(self.nodes[0].time_value)
        last_time = float(self.nodes[-1].time_value)

        if time < first_time or time > last_time:
            if self.extrapolation == ExtrapolationPolicy.ERROR:
                raise ExtrapolationError(
                    "curve_time",
                    f"curve time {time:.16g} is outside [{first_time:.16g}, {last_time:.16g}]",
                )
            if self.extrapolation == ExtrapolationPolicy.FLAT_ZERO:
                edge = self.nodes[0] if time < first_time else self.nodes[-1]
                return self._df_from_zero(edge.rate_value, time)
            if self.extrapolation == ExtrapolationPolicy.FLAT_FORWARD:
                df = self._flat_forward_logdf(time)
                if not math.isfinite(df) or df <= 0:
                    raise ValidationError(
                        "discount_factor", "discount factor must be finite and positive"
                    )
                return df

        for node in self.nodes:
            node_time = float(node.time_value)
            if abs(time - node_time) <= 1e-15:
                return self._df_from_zero(node.rate_value, node_time)

        if self.interpolation == InterpolationMethod.LINEAR_ZERO:
            return self._df_from_zero(self.zero_rate_at(time), time)

        for left, right in zip(self.nodes, self.nodes[1:], strict=False):
            left_time = float(left.time_value)
            right_time = float(right.time_value)
            if left_time <= time <= right_time:
                left_df = self._df_from_zero(left.rate_value, left_time)
                right_df = self._df_from_zero(right.rate_value, right_time)
                fraction = (time - left_time) / (right_time - left_time)
                log_df = math.log(left_df) + fraction * (math.log(right_df) - math.log(left_df))
                return math.exp(log_df)

        return self._df_from_zero(float(self.nodes[-1].rate_value), time)

    def shifted(self, shift: float) -> ZeroCurve:
        if not math.isfinite(float(shift)):
            raise ValidationError("curve_shift", "curve shift must be finite")
        shifted_nodes = [
            CurveNode(time=float(node.time_value), zero_rate=node.rate_value + float(shift))
            for node in self.nodes
        ]
        return ZeroCurve(
            shifted_nodes,
            self.as_of_date,
            interpolation=self.interpolation,
            extrapolation=self.extrapolation,
            compounding=self.compounding,
            frequency=self.frequency,
        )
