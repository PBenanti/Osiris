"""Scelta del registro societario, comune ai due moduli che li interrogano."""

import os
from typing import Any, Dict, List, Optional

from tools.organizations.registries import (
    COMPANIES_HOUSE,
    KEY,
    LABEL,
    OPENCORPORATES,
)

from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.logger import Logger

ALL = "all"


class RegistryEnricher(Enricher):
    """Interroga Companies House, OpenCorporates o entrambi: il parametro
    `registry` sceglie, e di ciascun registro scelto serve la chiave."""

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
    def get_params_schema(cls) -> List[Dict[str, Any]]:
        return [
            {
                "name": "registry",
                "type": "select",
                "description": "Which register to query. «Both» uses every register whose key is in the vault.",
                "required": False,
                "default": ALL,
                "options": [
                    {"label": "Both", "value": ALL},
                    {"label": LABEL[COMPANIES_HOUSE], "value": COMPANIES_HOUSE},
                    {"label": LABEL[OPENCORPORATES], "value": OPENCORPORATES},
                ],
            },
            {
                "name": KEY[COMPANIES_HOUSE],
                "type": "vaultSecret",
                "description": "Companies House API key (free, UK companies).",
                "required": False,
            },
            {
                "name": KEY[OPENCORPORATES],
                "type": "vaultSecret",
                "description": "OpenCorporates API token (many jurisdictions).",
                "required": False,
            },
        ]

    def registries(self) -> Dict[str, str]:
        """I registri da interrogare, ciascuno con la sua chiave. Un registro
        scelto ma senza chiave è segnalato e saltato."""
        chosen = self.params.get("registry") or ALL
        wanted = [COMPANIES_HOUSE, OPENCORPORATES] if chosen == ALL else [chosen]
        ready = {}
        for registry in wanted:
            key = self.get_secret(KEY[registry], os.getenv(KEY[registry]))
            if key:
                ready[registry] = key
            elif chosen != ALL:
                Logger.error(
                    self.sketch_id,
                    {
                        "message": f"[REGISTRI] {LABEL[registry]}: manca la chiave "
                        f"{KEY[registry]} nel vault."
                    },
                )
        if not ready and chosen == ALL:
            Logger.error(
                self.sketch_id,
                {
                    "message": "[REGISTRI] Nessuna chiave nel vault: aggiungere "
                    f"{KEY[COMPANIES_HOUSE]} o {KEY[OPENCORPORATES]}."
                },
            )
        return ready
