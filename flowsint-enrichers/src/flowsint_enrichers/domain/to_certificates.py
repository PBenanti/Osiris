from typing import List

from tools.network.openinfra import CrtShTool, certificate_issuers, certificate_names

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.domain import Domain
from osiris_core import Reliability

MAX_NAMES = 300


@flowsint_enricher
class DomainToCertificatesEnricher(Enricher):
    """[CRT.SH] Subdomains named in publicly logged certificates, with the dates they were first and last issued."""

    InputType = Domain
    OutputType = Domain

    @classmethod
    def name(cls) -> str:
        return "domain_to_certificates"

    @classmethod
    def category(cls) -> str:
        return "Domain"

    @classmethod
    def key(cls) -> str:
        return "domain"

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        tool = CrtShTool()
        for domain in data:
            try:
                reply = tool.launch(domain.domain)
            except Exception as e:
                Logger.error(
                    self.sketch_id, {"message": f"[CRT.SH] {domain.domain}: {e}"}
                )
                continue
            rows = reply.data if isinstance(reply.data, list) else []
            names = certificate_names(rows, domain.domain)
            issuers = certificate_issuers(rows)
            with self.evidence(
                reply.url,
                reply.raw,
                publisher=CrtShTool.PUBLISHER,
                reliability=Reliability.A,
            ):
                if issuers:
                    self.create_node(
                        Domain(
                            domain=domain.domain,
                            certificate_issuers=", ".join(issuers),
                            certificates_logged=len(rows),
                        )
                    )
                for name in sorted(names)[:MAX_NAMES]:
                    seen = names[name]
                    try:
                        sub = Domain(
                            domain=name,
                            certificate_first_issued=seen["first"],
                            certificate_last_issued=seen["last"],
                            certificates_logged=seen["certificates"],
                        )
                    except Exception:
                        continue
                    self.create_node(sub)
                    self.create_relationship(domain, sub, "HAS_SUBDOMAIN")
                    results.append(sub)
            extra = f" (first {MAX_NAMES} kept)" if len(names) > MAX_NAMES else ""
            Logger.info(
                self.sketch_id,
                {
                    "message": f"[CRT.SH] {len(names)} names in {len(rows)} certificates for {domain.domain}{extra}"
                },
            )
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = DomainToCertificatesEnricher.InputType
OutputType = DomainToCertificatesEnricher.OutputType
