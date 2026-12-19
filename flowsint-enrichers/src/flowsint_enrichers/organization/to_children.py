from typing import List, Optional

from tools.organizations import gleif
from tools.organizations.gleif import GleifTool

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from osiris_core import Reliability


@flowsint_enricher
class OrgToChildrenEnricher(Enricher):
    """[GLEIF] From an organization's LEI to the entities that report it as their direct parent."""

    InputType = Organization
    OutputType = Organization

    @classmethod
    def name(cls) -> str:
        return "org_to_children"

    @classmethod
    def category(cls) -> str:
        return "Organization"

    @classmethod
    def key(cls) -> str:
        return "name"

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        tool = GleifTool()
        for org in data:
            lei: Optional[str] = getattr(org, "lei", None)
            if not gleif.is_lei(lei):
                Logger.warn(
                    self.sketch_id,
                    {
                        "message": f"[GLEIF] {org.name} has no LEI: run org_to_lei first and pick the right entity."
                    },
                )
                continue
            try:
                reply = tool.children(lei)
            except Exception as e:
                Logger.error(self.sketch_id, {"message": f"[GLEIF] {org.name}: {e}"})
                continue
            records = reply.data or []
            with self.evidence(
                reply.url,
                reply.raw,
                publisher=gleif.PUBLISHER,
                license=gleif.LICENSE,
                reliability=Reliability.B,
            ):
                for record in records:
                    fields = gleif.to_fields(record)
                    if not fields:
                        continue
                    child = Organization(**fields)
                    self.create_node(child)
                    self.create_relationship(child, org, "HAS_DIRECT_PARENT")
                    results.append(child)
            Logger.info(
                self.sketch_id,
                {
                    "message": f"[GLEIF] {len(records)} direct children for {org.name}"
                    + (
                        f" (first {gleif.MAX_CHILDREN} only)"
                        if len(records) >= gleif.MAX_CHILDREN
                        else ""
                    )
                },
            )
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OrgToChildrenEnricher.InputType
OutputType = OrgToChildrenEnricher.OutputType
