from typing import List

from tools.network.openinfra import WaybackTool, archive_fields

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.domain import Domain
from osiris_core import Reliability


@flowsint_enricher
class DomainToArchiveEnricher(Enricher):
    """[WAYBACK] First and latest capture of a domain's home page in the Wayback Machine, and the years it was captured."""

    InputType = Domain
    OutputType = Domain

    @classmethod
    def name(cls) -> str:
        return "domain_to_archive"

    @classmethod
    def category(cls) -> str:
        return "Domain"

    @classmethod
    def key(cls) -> str:
        return "domain"

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        tool = WaybackTool()
        for domain in data:
            try:
                reply = tool.launch(domain.domain)
            except Exception as e:
                Logger.error(
                    self.sketch_id, {"message": f"[WAYBACK] {domain.domain}: {e}"}
                )
                continue
            fields = archive_fields(reply.data or [])
            if not fields:
                Logger.info(
                    self.sketch_id,
                    {"message": f"[WAYBACK] No captures of {domain.domain}"},
                )
                continue
            with self.evidence(
                reply.url,
                reply.raw,
                publisher=WaybackTool.PUBLISHER,
                reliability=Reliability.A,
            ):
                enriched = Domain(domain=domain.domain, **fields)
                self.create_node(enriched)
            results.append(enriched)
            Logger.info(
                self.sketch_id,
                {
                    "message": f"[WAYBACK] {domain.domain}: captured from {fields['archive_first_capture']} to {fields['archive_last_capture']}"
                },
            )
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = DomainToArchiveEnricher.InputType
OutputType = DomainToArchiveEnricher.OutputType
