"""Structural inputs require no ID. Stored objects also satisfy the input protocols."""

from collections.abc import Collection, Mapping, Sequence
from typing import Protocol


class Dataset[Key: str](Protocol):
    @property
    def key(self) -> Key: ...

    @property
    def display_name(self) -> str: ...

    @property
    def description(self) -> str | None: ...

    @property
    def visibility(self) -> str: ...

    @property
    def default_priority(self) -> int: ...

    @property
    def metadata(self) -> Mapping[str, object]: ...


class StoredDataset[ID, Key: str](Dataset[Key], Protocol):
    @property
    def id(self) -> ID: ...


class Source[Key: str, Data, Metadata](Protocol):
    """The key identifies the dataset containing this record."""

    @property
    def key(self) -> Key: ...

    @property
    def data(self) -> Data: ...

    @property
    def metadata(self) -> Metadata: ...


class StoredSource[ID, Key: str, Data, Metadata](Source[Key, Data, Metadata], Protocol):
    @property
    def id(self) -> ID: ...


class Resource[Key: str, Data, Metadata](Protocol):
    @property
    def sources(self) -> Collection[Source[Key, Data, Metadata]]: ...


class StoredResource[ID, Key: str, Data, Metadata](
    Resource[Key, Data, Metadata], Protocol
):
    @property
    def id(self) -> ID: ...

    @property
    def sources(self) -> Collection[StoredSource[ID, Key, Data, Metadata]]: ...


class Merge[ID](Protocol):
    @property
    def resource_ids(self) -> Sequence[ID]: ...


class StoredMerge[ID](Merge[ID], Protocol):
    @property
    def id(self) -> ID: ...

    @property
    def status(self) -> str: ...
