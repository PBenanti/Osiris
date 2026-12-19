from datetime import date, timedelta

import pytest
from sqlalchemy import text

from osiris_core import (
    CaseNotCollectable,
    CaseStatus,
    Kind,
    OsirisError,
    Reliability,
    Store,
    UnsourcedAssertion,
)

FUTURE = date.today() + timedelta(days=90)
PURPOSE = "Verificare la catena di controllo della società Alfa S.p.A."


@pytest.fixture
def store(tmp_path):
    return Store(f"sqlite:///{tmp_path / 'osiris.db'}", tmp_path / "archive")


@pytest.fixture
def case(store):
    return store.open_case("Alfa", PURPOSE, FUTURE)


def test_case_needs_a_declared_purpose(store):
    with pytest.raises(OsirisError):
        store.open_case("Alfa", "curiosità", FUTURE)
    with pytest.raises(OsirisError):
        store.open_case("Alfa", PURPOSE, date.today())


def test_fact_requires_source_and_inference_requires_premises(store, case):
    with pytest.raises(UnsourcedAssertion):
        store.assert_(case.id, "alfa", "Company", "name", "Alfa S.p.A.")
    with pytest.raises(UnsourcedAssertion):
        store.assert_(case.id, "alfa", "Company", "owner", "Beta", kind=Kind.INFERENCE)
    src = store.add_source(case.id, "https://example.org/visura", b"visura")
    fact = store.assert_(
        case.id, "alfa", "Company", "name", "Alfa S.p.A.", source_id=src.id
    )
    inf = store.assert_(
        case.id,
        "alfa",
        "Company",
        "owner",
        "Beta",
        kind=Kind.INFERENCE,
        derived_from=[fact.id],
        confidence=0.6,
    )
    assert inf.derived_from == [fact.id]
    with pytest.raises(UnsourcedAssertion):
        store.assert_(
            case.id, "a", "Company", "x", "y", kind=Kind.INFERENCE, derived_from=["no"]
        )


def test_source_from_another_case_is_refused(store, case):
    other = store.open_case("Gamma", PURPOSE, FUTURE)
    src = store.add_source(other.id, "https://example.org/x", b"x")
    with pytest.raises(UnsourcedAssertion):
        store.assert_(case.id, "alfa", "Company", "name", "Alfa", source_id=src.id)


def test_archive_is_content_addressed_and_verified(store, case):
    a = store.add_source(case.id, "https://example.org/1", b"same bytes")
    b = store.add_source(case.id, "https://example.org/2", b"same bytes")
    assert a.sha256 == b.sha256
    assert store.read_archived(a) == b"same bytes"
    store._blob_path(a.sha256).write_bytes(b"tampered")
    with pytest.raises(OsirisError):
        store.read_archived(a)


def test_history_is_kept_and_view_is_dated(store, case):
    src = store.add_source(
        case.id, "https://example.org/reg", b"r", reliability=Reliability.A
    )
    store.assert_(
        case.id,
        "alfa",
        "Company",
        "director",
        "Rossi",
        source_id=src.id,
        valid_from=date(2020, 1, 1),
        valid_to=date(2023, 6, 30),
    )
    store.assert_(
        case.id,
        "alfa",
        "Company",
        "director",
        "Bianchi",
        source_id=src.id,
        valid_from=date(2023, 7, 1),
    )
    assert len(store.history(case.id, "alfa")) == 2
    assert [
        a.value for a in store.view(case.id, "alfa", date(2022, 1, 1))["director"]
    ] == ["Rossi"]
    assert [
        a.value for a in store.view(case.id, "alfa", date(2024, 1, 1))["director"]
    ] == ["Bianchi"]
    assert store.conflicts(case.id, "alfa", date(2024, 1, 1)) == {}


def test_discordant_sources_stay_side_by_side(store, case):
    s1 = store.add_source(case.id, "https://example.org/a", b"a")
    s2 = store.add_source(case.id, "https://example.org/b", b"b")
    store.assert_(
        case.id, "alfa", "Company", "seat", "Roma", source_id=s1.id, confidence=0.9
    )
    store.assert_(
        case.id, "alfa", "Company", "seat", "Milano", source_id=s2.id, confidence=0.5
    )
    rows = store.conflicts(case.id, "alfa")["seat"]
    assert [r.value for r in rows] == ["Roma", "Milano"]


