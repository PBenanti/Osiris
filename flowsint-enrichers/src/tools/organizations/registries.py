"""Registri societari con chiave: Companies House e OpenCorporates.

- Companies House è il registro ufficiale del Regno Unito: fonte primaria.
- OpenCorporates aggrega i registri di molte giurisdizioni: fonte derivata,
  da riscontrare sul registro d'origine che indica.

Dei titolari di carica si leggono nome, ruolo e periodo. Data di nascita,
nazionalità, professione, paese di residenza e indirizzo di recapito, che i
registri espongono, non vengono letti.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlencode

from flowsint_core.core.url_safety import safe_session

from ..base import Tool

COMPANIES_HOUSE, OPENCORPORATES = "companies_house", "opencorporates"
LABEL = {COMPANIES_HOUSE: "Companies House", OPENCORPORATES: "OpenCorporates"}
LICENSE = {COMPANIES_HOUSE: "", OPENCORPORATES: "ODbL 1.0"}
KEY = {
    COMPANIES_HOUSE: "COMPANIES_HOUSE_API_KEY",
    OPENCORPORATES: "OPENCORPORATES_API_KEY",
}

_CORPORATE = re.compile(
    r"\b(ltd|limited|llp|llc|plc|inc|corp|corporation|gmbh|ag|sa|sarl|sas|bv|nv|"
    r"spa|srl|trust|foundation|fund|holdings?|partners|company)$",
    re.I,
)


@dataclass
class Reply:
    url: str
    raw: bytes
    data: Any


@dataclass
class Officer:
    name: str
    role: str
    corporate: bool = False
    start: Optional[date] = None
    end: Optional[date] = None
    position: str = field(default="", compare=False)


def _iso(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _role(position: str) -> str:
    text = (position or "").lower()
    if "director" in text or "amministratore" in text:
        return "DIRECTOR_OF"
    if "secretary" in text:
        return "SECRETARY_OF"
    if "member" in text or "partner" in text:
        return "MEMBER_OF"
    return "OFFICER_OF"


class _Base(Tool):
    @classmethod
    def version(cls) -> str:
        return "1.0.0"

    @classmethod
    def category(cls) -> str:
        return "Business intelligence"


# ---- Companies House -------------------------------------------------------


class CompaniesHouseTool(_Base):
    API = "https://api.company-information.service.gov.uk"
    PAGE = "https://find-and-update.company-information.service.gov.uk/company"

    @classmethod
    def name(cls) -> str:
        return "companies_house"

    @classmethod
    def description(cls) -> str:
        return "UK companies and their officers from the Companies House register."

    def _get(self, api_key: str, url: str) -> Reply:
        # La chiave viaggia nell'intestazione: l'indirizzo archiviato non la contiene.
        with safe_session() as session:
            resp = session.get(url, auth=(api_key, ""), timeout=30)
        resp.raise_for_status()
        return Reply(url=url, raw=resp.content, data=resp.json())

    def launch(self, api_key: str, name: str) -> Reply:
        return self.search(api_key, name)

    def search(self, api_key: str, name: str, limit: int = 5) -> Reply:
        query = urlencode({"q": name, "items_per_page": limit})
        return self._get(api_key, f"{self.API}/search/companies?{query}")

    def officers(self, api_key: str, number: str) -> Reply:
        return self._get(
            api_key,
            f"{self.API}/company/{quote(number, safe='')}/officers?items_per_page=100",
        )


def companies_house_fields(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    name, number = item.get("title"), item.get("company_number")
    if not name or not number:
        return None
    fields = {
        "name": name,
        "registration_number": number,
        "companies_house_number": number,
        "jurisdiction": "GB",
        "legal_form": item.get("company_type"),
        "entity_status": item.get("company_status"),
        "founded": item.get("date_of_creation"),
        "dissolved": item.get("date_of_cessation"),
        "legal_address": item.get("address_snippet"),
        "registration_authority": LABEL[COMPANIES_HOUSE],
        "registry_url": f"{CompaniesHouseTool.PAGE}/{number}",
    }
    return {k: v for k, v in fields.items() if v}


def _forename_first(name: str) -> str:
    """Il registro scrive «COGNOME, Nome»."""
    surname, _, forenames = name.partition(",")
    return f"{forenames.strip()} {surname.strip()}" if forenames.strip() else name


def companies_house_officers(data: Dict[str, Any]) -> List[Officer]:
    out = []
    for item in (data or {}).get("items") or []:
        name, position = item.get("name"), item.get("officer_role") or ""
        if not name:
            continue
        corporate = position.startswith("corporate-")
        out.append(
            Officer(
                name=name.strip() if corporate else _forename_first(name),
                role=_role(position),
                corporate=corporate,
                start=_iso(item.get("appointed_on")),
                end=_iso(item.get("resigned_on")),
                position=position,
            )
        )
    return out


# ---- OpenCorporates --------------------------------------------------------


class OpenCorporatesTool(_Base):
    API = "https://api.opencorporates.com/v0.4"

    @classmethod
    def name(cls) -> str:
        return "opencorporates"

    @classmethod
    def description(cls) -> str:
        return "Companies and officers from the registers aggregated by OpenCorporates."

    def _get(self, api_key: str, path: str, params: Dict[str, Any]) -> Reply:
        url = f"{self.API}{path}"
        with safe_session() as session:
            resp = session.get(url, params={**params, "api_token": api_key}, timeout=30)
        resp.raise_for_status()
        # Il servizio vuole la chiave nell'indirizzo: quello archiviato ne è privo.
        shown = f"{url}?{urlencode(params)}" if params else url
        return Reply(url=shown, raw=resp.content, data=resp.json())

    def launch(self, api_key: str, name: str) -> Reply:
        return self.search(api_key, name)

    def search(self, api_key: str, name: str, limit: int = 5) -> Reply:
        return self._get(api_key, "/companies/search", {"q": name, "per_page": limit})

    def officers(self, api_key: str, jurisdiction: str, number: str) -> Reply:
        path = f"/companies/{quote(jurisdiction, safe='')}/{quote(number, safe='')}"
        return self._get(api_key, path, {})


def opencorporates_fields(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    company = item.get("company") or {}
    name, number = company.get("name"), company.get("company_number")
    code = company.get("jurisdiction_code")
    if not name or not number or not code:
        return None
    fields = {
        "name": name,
        "registration_number": number,
        "opencorporates_number": number,
        "opencorporates_jurisdiction": code,
        "jurisdiction": code.upper().replace("_", "-"),
        "legal_form": company.get("company_type"),
        "entity_status": company.get("current_status"),
        "founded": company.get("incorporation_date"),
        "dissolved": company.get("dissolution_date"),
        "legal_address": company.get("registered_address_in_full"),
        "opencorporates_url": company.get("opencorporates_url"),
        "registry_url": company.get("registry_url"),
    }
    return {k: v for k, v in fields.items() if v}


def opencorporates_officers(data: Dict[str, Any]) -> List[Officer]:
    company = ((data or {}).get("results") or {}).get("company") or {}
    out = []
    for item in company.get("officers") or []:
        officer = item.get("officer") or {}
        name, position = (
            (officer.get("name") or "").strip(),
            officer.get("position") or "",
        )
        if not name:
            continue
        out.append(
            Officer(
                name=name,
                role=_role(position),
                # La fonte non distingue persone ed enti: decide la ragione sociale.
                corporate=bool(_CORPORATE.search(name.replace(".", "").strip())),
                start=_iso(officer.get("start_date")),
                end=_iso(officer.get("end_date")),
                position=position,
            )
        )
    return out


def strip_key(raw: bytes, api_key: str) -> bytes:
    """Toglie la chiave se il servizio la ripete nella risposta."""
    return raw.replace(api_key.encode(), b"***") if api_key else raw
