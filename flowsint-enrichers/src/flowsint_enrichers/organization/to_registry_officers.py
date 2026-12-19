from typing import List, Optional, Tuple

from tools.organizations.registries import (
    COMPANIES_HOUSE,
    LABEL,
    LICENSE,
    CompaniesHouseTool,
    Officer,
    OpenCorporatesTool,
    Reply,
    companies_house_officers,
    opencorporates_officers,
    strip_key,
)

from flowsint_core.core.logger import Logger
from flowsint_enrichers.organization.registry_base import RegistryEnricher
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from flowsint_types.public_role import Officeholder
from osiris_core import Reliability


@flowsint_enricher
class OrgToRegistryOfficersEnricher(RegistryEnricher):
    """[REGISTRI] Directors, secretaries and other officers of a registered company from Companies House, OpenCorporates or both: name, role and period only."""

    InputType = Organization
    OutputType = Officeholder

    @classmethod
    def name(cls) -> str:
        return "org_to_registry_officers"

    @classmethod
    def category(cls) -> str:
        return "Organization"

    @classmethod
    def key(cls) -> str:
        return "name"

    def _officers(
        self, registry: str, api_key: str, org: Organization
    ) -> Optional[Tuple[Reply, List[Officer]]]:
        """None quando il nodo non porta il numero con cui quel registro
        identifica la società: per nome non si attribuiscono cariche."""
        if registry == COMPANIES_HOUSE:
            number = getattr(org, "companies_house_number", None)
            code = getattr(org, "opencorporates_jurisdiction", None)
            if not number and code == "gb":
                number = getattr(org, "opencorporates_number", None)
            if not number:
                return None
            reply = CompaniesHouseTool().officers(api_key, number)
            return reply, companies_house_officers(reply.data)
        code = getattr(org, "opencorporates_jurisdiction", None)
        number = getattr(org, "opencorporates_number", None)
        if not code and getattr(org, "companies_house_number", None):
            code, number = "gb", org.companies_house_number
        if not code or not number:
            return None
        reply = OpenCorporatesTool().officers(api_key, code, number)
        return reply, opencorporates_officers(reply.data)

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        registries = self.registries()
        for org in data:
            asked = 0
            for registry, api_key in registries.items():
                try:
                    found = self._officers(registry, api_key, org)
                except Exception as e:
                    Logger.error(
                        self.sketch_id,
                        {"message": f"[{LABEL[registry]}] {org.name}: {e}"},
                    )
                    continue
                if found is None:
                    continue
                asked += 1
                reply, officers = found
                Logger.info(
                    self.sketch_id,
                    {
                        "message": f"[{LABEL[registry]}] {org.name}: "
                        f"{len(officers)} cariche"
                    },
                )
                with self.evidence(
                    reply.url,
                    strip_key(reply.raw, api_key),
                    publisher=LABEL[registry],
                    license=LICENSE[registry],
                    reliability=Reliability.A
                    if registry == COMPANIES_HOUSE
                    else Reliability.B,
                ):
                    for officer in officers:
                        if officer.corporate:
                            holder = Organization(name=officer.name)
                        else:
                            holder = Officeholder(
                                name=officer.name, source=LABEL[registry]
                            )
                        self.create_node(holder)
                        self.create_relationship(
                            holder,
                            org,
                            officer.role,
                            valid_from=officer.start,
                            valid_to=officer.end,
                        )
                        if not officer.corporate and holder not in results:
                            results.append(holder)
            if registries and not asked:
                Logger.info(
                    self.sketch_id,
                    {
                        "message": f"[REGISTRI] {org.name}: il nodo non ha un numero "
                        "di registro. Lanciare prima org_to_registry e ripetere sul "
                        "nodo che corrisponde."
                    },
                )
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OrgToRegistryOfficersEnricher.InputType
OutputType = OrgToRegistryOfficersEnricher.OutputType
