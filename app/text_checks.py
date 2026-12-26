"""Text from outside. The database refuses a null character, which would crash with a 500."""
from typing import Annotated

from pydantic import AfterValidator


def _no_null(value: str) -> str:
    if "\x00" in value:
        raise ValueError("must not contain a null character")
    return value


SafeText = Annotated[str, AfterValidator(_no_null)]
