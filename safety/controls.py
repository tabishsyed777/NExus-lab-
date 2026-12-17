"""Global controls: emergency stop and budget enforcement."""

from __future__ import annotations

from sqlalchemy.orm import Session

from database.models import BudgetRecord, ResearchSession, SystemFlag

EMERGENCY_STOP_KEY = "emergency_stop"


class BudgetExceededError(RuntimeError):
    pass


def set_flag(db: Session, key: str, value: str, detail: dict | None = None) -> SystemFlag:
    flag = db.get(SystemFlag, key)
    if flag is None:
        flag = SystemFlag(key=key, value=value, detail=detail or {})
        db.add(flag)
    else:
        flag.value = value
        flag.detail = detail or {}
    db.flush()
    return flag


def get_flag(db: Session, key: str) -> SystemFlag | None:
    return db.get(SystemFlag, key)


def set_emergency_stop(db: Session, engaged: bool, reason: str = "") -> SystemFlag:
    return set_flag(db, EMERGENCY_STOP_KEY, "engaged" if engaged else "clear", {"reason": reason})


def is_emergency_stopped(db: Session) -> bool:
    flag = get_flag(db, EMERGENCY_STOP_KEY)
    return flag is not None and flag.value == "engaged"


class BudgetGuard:
    """Enforces per-session USD and time budgets."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def check(self, session: ResearchSession) -> None:
        spent = self.spent_usd(session.id)
        if session.budget_limit_usd and spent > session.budget_limit_usd:
            raise BudgetExceededError(
                f"session {session.id} spent {spent:.4f} USD > limit {session.budget_limit_usd:.2f}"
            )

    def spent_usd(self, session_id: str) -> float:
        rows = (
            self.db.query(BudgetRecord)
            .filter(BudgetRecord.session_id == session_id)
            .all()
        )
        return round(sum(r.amount for r in rows if r.kind == "usd"), 6)

    def remaining_usd(self, session: ResearchSession) -> float:
        return round(session.budget_limit_usd - self.spent_usd(session.id), 6)

    def record(self, session_id: str, kind: str, amount: float, note: str = "") -> BudgetRecord:
        record = BudgetRecord(session_id=session_id, kind=kind, amount=amount, note=note)
        self.db.add(record)
        self.db.flush()
        return record
