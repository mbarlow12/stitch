from dataclasses import dataclass
from typing import Protocol

from .repositories import DatasetRepository, MergeRepository
from .repositories import ResourceRepository, SourceRepository


class PersistenceFacade[ID, Key: str, Data, Metadata](Protocol):
    @property
    def datasets(self) -> DatasetRepository[ID, Key]: ...

    @property
    def sources(self) -> SourceRepository[ID, Key, Data, Metadata]: ...

    @property
    def resources(self) -> ResourceRepository[ID, Key, Data, Metadata]: ...

    @property
    def merges(self) -> MergeRepository[ID]: ...


@dataclass(frozen=True)
class Persistence[ID, Key: str, Data, Metadata]:
    """Group repositories supplied by the caller, who owns their transaction."""

    datasets: DatasetRepository[ID, Key]
    sources: SourceRepository[ID, Key, Data, Metadata]
    resources: ResourceRepository[ID, Key, Data, Metadata]
    merges: MergeRepository[ID]
