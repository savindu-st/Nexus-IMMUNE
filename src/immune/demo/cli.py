"""``immune-demo`` Phase 8 commands: seed, play, status and list.

The Phase 1 vertical slice remains available as ``immune-demo phase1``. The demo commands are
offline: seeding uses the committed simulator and the player only talks to the local gateway.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
from pathlib import Path
from typing import Any

from immune.adapters.demo import main as phase1_main
from immune.adapters.demo_runtime import DEFAULT_STATE_DIR, JsonScenarioStateStore
from immune.demo.runtime import DemoDatasetSource, play, seed_scenario


def _scenario_dir() -> Path:
    return Path(os.getenv("IMMUNE_SCENARIO_DIR", "configs/scenarios"))


def _cmd_seed(args: argparse.Namespace) -> int:
    paths = [Path(args.scenario)] if args.scenario else sorted(_scenario_dir().glob("demo_*.yaml"))
    if not paths:
        raise LookupError("no demo scenarios found")
    results = []
    for path in paths:
        manifest = seed_scenario(
            scenario_path=path,
            out_root=Path(args.out),
            noise_path=Path(args.noise) if args.noise else None,
        )
        results.append(manifest.to_dict())
    print(json.dumps({"seeded": results}, indent=2, sort_keys=True))
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    source = DemoDatasetSource(Path(args.out))
    store = JsonScenarioStateStore(Path(args.state_dir))
    states = {state.scenario_id: state.to_dict() for state in store.list_states()}
    print(
        json.dumps(
            {
                "scenarios": source.manifests(),
                "state": states,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    store = JsonScenarioStateStore(Path(args.state_dir))
    payload: Any
    if args.scenario:
        state = store.load(args.scenario)
        payload = state.to_dict() if state else None
    else:
        payload = [state.to_dict() for state in store.list_states()]
    print(json.dumps({"state": payload}, indent=2, sort_keys=True))
    return 0


def _cmd_play(args: argparse.Namespace) -> int:
    stop = threading.Event()

    def handle_signal(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    return play(
        out_root=Path(args.out),
        query_url=args.query_url,
        scenario_id=args.scenario,
        state_dir=Path(args.state_dir),
        default_run_id=args.run_id,
        auto_start=not args.no_auto_start,
        poll_seconds=args.poll_seconds,
        stop_event=stop,
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="IMMUNE demo utilities")
    sub = parser.add_subparsers(dest="command")
    seed = sub.add_parser("seed", help="generate and cache deterministic demo datasets")
    seed.add_argument("--scenario", default=None, help="one scenario YAML; default all demo_*")
    seed.add_argument("--noise", default=None)
    seed.add_argument("--out", default="artifacts/demo")
    seed.set_defaults(handler=_cmd_seed)
    play_parser = sub.add_parser("play", help="play seeded scenarios through the gateway")
    play_parser.add_argument("--scenario", default=os.getenv("IMMUNE_DEMO_SCENARIO"))
    play_parser.add_argument("--run-id", default=None)
    play_parser.add_argument("--out", default="artifacts/demo")
    play_parser.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    play_parser.add_argument(
        "--query-url", default=os.getenv("IMMUNE_QUERY_URL", "http://127.0.0.1:8000")
    )
    play_parser.add_argument("--poll-seconds", type=float, default=1.0)
    play_parser.add_argument("--no-auto-start", action="store_true")
    play_parser.set_defaults(handler=_cmd_play)
    list_parser = sub.add_parser("list", help="list seeded scenarios and state")
    list_parser.add_argument("--out", default="artifacts/demo")
    list_parser.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    list_parser.set_defaults(handler=_cmd_list)
    status = sub.add_parser("status", help="show scenario player state")
    status.add_argument("--scenario", default=None)
    status.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    status.set_defaults(handler=_cmd_status)
    phase1 = sub.add_parser("phase1", help="run the Phase 1 vertical slice")
    phase1.add_argument("remainder", nargs=argparse.REMAINDER)
    phase1.set_defaults(handler=lambda args: phase1_main(args.remainder))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    try:
        return int(args.handler(args))
    except (ValueError, LookupError, RuntimeError) as exc:
        print(f"demo refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
