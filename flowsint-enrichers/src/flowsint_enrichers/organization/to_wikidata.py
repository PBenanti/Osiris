from typing import List

from tools.knowledge.open_reference import WikidataTool, wikidata_fields

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from osiris_core import Reliability


@flowsint_enricher
class OrgToWikidataEnricher(Enricher):
    """[WIKIDATA] Wikidata items matching an organization's name, with LEI, website, founding date and other cross-identifiers."""

    InputType = Organization
    OutputType = Organization

    @classmethod
    def name(cls) -> str:
        return "org_to_wikidata"

    @classmethod
    def category(cls) -> str:
        return "Organization"

    @classmethod
    def key(cls) -> str:
        return "name"

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        tool = WikidataTool()
        for org in data:
            try:
                reply = tool.launch(str(org.name))
            except Exception as e:
                Logger.error(self.sketch_id, {"message": f"[WIKIDATA] {org.name}: {e}"})
                continue
            candidates = [
                fields
                for qid, entity in (reply.data or {}).items()
                if (fields := wikidata_fields(qid, entity))
            ]
            Logger.info(
                self.sketch_id,
                {"message": f"[WIKIDATA] {len(candidates)} items for {org.name}"},
            )
            # Wikidata è compilata da volontari: utile per incrociare
            # identificativi, da riscontrare sulla fonte primaria.
            with self.evidence(
                reply.url,
                reply.raw,
                publisher=WikidataTool.PUBLISHER,
                license=WikidataTool.LICENSE,
                reliability=Reliability.C,
            ):
                for fields in candidates:
                    found = Organization(**fields)
                    self.create_node(found)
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


InputType = OrgToWikidataEnricher.InputType
OutputType = OrgToWikidataEnricher.OutputType
