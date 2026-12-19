import os
from typing import Any, Dict, List, Optional

from tools.organizations import opensanctions
from tools.organizations.opensanctions import OpenSanctionsTool

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from osiris_core import Reliability


@flowsint_enricher
class OrgToSanctionsEnricher(Enricher):
    """[OPENSANCTIONS] Screens an organization against sanctions and risk lists. One credit per organization."""

    InputType = Organization
    OutputType = Organization

    def __init__(
        self,
        sketch_id: Optional[str] = None,
        scan_id: Optional[str] = None,
        vault=None,
        params: Optional[Dict[str, Any]] = None,
        **kwargs,
    ):
        super().__init__(
            sketch_id=sketch_id,
            scan_id=scan_id,
            params_schema=self.get_params_schema(),
            vault=vault,
            params=params,
            **kwargs,
        )

    @classmethod
    def required_params(cls) -> bool:
        return True

    @classmethod
    def get_params_schema(cls) -> List[Dict[str, Any]]:
        return [
            {
                "name": "OPENSANCTIONS_API_KEY",
                "type": "vaultSecret",
                "description": "OpenSanctions API key. Each organization screened uses one credit.",
                "required": True,
            },
        ]

    @classmethod
    def name(cls) -> str:
        return "org_to_sanctions"

    @classmethod
    def category(cls) -> str:
        return "Organization"

    @classmethod
    def key(cls) -> str:
        return "name"

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        api_key = self.get_secret(
            "OPENSANCTIONS_API_KEY", os.getenv("OPENSANCTIONS_API_KEY")
        )
        if not api_key:
            Logger.error(
                self.sketch_id,
                {
                    "message": "[OPENSANCTIONS] No API key: add OPENSANCTIONS_API_KEY to the vault."
                },
            )
            return results
        tool = OpenSanctionsTool()
        for org in data:
            properties = opensanctions.query_properties(
                str(org.name),
                getattr(org, "lei", None),
                getattr(org, "jurisdiction", None),
            )
            try:
                reply = tool.launch(api_key, properties)
            except Exception as e:
                Logger.error(
                    self.sketch_id, {"message": f"[OPENSANCTIONS] {org.name}: {e}"}
                )
                continue
            hits = [f for f in map(opensanctions.to_fields, reply.results) if f]
            Logger.info(
                self.sketch_id,
                {
                    "message": f"[OPENSANCTIONS] {len(hits)} possible listings for {org.name}"
                },
            )
            with self.evidence(
                reply.url,
                reply.raw,
                publisher=opensanctions.PUBLISHER,
                license=opensanctions.LICENSE,
                reliability=Reliability.B,
            ):
                for fields in hits:
                    listed = Organization(**fields)
                    self.create_node(listed)
                    # Un risultato è un candidato, non un accertamento: anche
                    # con punteggio alto il legame resta un'ipotesi da vagliare.
                    if listed.nodeLabel != org.nodeLabel:
                        self.create_relationship(
                            org, listed, "POSSIBLY_SAME_AS", hypothesis=True
                        )
                    results.append(listed)
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OrgToSanctionsEnricher.InputType
OutputType = OrgToSanctionsEnricher.OutputType