def test_closed_case_refuses_collection(store, case):
    store.close_case(case.id)
    with pytest.raises(CaseNotCollectable):
        store.add_source(case.id, "https://example.org/x", b"x")
    with pytest.raises(CaseNotCollectable):
        store.log_query(case.id, "opencorporates", "Alfa")


def test_purge_removes_data_and_blobs_but_keeps_audit(store, case):
    other = store.open_case("Gamma", PURPOSE, FUTURE)
    src = store.add_source(case.id, "https://example.org/x", b"only here")
    shared = store.add_source(case.id, "https://example.org/y", b"shared")
    store.add_source(other.id, "https://example.org/y", b"shared")
    store.assert_(case.id, "alfa", "Company", "name", "Alfa", source_id=src.id)
    assert store.purge_case(case.id) == 1
    assert store.history(case.id, "alfa") == []
    assert not store._blob_path(src.sha256).exists()
    assert store._blob_path(shared.sha256).exists()
    actions = [e.action for e in store.audit(case.id)]
    assert actions[0] == "open_case" and actions[-1] == "purge_case"


def test_expired_cases_are_purged(store, case):
    src = store.add_source(case.id, "https://example.org/x", b"x")
    store.assert_(case.id, "alfa", "Company", "name", "Alfa", source_id=src.id)
    assert store.purge_expired(today=FUTURE + timedelta(days=1)) == [case.id]
    assert store.get_case(case.id).status is CaseStatus.PURGED


def test_audit_chain_detects_tampering(store, case):
    store.log_query(case.id, "opencorporates", "Alfa S.p.A.")
    store.log_query(case.id, "gleif", "Alfa S.p.A.")
    assert store.verify_audit()
    with store.engine.begin() as c:
        c.execute(text("UPDATE osiris_audit SET target='altro' WHERE seq=2"))
    assert not store.verify_audit()


def test_collection_from_an_investigation_needs_an_open_case(store):
    with pytest.raises(CaseNotCollectable):
        store.authorize_collection("inv-1", "domain_to_whois", ["example.org"])
    case = store.open_case("Alfa", PURPOSE, FUTURE, investigation_id="inv-1")
    with pytest.raises(OsirisError):
        store.open_case("Bis", PURPOSE, FUTURE, investigation_id="inv-1")
    got = store.authorize_collection("inv-1", "domain_to_whois", ["a.org", "b.org"])
    assert got.id == case.id
    queries = [e for e in store.audit(case.id) if e.action == "query"]
    assert [(e.module, e.target) for e in queries] == [
        ("domain_to_whois", "a.org"),
        ("domain_to_whois", "b.org"),
    ]
    store.close_case(case.id)
    with pytest.raises(CaseNotCollectable):
        store.authorize_collection("inv-1", "domain_to_whois", ["a.org"])
    assert len([e for e in store.audit(case.id) if e.action == "query"]) == 2


