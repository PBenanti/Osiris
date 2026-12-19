import json
from typing import List

from flowsint_core.core import anac
from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from flowsint_types.tender import Tender
from osiris_core import Reliability


def open_session():
    from flowsint_core.core.postgre_db import SessionLocal

    return SessionLocal()


@flowsint_enricher
class OrgToItalianAwardsEnricher(Enricher):
    """[ANAC] Italian public contracts awarded to an organization, from the ANAC archives loaded locally."""

    InputType = Organization
    OutputType = Tender

    @classmethod
    def name(cls) -> str:
        return "org_to_italian_awards"

    @classmethod
    def category(cls) -> str:
        return "Organization"

    @classmethod
    def key(cls) -> str:
        return "name"

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        session = open_session()
        try:
            state = anac.status(session)
            if not state["aggiudicatari"]["rows"]:
                Logger.warn(
                    self.sketch_id,
                    {
                        "message": "[ANAC] No archive loaded yet: import aggiudicatari_csv.zip first (see OSIRIS.md)."
                    },
                )
                return results
            for org in data:
                tax_code = getattr(org, "tax_code", None)
                rows = anac.find_awards(session, str(org.name), tax_code)
                Logger.info(
                    self.sketch_id,
                    {
                        "message": f"[ANAC] {len(rows)} awards for {org.name}"
                        + (f" (tax code {tax_code})" if tax_code else " (by name)")
                    },
                )
                if not rows:
                    continue
                # La fonte è l'archivio caricato: se ne cita il file, la sua
                # impronta e le righe da cui vengono i dati.
                evidence = json.dumps(
                    {"archives": state, "rows": rows}, ensure_ascii=False, default=str
                ).encode()
                with self.evidence(
                    f"{anac.DATASET_URL}/aggiudicatari",
                    evidence,
                    publisher=anac.PUBLISHER,
                    license=anac.LICENSE,
                    reliability=Reliability.A,
                ):
                    for row in rows:
                        tender = Tender(
                            publication_number=row["cig"],
                            notice_type="aggiudicazione",
                            publication_date=row["data_aggiudicazione"],
                            value=row["importo"],
                            currency="EUR" if row["importo"] else None,
                            source="ANAC",
                            awardee_name=row["denominazione"],
                            awardee_role=row["ruolo"],
                            outcome=row["esito"],
                        )
                        self.create_node(tender)
                        self.create_relationship(
                            org, tender, "AWARDED", hypothesis=not row["exact"]
                        )
                        results.append(tender)
        finally:
            session.close()
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OrgToItalianAwardsEnricher.InputType
OutputType = OrgToItalianAwardsEnricher.OutputType
