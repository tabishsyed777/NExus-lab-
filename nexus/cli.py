"""Command line interface: serve the API, drive research, inspect state.

Usage:
    python -m nexus serve
    python -m nexus init-db
    python -m nexus agents
    python -m nexus research run --objective "..." [--smoke] [--auto-approve]
    python -m nexus research resume --session-id <id>
    python -m nexus status --session-id <id>
    python -m nexus approvals list|decide ...
    python -m nexus controls status|stop|clear
"""

from __future__ import annotations

import argparse
import json
from typing import Any


def _print(data: Any) -> None:
    print(json.dumps(data, indent=2, default=str))


def _session_summary(session) -> dict[str, Any]:
    return {
        "id": session.id,
        "project_id": session.project_id,
        "status": session.status,
        "current_state": session.current_state,
        "iteration": session.iteration,
        "budget_limit_usd": session.budget_limit_usd,
        "started_at": session.started_at,
        "finished_at": session.finished_at,
        "error": session.error,
        "checkpoint_keys": sorted((session.checkpoint or {}).keys()),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nexus",
        description="NEXUS LAB - Autonomous Agentic AI Research Laboratory",
    )
    parser.add_argument("--profile", default=None, help="configuration profile name")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)

    sub.add_parser("init-db", help="create the database schema")
    sub.add_parser("agents", help="list registered agents")

    research = sub.add_parser("research", help="research sessions")
    research_sub = research.add_subparsers(dest="research_command", required=True)
    run = research_sub.add_parser("run", help="start and drive a new research session")
    run.add_argument("--objective", required=True)
    run.add_argument("--name", default="CLI research session")
    run.add_argument("--smoke", action="store_true", help="small, fast experiment configuration")
    run.add_argument("--max-steps", type=int, default=None)
    run.add_argument(
        "--auto-approve", action="store_true", help="approve experiment gates automatically"
    )
    resume = research_sub.add_parser("resume", help="resume an existing session")
    resume.add_argument("--session-id", required=True)
    resume.add_argument("--smoke", action="store_true")
    resume.add_argument("--max-steps", type=int, default=None)
    resume.add_argument("--auto-approve", action="store_true")

    status = sub.add_parser("status", help="show a session")
    status.add_argument("--session-id", required=True)

    approvals = sub.add_parser("approvals", help="human approval queue")
    approvals_sub = approvals.add_subparsers(dest="approvals_command", required=True)
    approvals_list = approvals_sub.add_parser("list", help="list approval requests")
    approvals_list.add_argument("--status", default=None)
    decide = approvals_sub.add_parser("decide", help="approve or reject a request")
    decide.add_argument("approval_id")
    decision = decide.add_mutually_exclusive_group(required=True)
    decision.add_argument("--approve", action="store_true")
    decision.add_argument("--reject", action="store_true")
    decide.add_argument("--by", default="human:cli")
    decide.add_argument("--note", default="")

    controls = sub.add_parser("controls", help="global safety controls")
    controls_sub = controls.add_subparsers(dest="controls_command", required=True)
    controls_sub.add_parser("status")
    stop = controls_sub.add_parser("stop")
    stop.add_argument("--reason", default="")
    controls_sub.add_parser("clear")

    return parser


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------
def _drive(orch, db, args) -> Any:
    from safety.approvals import decide_approval, latest_pending

    report = orch.run(smoke=args.smoke, max_steps=args.max_steps)
    for _ in range(20):
        if not (args.auto_approve and report.status == "awaiting_approval"):
            break
        pending = latest_pending(db, orch.session.id, "experiment")
        if pending is None:
            break
        decide_approval(db, pending.id, approve=True, decided_by="human:cli")
        db.flush()
        report = orch.run(max_steps=args.max_steps)
    return report


