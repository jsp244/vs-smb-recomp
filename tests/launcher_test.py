#!/usr/bin/env python3
"""tests/launcher_test.py PACKAGE ROM [ID=FILE...]: starts a package the way RecompLauncher does.

Unpacks the package into a scratch folder and does what its recomplauncher.json tells the launcher:
writes a player's choices into the settings file before the game ever ran, then starts the program
named for this system with the ROM (and the files given for its other inputs). Checked: the game starts without its menu, keeps those choices
beside its own first settings, remembers the ROM and keeps its files in the game's folder.
Runs without a window or sound (SDL's offscreen and dummy drivers)."""
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile


def unpack(package, to):
    if package.endswith(".zip"):
        if sys.platform == "darwin":
            subprocess.check_call(["ditto", "-x", "-k", package, to])   # keeps the app's permissions and links
        else:
            zipfile.ZipFile(package).extractall(to)
    else:
        tarfile.open(package).extractall(to)
    top = [n for n in os.listdir(to) if not n.startswith(("__MACOSX", "."))]
    return os.path.join(to, top[0]) if len(top) == 1 else to   # the launcher takes one top folder off


def program_for_this_system(install, names):
    for name in names:
        path = os.path.join(install, name)
        if not os.path.exists(path) or name.endswith((".exe", ".cmd", ".bat")) != (os.name == "nt"):
            continue
        if name.endswith(".app"):
            with open(os.path.join(path, "Contents", "Info.plist"), "rb") as f:
                path = os.path.join(path, "Contents", "MacOS", plistlib.load(f)["CFBundleExecutable"])
        return path
    raise SystemExit("start.program names no program of this package: %s" % names)


def main():
    package, rom = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    scratch = os.path.realpath(tempfile.mkdtemp(prefix="launcher-test-"))
    try:
        install = unpack(package, scratch)
        with open(os.path.join(install, "recomplauncher.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        data = os.path.join(install, "recompdata")
        os.mkdir(data)
        inputs = {"game": rom}
        inputs.update((i, os.path.abspath(f)) for i, f in (a.split("=", 1) for a in sys.argv[3:]))

        def fill(text):
            for name, value in inputs.items():
                text = text.replace("{input:%s}" % name, value)
            return text.replace("{install}", install).replace("{data}", data)

        # a player's choices on the game's page, written before the first start: the last of each setting
        chosen = {}
        for setting in manifest["settings"]:
            if setting["id"] != "display":
                chosen.update(setting["choices"][-1]["set"])
        settings = fill(manifest["config"][0]["file"][0]["path"])
        with open(settings, "w", encoding="utf-8") as f:
            f.writelines("%s=%s\n" % item for item in chosen.items())

        # an argument with a file the player did not pick is left out
        args = [a for a in map(fill, manifest["start"]["args"]) if "{input:" not in a]
        program = program_for_this_system(install, manifest["start"]["program"])
        stats, log = os.path.join(scratch, "stats.txt"), os.path.join(scratch, "output.txt")
        env = dict(os.environ, RECOMPLAUNCHER="1", RECOMPLAUNCHER_VERSION="1.0", RECOMPLAUNCHER_MODE="desktop",
                   RECOMPLAUNCHER_PAD="xbox", RECOMPLAUNCHER_DATA=data)
        env.setdefault("SDL_VIDEODRIVER", "dummy" if sys.platform == "darwin" else "offscreen")
        env.setdefault("SDL_AUDIODRIVER", "dummy")
        if sys.platform == "darwin":
            env.setdefault("SDL_RENDER_DRIVER", "software")
        with open(log, "wb") as out:
            game = subprocess.Popen([program] + args + ["--stats", stats], cwd=os.path.dirname(program), env=env,
                                    stdout=out, stderr=subprocess.STDOUT)
            frames = ""
            for _ in range(300):   # the frame times are only written while the game itself runs, not in the menu
                time.sleep(0.2)
                if os.path.exists(stats):
                    with open(stats, encoding="utf-8", errors="replace") as f:
                        frames = f.read()
                if frames.count(" fps)") >= 2 or game.poll() is not None:
                    break
            game.terminate()
            game.wait(30)
        with open(log, encoding="utf-8", errors="replace") as f:
            output = f.read()
        with open(settings, encoding="utf-8") as f:
            saved = dict(re.findall(r"^(\w+)=([^;\r\n]*?)\s*(?:;.*)?$", f.read(), re.M))
        folder = re.search(r"data folder: (.*)", output)

        def same(a, b):
            return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
        checks = [
            ("the game started without its menu", frames.count(" fps)") >= 2),
            ("the choices made before the first start were kept", all(saved.get(k) == v for k, v in chosen.items())),
            ("the game added its own first settings", "window_size" in saved),
            ("the ROM was loaded and remembered", bool(saved.get("rom")) and same(saved["rom"], rom)),
            ("its files stay in the game's folder", bool(folder) and same(folder.group(1).strip(), install)),
        ]
        for what, ok in checks:
            print("launcher-test: %s: %s" % (what, "ok" if ok else "FAILED"))
        if not all(ok for _, ok in checks):
            sys.exit("launcher-test: FAILED\n" + output[-2000:])
        print("launcher-test: %s starts as RecompLauncher starts it" % os.path.basename(package))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    main()
