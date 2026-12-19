"""RDAP, crt.sh and Wayback enrichers.

Replies follow RFC 9083 (RDAP), crt.sh's JSON rows and the Wayback CDX table.
No network: each tool's launch is replaced by a canned reply.
"""

import asyncio
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from tools.network import openinfra
from tools.network.openinfra import CrtShTool, RdapTool, Reply, WaybackTool

from flowsint_core.core import enricher_base
from flowsint_enrichers import ENRICHER_REGISTRY
from flowsint_enrichers.domain.to_archive import DomainToArchiveEnricher
from flowsint_enrichers.domain.to_certificates import DomainToCertificatesEnricher
from flowsint_enrichers.domain.to_registration import DomainToRegistrationEnricher

RDAP = {
    "ldhName": "EXAMPLE.ORG",
    "status": ["client transfer prohibited", "active"],
    "events": [
        {"eventAction": "registration", "eventDate": "1995-08-31T04:00:00Z"},
        {"eventAction": "expiration", "eventDate": "2027-08-30T04:00:00Z"},
        {"eventAction": "last changed", "eventDate": "2026-08-01T10:00:00Z"},
    ],
    "entities": [
        {
            "roles": ["registrant"],
            "vcardArray": ["vcard", [["fn", {}, "text", "Mario Rossi"]]],
        },
        {
            "roles": ["registrar"],
            "handle": "376",
            "vcardArray": [
                "vcard",
                [["version", {}, "text", "4.0"], ["fn", {}, "text", "Registrar S.A."]],
            ],
            "publicIds": [{"type": "IANA Registrar ID", "identifier": "376"}],
        },
    ],
    "nameservers": [
        {"ldhName": "B.IANA-SERVERS.NET."},
        {"ldhName": "a.iana-servers.net"},
    ],
}
CERTS = [
    {
        "issuer_name": 'C=US, O="DigiCert Inc", CN=DigiCert TLS',
        "name_value": "example.org\nwww.example.org\n*.dev.example.org",
        "not_before": "2024-01-15T00:00:00",
    },
    {
        "issuer_name": "C=US, O=Let's Encrypt, CN=R3",
        "name_value": "www.example.org\nevil-example.org\nmail.example.org",
        "not_before": "2021-03-01T00:00:00",
    },
]
CDX = [
    ["20020120142510", "http://example.org:80/", "200"],
    ["20150305081211", "http://example.org/", "200"],
    ["20261201120000", "https://example.org/", "200"],
]


class FakeRecorder:
    def __init__(self):
        self.sources = []
        self.nodes = []
        self.relationships = []

    @contextmanager
    def evidence(self, url, content, **meta):
        self.sources.append((url, meta))
        yield

    def node(self, obj):
        self.nodes.append(obj)

    def relationship(self, a, b, label, kind):
        self.relationships.append((a.nodeLabel, label, b.nodeLabel, kind.value))

    def finish(self):
        pass


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(enricher_base, "Logger", MagicMock())
    logs = {}
    for module in ("to_registration", "to_certificates", "to_archive"):
        logs[module] = MagicMock()
        monkeypatch.setattr(f"flowsint_enrichers.domain.{module}.Logger", logs[module])
    return logs


def run(enricher_cls, monkeypatch, recorder=None):
    monkeypatch.setattr(
        enricher_base, "open_recorder", lambda *a, **k: (recorder, None)
    )
    enricher = enricher_cls("sketch", "scan", graph_service=MagicMock())
    return asyncio.run(enricher.execute(["example.org"]))


def canned(monkeypatch, tool, data):
    monkeypatch.setattr(
        tool,
        "launch",
        lambda self, d: Reply(url=f"https://x/{d}", raw=b"{}", data=data),
    )


def test_the_three_enrichers_are_registered():
    for name in (
        "domain_to_registration",
        "domain_to_certificates",
        "domain_to_archive",
    ):
        assert ENRICHER_REGISTRY.get_enricher(name, "s", "s").name() == name