def test_store_can_ride_on_a_caller_session(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from osiris_core.models import Base

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    store = Store(session=session, archive_dir=tmp_path / "archive")
    case = store.open_case("Alfa", PURPOSE, FUTURE, investigation_id="inv-1")
    with pytest.raises(CaseNotCollectable):
        store.authorize_collection("inv-2", "m", ["x"])
    store.authorize_collection("inv-1", "m", ["x"])
    assert store.case_for_investigation("inv-1").id == case.id
    assert store.verify_audit()
    with pytest.raises(OsirisError):
        Store()


def test_a_hypothesis_is_confirmed_or_rejected_once(store, case):
    src = store.add_source(case.id, "https://example.org/reg", b"r")
    same = store.assert_(
        case.id,
        "organization:Alfa",
        "Organization",
        "rel:POSSIBLY_SAME_AS",
        "organization:Alfa S.p.A.",
        source_id=src.id,
        kind=Kind.HYPOTHESIS,
    )
    other = store.assert_(
        case.id,
        "organization:Alfa",
        "Organization",
        "rel:TENDERED_IN",
        "tender:1-2025",
        source_id=src.id,
        kind=Kind.HYPOTHESIS,
    )
    fact = store.assert_(
        case.id, "organization:Alfa", "Organization", "name", "Alfa", source_id=src.id
    )
    assert store.stats(case.id)["pending"] == 2

    store.review_hypothesis(case.id, same.id, confirmed=True, note="stesso LEI")
    store.review_hypothesis(case.id, other.id, confirmed=False, note="omonimia")

    assert store.stats(case.id)["pending"] == 0
    assert store.hypotheses(case.id, pending_only=True) == []
    reviewed = {h.id: h for h in store.hypotheses(case.id)}
    assert reviewed[same.id].review == "confirmed"
    assert reviewed[other.id].review == "rejected"
    assert reviewed[other.id].review_note == "omonimia"
    inferences = [
        a
        for a in store.history(case.id, "organization:Alfa")
        if a.kind is Kind.INFERENCE
    ]
    assert [(a.prop, a.value, a.derived_from) for a in inferences] == [
        ("rel:SAME_AS", "organization:Alfa S.p.A.", [same.id])
    ]
    assert inferences[0].confidence == 0.9
    actions = [e.action for e in store.audit(case.id)]
    assert actions[-2:] == ["confirm_hypothesis", "reject_hypothesis"]
    for target in (same.id, fact.id, "missing"):
        with pytest.raises(OsirisError):
            store.review_hypothesis(case.id, target, confirmed=True)
    store.close_case(case.id)
    with pytest.raises(CaseNotCollectable):
        store.review_hypothesis(case.id, other.id, confirmed=True)


def test_a_source_is_rated_and_assertions_are_searched(store, case):
    src = store.add_source(
        case.id, "https://example.org/reg", b"r", publisher="Registro"
    )
    store.assert_(
        case.id,
        "organization:Alfa",
        "Organization",
        "seat",
        "Roma",
        source_id=src.id,
        note="p. 3: «sede in Roma»",
    )

    rated = store.rate_source(case.id, src.id, Reliability.B)

    assert rated.reliability is Reliability.B
    assert store.audit(case.id)[-1].target == "Registro: F → B"
    with pytest.raises(OsirisError):
        store.rate_source(case.id, "missing", Reliability.A)
    assert [a.value for a in store.search(case.id, "ROMA")] == ["Roma"]
    assert [a.value for a in store.search(case.id, "alfa")] == ["Roma"]
    assert store.search(case.id, "sede in") != []
    assert store.search(case.id, "x") == [] and store.search(case.id, "milano") == []


def test_a_watch_reports_what_a_recheck_added(store, case):
    src = store.add_source(case.id, "https://example.org/rdap", b"r")
    watch = store.add_watch(case.id, "sketch-1", "domain_to_registration", "alfa.it")
    with pytest.raises(OsirisError):
        store.add_watch(case.id, "sketch-1", "domain_to_registration", " alfa.it ")
    with pytest.raises(OsirisError):
        store.add_watch(case.id, "sketch-1", "", "alfa.it")

    # first run: the baseline, nothing is reported
    before = store.triples(case.id)
    store.assert_(
        case.id,
        "domain:alfa.it",
        "Domain",
        "expires_on",
        "2027-01-01",
        source_id=src.id,
    )
    assert store.record_watch_run(watch.id, before) == []

    # same data again: no change
    before = store.triples(case.id)
    store.assert_(
        case.id,
        "domain:alfa.it",
        "Domain",
        "expires_on",
        "2027-01-01",
        source_id=src.id,
    )
    assert store.record_watch_run(watch.id, before) == []
    assert store.watches(case.id)[0].changed_at is None

    # a new value: reported and logged
    before = store.triples(case.id)
    store.assert_(
        case.id,
        "domain:alfa.it",
        "Domain",
        "registrar",
        "Nuovo S.r.l.",
        source_id=src.id,
    )
    changes = store.record_watch_run(watch.id, before)
    assert changes == [
        {"entity": "domain:alfa.it", "prop": "registrar", "value": "Nuovo S.r.l."}
    ]
    seen = store.watches(case.id)[0]
    assert seen.changed_at is not None and seen.last_changes == changes
    assert store.audit(case.id)[-1].action == "watch_change"

    # a failed run keeps the last known changes and records the error
    assert (
        store.record_watch_run(watch.id, store.triples(case.id), error="timeout") == []
    )
    seen = store.watches(case.id)[0]
    assert seen.last_error == "timeout" and seen.last_changes == changes

    store.remove_watch(case.id, watch.id)
    assert store.watches(case.id) == []
    with pytest.raises(OsirisError):
        store.remove_watch(case.id, watch.id)


def test_a_closed_case_takes_no_watch_and_a_purge_removes_them(store, case):
    store.add_watch(case.id, "sketch-1", "domain_to_registration", "alfa.it")
    store.close_case(case.id)
    with pytest.raises(CaseNotCollectable):
        store.add_watch(case.id, "sketch-1", "domain_to_archive", "alfa.it")

    store.purge_case(case.id)

    assert store.watches() == []
