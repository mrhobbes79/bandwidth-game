#!/usr/bin/env python3
"""Checks a built BANDWIDTH.app.   usage: build/venv/bin/python tools/check_app.py <app> [--window]
                                         build/venv/bin/python tools/check_app.py --released <notarized dmg>

Static: what is inside (no GPL font, every binary named in the notices, no personal paths).
Run: the shipped executable, on a copy, from a path with spaces, with a throwaway HOME: once as a player starts
it and once as the stand does (--booth). The audio engine swallows its own errors, so a broken bundle would be
silently mute. The probe is appended to the COPY's pygame/__init__.py (pygame ships as .py files); nothing of it
is in the app that is distributed. The copy is then signed again under its own identifier: macOS calls an edited
app "damaged" in front of whoever is at the screen, so nothing with a broken seal is ever launched.
Video is off unless --window is given. Run it before notarizing, never on a notarized app.

Released: the final proof, on the notarized DMG. A copy quarantined as a browser would is only assessed; the
untouched app is run without quarantine, with no window and no sound. Nothing here can raise a dialog.
"""
import hashlib
import json
import marshal
import os
import plistlib
import pwd
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
import uuid
import zipfile

MACHO = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")
OLD_SAVE = {"selected_language": "PT", "easter_eggs_found": ["MIMOSA"],
            "progression": {"completed_levels": {"1": 900, "2": 700}}}

PROBE = r'''

def _bw_probe(out_path):
    import json, os, sys, traceback
    real_channel, real_flip = mixer.Channel, display.flip
    opened, written = set(), set()

    def audit(name, args):
        if name == "open" and isinstance(args[0], str):
            opened.add(args[0])
            if args[2] & (os.O_WRONLY | os.O_RDWR):
                written.add(args[0])
    sys.addaudithook(audit)

    class Quiet:                                        # the check must not be heard
        def __init__(self, i): self.c = real_channel(i)
        def play(self, *a, **k):
            self.c.play(*a, **k)
            self.c.set_volume(0)
        def set_volume(self, *a): self.c.set_volume(0)
        def __getattr__(self, name): return getattr(self.c, name)
    mixer.Channel = Quiet

    def press(game, *keys, up=True):
        for k in keys:
            event.post(event.Event(KEYDOWN, key=k))
            if up:
                event.post(event.Event(KEYUP, key=k))
            game.handle_events()

    def release(game, *keys):
        for k in keys:
            event.post(event.Event(KEYUP, key=k))
        game.handle_events()

    def player_game(game, main, out):
        out["completed"] = sorted(game.progression.completed_levels)
        out["codes"] = sorted(game.menu_screen.easter_found)
        game._start_level(1)
        while game._bake_step():
            pass
        for _ in range(90):
            game.update()
            game.render()
        out["playing"] = game.state.name
        game._save()
        out["saved"] = not game.save_failed
        image.save(game.screen, out_path + ".bmp")
        event.post(event.Event(QUIT))                   # a player closing the window
        game.handle_events()

    def stand_turn(game, main, out):
        def run(secs):
            for _ in range(round(secs * main.FPS)):
                game.update()
        game.render()
        image.save(game.screen, out_path + ".attract.bmp")
        press(game, K_SPACE)                            # any key starts: the short help
        run(1.1)
        press(game, K_SPACE)
        out["playing"] = game.state.name
        while game._bake_step():
            pass
        x = game.player.x
        press(game, K_RIGHT, up=False)
        for _ in range(60):
            game.update()
            game.render()
        press(game, K_SPACE)
        run(1.0)
        release(game, K_RIGHT)
        out["moved"], out["clock"] = game.player.x - x, game.turn_left
        game.render()
        image.save(game.screen, out_path + ".bmp")
        game.player.score, game.turn_left = 1234, 0.05  # the clock runs out
        run(0.2)
        out["over"] = game.state.name
        run(1.6)
        press(game, K_RETURN)
        out["initials"] = game.state.name
        run(1.1)
        press(game, K_a, K_n, K_a, K_RETURN)
        out["after"] = game.state.name
        with open(main.BOOTH_FILE, encoding="utf-8") as f:
            out["board"] = json.load(f)
        out["today"] = game.board.today()
        press(game, K_LCTRL, K_LSHIFT, K_b, up=False)   # staff: hold, then "close the game"
        run(2.2)
        out["staff"] = game.staff
        release(game, K_LCTRL, K_LSHIFT, K_b)
        press(game, K_DOWN, K_DOWN, K_RETURN)

    def flip():
        main = sys.modules["__main__"]
        game = getattr(main, "game", None)
        if game is None:
            return real_flip()
        display.flip = real_flip
        out = {}
        try:
            audio = game.audio
            out["audio"] = audio.initialized
            out["sounds"] = sorted(audio.sounds)
            out["silent"] = sorted(n for n, s in audio.sounds.items() if not sndarray.array(s).any())
            for sound in audio.sounds.values():
                sound.set_volume(0)
            out["mode"], out["first"] = type(game).__name__, game.state.name
            out["language"] = main.current_language
            out["font"] = main.FONT_FILE
            out["font_ok"] = os.path.isfile(main.FONT_FILE)
            out["save"] = main.SAVE_FILE
            out["video"] = display.get_driver()
            (stand_turn if out["mode"] == "BoothGame" else player_game)(game, main, out)
            out["closing"] = not game.running
        except BaseException:
            out["error"] = traceback.format_exc()
        out["opened"], out["written"] = sorted(opened), sorted(written)
        with open(out_path, "w") as f:
            json.dump(out, f)
        if not out.get("closing"):
            os._exit(0)
        return real_flip()                              # let the game end by itself: its exit code is checked
    display.flip = flip

'''