def _research_run(args) -> int:
    from configs import get_settings
    from database.db import init_db, session_scope
    from database.models import ResearchProject, ResearchSession
    from orchestration.orchestrator import ResearchOrchestrator

    settings = get_settings()
    init_db()
    with session_scope() as db:
        project = ResearchProject(name=args.name, objective=args.objective)
        db.add(project)
        db.flush()
        session = ResearchSession(
            project_id=project.id,
            max_iterations=settings.research.max_iterations,
            budget_limit_usd=settings.research.budget_usd,
            time_limit_seconds=settings.research.max_runtime_seconds,
            model_mode=settings.models.mode,
        )
        db.add(session)
        db.flush()
        report = _drive(ResearchOrchestrator(db, settings, session), db, args)
        _print({"session": _session_summary(session), "report": report.to_dict()})
    return 0


def _research_resume(args) -> int:
    from configs import get_settings
    from database.db import init_db, session_scope
    from database.models import ResearchSession
    from orchestration.orchestrator import ResearchOrchestrator

    settings = get_settings()
    init_db()
    with session_scope() as db:
        session = db.get(ResearchSession, args.session_id)
        if session is None:
            _print({"error": f"unknown session: {args.session_id}"})
            return 1
        report = _drive(ResearchOrchestrator(db, settings, session), db, args)
        _print({"session": _session_summary(session), "report": report.to_dict()})
    return 0


def _status(args) -> int:
    from database.db import init_db, session_scope
    from database.models import AgentTask, ResearchSession

    init_db()
    with session_scope() as db:
        session = db.get(ResearchSession, args.session_id)
        if session is None:
            _print({"error": f"unknown session: {args.session_id}"})
            return 1
        tasks = db.query(AgentTask).filter(AgentTask.session_id == session.id).count()
        _print({**_session_summary(session), "agent_tasks": tasks})
    return 0


def _approvals(args) -> int:
    from database.db import init_db, session_scope
    from database.models import ApprovalRequest

    init_db()
    with session_scope() as db:
        if args.approvals_command == "list":
            stmt = db.query(ApprovalRequest).order_by(ApprovalRequest.created_at.desc())
            if args.status:
                stmt = stmt.filter(ApprovalRequest.status == args.status)
            _print(
                [
                    {
                        "id": r.id,
                        "session_id": r.session_id,
                        "kind": r.kind,
                        "title": r.title,
                        "status": r.status,
                    }
                    for r in stmt.all()
                ]
            )
            return 0
        from safety.approvals import ApprovalError, decide_approval

        try:
            request = decide_approval(
                db,
                args.approval_id,
                approve=args.approve,
                decided_by=args.by,
                note=args.note,
            )
        except ApprovalError as exc:
            _print({"error": str(exc)})
            return 1
        _print({"id": request.id, "status": request.status})
    return 0


def _controls(args) -> int:
    from database.db import init_db, session_scope
    from safety.controls import is_emergency_stopped, set_emergency_stop

    init_db()
    with session_scope() as db:
        if args.controls_command == "stop":
            set_emergency_stop(db, True, reason=args.reason)
        elif args.controls_command == "clear":
            set_emergency_stop(db, False)
        _print({"emergency_stop": is_emergency_stopped(db)})
    return 0


def _serve(args) -> int:
    import uvicorn

    from configs import get_settings
    from server.app import create_app

    settings = get_settings()
    uvicorn.run(
        create_app(settings),
        host=args.host or settings.api_host,
        port=args.port or settings.api_port,
    )
    return 0


def _agents(_args) -> int:
    from agents.registry import list_agents

    _print(list_agents())
    return 0


def _init_db(_args) -> int:
    from configs import get_settings
    from database.db import init_db

    init_db()
    _print({"status": "initialized", "database": get_settings().database_url})
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.profile:
        import os

        os.environ["NEXUS_PROFILE"] = args.profile
    handlers = {
        "serve": _serve,
        "init-db": _init_db,
        "agents": _agents,
        "status": _status,
        "approvals": _approvals,
        "controls": _controls,
    }
    if args.command == "research":
        return _research_run(args) if args.research_command == "run" else _research_resume(args)
    return handlers[args.command](args)
