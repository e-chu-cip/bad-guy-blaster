"""Package only the game's source for the browser, excluding local private files."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


def build_branch(project):
    """Use Cloudflare's branch name, or the checked-out branch for local builds."""
    branch = os.environ.get("CF_PAGES_BRANCH")
    if branch is None:
        try:
            branch = subprocess.run(
                ["git", "branch", "--show-current"], cwd=project,
                check=True, capture_output=True, text=True,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            branch = ""
    return branch


def main():
    project = Path(__file__).resolve().parent
    branch = build_branch(project)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-test-mode", action="store_true",
                        default=branch == "experimental-gameplay",
                        help="Keep Test Mode in a separate development browser build.")
    parser.add_argument("--preview-level-six", action="store_true",
                        help="Build a local-only shortcut to the level-6 completion screen.")
    args = parser.parse_args()
    output = project / "build" / ("level-six-preview" if args.preview_level_six else "web")
    output.parent.mkdir(exist_ok=True)

    # Pygbag packages its input folder. Include only the game and public settings.
    with tempfile.TemporaryDirectory(prefix="web-build-") as temporary:
        app = Path(temporary) / "bad-guy-blaster"
        app.mkdir()
        shutil.copy2(project / "main.py", app / "main.py")
        if args.preview_level_six:
            source = (app / "main.py").read_text(encoding="utf-8")
            entry = "    asyncio.run(Game().run())"
            bootstrap = '''    # Local test shortcut only; never sends live scores.
    preview_game = Game()
    preview_game.scores.enabled = False
    preview_game.scores.pending.clear()
    preview_game.scores.status = "Local Level 6 preview. No live scores are submitted."
    preview_game.test_settings['level'] = 6
    preview_game.start_test()
    preview_game.enemies.clear()
    preview_game.math_active = False
    preview_game.mega_pair_offered = True
    preview_game.update()
    asyncio.run(preview_game.run())'''
            if source.count(entry) != 1:
                raise RuntimeError("Could not create the local level-6 preview shortcut.")
            (app / "main.py").write_text(source.replace(entry, bootstrap), encoding="utf-8")
        shutil.copy2(project / "online.py", app / "online.py")
        shutil.copy2(project / "level_up.py", app / "level_up.py")
        from game_config import ONLINE_VARIANT
        variant = "production-15-v1" if branch == "main" else ONLINE_VARIANT
        (app / "game_config.py").write_text(
            f"TEST_MODE_ENABLED = {bool(args.include_test_mode or args.preview_level_six)!r}\nONLINE_VARIANT = {variant!r}\n", encoding="utf-8"
        )
        subprocess.run(
            [sys.executable, "-m", "pygbag", "--build", "--no_opt",
             "--title", "Bad Guy Blasters", "--width", "1000", "--height", "700",
             str(app)],
            check=True,
        )
        built = app / "build" / "web"
        archives = list(built.glob("*.apk"))
        if len(archives) != 1:
            raise RuntimeError("Expected one packaged game archive.")
        with zipfile.ZipFile(archives[0]) as archive:
            if set(archive.namelist()) != {"assets/main.py", "assets/game_config.py", "assets/online.py", "assets/level_up.py"}:
                raise RuntimeError("Unexpected files in game archive; stopping publication.")
        shutil.copytree(built, output, dirs_exist_ok=True)
    shutil.copy2(project / "web" / "scores.js", output / "scores.js")
    index = output / "index.html"
    html = index.read_text(encoding="utf-8")
    html = html.replace('<html lang="en-us">', '<html lang="en-us"><script src="scores.js"></script>', 1)
    if '<script src="scores.js"></script>' not in html:
        raise RuntimeError("Could not add the first-party scores connection to the page.")
    if args.preview_level_six:
        index.write_text(html, encoding="utf-8")
    else:
        (output / "game.html").write_text(html, encoding="utf-8")
        shutil.copytree(project / "web", output, dirs_exist_ok=True)
        worker = output / "sw.js"
        digest = hashlib.sha256()
        for source in sorted((project / "web").iterdir()) + [output / "game.html", output / archives[0].name]:
            if source.is_file():
                digest.update(source.read_bytes())
        worker.write_text(worker.read_text().replace("BUILD_HASH", digest.hexdigest()[:16]))
    (output / "_routes.json").write_text('{"version":1,"include":["/api/*"],"exclude":[]}', encoding="utf-8")

    relative_output = output.relative_to(project).as_posix()
    print(f"Browser build ready in {relative_output}")
    print(f"Preview: python -m http.server 8000 --bind 127.0.0.1 --directory {relative_output}")


if __name__ == "__main__":
    main()
