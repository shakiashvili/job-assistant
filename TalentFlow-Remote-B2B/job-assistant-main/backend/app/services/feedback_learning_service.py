"""Real application-outcome & user-feedback learning loop for personalized job ranking adjustments."""

from dataclasses import dataclass, field
import re
from typing import Dict, Optional, Set, Tuple
from sqlmodel import Session, select
from ..db.models import ApplicationTracker, JobPosting, UserJobMatch

_STOP_TOKENS = frozenset({
    "junior", "senior", "middle", "mid", "lead", "intern", "trainee", "specialist",
    "engineer", "manager", "associate", "coordinator", "assistant", "and", "the", "for", "with",
    "სპეციალისტი", "უმცროსი", "უფროსი", "სტაჟიორი", "და", "მენეჯერი",
})


def _extract_role_tokens(title: str) -> Set[str]:
    tokens = re.split(r"[\s/&(),\-–|:]+", (title or "").lower())
    return {t for t in tokens if len(t) >= 3 and t not in _STOP_TOKENS}


@dataclass
class UserLearningSignals:
    positive_companies: Set[str] = field(default_factory=set)
    negative_companies: Set[str] = field(default_factory=set)
    positive_tokens: Dict[str, int] = field(default_factory=dict)
    negative_tokens: Dict[str, int] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return not (self.positive_companies or self.negative_companies or self.positive_tokens or self.negative_tokens)


def load_user_learning_signals(
    session: Session,
    user_id: Optional[int],
    *,
    preloaded_matches: Optional[Dict[int, UserJobMatch]] = None,
    preloaded_jobs_by_id: Optional[Dict[int, JobPosting]] = None,
) -> UserLearningSignals:
    """
    Loads compact learning signals for `user_id` from real application outcomes (Interview/Offer/Rejected)
    and explicit job dismissals (`UserJobMatch.is_ignored`). Reuses pre-fetched matches/jobs when provided
    so batch ingest stays strictly within its SQL query budget.
    """
    signals = UserLearningSignals()
    if user_id is None:
        return signals

    # 1. Explicit job dismissals / irrelevant feedback (0 extra queries when preloaded in batch ingest!)
    if preloaded_matches is not None and preloaded_jobs_by_id is not None:
        dismissed_rows = [
            (
                preloaded_jobs_by_id[jid].title,
                preloaded_jobs_by_id[jid].company,
                m.match_breakdown,
            )
            for jid, m in preloaded_matches.items()
            if m.is_ignored and jid in preloaded_jobs_by_id
        ]
    else:
        dismissed_rows = list(
            session.exec(
                select(JobPosting.title, JobPosting.company, UserJobMatch.match_breakdown)
                .join(JobPosting, JobPosting.id == UserJobMatch.job_posting_id)  # type: ignore[arg-type]
                .where(
                    UserJobMatch.user_id == user_id,
                    UserJobMatch.is_ignored == True,  # noqa: E712
                )
            ).all()
        )
    for title, company, breakdown in dismissed_rows:
        reason = str((breakdown or {}).get("dismiss_reason") or "").lower()
        if reason == "already_applied":
            continue
        comp_low = (company or "").strip().lower()
        if comp_low and reason in ("not_interested", "low_salary", "wrong_location"):
            signals.negative_companies.add(comp_low)
        for tok in _extract_role_tokens(title or ""):
            signals.negative_tokens[tok] = signals.negative_tokens.get(tok, 0) + 1

    # 2. Real tracker outcomes (Interview / Offer -> positive; Rejected -> mild negative)
    tracker_rows = session.exec(
        select(ApplicationTracker.job_title, ApplicationTracker.company_name, ApplicationTracker.status)
        .where(
            ApplicationTracker.user_id == user_id,
            ApplicationTracker.is_deleted == False,  # noqa: E712
        )
    ).all()
    for role, company, status_val in tracker_rows:
        st = (status_val or "").strip().upper()
        comp_low = (company or "").strip().lower()
        role_toks = _extract_role_tokens(role or "")
        if st in ("INTERVIEW", "OFFER", "HR_SCREENING", "HR SCREENING"):
            if comp_low:
                signals.positive_companies.add(comp_low)
            for tok in role_toks:
                signals.positive_tokens[tok] = signals.positive_tokens.get(tok, 0) + 1
        elif st == "REJECTED":
            for tok in role_toks:
                signals.negative_tokens[tok] = signals.negative_tokens.get(tok, 0) + 1

    return signals


def compute_learning_adjustment(
    signals: UserLearningSignals,
    *,
    title: str,
    company: str,
) -> Tuple[float, Optional[str]]:
    """
    Computes a bounded, explainable suitability score adjustment (`-12.0` to `+10.0`)
    derived strictly from the user's real past outcomes and dismissal feedback.
    """
    if signals.is_empty:
        return 0.0, None

    delta = 0.0
    reasons = []
    comp_low = (company or "").strip().lower()
    role_toks = _extract_role_tokens(title)

    if comp_low and comp_low in signals.positive_companies:
        delta += 6.0
        reasons.append(f"prior interview/offer traction at {company}")
    elif comp_low and comp_low in signals.negative_companies:
        delta -= 6.0
        reasons.append(f"previously dismissed listings at {company}")

    pos_hits = sum(min(2, signals.positive_tokens.get(t, 0)) for t in role_toks)
    neg_hits = sum(min(2, signals.negative_tokens.get(t, 0)) for t in role_toks)

    if pos_hits > neg_hits:
        boost = min(4.0, float(pos_hits - neg_hits) * 2.0)
        delta += boost
        reasons.append("matches role pattern with positive interview history")
    elif neg_hits > pos_hits:
        penalty = min(6.0, float(neg_hits - pos_hits) * 2.0)
        delta -= penalty
        reasons.append("similar to previously dismissed/rejected roles")

    delta = round(max(-12.0, min(10.0, delta)), 1)
    if delta == 0.0 or not reasons:
        return 0.0, None
    sign = "+" if delta > 0 else ""
    return delta, f"Feedback learning ({sign}{delta:g}%): {'; '.join(reasons)}"
