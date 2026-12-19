from typing import List

from tools.organizations.registries import (
    COMPANIES_HOUSE,
    LABEL,
    LICENSE,
    CompaniesHouseTool,
    OpenCorporatesTool,
    companies_house_fields,
    opencorporates_fields,
    strip_key,
)

from flowsint_core.core.logger import Logger
from flowsint_enrichers.organization.registry_base import RegistryEnricher
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from osiris_core import Reliability


@flowsint_enricher
class OrgToRegistryEnricher(RegistryEnricher):
    """[REGISTRI] Companies matching an organization's name in Companies House, OpenCorporates or both: registration number, legal form, status, dates, registered address."""

    InputType = Organization
    OutputType = Organization

    @classmethod
    def name(cls) -> str:
        return "org_to_registry"

    @classmethod
    def category(cls) -> str:
        return "Organization"

    @classmethod
    def key(cls) -> str:
        return "name"

    def _search(self, registry: str, api_key: str, name: str):
        if registry == COMPANIES_HOUSE:
            reply = CompaniesHouseTool().search(api_key, name)
            found = map(companies_house_fields, (reply.data or {}).get("items") or [])
        else:
            reply = OpenCorporatesTool().search(api_key, name)
            companies = ((reply.data or {}).get("results") or {}).get("companies")
            found = map(opencorporates_fields, companies or [])
        return reply, [fields for fields in found if fields]

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        registries = self.registries()
        for org in data:
            for registry, api_key in registries.items():
                try:
                    reply, candidates = self._search(registry, api_key, str(org.name))
                except Exception as e:
                    Logger.error(
                        self.sketch_id,
                        {"message": f"[{LABEL[registry]}] {org.name}: {e}"},
                    )
                    continue
                Logger.info(
                    self.sketch_id,
                    {
                        "message": f"[{LABEL[registry]}] {len(candidates)} società "
                        f"per {org.name}"
                    },
                )
                with self.evidence(
                    reply.url,
                    strip_key(reply.raw, api_key),
                    publisher=LABEL[registry],
                    license=LICENSE[registry],
                    # Il registro ufficiale è fonte primaria; l'aggregatore no.
                    reliability=Reliability.A
                    if registry == COMPANIES_HOUSE
                    else Reliability.B,
                ):
                    for fields in candidates:
                        found = Organization(**fields)
                        self.create_node(found)
                        # Stesso nome non vuol dire stessa società: il legame
                        # con il nodo di partenza resta un'ipotesi da vagliare.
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


InputType = OrgToRegistryEnricher.InputType
OutputType = OrgToRegistryEnricher.OutputType
