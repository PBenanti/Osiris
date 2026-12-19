from typing import List

from tools.organizations import gleif
from tools.organizations.gleif import GleifTool

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from osiris_core import Reliability


@flowsint_enricher
class OrgToLeiEnricher(Enricher):
    """[GLEIF] Finds the legal entities registered under an organization's name in the Global LEI Index."""

    InputType = Organization
    OutputType = Organization

    @classmethod
    def name(cls) -> str:
        return "org_to_lei"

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
            try:
                reply = tool.search(str(org.name))
            except Exception as e:
                Logger.error(self.sketch_id, {"message": f"[GLEIF] {org.name}: {e}"})
                continue
            records = reply.data or []
            Logger.info(
                self.sketch_id,
                {"message": f"[GLEIF] {len(records)} LEI records for {org.name}"},
            )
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
                    found = Organization(**fields)
                    self.create_node(found)
                    # Stesso nome non vuol dire stessa entità: l'omonimia va
                    # sciolta da chi indaga, quindi il legame è un'ipotesi.
                    if found.nodeLabel != org.nodeLabel:
                        self.create_relationship(
                            org, found, "POSSIBLY_SAME_AS", hypothesis=True
                        )
                    results.append(found)
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OrgToLeiEnricher.InputType
OutputType = OrgToLeiEnricher.OutputType
