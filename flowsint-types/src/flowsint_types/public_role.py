"""Osiris: persone nel ruolo pubblico.

Una persona fisica entra nel grafo solo come titolare di una carica: il nome,
l'identificativo della scheda da cui la carica risulta, e nient'altro. Questi
tipi non hanno, per costruzione, campi per data di nascita, residenza,
famiglia, recapiti o conti personali.
"""

from typing import Optional, Self

from pydantic import Field, model_validator

from .flowsint_base import FlowsintType
from .registry import flowsint_type


@flowsint_type
class Officeholder(FlowsintType):
    """A person as holder of a public or corporate office: name and the reference record the office comes from, nothing else."""

    name: str = Field(
        ...,
        description="Name of the officeholder",
        title="Name",
        json_schema_extra={"primary": True},
    )
    wikidata_id: Optional[str] = Field(
        None, description="Wikidata item of the officeholder", title="Wikidata ID"
    )
    url: Optional[str] = Field(None, description="Reference record", title="URL")
    source: Optional[str] = Field(
        None, description="Where the office is recorded", title="Source"
    )

    @model_validator(mode="before")
    @classmethod
    def convert_string_to_dict(cls, data):
        if isinstance(data, str):
            return {"name": data}
        return data

    @model_validator(mode="after")
    def compute_label(self) -> Self:
        self.nodeLabel = self.name
        return self


@flowsint_type
class PublicOffice(FlowsintType):
    """A public office or mandate (member of a parliament, minister, mayor) that officeholders hold over time."""

    name: str = Field(
        ...,
        description="Name of the office",
        title="Name",
        json_schema_extra={"primary": True},
    )
    wikidata_id: Optional[str] = Field(
        None, description="Wikidata item of the office", title="Wikidata ID"
    )
    url: Optional[str] = Field(None, description="Reference record", title="URL")
    source: Optional[str] = Field(
        None, description="Where the office is recorded", title="Source"
    )

    @model_validator(mode="before")
    @classmethod
    def convert_string_to_dict(cls, data):
        if isinstance(data, str):
            return {"name": data}
        return data

    @model_validator(mode="after")
    def compute_label(self) -> Self:
        self.nodeLabel = self.name
        return self
