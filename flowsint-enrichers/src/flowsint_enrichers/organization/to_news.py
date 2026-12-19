from typing import List

from tools.knowledge.open_reference import GdeltTool, article_fields

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from flowsint_types.website import Website
from osiris_core import Reliability


@flowsint_enricher
class OrgToNewsEnricher(Enricher):
    """[GDELT] Recent news articles whose text contains an organization's exact name."""

    InputType = Organization
    OutputType = Website

    @classmethod
    def name(cls) -> str:
        return "org_to_news"

    @classmethod
    def category(cls) -> str:
        return "Organization"

    @classmethod
    def key(cls) -> str:
        return "name"

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        tool = GdeltTool()
        for org in data:
            try:
                reply = tool.launch(str(org.name))
            except Exception as e:
                Logger.error(self.sketch_id, {"message": f"[GDELT] {org.name}: {e}"})
                continue
            articles = (reply.data or {}).get("articles") or []
            Logger.info(
                self.sketch_id,
                {"message": f"[GDELT] {len(articles)} articles naming {org.name}"},
            )
            # GDELT è un indice: dice che l'articolo esiste e contiene il nome,
            # non ne garantisce il contenuto.
            with self.evidence(
                reply.url,
                reply.raw,
                publisher=GdeltTool.PUBLISHER,
                reliability=Reliability.B,
            ):
                for article in articles:
                    fields = article_fields(article)
                    if not fields:
                        continue
                    try:
                        page = Website(**fields)
                    except Exception:
                        continue
                    self.create_node(page)
                    self.create_relationship(org, page, "NAMED_IN")
                    results.append(page)
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OrgToNewsEnricher.InputType
OutputType = OrgToNewsEnricher.OutputType
