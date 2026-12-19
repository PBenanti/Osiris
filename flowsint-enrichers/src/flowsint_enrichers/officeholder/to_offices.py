from typing import List, Optional, Tuple

from tools.knowledge.open_reference import (
    Reply,
    WikidataTool,
    is_human,
    label,
    wikidata_offices,
)

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.public_role import Officeholder, PublicOffice
from osiris_core import Reliability


@flowsint_enricher
class OfficeholderToOfficesEnricher(Enricher):
    """[WIKIDATA] Public offices held by an officeholder, with the period of each. Reads the offices and nothing else of the person's record."""

    InputType = Officeholder
    OutputType = PublicOffice

    @classmethod
    def name(cls) -> str:
        return "officeholder_to_offices"

    @classmethod
    def category(cls) -> str:
        return "Officeholder"

    @classmethod
    def key(cls) -> str:
        return "name"

    def _lookup(self, tool: WikidataTool, holder: Officeholder) -> Optional[Tuple]:
        """La scheda del titolare: per identificativo, o per nome quando una
        sola persona con quel nome risulta aver ricoperto cariche."""
        if holder.wikidata_id:
            reply = tool.entities([holder.wikidata_id])
            entity = (reply.data or {}).get(holder.wikidata_id)
            return (holder.wikidata_id, entity, reply) if entity else None
        reply: Reply = tool.launch(holder.name)
        matches = [
            (qid, entity)
            for qid, entity in (reply.data or {}).items()
            if is_human(entity) and wikidata_offices(entity)
        ]
        if len(matches) != 1:
            Logger.info(
                self.sketch_id,
                {
                    "message": f"[WIKIDATA] {holder.name}: {len(matches)} persone con "
                    "cariche pubbliche portano questo nome; nessuna attribuzione."
                },
            )
            return None
        return (*matches[0], reply)

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        tool = WikidataTool()
        for holder in data:
            try:
                found = self._lookup(tool, holder)
                if not found:
                    continue
                qid, entity, reply = found
                if not is_human(entity):
                    continue
                tenures = wikidata_offices(entity)
                offices = tool.entities([t.qid for t in tenures], props="labels")
            except Exception as e:
                Logger.error(
                    self.sketch_id, {"message": f"[WIKIDATA] {holder.name}: {e}"}
                )
                continue
            names = {
                office_id: name
                for office_id, item in (offices.data or {}).items()
                if (name := label(item))
            }
            with self.evidence(
                reply.url,
                reply.raw,
                publisher=WikidataTool.PUBLISHER,
                license=WikidataTool.LICENSE,
                reliability=Reliability.C,
            ):
                if not holder.wikidata_id:
                    holder = Officeholder(
                        name=holder.name,
                        wikidata_id=qid,
                        url=f"https://www.wikidata.org/wiki/{qid}",
                        source=WikidataTool.PUBLISHER,
                    )
                    self.create_node(holder)
                for tenure in tenures:
                    if tenure.qid not in names:
                        continue
                    office = PublicOffice(
                        name=names[tenure.qid],
                        wikidata_id=tenure.qid,
                        url=f"https://www.wikidata.org/wiki/{tenure.qid}",
                        source=WikidataTool.PUBLISHER,
                    )
                    if office not in results:
                        self.create_node(office)
                        results.append(office)
                    self.create_relationship(
                        holder,
                        office,
                        tenure.role,
                        valid_from=tenure.start,
                        valid_to=tenure.end,
                    )
            Logger.info(
                self.sketch_id,
                {"message": f"[WIKIDATA] {holder.name}: {len(tenures)} cariche"},
            )
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OfficeholderToOfficesEnricher.InputType
OutputType = OfficeholderToOfficesEnricher.OutputType
