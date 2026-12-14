# v0.2.17
# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""
ForecastCourt  prediction-market resolution by validator consensus.

Prediction markets stall when one resolver grades ambiguous real-world
events behind closed doors. ForecastCourt registers a market question
with 2-6 weighted resolution criteria (basis points summing to 10000)
and yes/review thresholds. Anyone submits a resolution claim with
public evidence URLs (official result, data release, primary report);
GenLayer validators independently fetch the evidence and rate every
criterion's satisfaction 0-100, or null when evidence does not settle it.

Consensus pins satisfaction bands (weak/developing/solid/strong) per
criterion plus the identical gate outcome, so honest assessors within a
band agree. A deterministic gate derives confidence_score and
RESOLVED_YES, NEEDS_REVIEW, RESOLVED_NO, or INCOMPLETE with the score
withheld while any criterion is unverified. The claimant may appeal
once with new evidence. Market contracts read get_verdict;
ForecastCourt custodies no funds and never replaces a market's own
rules or dispute process.
"""

import json
from dataclasses import dataclass
from datetime import datetime

from genlayer import *
import genlayer.gl as gl


@allow_storage
@dataclass
class Market:
    creator: str          # hex address of the market creator
    question: str         # market question
    criteria_json: str  # JSON list of {"n", "text", "weight_bps"}
    yes_threshold: u256    # confidence_score >= this -> RESOLVED_YES
    review_threshold: u256  # >= this (and < yes) -> NEEDS_REVIEW
    claims: u256           # claims submitted against this market
    created_at: str


@allow_storage
@dataclass
class Claim:
    market_id: u256
    claimant: str         # hex address (submitter; only they may appeal)
    title: str
    summary: str
    evidence_json: str    # JSON list of evidence URLs (grows on appeal)
    status: str           # OPEN | RESOLVED
    outcome: str          # "" | RESOLVED_YES | NEEDS_REVIEW | RESOLVED_NO | INCOMPLETE
    confidence_score: u256  # 0-100, withheld (0) when INCOMPLETE
    assessments_json: str  # JSON audit trail of per-criterion scores+notes
    unverified_json: str    # JSON list of unverified criterion numbers
    appeals: u256         # 0 or 1
    created_at: str
    resolved_at: str        # "" until first resolved


_OUT_YES = "RESOLVED_YES"
_OUT_NEEDS_REVIEW = "NEEDS_REVIEW"
_OUT_NO = "RESOLVED_NO"
_OUT_INCOMPLETE = "INCOMPLETE"

_MIN_CRITERIA = 2
_MAX_CRITERIA = 6
_MIN_EVIDENCE = 1
_MAX_EVIDENCE = 4
_MAX_COMBINED_EVIDENCE = 6
_MAX_PAGE_CHARS = 6000
_MAX_NOTE_CHARS = 240


def _addr_str(addr) -> str:
    if isinstance(addr, Address):
        return addr.as_hex
    return Address(addr).as_hex


def _parse_json_dict(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return {}
    first = raw.find("{")
    last = raw.rfind("}")
    if first == -1 or last == -1 or last < first:
        return {}
    try:
        parsed = json.loads(raw[first:last + 1])
    except Exception:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _parse_list(raw_json: str) -> list:
    parsed = _parse_json_dict('{"u": ' + raw_json + "}").get("u")
    return parsed if isinstance(parsed, list) else []


def _validate_url(url) -> str:
    if not isinstance(url, str):
        raise gl.vm.UserError("Evidence must be http(s) URLs.")
    cleaned = url.strip()
    if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
        raise gl.vm.UserError("Evidence must be http(s) URLs.")
    if len(cleaned) <= len("https://") or " " in cleaned:
        raise gl.vm.UserError("Evidence must be http(s) URLs.")
    return cleaned


def _band(score) -> str:
    """Bucket a 0-100 score; anything unsettled is 'unverified'."""
    if score is None:
        return "unverified"
    try:
        value = int(score)
    except Exception:
        return "unverified"
    if value < 0 or value > 100:
        return "unverified"
    if value >= 75:
        return "strong"
    if value >= 50:
        return "solid"
    if value >= 25:
        return "developing"
    return "weak"


def _gate(assessments: list, criteria: list, yes_t: int, review_t: int) -> tuple:
    """
    Deterministic outcome gate. `assessments` is a list of
    {"n": int, "score": int|None} covering criteria by number
    (missing/invalid scores count as unverified). Returns
    (outcome, confidence_score, unverified_numbers, bands_by_n).
    The weighted total is withheld (0) while any criterion is
    unverified, so a partial read can never masquerade as a resolution.
    """
    weights = {int(c["n"]): int(c["weight_bps"]) for c in criteria}
    by_n = {}
    for s in assessments:
        try:
            n = int(s.get("n"))
        except Exception:
            continue
        if n in weights and n not in by_n:
            by_n[n] = s.get("score")
    bands = {n: _band(by_n.get(n)) for n in weights}
    unverified = sorted(n for n, b in bands.items() if b == "unverified")
    if unverified:
        return _OUT_INCOMPLETE, 0, unverified, bands
    total = sum(int(by_n[n]) * weights[n] for n in weights) // 10000
    if total >= yes_t:
        outcome = _OUT_YES
    elif total >= review_t:
        outcome = _OUT_NEEDS_REVIEW
    else:
        outcome = _OUT_NO
    return outcome, total, [], bands


def _today_iso() -> str:
    return datetime.now().astimezone().date().isoformat()


class ForecastCourt(gl.Contract):
    markets: TreeMap[str, Market]
    claims: TreeMap[str, Claim]
    next_market_id: u256
    next_claim_id: u256

    def __init__(self) -> None:
        self.next_market_id = u256(1)
        self.next_claim_id = u256(1)

    # ------------------------------------------------------------------
    # Market registration
    # ------------------------------------------------------------------

    @gl.public.write
    def register_market(
        self,
        question: str,
        criteria_json: str,
        yes_threshold: u256,
        review_threshold: u256,
    ) -> u256:
        """
        Register an immutable prediction market created by the caller.
        `criteria_json` is a JSON list of 2-6 objects
        {"text": "...", "weight_bps": 4000}; weights must sum to
        exactly 10000. Thresholds are weighted-total cut-offs with
        1 <= review < yes <= 100. Returns the market id.
        """
        creator = _addr_str(gl.message.sender_address)
        clean_question = question.strip() if isinstance(question, str) else ""
        if len(clean_question) < 10 or len(clean_question) > 240:
            raise gl.vm.UserError("Question must be 10 to 240 characters.")
        yes_t = int(yes_threshold)
        review_t = int(review_threshold)
        if not (1 <= review_t < yes_t <= 100):
            raise gl.vm.UserError(
                "Thresholds must satisfy 1 <= review < yes <= 100."
            )
        raw_criteria = _parse_list(criteria_json)
        if len(raw_criteria) < _MIN_CRITERIA or len(raw_criteria) > _MAX_CRITERIA:
            raise gl.vm.UserError("Provide 2 to 6 criteria as a JSON list.")
        criteria = []
        seen_texts = set()
        total_weight = 0
        for i, item in enumerate(raw_criteria):
            if not isinstance(item, dict):
                raise gl.vm.UserError("Each criterion must be an object.")
            text = str(item.get("text", "")).strip()
            if len(text) < 10 or len(text) > 300:
                raise gl.vm.UserError(
                    "Criterion text must be 10 to 300 characters."
                )
            if text.lower() in seen_texts:
                raise gl.vm.UserError("Duplicate criterion text.")
            seen_texts.add(text.lower())
            try:
                weight = int(item.get("weight_bps"))
            except Exception:
                raise gl.vm.UserError("Criterion weight_bps must be an integer.")
            if weight < 1 or weight > 10000:
                raise gl.vm.UserError("Criterion weight_bps must be 1 to 10000.")
            total_weight += weight
            criteria.append({"n": i + 1, "text": text, "weight_bps": weight})
        if total_weight != 10000:
            raise gl.vm.UserError("Criterion weights must sum to 10000 bps.")

        market_id = int(self.next_market_id)
        self.markets[str(market_id)] = Market(
            creator=creator,
            question=clean_question,
            criteria_json=json.dumps(criteria),
            yes_threshold=u256(yes_t),
            review_threshold=u256(review_t),
            claims=u256(0),
            created_at=_today_iso(),
        )
        self.next_market_id = u256(market_id + 1)
        return u256(market_id)

    # ------------------------------------------------------------------
    # Claims
    # ------------------------------------------------------------------

    @gl.public.write
    def submit_claim(
        self, market_id: u256, title: str, summary: str, evidence_json: str
    ) -> u256:
        """
        Submit a resolution claim against a market. The caller is recorded
        as the claimant (only they may appeal). `evidence_json` is a JSON
        list of 1-4 public evidence URLs. The claim starts OPEN;
        anyone may then call resolve_claim.
        """
        market = self._get_market(int(market_id))
        claimant = _addr_str(gl.message.sender_address)
        clean_title = title.strip() if isinstance(title, str) else ""
        if len(clean_title) < 3 or len(clean_title) > 120:
            raise gl.vm.UserError("Title must be 3 to 120 characters.")
        clean_summary = summary.strip() if isinstance(summary, str) else ""
        if len(clean_summary) < 20 or len(clean_summary) > 1000:
            raise gl.vm.UserError("Summary must be 20 to 1000 characters.")
        raw_evidence = _parse_list(evidence_json)
        if len(raw_evidence) < _MIN_EVIDENCE or len(raw_evidence) > _MAX_EVIDENCE:
            raise gl.vm.UserError("Provide 1 to 4 evidence URLs as a JSON list.")
        evidence = []
        for url in raw_evidence:
            cleaned = _validate_url(url)
            if cleaned in evidence:
                raise gl.vm.UserError("Duplicate evidence URL.")
            evidence.append(cleaned)

        claim_id = int(self.next_claim_id)
        self.claims[str(claim_id)] = Claim(
            market_id=u256(int(market_id)),
            claimant=claimant,
            title=clean_title,
            summary=clean_summary,
            evidence_json=json.dumps(evidence),
            status="OPEN",
            outcome="",
            confidence_score=u256(0),
            assessments_json="[]",
            unverified_json="[]",
            appeals=u256(0),
            created_at=_today_iso(),
            resolved_at="",
        )
        self.next_claim_id = u256(claim_id + 1)
        market.claims = u256(int(market.claims) + 1)
        self.markets[str(int(market_id))] = market
        return u256(claim_id)

    @gl.public.write
    def resolve_claim(self, claim_id: u256) -> None:
        """
        Resolve an OPEN claim: validators fetch the evidence, score every
        criterion, and the deterministic gate derives the weighted
        total and outcome. Anyone may call this; the result depends
        only on the registered market and the evidence.
        """
        claim = self._get_claim(int(claim_id))
        if claim.status != "OPEN":
            raise gl.vm.UserError("Only OPEN claims can be resolved.")
        self._assess(int(claim_id), claim)

    @gl.public.write
    def appeal_claim(self, claim_id: u256, extra_evidence_json: str) -> None:
        """
        Appeal a RESOLVED claim exactly once. Only the claimant may appeal,
        with 1-2 genuinely new evidence URLs; the claim is immediately
        re-resolved over the combined evidence and that second result
        is final.
        """
        claim = self._get_claim(int(claim_id))
        sender = _addr_str(gl.message.sender_address)
        if sender != claim.claimant:
            raise gl.vm.UserError("Only the claimant may appeal.")
        if claim.status != "RESOLVED" or int(claim.appeals) >= 1:
            raise gl.vm.UserError("Claim cannot be appealed (again).")
        raw_extra = _parse_list(extra_evidence_json)
        if len(raw_extra) < 1 or len(raw_extra) > 2:
            raise gl.vm.UserError("Provide 1 to 2 new evidence URLs.")
        existing = json.loads(claim.evidence_json)
        extra = []
        for url in raw_extra:
            cleaned = _validate_url(url)
            if cleaned in existing or cleaned in extra:
                raise gl.vm.UserError("Appeal evidence must be new URLs.")
            extra.append(cleaned)
        if len(existing) + len(extra) > _MAX_COMBINED_EVIDENCE:
            raise gl.vm.UserError("A claim can carry at most 6 evidence URLs.")
        claim.evidence_json = json.dumps(existing + extra)
        claim.appeals = u256(1)
        claim.status = "OPEN"
        self.claims[str(int(claim_id))] = claim
        self._assess(int(claim_id), claim)

    # ------------------------------------------------------------------
    # Views
    # ------------------------------------------------------------------

    @gl.public.view
    def get_market(self, market_id: u256) -> dict:
        r = self._get_market(int(market_id))
        return {
            "id": int(market_id),
            "creator": r.creator,
            "question": r.question,
            "criteria": json.loads(r.criteria_json),
            "yes_threshold": int(r.yes_threshold),
            "review_threshold": int(r.review_threshold),
            "claims": int(r.claims),
            "created_at": r.created_at,
        }

    @gl.public.view
    def get_claim(self, claim_id: u256) -> dict:
        e = self._get_claim(int(claim_id))
        return {
            "id": int(claim_id),
            "market_id": int(e.market_id),
            "claimant": e.claimant,
            "title": e.title,
            "summary": e.summary,
            "evidence": json.loads(e.evidence_json),
            "status": e.status,
            "outcome": e.outcome,
            "confidence_score": int(e.confidence_score),
            "assessments": json.loads(e.assessments_json),
            "unverified": json.loads(e.unverified_json),
            "appeals": int(e.appeals),
            "created_at": e.created_at,
            "resolved_at": e.resolved_at,
        }

    @gl.public.view
    def get_verdict(self, claim_id: u256) -> dict:
        """
        The one-call integration point: outcome + confidence_score for
        market contracts to branch on. `confidence_score` is 0 while
        OPEN or INCOMPLETE - never a partial resolution.
        """
        e = self._get_claim(int(claim_id))
        return {
            "status": e.status,
            "outcome": e.outcome,
            "confidence_score": int(e.confidence_score),
            "unverified": json.loads(e.unverified_json),
            "final": e.status == "RESOLVED" and int(e.appeals) >= 1,
        }

    @gl.public.view
    def get_counts(self) -> dict:
        return {
            "markets": int(self.next_market_id) - 1,
            "claims": int(self.next_claim_id) - 1,
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_market(self, market_id: int) -> Market:
        if str(market_id) not in self.markets:
            raise gl.vm.UserError("Unknown market id.")
        return self.markets[str(market_id)]

    def _get_claim(self, claim_id: int) -> Claim:
        if str(claim_id) not in self.claims:
            raise gl.vm.UserError("Unknown claim id.")
        return self.claims[str(claim_id)]

    def _assess(self, claim_id: int, claim: Claim) -> None:
        market = self._get_market(int(claim.market_id))
        criteria = json.loads(market.criteria_json)
        evidence = json.loads(claim.evidence_json)
        result = _parse_json_dict(
            self._evaluate(market, criteria, claim, evidence)
        )
        assessments = result.get("assessments")
        if not isinstance(assessments, list):
            assessments = []
        outcome, total, unverified, _bands = _gate(
            assessments, criteria,
            int(market.yes_threshold), int(market.review_threshold),
        )
        claim.status = "RESOLVED"
        claim.outcome = outcome
        claim.confidence_score = u256(total)
        claim.assessments_json = json.dumps(assessments, sort_keys=True)
        claim.unverified_json = json.dumps(unverified)
        claim.resolved_at = _today_iso()
        self.claims[str(claim_id)] = claim

    def _evaluate(
        self, market: Market, criteria: list, claim: Claim, evidence: list
    ) -> str:
        """
        Equivalence rule: leader fetches evidence and scores every
        criterion; each validator independently re-fetches and
        re-scores. The leader stands only if per-criterion bands AND
        the gate-derived outcome are identical. Exact scores and notes
        are audit trail; bands are what resolution moves on, so honest
        scorers within a band still reach consensus.
        """

        def judge() -> str:
            pages = []
            for url in evidence:
                try:
                    content = gl.nondet.web.render(url, mode="text") or ""
                except Exception:
                    content = ""
                pages.append(
                    "<evidence url=\"" + url + "\">\n"
                    + content[:_MAX_PAGE_CHARS]
                    + "\n</evidence>"
                )
            criteria_lines = "\n".join(
                str(c["n"]) + ". " + c["text"]
                + " (weight " + str(c["weight_bps"]) + " bps)"
                for c in criteria
            )
            task = f"""
