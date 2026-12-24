from collections.abc import Collection
from typing import Protocol

from .entities import Dataset, Merge, Resource, Source
from .entities import StoredDataset, StoredMerge, StoredResource, StoredSource


class Repository[ID, New, Stored](Protocol):
    async def get(self, key: ID) -> Stored | None: ...
    async def create(self, entity: New) -> Stored: ...
    async def query(
        self, limit: int, offset: int, *args, **kwargs
    ) -> Collection[Stored]: ...
    async def update(self, entity: Stored) -> Stored: ...
    async def delete(self, key: ID) -> None: ...


class DatasetRepository[ID, Key: str](
    Repository[ID, Dataset[Key], StoredDataset[ID, Key]], Protocol
): ...


class SourceRepository[ID, Key: str, Data, Metadata](
    Repository[ID, Source[Key, Data, Metadata], StoredSource[ID, Key, Data, Metadata]],
    Protocol,
): ...


class ResourceRepository[ID, Key: str, Data, Metadata](
    Repository[
        ID, Resource[Key, Data, Metadata], StoredResource[ID, Key, Data, Metadata]
    ],
    Protocol,
): ...


class MergeRepository[ID](Repository[ID, Merge[ID], StoredMerge[ID]], Protocol): ...