def files(app):
    for root, _, names in os.walk(app):
        for name in names:
            path = os.path.join(root, name)
            if not os.path.islink(path):
                yield path


def read(path):
    with open(path, "rb") as f:
        return f.read()


def code_strings(code):
    """Every string inside a code object: file names and constants."""
    stack = [code]
    while stack:
        item = stack.pop()
        if isinstance(item, types.CodeType):
            stack += [item.co_filename, *item.co_consts]
        elif isinstance(item, (tuple, list, frozenset)):
            stack += item
        elif isinstance(item, str):
            yield item


def texts(app, exe):
    """(where, bytes) for every file, plus what is compressed inside the executable and base_library.zip."""
    from PyInstaller.archive.readers import CArchiveReader
    for path in files(app):
        yield os.path.relpath(path, app), read(path)
        if path.endswith(".zip"):
            with zipfile.ZipFile(path) as z:
                for name in z.namelist():
                    data = z.read(name)
                    if name.endswith(".pyc"):
                        data = "\n".join(code_strings(marshal.loads(data[16:]))).encode("utf-8", "replace")
                    yield f"base_library/{name}", data
    archive = CArchiveReader(exe)
    for name, entry in archive.toc.items():
        if entry[-1] in ("z", "Z"):                      # the PYZ with every pure module
            pyz = archive.open_embedded_archive(name)
            for module in pyz.toc:
                code = pyz.extract(module)
                if code is not None:
                    yield f"PYZ/{module}", "\n".join(code_strings(code)).encode("utf-8", "replace")
        else:
            data = archive.extract(name)
            if entry[-1] == "s":                         # entry scripts: marshalled code
                data = "\n".join(code_strings(marshal.loads(data))).encode("utf-8", "replace")
            yield f"PKG/{name}", data


def personal():
    """Strings that would give away who built it. From the account, not from $HOME: callers may override it."""
    me = pwd.getpwuid(os.getuid())
    out = {me.pw_dir, me.pw_name, os.environ.get("TMPDIR", "").rstrip("/")}
    for key in ("user.name", "user.email"):
        git = subprocess.run(["git", "config", key], capture_output=True, text=True, cwd="/",
                             env=os.environ | {"HOME": me.pw_dir})
        out.add(git.stdout.strip())
    return [s.encode() for s in out if len(s) > 3]


