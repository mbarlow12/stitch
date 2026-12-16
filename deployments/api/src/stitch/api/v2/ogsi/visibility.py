from typing import get_args

from stitch.api.v2.typings import TokenClaims
from stitch.ogsi.model.types import OGSISrcKey

# Source keys stand in for visibility values until sources store them separately.
type Visibility = OGSISrcKey

SOURCE_READ_PREFIX = "source:read:"
_VISIBILITY_BY_PERMISSION: dict[str, Visibility] = {
    f"{SOURCE_READ_PREFIX}{source}": source for source in get_args(OGSISrcKey)
}
SOURCE_READ_PERMISSIONS = frozenset(_VISIBILITY_BY_PERMISSION)


def visible_values(claims: TokenClaims) -> frozenset[Visibility]:
    return frozenset(
        value
        for permission, value in _VISIBILITY_BY_PERMISSION.items()
        if permission in claims.permissions
    )
