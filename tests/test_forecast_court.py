"""Direct-mode tests for ForecastCourt. Run: .venv/bin/python -m pytest tests/ -v"""

import json

CONTRACT = "contracts/forecast_court.py"
URL_A = "https://github.com/example/project"
URL_B = "https://demo.example.com/app"
URL_C = "https://github.com/example/project/releases"

CRITERIA = json.dumps([
    {"text": "Official source confirms the event happened", "weight_bps": 4000},
    {"text": "Event occurred before the market deadline", "weight_bps": 3000},
    {"text": "Result matches the market rules exactly", "weight_bps": 3000},
])
SUMMARY = "Official result confirms the event happened before the deadline."


def _assessments(*pairs):
    return json.dumps({"assessments": [
        {"n": n, "score": s, "note": "evidence note"} for n, s in pairs
    ]})


STRONG = _assessments((1, 90), (2, 80), (3, 85))       # total 85 -> RESOLVED_YES
SOLID = _assessments((1, 60), (2, 55), (3, 65))        # total 60 -> NEEDS_REVIEW
WEAK = _assessments((1, 20), (2, 30), (3, 10))         # total 20 -> RESOLVED_NO
PARTIAL = _assessments((1, 90), (2, None), (3, 85))    # INCOMPLETE
GARBAGE = json.dumps({"assessments": [{"n": 1, "score": "great"}]})


def setup_claim(direct_vm, direct_deploy, claimant):
    contract = direct_deploy(CONTRACT)
    rid = contract.register_market("Will the demo event happen before the deadline?", CRITERIA, 75, 50)
    assert rid == 1
    with direct_vm.prank(claimant):
        eid = contract.submit_claim(
            1, "Event happened", SUMMARY, json.dumps([URL_A, URL_B]))
    assert eid == 1
    return contract


def mock_pages(direct_vm):
    for host in (r"github\.com", r"demo\.example\.com"):
        direct_vm.mock_web(host, {
            "method": "GET", "status": 200,
            "body": "Official result: event happened before deadline per market rules.",
        })


def test_register_and_views(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    rid = contract.register_market("Will the demo event happen before the deadline?", CRITERIA, 75, 50)
    assert rid == 1
    r = contract.get_market(1)
    assert r["question"] == "Will the demo event happen before the deadline?"
    assert [c["n"] for c in r["criteria"]] == [1, 2, 3]
    assert sum(c["weight_bps"] for c in r["criteria"]) == 10000
    assert contract.get_counts() == {"markets": 1, "claims": 0}


def test_register_validation(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    with direct_vm.expect_revert("sum to 10000"):
        contract.register_market("Will the demo event happen before the deadline?", json.dumps([
            {"text": "Official source confirms the event happened", "weight_bps": 4000},
            {"text": "Event occurred before the market deadline", "weight_bps": 3000},
        ]), 75, 50)
    with direct_vm.expect_revert("review < yes"):
        contract.register_market("Will the demo event happen before the deadline?", CRITERIA, 50, 75)
    with direct_vm.expect_revert("2 to 6 criteria"):
        contract.register_market("Will the demo event happen before the deadline?", json.dumps([
            {"text": "Official source confirms the event happened", "weight_bps": 10000},
        ]), 75, 50)
    assert contract.get_counts()["markets"] == 0


def test_pass_confidence_score(direct_vm, direct_deploy, direct_bob):
    contract = setup_claim(direct_vm, direct_deploy, direct_bob)
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker", STRONG)
    contract.resolve_claim(1)
    # (90*4000 + 80*3000 + 85*3000) / 10000 = 85.5 -> floor 85
    assert contract.get_verdict(1) == {
        "status": "RESOLVED", "outcome": "RESOLVED_YES", "confidence_score": 85,
        "unverified": [], "final": False}
    assert direct_vm.run_validator() is True


def test_review_and_fail(direct_vm, direct_deploy, direct_bob):
    contract = setup_claim(direct_vm, direct_deploy, direct_bob)
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker", SOLID)
    contract.resolve_claim(1)
    r = contract.get_verdict(1)
    assert r["outcome"] == "NEEDS_REVIEW" and r["confidence_score"] == 60


def test_fail_outcome(direct_vm, direct_deploy, direct_bob):
    contract = setup_claim(direct_vm, direct_deploy, direct_bob)
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker", WEAK)
    contract.resolve_claim(1)
    r = contract.get_verdict(1)
    assert r["outcome"] == "RESOLVED_NO" and r["confidence_score"] == 20


def test_unverified_withholds_total(direct_vm, direct_deploy, direct_bob):
    contract = setup_claim(direct_vm, direct_deploy, direct_bob)
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker", PARTIAL)
    contract.resolve_claim(1)
    r = contract.get_verdict(1)
    assert r["outcome"] == "INCOMPLETE"
    assert r["confidence_score"] == 0 and r["unverified"] == [2]


def test_garbage_assessments_never_pass(direct_vm, direct_deploy, direct_bob):
    contract = setup_claim(direct_vm, direct_deploy, direct_bob)
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker", GARBAGE)
    contract.resolve_claim(1)
    r = contract.get_verdict(1)
    assert r["outcome"] == "INCOMPLETE" and r["unverified"] == [1, 2, 3]


def test_validator_band_equivalence(direct_vm, direct_deploy, direct_bob):
    # Same bands, different exact scores -> consensus holds.
    contract = setup_claim(direct_vm, direct_deploy, direct_bob)
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker", STRONG)
    contract.resolve_claim(1)
    direct_vm.clear_mocks()
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker",
                       _assessments((1, 78), (2, 99), (3, 76)))
    assert direct_vm.run_validator() is True
    # Different band on one criterion -> consensus breaks.
    direct_vm.clear_mocks()
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker",
                       _assessments((1, 90), (2, 40), (3, 85)))
    assert direct_vm.run_validator() is False


def test_appeal_once_by_claimant_only(
        direct_vm, direct_deploy, direct_alice, direct_bob):
    contract = setup_claim(direct_vm, direct_deploy, direct_bob)
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker", WEAK)
    contract.resolve_claim(1)
    assert contract.get_verdict(1)["outcome"] == "RESOLVED_NO"

    with direct_vm.prank(direct_alice):
        with direct_vm.expect_revert("Only the claimant"):
            contract.appeal_claim(1, json.dumps([URL_C]))
    direct_vm.clear_mocks()
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker", STRONG)
    with direct_vm.prank(direct_bob):
        contract.appeal_claim(1, json.dumps([URL_C]))
    r = contract.get_verdict(1)
    assert r["outcome"] == "RESOLVED_YES" and r["final"] is True
    assert contract.get_claim(1)["evidence"] == [URL_A, URL_B, URL_C]

    with direct_vm.prank(direct_bob):
        with direct_vm.expect_revert("cannot be appealed"):
            contract.appeal_claim(
                1, json.dumps(["https://github.com/example/more"]))


def test_double_resolution_rejected(direct_vm, direct_deploy, direct_bob):
    contract = setup_claim(direct_vm, direct_deploy, direct_bob)
    mock_pages(direct_vm)
    direct_vm.mock_llm(r"prediction-market resolution worker", STRONG)
    contract.resolve_claim(1)
    with direct_vm.expect_revert("Only OPEN claims"):
        contract.resolve_claim(1)
