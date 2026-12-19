from typing import List

from tools.organizations import ted
from tools.organizations.ted import TedTool

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from flowsint_types.tender import Tender
from osiris_core import Reliability


@flowsint_enricher
class OrgToTendersEnricher(Enricher):
    """[TED] EU procurement notices that name an organization among the tenderers, with their buyers."""

    InputType = Organization
    OutputType = Tender

    @classmethod
    def name(cls) -> str:
        return "org_to_tenders"

    @classmethod
    def category(cls) -> str:
        return "Organization"

    @classmethod
    def key(cls) -> str:
        return "name"

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        tool = TedTool()
        for org in data:
            try:
                reply = tool.launch(ted.tenderer_query(str(org.name)))
            except Exception as e:
                Logger.error(self.sketch_id, {"message": f"[TED] {org.name}: {e}"})
                continue
            shown = len(reply.notices)
            more = f" of {reply.total}" if reply.total and reply.total > shown else ""
            Logger.info(
                self.sketch_id,
                {"message": f"[TED] {shown}{more} notices for {org.name}"},
            )
            with self.evidence(
                reply.url,
                reply.raw,
                publisher=ted.PUBLISHER,
                license=ted.LICENSE,
                reliability=Reliability.A,
            ):
                for notice in reply.notices:
                    fields = ted.to_fields(notice)
                    if not fields:
                        continue
                    tender = Tender(**fields)
                    self.create_node(tender)
                    # La ricerca è per somiglianza del nome: il legame è un
                    # fatto solo se l'avviso nomina proprio questa organizzazione.
                    exact = ted.names_the_organization(
                        notice, str(org.name), getattr(org, "registration_number", None)
                    )
                    self.create_relationship(
                        org, tender, "TENDERED_IN", hypothesis=not exact
                    )
                    for buyer_name in ted.texts(notice.get("buyer-name"))[:1]:
                        buyer = Organization(name=buyer_name)
                        self.create_node(buyer)
                        self.create_relationship(buyer, tender, "BUYER_IN")
                    results.append(tender)
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OrgToTendersEnricher.InputType
OutputType = OrgToTendersEnricher.OutputType