def check_static(app, exe):
    with open(f"{app}/Contents/Info.plist", "rb") as f:
        plist = plistlib.load(f)
    assert plist["CFBundleIdentifier"] == "com.rigelopenlabs.bandwidth", plist["CFBundleIdentifier"]
    assert plist["LSMinimumSystemVersion"] == "14.0", plist.get("LSMinimumSystemVersion")
    assert "Mesquite Tech" in plist["NSHumanReadableCopyright"]
    res = f"{app}/Contents/Resources"
    for need in ("assets/fonts/Outfit-Bold.ttf", "assets/fonts/OFL.txt", "THIRD-PARTY-NOTICES.txt", "licenses",
                 "LICENSE.md", "LICENSE-EXCEPTION.md", "booth/bandwidth-stand.command"):   # the launcher looks for booth/
        assert os.path.exists(f"{res}/{need}"), f"missing from the app: {need}"

    import pygame
    gpl = hashlib.sha256(read(os.path.join(os.path.dirname(pygame.__file__), "freesansbold.ttf"))).hexdigest()
    machos, fonts = [], []
    for path in files(app):
        data = read(path)
        name = os.path.relpath(path, f"{app}/Contents")
        assert hashlib.sha256(data).hexdigest() != gpl and "freesansbold" not in path, f"GPL font: {name}"
        assert "__pycache__" not in name, f"bytecode inside the bundle: {name}"
        if data[:4] in MACHO:
            machos.append(name)
        if path.lower().endswith((".ttf", ".otf")):
            fonts.append(name)
    assert fonts == ["Resources/assets/fonts/Outfit-Bold.ttf"], fonts
    print("OK no GPL font; the only font is Outfit")

    with open(f"{res}/THIRD-PARTY-NOTICES.txt", encoding="utf-8") as f:
        notices = f.read()
    words = set(notices.split())
    groups = ("/pygame/", "/numpy/", "/lib-dynload/")
    unmatched = [m for m in machos if m != "MacOS/BANDWIDTH" and os.path.basename(m) not in words
                 and not (m.endswith(".so") and any(g in f"/{m}" for g in groups))]
    assert not unmatched, f"binaries the notices do not name: {unmatched}"
    shipped = {os.path.basename(m) for m in machos}
    absent = sorted(w for w in words if w.endswith(".dylib") and "/" not in w and w not in shipped)
    assert not absent, f"the notices name libraries that are not shipped: {absent}"
    print(f"OK {len(machos)} binaries, all named in THIRD-PARTY-NOTICES.txt")

    mine, homes = personal(), set()
    for where, data in texts(app, exe):
        hit = [s for s in mine if s in data]
        assert not hit, f"personal data in {where}: {hit}"
        start = data.find(b"/Users/")
        while start >= 0:
            end = start + 7
            while end < len(data) and (chr(data[end]).isalnum() or data[end] in b"-_."):
                end += 1
            homes.add((data[start:end].decode(), where.split("/")[0]))
            start = data.find(b"/Users/", end)
    # Build machines inside prebuilt binaries, not ours: runner = the CI that built the pygame wheel,
    # nad = python.org's macOS release build. A bare "/Users/" is pygame looking for the player's fonts.
    others = sorted(h for h in homes if h[0] not in ("/Users/runner", "/Users/nad", "/Users/"))
    assert not others, f"home folders inside the bundle: {others}"
    print(f"OK no personal data; /Users paths: {sorted({h[0] for h in homes}) or 'none'}")


