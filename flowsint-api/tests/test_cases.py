"""Contract for the case endpoints: who may open, read and close a case."""

import uuid
from datetime import date, timedelta

from flowsint_core.core.auth import create_access_token
from flowsint_core.core.models import Investigation, InvestigationUserRole, Profile
from flowsint_core.core.types import Role

PAYLOAD = {
    "title": "Alfa",
    "purpose": "Verificare la catena di controllo della società Alfa.",
    "retain_until": str(date.today() + timedelta(days=30)),
}


def _seed(db_session, roles=(Role.OWNER,)):
    user = Profile(
        id=uuid.uuid4(), email=f"{uuid.uuid4()}@example.com", hashed_password="x"
    )
    investigation = Investigation(id=uuid.uuid4(), name="Alfa", owner_id=user.id)
    db_session.add_all([user, investigation])
    if roles:
        db_session.add(
            InvestigationUserRole(
                user_id=user.id, investigation_id=investigation.id, roles=list(roles)
            )
        )
    db_session.commit()
    headers = {"Authorization": f"Bearer {create_access_token({'sub': user.email})}"}
    return headers, f"/api/cases/by-investigation/{investigation.id}"


def test_an_investigation_starts_without_a_case(client, db_session):
    headers, url = _seed(db_session)

    res = client.get(url, headers=headers)

    assert res.status_code == 200
    assert res.json() is None


def test_open_read_close_and_audit(client, db_session):
    headers, url = _seed(db_session)

    opened = client.post(url, json=PAYLOAD, headers=headers)
    assert opened.status_code == 200
    case = opened.json()
    assert case["status"] == "open" and case["collectable"] is True
    assert client.get(url, headers=headers).json()["id"] == case["id"]

    assert client.post(url, json=PAYLOAD, headers=headers).status_code == 422

    closed = client.post(f"/api/cases/{case['id']}/close", headers=headers)
    assert closed.json()["status"] == "closed"
    assert closed.json()["collectable"] is False

    audit = client.get(f"/api/cases/{case['id']}/audit", headers=headers).json()
    assert [e["action"] for e in audit] == ["open_case", "close_case"]


def test_a_vague_purpose_or_a_past_date_is_rejected(client, db_session):
    headers, url = _seed(db_session)

    vague = client.post(url, json={**PAYLOAD, "purpose": "vedere"}, headers=headers)
    past = client.post(
        url, json={**PAYLOAD, "retain_until": str(date.today())}, headers=headers
    )

    assert vague.status_code == 422
    assert past.status_code == 422


def test_a_viewer_reads_but_does_not_open(client, db_session):
    headers, url = _seed(db_session, roles=(Role.VIEWER,))

    assert client.get(url, headers=headers).status_code == 200
    assert client.post(url, json=PAYLOAD, headers=headers).status_code == 403


def test_a_stranger_sees_nothing(client, db_session):
    owner_headers, url = _seed(db_session)
    case = client.post(url, json=PAYLOAD, headers=owner_headers).json()
    stranger_headers, _ = _seed(db_session)

    assert client.get(url, headers=stranger_headers).status_code == 403
    assert (
        client.get(
            f"/api/cases/{case['id']}/audit", headers=stranger_headers
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/cases/{case['id']}/close", headers=stranger_headers
        ).status_code
        == 403
    )


def test_assertions_are_read_with_their_source(client, db_session):
    from osiris_core import Store

    headers, url = _seed(db_session)
    case = client.post(url, json=PAYLOAD, headers=headers).json()
    store = Store(session=db_session)
    src = store.add_source(case["id"], "https://example.org/reg", publisher="registro")
    store.assert_(
        case["id"], "company:alfa", "Company", "name", "Alfa", source_id=src.id
    )

    rows = client.get(
        f"/api/cases/{case['id']}/assertions",
        params={"entity_id": "company:alfa"},
        headers=headers,
    ).json()
    stats = client.get(url, headers=headers).json()

    assert [(r["prop"], r["value"], r["kind"]) for r in rows] == [
        ("name", "Alfa", "fact")
    ]
    assert rows[0]["source_url"] == "https://example.org/reg"
    assert rows[0]["schema_name"] == "Company"
    assert (stats["n_assertions"], stats["n_entities"], stats["n_sources"]) == (1, 1, 1)


