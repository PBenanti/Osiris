from typing import List, Optional

from tools.organizations import gleif
from tools.organizations.gleif import GleifTool, Reply

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger
from flowsint_enrichers.registry import flowsint_enricher
from flowsint_types.organization import Organization
from osiris_core import Reliability

LEVELS = {
    "direct": ("HAS_DIRECT_PARENT", "direct_parent_exception"),
    "ultimate": ("HAS_ULTIMATE_PARENT", "ultimate_parent_exception"),
}


@flowsint_enricher
class OrgToParentsEnricher(Enricher):
    """[GLEIF] From an organization's LEI to the direct and ultimate parent it reports, or the reason it reports none."""

    InputType = Organization
    OutputType = Organization

    @classmethod
    def name(cls) -> str:
        return "org_to_parents"

    @classmethod
    def category(cls) -> str:
        return "Organization"

    @classmethod
    def key(cls) -> str:
        return "name"

    def _evidence(self, reply: Reply):
        return self.evidence(
            reply.url,
            reply.raw,
            publisher=gleif.PUBLISHER,
            license=gleif.LICENSE,
            reliability=Reliability.B,
        )

    async def scan(self, data: List[InputType]) -> List[OutputType]:
        results: List[OutputType] = []
        tool = GleifTool()
        for org in data:
            lei: Optional[str] = getattr(org, "lei", None)
            if not gleif.is_lei(lei):
                Logger.warn(
                    self.sketch_id,
                    {
                        "message": f"[GLEIF] {org.name} has no LEI: run org_to_lei first and pick the right entity."
                    },
                )
                continue
            try:
                own = tool.record(lei)
                if own.data is None:
                    Logger.warn(
                        self.sketch_id, {"message": f"[GLEIF] LEI {lei} not found"}
                    )
                    continue
                for level, (rel_label, exception_field) in LEVELS.items():
                    links = gleif.parent_links(own.data, level)
                    if "lei-record" in links:
                        parent = tool.launch(links["lei-record"])
                        fields = gleif.to_fields(parent.data or {})
                        if not fields:
                            continue
                        with self._evidence(parent):
                            parent_org = Organization(**fields)
                            self.create_node(parent_org)
                            self.create_relationship(org, parent_org, rel_label)
                        results.append(parent_org)
                        Logger.graph_append(
                            self.sketch_id,
                            {
                                "message": f"[GLEIF] {org.name} -> {level} parent {parent_org.name}"
                            },
                        )
                    elif "reporting-exception" in links:
                        exc = tool.launch(links["reporting-exception"])
                        attrs = (exc.data or {}).get("attributes") or {}
                        reason = attrs.get("reason") or "REPORTED_WITHOUT_REASON"
                        with self._evidence(exc):
                            setattr(org, exception_field, reason)
                            self.create_node(org)
                        Logger.info(
                            self.sketch_id,
                            {
                                "message": f"[GLEIF] {org.name} reports no {level} parent: {reason}"
                            },
                        )
            except Exception as e:
                Logger.error(self.sketch_id, {"message": f"[GLEIF] {org.name}: {e}"})
        return results

    def postprocess(
        self, results: List[OutputType], original_input: List[InputType]
    ) -> List[OutputType]:
        return results


InputType = OrgToParentsEnricher.InputType
OutputType = OrgToParentsEnricher.OutputType