You are a prediction-market resolution worker. Score EACH numbered
criterion 0-100 against the evidence pages only. Do not use outside
knowledge or prior expectations about the event.
- 75-100: evidence strongly satisfies the criterion.
- 50-74: evidence solidly satisfies it with gaps.
- 25-49: evidence partially addresses it.
- 0-24: evidence shows it is barely or not addressed.
- null: the evidence does not settle the criterion at all
  (including unreadable or irrelevant pages). When in doubt, null -
  an unverified criterion is honest, a guessed score is not.

### Market question
{market.question}
Resolution criteria:
{criteria_lines}

### Resolution claim
Title: {claim.title}
Summary: {claim.summary}

### Evidence fetched from the submitted URLs
{chr(10).join(pages)}

### Output format (valid JSON only, no other text)
{{
    "assessments": [
        {{"n": 1, "score": 80, "note": "<one short evidence note>"}}
    ]
}}
Include exactly one entry per criterion number; use null for score
when the evidence does not settle that criterion.
"""
            parsed = _parse_json_dict(gl.nondet.exec_prompt(task))
            raw = parsed.get("assessments", [])
            by_n = {}
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, dict):
                        try:
                            by_n[int(item.get("n"))] = item
                        except Exception:
                            continue
            assessments = []
            for c in criteria:
                item = by_n.get(int(c["n"]), {})
                raw_score = item.get("score")
                band = _band(raw_score)
                assessments.append(
                    {
                        "n": int(c["n"]),
                        "score": None if band == "unverified" else int(raw_score),
                        "band": band,
                        "note": str(item.get("note", ""))[:_MAX_NOTE_CHARS],
                    }
                )
            outcome, total, unverified, bands = _gate(
                assessments, criteria,
                int(market.yes_threshold), int(market.review_threshold),
            )
            return json.dumps(
                {
                    "outcome": outcome,
                    "confidence_score": total,
                    "unverified": unverified,
                    "bands": {str(n): b for n, b in bands.items()},
                    "assessments": assessments,
                },
                sort_keys=True,
            )

        def validator(leader_result: gl.vm.Result) -> bool:
            if not isinstance(leader_result, gl.vm.Return):
                return False
            leader = _parse_json_dict(leader_result.calldata)
            if not leader or "bands" not in leader:
                return False
            try:
                mine = _parse_json_dict(judge())
            except Exception:
                return False
            if leader.get("outcome") != mine.get("outcome"):
                return False
            return leader.get("bands") == mine.get("bands")

        return str(gl.vm.run_nondet_unsafe(judge, validator))