def signed_probe_copy(app, tmp):
    """A copy with the probe in it, signed like the app (same identity and entitlement) under its own identifier."""
    copy = f"{tmp}/copy with spaces/BANDWIDTH.app"
    subprocess.run(["ditto", app, copy], check=True)
    with open(f"{copy}/Contents/Info.plist", "rb") as f:
        plist = plistlib.load(f)
    plist["CFBundleIdentifier"] += ".check"
    with open(f"{copy}/Contents/Info.plist", "wb") as f:
        plistlib.dump(plist, f)
    if os.path.exists(f"{copy}/Contents/CodeResources"):             # a notarization ticket is not the copy's
        os.remove(f"{copy}/Contents/CodeResources")
    with open(f"{copy}/Contents/Resources/pygame/__init__.py", "a", encoding="utf-8") as f:
        f.write(PROBE + '_bw_probe(__import__("os").environ["BW_PROBE_OUT"])\n')    # pygame deletes its own "os"
    info = subprocess.run(["codesign", "-dvv", app], capture_output=True, text=True).stderr
    identity = next((line[10:] for line in info.splitlines() if line.startswith("Authority=")), "-")
    sign = ["codesign", "--force", "--timestamp=none", "--sign", identity]
    if "(runtime)" in info or ",runtime)" in info:
        sign += ["--options", "runtime"]
    entitlements = subprocess.run(["codesign", "-d", "--entitlements", "-", "--xml", app], capture_output=True).stdout
    if entitlements:
        with open(f"{tmp}/entitlements.plist", "wb") as f:
            f.write(entitlements)
        sign += ["--entitlements", f"{tmp}/entitlements.plist"]
    subprocess.run(sign + [copy], check=True, capture_output=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", copy], check=True)   # never launch a broken seal
    return copy


def launch(copy, tmp, name, args, save, window=False):
    """Run the probe copy once with a HOME of its own that holds the given save. Returns what the probe saw."""
    home, out = f"{tmp}/home-{name}", f"{tmp}/{name}.json"
    os.makedirs(home)
    with open(f"{home}/bandwidth_save.json", "w") as f:
        json.dump(save, f)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")} | {"HOME": home, "BW_PROBE_OUT": out}
    if not window:
        env["SDL_VIDEODRIVER"] = "dummy"
    run = subprocess.run([f"{copy}/Contents/MacOS/BANDWIDTH", *args], env=env, cwd="/", capture_output=True,
                         text=True, timeout=90)
    assert os.path.isfile(out), f"the app did not reach its first frame ({run.returncode}): {run.stderr[-2000:]}"
    with open(out) as f:
        got = json.load(f)
    assert "error" not in got, got["error"]
    assert got["audio"] is True, "mute: the audio engine did not initialize"
    assert {"music_menu", "music_gameplay", "music_boss", "jump"} <= set(got["sounds"]), got["sounds"]
    assert not got["silent"], f"sounds with no signal: {got['silent']}"
    assert got["font_ok"] and got["font"].startswith(f"{copy}/Contents/"), got["font"]
    assert got["save"] == f"{home}/bandwidth_save.json", got["save"]
    assert got["closing"] and run.returncode == 0, (got["closing"], run.returncode, run.stderr[-2000:])
    if os.environ.get("BW_SHOT"):
        for suffix in (".bmp", ".attract.bmp"):
            if os.path.exists(out + suffix):
                subprocess.run(["sips", "-s", "format", "png", out + suffix, "--out",
                                f"{os.environ['BW_SHOT']}/{name}{suffix[:-4]}.png"], check=True, capture_output=True)
    return got, home


def check_run(app, window):
    # The probe edits a copy. macOS refuses an edited copy of a notarized app and tells whoever is at the
    # screen that it is damaged, so this check only runs before notarization.
    verdict = subprocess.run(["spctl", "-a", "-vv", app], capture_output=True, text=True).stderr
    assert "source=Notarized" not in verdict, "notarized app: not launching an edited copy of it"
    with tempfile.TemporaryDirectory(prefix="bw-check-") as tmp:
        tmp = os.path.realpath(tmp)
        copy = signed_probe_copy(app, tmp)
        before = sorted(files(copy))

        got, home = launch(copy, tmp, "player", [], OLD_SAVE, window)
        assert got["mode"] == "Game" and got["first"] == "BOOT", (got["mode"], got["first"])
        assert got["playing"] == "PLAYING" and got["saved"], got
        assert got["language"] == "PT" and got["completed"] == [1, 2] and got["codes"] == ["MICHELADA"], got
        assert os.listdir(home) == ["bandwidth_save.json"], os.listdir(home)
        # the detector the stand run relies on does see the save here
        assert f"{home}/bandwidth_save.json" in got["opened"] and f"{home}/bandwidth_save.json.tmp" in got["written"], got
        print(f"OK audio: {len(got['sounds'])} sounds generated")
        print(f"OK level 1 running ({got['video']}), font from the bundle, old save loaded and saved in HOME, quits")

        stand, home = launch(copy, tmp, "booth", ["--booth", "--lang=es"], OLD_SAVE)
        assert stand["mode"] == "BoothGame" and stand["first"] == "ATTRACT" and stand["language"] == "ES", stand
        assert stand["playing"] == "PLAYING" and stand["moved"] > 0 and 0 < stand["clock"] < 150, stand
        assert (stand["over"], stand["initials"], stand["after"]) == ("GAME_OVER", "INITIALS", "ATTRACT"), stand
        assert stand["board"] == {stand["today"]: [["ANA", 1234]]} and stand["staff"] == 0, stand
        with open(f"{home}/bandwidth_save.json") as f:
            assert json.load(f) == OLD_SAVE, "the stand changed the player's save"
        assert f"{home}/bandwidth_save.json" not in stand["opened"], "the stand opened the player's save"
        written = [p for p in stand["written"] if p != os.devnull]      # pygame's macosx.py runs uname at start
        assert written == [f"{home}/bandwidth_booth.json.tmp"], stand["written"]
        assert sorted(os.listdir(home)) == ["bandwidth_booth.json", "bandwidth_save.json"], os.listdir(home)
        print("OK --booth: attract, one turn, initials on today's board, staff closes it; only bandwidth_booth.json written")
        assert sorted(files(copy)) == before, "the app wrote inside its own bundle: that breaks its signature"


def listing(app):
    """Every entry of a bundle with what it holds, to tell whether two bundles are byte for byte the same."""
    out = []
    for root, dirs, names in os.walk(app):
        for name in dirs + names:
            path = os.path.join(root, name)
            held = (os.readlink(path) if os.path.islink(path) else
                    hashlib.sha256(read(path)).hexdigest() if os.path.isfile(path) else "folder")
            out.append((os.path.relpath(path, app), held))
    return sorted(out)


def quarantine(path):
    mark = f"0083;{int(time.time()):x};Safari;{str(uuid.uuid4()).upper()}"       # what a browser download carries
    subprocess.run(["xattr", "-r", "-s", "-w", "com.apple.quarantine", mark, path], check=True)


def gatekeeper(path, *kind):
    """Gatekeeper accepts it as notarized and its ticket is stapled. Assesses only."""
    got = subprocess.run(["spctl", "-a", "-vv", *kind, path], capture_output=True, text=True)
    assert got.returncode == 0 and "source=Notarized Developer ID" in got.stderr, f"refused: {got.stderr}"
    subprocess.run(["xcrun", "stapler", "validate", "-q", path], check=True)


def run_intact(app, home, args):
    """Start the untouched app with no window and no sound, see it stay up, ask it to stop. Its exit code."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env |= {"HOME": home, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"}
    game = subprocess.Popen([f"{app}/Contents/MacOS/BANDWIDTH", *args], env=env, cwd="/", stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)
    try:
        try:
            game.wait(8)
        except subprocess.TimeoutExpired:
            game.terminate()
            game.communicate(timeout=20)
            return game.returncode
        raise AssertionError(f"closed by itself ({game.returncode}): {game.stderr.read()[-2000:]}")
    finally:
        if game.poll() is None:
            game.kill()


def owner_files():
    """The real save and board of whoever runs this: hash, or None when there is none."""
    home = pwd.getpwuid(os.getuid()).pw_dir
    return [hashlib.sha256(read(p)).hexdigest() if os.path.exists(p) else None
            for p in (f"{home}/bandwidth_save.json", f"{home}/bandwidth_booth.json")]


def check_released(dmg):
    mine, start = owner_files(), time.strftime("%Y-%m-%d %H:%M:%S")
    with tempfile.TemporaryDirectory(prefix="bw-released-") as tmp:
        tmp = os.path.realpath(tmp)
        download, mnt, home = f"{tmp}/download.dmg", f"{tmp}/mnt", f"{tmp}/home"
        copy = f"{tmp}/Descargas de prueba/BANDWIDTH.app"
        shutil.copyfile(dmg, download)
        quarantine(download)
        subprocess.run(["codesign", "--verify", "--strict", download], check=True)
        gatekeeper(download, "-t", "open", "--context", "context:primary-signature")
        print("OK quarantined DMG: notarized and stapled")

        os.makedirs(mnt)
        subprocess.run(["hdiutil", "attach", "-quiet", "-nobrowse", "-readonly", "-mountpoint", mnt, dmg], check=True)
        try:
            subprocess.run(["ditto", f"{mnt}/BANDWIDTH.app", copy], check=True)
            shipped = listing(f"{mnt}/BANDWIDTH.app")
        finally:
            subprocess.run(["hdiutil", "detach", "-quiet", mnt], check=True)
        assert listing(copy) == shipped, "the copy differs from the app in the DMG"
        check_static(copy, f"{copy}/Contents/MacOS/BANDWIDTH")

        def downloaded():
            quarantine(copy)
            subprocess.run(["codesign", "--verify", "--deep", "--strict", copy], check=True)
            gatekeeper(copy)
        downloaded()
        subprocess.run(["xattr", "-r", "-s", "-d", "com.apple.quarantine", copy], check=True)
        os.makedirs(home)
        with open(f"{home}/bandwidth_save.json", "w") as f:
            json.dump(OLD_SAVE, f)
        assert run_intact(copy, home, []) == 0, "the game did not quit cleanly"
        # the stand ignores a polite QUIT on purpose; kill must close it with an error, so the launcher reopens it
        assert run_intact(copy, home, ["--booth"]) == -signal.SIGTERM, "--booth did not stay up until killed"
        with open(f"{home}/bandwidth_save.json") as f:
            assert json.load(f) == OLD_SAVE and os.listdir(home) == ["bandwidth_save.json"], os.listdir(home)
        assert listing(copy) == shipped, "running the app changed its bundle"
        downloaded()
        print(f"OK quarantined app accepted before and after two runs (player, --booth); {len(shipped)} entries unchanged")

    log = subprocess.run(["log", "show", "--start", start, "--style", "compact", "--predicate",
                          'process == "syspolicyd" AND category == "exec"'], capture_output=True, text=True, check=True)
    prompts = [l for l in log.stdout.splitlines() if "Prompt shown" in l and "com.rigelopenlabs.bandwidth" in l]
    assert not prompts, f"Gatekeeper showed a dialog: {prompts}"
    assert owner_files() == mine, "the real save or board of this account changed during the check"
    print("OK no Gatekeeper prompt; the real save and board are untouched")


if __name__ == "__main__":
    if sys.argv[1] == "--released":
        check_released(os.path.abspath(sys.argv[2]))
        sys.exit()
    app = os.path.abspath(sys.argv[1])
    check_static(app, f"{app}/Contents/MacOS/BANDWIDTH")
    check_run(app, "--window" in sys.argv[2:])