TEXT = b"La Alfa Costruzioni S.p.A. usa alfa-costruzioni.it dal 12 marzo 2024."


def _with_sketch(client, db_session):
    from flowsint_core.core.models import Sketch

    headers, url = _seed(db_session)
    case = client.post(url, json=PAYLOAD, headers=headers).json()
    sketch = Sketch(
        id=uuid.uuid4(), title="Board", investigation_id=uuid.UUID(url.split("/")[-1])
    )
    db_session.add(sketch)
    db_session.commit()
    return headers, case, str(sketch.id)


def test_a_document_is_archived_and_its_mentions_recorded(
    client, db_session, monkeypatch
):
    from unittest.mock import MagicMock

    graph = MagicMock()
    monkeypatch.setattr("app.api.routes.cases.get_sketch_graph", lambda _id: graph)
    headers, case, sketch_id = _with_sketch(client, db_session)

    res = client.post(
        f"/api/cases/{case['id']}/documents",
        files={"file": ("verbale.txt", TEXT, "text/plain")},
        data={"sketch_id": sketch_id},
        headers=headers,
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["counts"] == {"organization": 1, "domain": 1, "date": 1}
    assert body["in_graph"] is True and len(body["sha256"]) == 64
    assert graph.create_node_from_flowsint_type.call_count == 3
    rows = client.get(
        f"/api/cases/{case['id']}/assertions",
        params={"entity_id": "organization:Alfa Costruzioni S.p.A."},
        headers=headers,
    ).json()
    assert [(r["prop"], r["value"]) for r in rows] == [("mentioned_in", "verbale.txt")]
    assert rows[0]["source_url"] == "upload:verbale.txt"


def test_document_upload_refusals(client, db_session):
    headers, case, _ = _with_sketch(client, db_session)
    url = f"/api/cases/{case['id']}/documents"
    stranger, _ = _seed(db_session)

    wrong_type = client.post(url, files={"file": ("a.exe", b"x")}, headers=headers)
    other_sketch = client.post(
        url,
        files={"file": ("a.txt", TEXT)},
        data={"sketch_id": str(uuid.uuid4())},
        headers=headers,
    )
    forbidden = client.post(url, files={"file": ("a.txt", TEXT)}, headers=stranger)
    client.post(f"/api/cases/{case['id']}/close", headers=headers)
    closed = client.post(url, files={"file": ("a.txt", TEXT)}, headers=headers)

    assert wrong_type.status_code == 415
    assert other_sketch.status_code == 404
    assert forbidden.status_code == 403
    assert closed.status_code == 409


def test_the_report_downloads_as_a_word_file(client, db_session):
    import io
    import zipfile

    headers, case, _ = _with_sketch(client, db_session)
    client.post(
        f"/api/cases/{case['id']}/documents",
        files={"file": ("verbale.txt", TEXT)},
        headers=headers,
    )
    stranger, _ = _seed(db_session)

    res = client.get(f"/api/cases/{case['id']}/report", headers=headers)

    assert res.status_code == 200
    assert res.headers["content-type"].endswith("wordprocessingml.document")
    with zipfile.ZipFile(io.BytesIO(res.content)) as archive:
        document = archive.read("word/document.xml").decode()
        notes = archive.read("word/footnotes.xml").decode()
    assert "Alfa Costruzioni S.p.A." in document
    assert "verbale.txt" in notes
    assert (
        client.get(f"/api/cases/{case['id']}/report", headers=stranger).status_code
        == 403
    )


def test_hypotheses_are_listed_and_reviewed(client, db_session):
    from osiris_core import Kind, Store

    headers, url = _seed(db_session)
    case = client.post(url, json=PAYLOAD, headers=headers).json()
    store = Store(session=db_session)
    src = store.add_source(case["id"], "https://example.org/reg", publisher="GLEIF")
    hyp = store.assert_(
        case["id"],
        "organization:Alfa",
        "Organization",
        "rel:POSSIBLY_SAME_AS",
        "organization:Alfa S.p.A.",
        source_id=src.id,
        kind=Kind.HYPOTHESIS,
    )
    base = f"/api/cases/{case['id']}/hypotheses"
    viewer, _ = _seed(db_session)

    listed = client.get(base, params={"pending_only": True}, headers=headers).json()
    assert [(h["value"], h["source_publisher"]) for h in listed] == [
        ("organization:Alfa S.p.A.", "GLEIF")
    ]
    assert client.get(url, headers=headers).json()["n_pending"] == 1
    assert (
        client.post(
            f"{base}/{hyp.id}/review", json={"confirmed": True}, headers=viewer
        ).status_code
        == 403
    )

    done = client.post(
        f"{base}/{hyp.id}/review",
        json={"confirmed": True, "note": "stesso LEI"},
        headers=headers,
    )
    assert done.status_code == 200 and done.json()["review"] == "confirmed"
    assert done.json()["graph_changes"] == 0  # no sketch in this investigation
    again = client.post(
        f"{base}/{hyp.id}/review", json={"confirmed": False}, headers=headers
    )
    assert again.status_code == 422
    assert client.get(base, params={"pending_only": True}, headers=headers).json() == []
    assert client.get(url, headers=headers).json()["n_pending"] == 0
    history = client.get(
        f"/api/cases/{case['id']}/assertions",
        params={"entity_id": "organization:Alfa"},
        headers=headers,
    ).json()
    assert ("rel:SAME_AS", "inference") in [(h["prop"], h["kind"]) for h in history]


def test_the_timeline_lists_dated_assertions_in_order(client, db_session):
    headers, case, _ = _with_sketch(client, db_session)
    client.post(
        f"/api/cases/{case['id']}/documents",
        files={"file": ("verbale.txt", TEXT + b" Poi il 01/02/2023.")},
        headers=headers,
    )
    stranger, _ = _seed(db_session)

    res = client.get(f"/api/cases/{case['id']}/timeline", headers=headers)

    assert res.status_code == 200
    assert [(e["day"], e["what"], e["entity_id"]) for e in res.json()] == [
        ("2023-02-01", "data citata", "file:verbale.txt"),
        ("2024-03-12", "data citata", "file:verbale.txt"),
    ]
    assert res.json()[0]["source"] == "documento caricato"
    assert (
        client.get(f"/api/cases/{case['id']}/timeline", headers=stranger).status_code
        == 403
    )


def test_sources_are_listed_rated_and_the_rating_is_logged(client, db_session):
    headers, case, _ = _with_sketch(client, db_session)
    client.post(
        f"/api/cases/{case['id']}/documents",
        files={"file": ("verbale.txt", TEXT)},
        headers=headers,
    )
    base = f"/api/cases/{case['id']}/sources"
    stranger, _ = _seed(db_session)

    listed = client.get(base, headers=headers).json()
    assert [(s["url"], s["reliability"]) for s in listed] == [
        ("upload:verbale.txt", "F")
    ]
    rated = client.post(
        f"{base}/{listed[0]['id']}/reliability",
        json={"reliability": "B"},
        headers=headers,
    )
    assert rated.status_code == 200 and rated.json()["reliability"] == "B"
    bad = client.post(
        f"{base}/{listed[0]['id']}/reliability",
        json={"reliability": "Z"},
        headers=headers,
    )
    assert bad.status_code == 422
    assert (
        client.post(
            f"{base}/missing/reliability", json={"reliability": "A"}, headers=headers
        ).status_code
        == 404
    )
    assert client.get(base, headers=stranger).status_code == 403
    audit = client.get(f"/api/cases/{case['id']}/audit", headers=headers).json()
    assert audit[-1]["action"] == "rate_source"
    assert audit[-1]["target"] == "documento caricato: F → B"


def test_search_looks_in_assertions_and_in_archived_text(client, db_session):
    headers, case, _ = _with_sketch(client, db_session)
    client.post(
        f"/api/cases/{case['id']}/documents",
        files={
            "file": (
                "verbale.txt",
                TEXT
                + b" "
                + b"parole di riempimento " * 12
                + b"Clausola riservata al punto 7.",
            )
        },
        headers=headers,
    )
    url = f"/api/cases/{case['id']}/search"

    found = client.get(url, params={"q": "alfa costruzioni"}, headers=headers).json()
    assert {a["entity_id"] for a in found["assertions"]} >= {
        "organization:Alfa Costruzioni S.p.A."
    }
    only_text = client.get(
        url, params={"q": "CLAUSOLA riservata"}, headers=headers
    ).json()
    assert only_text["assertions"] == []
    assert [(p["source"], p["page"]) for p in only_text["passages"]] == [
        ("documento caricato", 1)
    ]
    assert "punto 7" in only_text["passages"][0]["snippet"]
    empty = client.get(url, params={"q": "x"}, headers=headers).json()
    assert empty == {"assertions": [], "passages": []}


def test_watches_are_added_listed_run_and_removed(client, db_session, monkeypatch):
    from unittest.mock import MagicMock

    from flowsint_core.core.celery import celery

    sent = MagicMock(return_value=MagicMock(id="task-1"))
    monkeypatch.setattr(celery, "send_task", sent)
    headers, case, sketch_id = _with_sketch(client, db_session)
    base = f"/api/cases/{case['id']}/watches"
    body = {
        "sketch_id": sketch_id,
        "module": "domain_to_registration",
        "target": "alfa.it",
    }
    stranger, _ = _seed(db_session)

    added = client.post(base, json=body, headers=headers)
    assert added.status_code == 200, added.text
    watch = added.json()
    assert watch["target"] == "alfa.it" and watch["last_run_at"] is None
    assert client.post(base, json=body, headers=headers).status_code == 422
    assert (
        client.post(
            base, json={**body, "sketch_id": str(uuid.uuid4())}, headers=headers
        ).status_code
        == 404
    )
    assert client.get(base, headers=stranger).status_code == 403
    assert [w["id"] for w in client.get(base, headers=headers).json()] == [watch["id"]]

    ran = client.post(f"{base}/{watch['id']}/run", headers=headers)
    assert ran.status_code == 202 and ran.json() == {"id": "task-1"}
    sent.assert_called_once_with("osiris_run_watch", args=[watch["id"]])
    assert client.post(f"{base}/missing/run", headers=headers).status_code == 404

    assert client.delete(f"{base}/{watch['id']}", headers=headers).status_code == 204
    assert client.get(base, headers=headers).json() == []
    assert client.delete(f"{base}/{watch['id']}", headers=headers).status_code == 404


def test_the_assistant_is_asked_in_the_background_and_read_later(
    client, db_session, monkeypatch
):
    from unittest.mock import MagicMock

    from flowsint_core.core.celery import celery

    headers, url = _seed(db_session)
    case = client.post(url, json=PAYLOAD, headers=headers).json()
    stranger, _ = _seed(db_session)
    base = f"/api/cases/{case['id']}/assistant"
    monkeypatch.setattr(celery, "send_task", MagicMock(return_value=MagicMock(id="t1")))
    pending = MagicMock()
    pending.ready.return_value = False
    done = MagicMock()
    done.ready.return_value = True
    done.failed.return_value = False
    done.result = {"model": "m", "observations": [], "discarded": 2}
    states = iter([pending, done])
    monkeypatch.setattr(celery, "AsyncResult", lambda _id: next(states))

    assert client.post(base, headers=stranger).status_code == 403
    asked = client.post(base, headers=headers)
    assert asked.status_code == 202 and asked.json() == {"id": "t1"}
    celery.send_task.assert_called_once_with("osiris_advise", args=[case["id"]])
    assert client.get(f"{base}/t1", headers=headers).json() == {"ready": False}
    assert client.get(f"{base}/t1", headers=headers).json() == {
        "ready": True,
        "model": "m",
        "observations": [],
        "discarded": 2,
    }
