from decimal import Decimal

from execution_service.domain.exceptions import ValidationError


def required_text(value: str | None, message: str) -> str:
    if value is None or not value.strip():
        raise ValidationError(message)
    return value.strip()


def optional_text(value: str | None) -> str | None:
    return value.strip() or None if value is not None else None


def positive_decimal(value: Decimal, message: str) -> Decimal:
    if value <= 0:
        raise ValidationError(message)
    return value


def positive_int(value: int, message: str) -> int:
    if value <= 0:
        raise ValidationError(message)
    return value


def non_negative_int(value: int, message: str) -> int:
    if value < 0:
        raise ValidationError(message)
    return value