def test_rdap_reads_the_registry_and_leaves_the_registrant_out():
    fields = openinfra.rdap_fields(RDAP)

    assert fields == {
        "registered_on": "1995-08-31",
        "expires_on": "2027-08-30",
        "registration_updated_on": "2026-08-01",
        "registrar": "Registrar S.A.",
        "registrar_iana_id": "376",
        "registration_status": "client transfer prohibited, active",
        "nameservers": "a.iana-servers.net, b.iana-servers.net",
    }
    assert "Rossi" not in str(fields)
    assert openinfra.rdap_fields({}) == {}


def test_registration_links_the_domain_to_its_registrar(quiet, monkeypatch):
    canned(monkeypatch, RdapTool, RDAP)
    recorder = FakeRecorder()

    results = run(DomainToRegistrationEnricher, monkeypatch, recorder)

    assert results[0].registered_on == "1995-08-31"
    assert recorder.relationships == [
        ("example.org", "REGISTERED_THROUGH", "Registrar S.A.", "fact")
    ]
    assert recorder.sources[0][1]["publisher"].startswith("RDAP")
    assert [n.nodeLabel for n in recorder.nodes] == ["example.org", "Registrar S.A."]


def test_a_registry_without_rdap_is_reported_not_invented(quiet, monkeypatch):
    canned(monkeypatch, RdapTool, None)

    assert run(DomainToRegistrationEnricher, monkeypatch) == []
    assert (
        "may not offer RDAP"
        in quiet["to_registration"].warn.call_args.args[1]["message"]
    )


def test_certificate_names_keep_only_real_subdomains():
    names = openinfra.certificate_names(CERTS, "example.org")

    assert sorted(names) == ["dev.example.org", "mail.example.org", "www.example.org"]
    assert names["www.example.org"] == {
        "first": "2021-03-01",
        "last": "2024-01-15",
        "certificates": 2,
    }
    assert openinfra.certificate_issuers(CERTS) == ["DigiCert Inc", "Let's Encrypt"]


def test_certificates_become_dated_subdomains(quiet, monkeypatch):
    canned(monkeypatch, CrtShTool, CERTS)
    recorder = FakeRecorder()

    results = run(DomainToCertificatesEnricher, monkeypatch, recorder)

    assert [d.domain for d in results] == [
        "dev.example.org",
        "mail.example.org",
        "www.example.org",
    ]
    assert results[2].certificate_first_issued == "2021-03-01"
    assert (
        "example.org",
        "HAS_SUBDOMAIN",
        "mail.example.org",
        "fact",
    ) in recorder.relationships
    root = recorder.nodes[0]
    assert root.certificate_issuers == "DigiCert Inc, Let's Encrypt"


def test_archive_reports_first_and_latest_capture(quiet, monkeypatch):
    canned(monkeypatch, WaybackTool, CDX)

    results = run(DomainToArchiveEnricher, monkeypatch, FakeRecorder())

    domain = results[0]
    assert domain.archive_first_capture == "2002-01-20"
    assert domain.archive_last_capture == "2026-12-01"
    assert domain.archive_years == "2002, 2015, 2026"
    assert (
        domain.archive_first_capture_url
        == "https://web.archive.org/web/20020120142510/http://example.org:80/"
    )


def test_a_domain_never_archived_yields_nothing(quiet, monkeypatch):
    canned(monkeypatch, WaybackTool, [])

    assert run(DomainToArchiveEnricher, monkeypatch) == []
    assert openinfra.archive_fields([["bad", "x"]]) == {}


def test_a_failing_service_is_logged_and_skipped(quiet, monkeypatch):
    def boom(self, domain):
        raise RuntimeError("timeout")

    for tool, enricher, module in (
        (RdapTool, DomainToRegistrationEnricher, "to_registration"),
        (CrtShTool, DomainToCertificatesEnricher, "to_certificates"),
        (WaybackTool, DomainToArchiveEnricher, "to_archive"),
    ):
        monkeypatch.setattr(tool, "launch", boom)
        assert run(enricher, monkeypatch) == []
        assert "timeout" in quiet[module].error.call_args.args[1]["message"]
