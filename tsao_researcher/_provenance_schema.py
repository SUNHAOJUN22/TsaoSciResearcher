"""Validate persisted provenance against the schemas shipped with the runtime."""

from __future__ import annotations

import json
import re
from datetime import datetime
from functools import lru_cache
from importlib.resources import files
from typing import TYPE_CHECKING, Any

from .errors import ValidationError

if TYPE_CHECKING:
    from jsonschema import Draft202012Validator

_DATE_TIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _is_date_time(value: object) -> bool:
    # Schema type validation handles nonstrings. Do not depend on optional
    # jsonschema format extras, which are absent from the locked environment.
    if not isinstance(value, str):
        return True
    if _DATE_TIME.fullmatch(value) is None:
        return False
    try:
        datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


@lru_cache(maxsize=2)
def _validator(schema_name: str) -> Draft202012Validator:
    from jsonschema import Draft202012Validator, FormatChecker

    resource = files("tsao_researcher").joinpath("data").joinpath("schemas").joinpath(schema_name)
    schema = json.loads(resource.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    checker = FormatChecker(formats=[])
    checker.checks("date-time")(_is_date_time)
    return Draft202012Validator(schema, format_checker=checker)


def validate_provenance(payload: dict[str, Any], schema_name: str, label: str) -> None:
    """Validate format and structure, without authenticating a declared source."""

    error = next(_validator(schema_name).iter_errors(payload), None)
    if error is not None:
        location = ".".join(map(str, error.absolute_path)) or "<root>"
        raise ValidationError(f"{label} schema invalid at {location}: {error.message}") from error
