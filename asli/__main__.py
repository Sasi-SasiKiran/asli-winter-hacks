import argparse
import json
import sys

from .engine import say
from .evaluate import evaluate, lines
from .fetch import FetchError
from .local import fixture_index, handler, read_json
from .state import LocalState


def main(argv=None):
    parser = argparse.ArgumentParser(description="Asli estimates deal risk. Offline unless --live is explicit.")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--demo", action="store_true", help="Check all included synthetic fixtures offline.")
    action.add_argument("--eval", metavar="CSV", help="Evaluate independent fixture evidence offline.")
    action.add_argument("--serve", action="store_true", help="Open the local judge screen at http://127.0.0.1:PORT.")
    parser.add_argument("url", nargs="?", help="Product URL. With no arguments, paste a bundled fixture URL when prompted.")
    parser.add_argument("--live", action="store_true", help="Explicitly permit a public product fetch and registry lookup.")
    parser.add_argument("--prices", metavar="JSON", help="Use locally sourced comparison quotes in live mode.")
    parser.add_argument("--state-dir", metavar="DIR", help="Optionally save local verdict snapshots and cache complete live acquisitions.")
    parser.add_argument("--port", type=int, default=8000, help="Port for --serve (default 8000, loopback only).")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of text.")
    args = parser.parse_args(argv)
    if ((args.demo or args.eval) and (args.url or args.live or args.serve)) or (args.serve and args.url) \
            or (args.prices and not args.live) or (args.eval and args.state_dir) or (args.port != 8000 and not args.serve) \
            or (args.serve and args.json):
        parser.error("--demo, --eval and --serve are separate; --serve takes no URL; --prices requires --live; "
                     "--eval writes no local state; --port needs --serve.")
    try:
        if args.eval:
            result = evaluate(args.eval)
            print(json.dumps(result, indent=2, ensure_ascii=True) if args.json else "\n".join(lines(result)))
            return 0
        state = LocalState(args.state_dir) if args.state_dir else None
        if args.serve:
            from .web import serve
            serve(args.port, live=args.live, state=state)
            return 0
        if args.demo:
            result = [handler({"url": url}, state=state) for url in fixture_index()]
        else:
            if args.url is None and not sys.stdin.isatty():
                parser.error("Give a URL, --demo, or --eval CSV.")
            url = args.url or input("Product URL: ").strip()
            prices = read_json(args.prices) if args.prices else None
            if args.prices and not isinstance(prices, list):
                raise ValueError("Comparison JSON must be an array of records.")
            result = handler({"url": url, "live": args.live, "quotes": prices}, state=state)
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=True))
        else:
            for item in result if isinstance(result, list) else [result]:
                verdict = item["verdict"].replace("_", " ").upper()
                if item["verdict"] == "no_strong_flags":
                    verdict += " ON CHECKS THAT RAN"
                print(f"{item['host']} [{item['source']}, as of {item['as_of']}]: {verdict}")
                print(f"  Checks with evidence: {len(item['checked'])}/{len(item['signals'])}.")
                for evidence in item["signals"]:
                    print(f"  {evidence['id']} [{evidence['state']}]: {evidence['evidence']}")
                for note in item["acquisition_notes"]:
                    print(f"  Note: {note}")
                print(f"  Next: {item['next_step']}\n  {item['disclaimer']}")
        return 0
    except (ValueError, OSError, FetchError, EOFError, RecursionError) as exc:
        print(f"Asli: {say(exc, 220)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
