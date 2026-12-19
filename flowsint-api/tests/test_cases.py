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
