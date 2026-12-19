"""The local-model assistant: grounded prompt, and answers filtered by citation."""

import json
from datetime import date, timedelta

import pytest

from flowsint_core.core import assistant
from flowsint_core.core.assistant import AssistantError, advise, build_prompt, parse
from osiris_core import Kind, Store

PURPOSE = "Verificare la catena di controllo della società Alfa S.p.A."
ALFA = "organization:Alfa S.p.A."


@pytest.fixture
def store(tmp_path):
    return Store(f"sqlite:///{tmp_path / 'osiris.db'}", tmp_path / "archive")


@pytest.fixture
def case(store):
    case = store.open_case("Alfa", PURPOSE, date.today() + timedelta(days=30))
    src = store.add_source(case.id, "https://example.org/r", publisher="GLEIF")
    store.assert_(case.id, ALFA, "Organization", "lei", "L1", source_id=src.id)
    store.assert_(
        case.id,
        ALFA,
        "Organization",
        "rel:HAS_DIRECT_PARENT",
        "organization:Gamma GmbH",
        source_id=src.id,
    )
    gone = store.assert_(
        case.id,
        ALFA,
        "Organization",
        "rel:POSSIBLY_SAME_AS",
        "organization:Alfa Ltd",
        source_id=src.id,
        kind=Kind.HYPOTHESIS,
    )
    store.review_hypothesis(case.id, gone.id, confirmed=False)
    store.assert_(
        case.id,
        ALFA,
        "Organization",
        "rel:TENDERED_IN",
        "tender:1-2025",
        source_id=src.id,
        kind=Kind.HYPOTHESIS,
    )
    return case


def test_the_prompt_lists_numbered_assertions_without_rejected_ones(store, case):
    prompt, index, truncated = build_prompt(store, case.id)

    assert PURPOSE in prompt and not truncated
    assert sorted(index) == ["A1", "A2", "A3"]
    assert "[A1] Alfa S.p.A. — LEI: L1 (fatto)" in prompt
    assert "— controllante diretta — Gamma GmbH (fatto)" in prompt
    assert "— offerente in — 1-2025 (ipotesi)" in prompt
    assert "Alfa Ltd" not in prompt


def test_only_observations_citing_real_assertions_survive(store, case):
    _, index, _ = build_prompt(store, case.id)
    answer = json.dumps(
        {
            "osservazioni": [
                {
                    "tipo": "pista",
                    "testo": "Verificare Gamma GmbH.",
                    "rinvii": ["A2", "[a2]"],
                },
                {
                    "tipo": "lacuna",
                    "testo": "Manca la controllante ultima.",
                    "rinvii": [],
                },
                {"tipo": "pista", "testo": "Inventata.", "rinvii": ["A99"]},
                {"tipo": "strano", "testo": "Tipo ignoto.", "rinvii": ["A1"]},
                {"tipo": "pista", "testo": "", "rinvii": ["A1"]},
                "non un oggetto",
            ]
        }
    )

    kept, discarded = parse(answer, index)

    assert [(o.kind, o.text) for o in kept] == [
        ("pista", "Verificare Gamma GmbH."),
        ("pista", "Tipo ignoto."),
    ]
    assert kept[0].references == [
        {"id": "A2", "text": "Alfa S.p.A. — controllante diretta — Gamma GmbH (fatto)"}
    ]
    assert discarded == 4


def test_malformed_answers_are_errors_not_guesses(store, case):
    _, index, _ = build_prompt(store, case.id)

    for bad in ("non so", '{"altro": 1}', '{"osservazioni": "testo"}', "{rotto"):
        with pytest.raises(AssistantError):
            parse(bad, index)
    wrapped = 'Ecco: {"osservazioni": [{"testo": "Ok.", "rinvii": ["A1"]}]} fine'
    assert len(parse(wrapped, index)[0]) == 1


def test_advise_asks_the_local_model_and_logs_without_writing_assertions(
    store, case, monkeypatch
):
    monkeypatch.setenv("OSIRIS_LLM_MODEL", "modello-di-prova")
    seen = {}

    def ask(system, user, model, url):
        seen.update(system=system, user=user, model=model, url=url)
        return json.dumps(
            {
                "osservazioni": [
                    {"tipo": "lacuna", "testo": "Manca X.", "rinvii": ["A1"]},
                    {"tipo": "pista", "testo": "Senza rinvio."},
                ]
            }
        )

    before = len(store.assertions(case.id))
    advice = advise(store, case.id, ask)

    assert seen["model"] == "modello-di-prova" and seen["url"] == assistant.DEFAULT_URL
    assert "Usa solo ciò che è nell'elenco" in seen["system"]
    assert (advice.considered, advice.discarded) == (3, 1)
    assert advice.to_dict()["observations"][0]["text"] == "Manca X."
    assert len(store.assertions(case.id)) == before
    last = store.audit(case.id)[-1]
    assert (last.module, last.action) == ("assistant", "advise")
    assert last.target == "modello-di-prova: 1 osservazioni, 1 scartate"


def test_an_empty_case_and_a_silent_model_are_reported(store, monkeypatch):
    empty = store.open_case("Vuoto", PURPOSE, date.today() + timedelta(days=30))
    with pytest.raises(AssistantError, match="non ha ancora asserzioni"):
        advise(store, empty.id, lambda *a: "{}")

    class Missing:
        status_code, ok, text = 404, False, "model not found"

    monkeypatch.setattr(assistant.requests, "post", lambda *a, **k: Missing())
    with pytest.raises(AssistantError, match="ollama pull llama3.2"):
        assistant.call_ollama("s", "u", "llama3.2", "http://ollama:11434")

    def down(*a, **k):
        raise assistant.requests.ConnectionError("refused")

    monkeypatch.setattr(assistant.requests, "post", down)
    with pytest.raises(AssistantError, match="non risponde"):
        assistant.call_ollama("s", "u", "llama3.2", "http://ollama:11434")
