"""Build and serve a local shortcut for testing CONTINUE versus LEVEL UP."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8060)
    args = parser.parse_args()
    project = Path(__file__).resolve().parent
    print("Building the level-6 completion preview...", flush=True)
    result = subprocess.run([sys.executable, "build_web.py", "--preview-level-six"],
                            cwd=project, capture_output=True, text=True)
    if result.returncode:
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        raise SystemExit(result.returncode)
    handler = partial(SimpleHTTPRequestHandler, directory=str(project / "build" / "level-six-preview"))
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"Open http://127.0.0.1:{args.port}/ in Chrome.", flush=True)
        print("Starts at LEVEL 6 COMPLETE: choose CONTINUE or LEVEL UP.", flush=True)
        print("Local testing only; no live play counts or leaderboard submissions.", flush=True)
        print("Keep this terminal open. Press Control+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
