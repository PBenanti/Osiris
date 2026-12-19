from typing import List

from tools.network.openinfra import RdapTool, rdap_fields

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.domain import Domain
from flowsint_types.organization import Organization
from osiris_core import Reliability


@flowsint_enricher
class DomainToRegistrationEnricher(Enricher):
    """[RDAP] Registration dates, status, name servers and registrar of a domain, from its registry."""

    InputType = Domain
    OutputType = Domain

    @classmethod
    def name(cls) -> str:
        return "domain_to_registration"

    @classmethod
    def category(cls) -> str:
        return "Domain"

    @classmethod
    def key(cls) -> str:
        return "domain"

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        tool = RdapTool()
        for domain in data:
            try:
                reply = tool.launch(domain.domain)
            except Exception as e:
                Logger.error(
                    self.sketch_id, {"message": f"[RDAP] {domain.domain}: {e}"}
                )
                continue
            if not isinstance(reply.data, dict):
                Logger.warn(
                    self.sketch_id,
                    {
                        "message": f"[RDAP] No registration data for {domain.domain}: its registry may not offer RDAP."
                    },
                )
                continue
            fields = rdap_fields(reply.data)
            with self.evidence(
                reply.url,
                reply.raw,
                publisher=RdapTool.PUBLISHER,
                reliability=Reliability.A,
            ):
                enriched = Domain(domain=domain.domain, **fields)
                self.create_node(enriched)
                if fields.get("registrar"):
                    registrar = Organization(name=fields["registrar"])
                    self.create_node(registrar)
                    self.create_relationship(enriched, registrar, "REGISTERED_THROUGH")
            results.append(enriched)
            Logger.info(
                self.sketch_id,
                {
                    "message": f"[RDAP] {domain.domain}: registered {fields.get('registered_on', 'n/a')} through {fields.get('registrar', 'n/a')}"
                },
            )
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = DomainToRegistrationEnricher.InputType
OutputType = DomainToRegistrationEnricher.OutputType
