from typing import ClassVar, Literal, get_args
from pydantic import BaseModel, ConfigDict, Field

from stitch.core.models import (
    CountryCodeAlpha3,
    Latitude,
    Longitude,
    Year,
    FractionalPercentage,
)

from .types import (
    LocationType,
    ProductionConventionality,
    PrimaryHydrocarbonGroup,
    FieldStatus,
)


class OilGasOwner(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(use_attribute_docstrings=True)

    name: str

    stake: FractionalPercentage | None = None


class OilGasOperator(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(use_attribute_docstrings=True)

    name: str

    stake: FractionalPercentage | None = None


class OilGasFieldBase(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(use_attribute_docstrings=True)

    name: str | None = Field(min_length=1)

    country: CountryCodeAlpha3 | None

    latitude: Latitude | None = None

    longitude: Longitude | None = None

    name_local: str | None = None

    state_province: str | None = None

    region: str | None = None

    basin: str | None = None

    owners: list[OilGasOwner] | None = None

    operators: list[OilGasOperator] | None = None

    location_type: LocationType | None = None

    production_conventionality: ProductionConventionality | None = None

    primary_hydrocarbon_group: PrimaryHydrocarbonGroup | None = None

    reservoir_formation: str | None = None

    discovery_year: Year | None = None

    production_start_year: Year | None = None

    fid_year: Year | None = None

    field_status: FieldStatus | None = None


OGFieldName = Literal[
    "name",
    "country",
    "latitude",
    "longitude",
    "name_local",
    "state_province",
    "region",
    "basin",
    "owners",
    "operators",
    "location_type",
    "production_conventionality",
    "primary_hydrocarbon_group",
    "reservoir_formation",
    "discovery_year",
    "production_start_year",
    "fid_year",
    "field_status",
]

if set(get_args(OGFieldName)) != set(OilGasFieldBase.model_fields):
    raise RuntimeError(
        "OGFieldName out of sync with OilGasFieldBase fields: "
        f"{set(get_args(OGFieldName)) ^ set(OilGasFieldBase.model_fields)}"
    )
