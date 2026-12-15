"""Connect the SDK to one authorized disposable Journal."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

from transport.http import BASE_URL, CAPTURE, WireObject


@contextmanager
def sdk_environment(
    url: str = BASE_URL, *, capture: WireObject | None = None
) -> Iterator[None]:
    """Inject the exact attempt's SDK token without exposing its source grants."""
    registration = CAPTURE if capture is None else capture
    with patch.dict(
        os.environ,
        MEMSCOPE_URL=url,
        MEMSCOPE_SDK_TOKEN=registration["sdk"]["token"],
    ):
        yield
