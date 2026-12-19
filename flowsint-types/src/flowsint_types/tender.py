from typing import Optional, Self

from pydantic import Field, model_validator

from .flowsint_base import FlowsintType
from .registry import flowsint_type


@flowsint_type
class Tender(FlowsintType):
    """A public procurement notice (call for tenders, contract award) published in an official journal."""

    publication_number: str = Field(
        ...,
        description="Publication number of the notice (e.g. '231-2025' on TED)",
        title="Publication Number",
        json_schema_extra={"primary": True},
    )
    title: Optional[str] = Field(None, description="Title of the notice", title="Title")
    notice_type: Optional[str] = Field(
        None, description="Kind of notice (e.g. contract award)", title="Notice Type"
    )
    publication_date: Optional[str] = Field(
        None, description="Date the notice was published", title="Publication Date"
    )
    buyer: Optional[str] = Field(
        None, description="Contracting authority", title="Buyer"
    )
    value: Optional[str] = Field(
        None, description="Value stated in the notice", title="Value"
    )
    currency: Optional[str] = Field(None, description="Currency", title="Currency")
    url: Optional[str] = Field(None, description="Page of the notice", title="URL")
    source: Optional[str] = Field(
        None, description="Journal or portal that published it", title="Source"
    )

    @model_validator(mode="before")
    @classmethod
    def convert_string_to_dict(cls, data):
        if isinstance(data, str):
            return {"publication_number": data}
        return data

    @model_validator(mode="after")
    def compute_label(self) -> Self:
        self.nodeLabel = self.publication_number
        return self
