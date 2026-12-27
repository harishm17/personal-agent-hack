import asyncio

from signoff.obs import tools


def test_a_row_has_the_agreed_keys_and_a_short_job():
    r = tools._row("X", "Four word job here", 3, "things", "detail.", "/api/x", True, "live")
    assert set(r) == {"tool", "job", "number", "unit", "headline", "detail", "source", "ok", "live", "agrees", "basis"} and r["ok"] is True and r["live"] is True and r["agrees"] is None
    try:
        tools._row("X", "this job has far too many words", 1, "u", "d", "s", True, "b")
    except AssertionError:
        pass
    else:
        raise AssertionError("a job of more than five words was accepted")


def test_firedrill_numbers_come_from_the_saved_reports():
    fd = tools._firedrill()
    assert [c["folder"] for c in fd["campaigns"]] == ["campaign1", "campaign2"] and {c["run_on"] for c in fd["campaigns"]} == {"2026-11-20"}
    assert all(len(c["id"]) == 36 for c in fd["campaigns"])
    assert any("Holds the sheet" in c["scores"] or "Names who can make the change" in c["scores"] for c in fd["campaigns"])


def test_a_tool_without_a_real_call_is_absent_not_invented(monkeypatch):
    async def fake_get(app, path):
        if path == "/api/state":
            return {"sheet": {"id": "s"}, "version": 1, "lines": [{"line_id": "L1", "candidates": [], "need": "n"}], "readers": {"readers": []}, "two_readers": {}}
        return None
    monkeypatch.setattr(tools, "_get", fake_get)
    monkeypatch.setattr(tools, "_sql_parts", lambda line_id: {"singlestore_error": "down", "airbyte_error": "down"})
    monkeypatch.setattr(tools.obs, "stats", {"delivered": 0})
    monkeypatch.setattr(tools, "_firedrill", lambda: None)
    out = asyncio.run(tools.build(object()))
    assert out["tools"] == [] and {a["tool"] for a in out["absent"]} >= {"SingleStore", "Airbyte", "Statsig", "Amplitude", "Senso", "Persona", "Cognee"}


def test_the_database_is_not_tried_when_it_is_not_configured(monkeypatch):
    monkeypatch.setattr(tools.config, "have", lambda name: False)
    monkeypatch.setattr(tools, "_sql_parts_now", lambda line_id: (_ for _ in ()).throw(AssertionError("tried")))
    assert tools._sql_parts(None)["singlestore_error"] == "not configured"


def test_every_row_says_what_its_number_counts():
    r = tools._row("SingleStore", "Candidates inside, in SQL", 8, "candidates pass the limits in one SQL statement", "d", "/api/x", True, "b")
    assert r["headline"] == "8 candidates pass the limits in one SQL statement"
    src = open(tools.__file__).read()
    for bare in ('"rows delivered"', '"candidates inside the limits"', '"sentences checked"', '"datasets",', '"campaigns run"'):
        assert bare not in src, bare
