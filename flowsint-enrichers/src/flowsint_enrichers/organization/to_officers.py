from typing import List

from tools.knowledge.open_reference import (
    WikidataTool,
    is_human,
    label,
    wikidata_officers,
)

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from flowsint_types.public_role import Officeholder
from osiris_core import Reliability


@flowsint_enricher
class OrgToOfficersEnricher(Enricher):
    """[WIKIDATA] People recorded as holding a role in an organization (chief executive, chair, board member, director, head of government, founder), with the period of each role."""

    InputType = Organization
    OutputType = Officeholder

    @classmethod
    def name(cls) -> str:
        return "org_to_officers"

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
            qid = getattr(org, "wikidata_id", None)
            if not qid:
                # Senza scheda certa non si attribuiscono persone a un ente
                # per somiglianza di nome.
                Logger.info(
                    self.sketch_id,
                    {
                        "message": f"[WIKIDATA] {org.name}: nessuna scheda Wikidata "
                        "associata. Lanciare prima org_to_wikidata e ripetere sul "
                        "nodo che corrisponde."
                    },
                )
                continue
            try:
                record = tool.entities([qid])
                tenures = wikidata_officers((record.data or {}).get(qid, {}))
                people = tool.entities([t.qid for t in tenures]) if tenures else None
            except Exception as e:
                Logger.error(self.sketch_id, {"message": f"[WIKIDATA] {org.name}: {e}"})
                continue
            if not people:
                Logger.info(
                    self.sketch_id,
                    {"message": f"[WIKIDATA] {org.name}: nessun ruolo registrato"},
                )
                continue
            named = {}
            for person_id, entity in (people.data or {}).items():
                # Il ruolo può essere di un altro ente (un fondatore società,
                # un controllante): qui interessano solo le persone.
                if is_human(entity) and (name := label(entity)):
                    named[person_id] = Officeholder(
                        name=name,
                        wikidata_id=person_id,
                        url=f"https://www.wikidata.org/wiki/{person_id}",
                        source=WikidataTool.PUBLISHER,
                    )
            # Dall'ente il ruolo, dalle schede delle persone solo il nome.
            with self.evidence(
                record.url,
                record.raw,
                publisher=WikidataTool.PUBLISHER,
                license=WikidataTool.LICENSE,
                reliability=Reliability.C,
            ):
                for tenure in tenures:
                    holder = named.get(tenure.qid)
                    if holder is None:
                        continue
                    if holder not in results:
                        self.create_node(holder)
                        results.append(holder)
                    self.create_relationship(
                        holder,
                        org,
                        tenure.role,
                        valid_from=tenure.start,
                        valid_to=tenure.end,
                    )
            Logger.info(
                self.sketch_id,
                {"message": f"[WIKIDATA] {org.name}: {len(named)} titolari di ruolo"},
            )
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OrgToOfficersEnricher.InputType
OutputType = OrgToOfficersEnricher.OutputType
