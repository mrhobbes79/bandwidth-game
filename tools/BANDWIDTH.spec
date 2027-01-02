"""PyInstaller recipe for BANDWIDTH.app. tools/release_macos.sh runs it, signs and packages."""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(SPECPATH)


def at(path):
    return os.path.join(ROOT, path)


with open(at("bandwidth_game.py"), encoding="utf-8") as f:
    version = re.search(r"BAND//WIDTH  v(\d+\.\d+\.\d+)", f.read()).group(1)   # the number the boot screen shows

iconset, icns = os.path.join(workpath, "BANDWIDTH.iconset"), os.path.join(workpath, "BANDWIDTH.icns")
subprocess.run([sys.executable, at("tools/make_icon.py"), iconset], check=True)
subprocess.run(["iconutil", "-c", "icns", iconset, "-o", icns], check=True)

a = Analysis(
    [at("bandwidth_game.py")],
    datas=[(at("assets/fonts"), "assets/fonts"), (at("licenses"), "licenses"),
           (at("THIRD-PARTY-NOTICES.txt"), "."), (at("LICENSE.md"), "."), (at("LICENSE-EXCEPTION.md"), "."),
           (at("booth"), "booth")],             # its launcher looks for this folder to know the app has --booth
    # imageext: the game loads no image files, and it drags in SDL_image, libjpeg, libtiff and libwebp.
    # pypm: MIDI ports, unused. ssl, hashlib and lzma would add OpenSSL and XZ to a game that uses neither.
    excludes=["pygame.imageext", "pygame.pypm", "ssl", "_ssl", "_hashlib", "lzma", "_lzma"],
    module_collection_mode={"pygame": "py"},        # LGPL: users can replace pygame's modules
)
# pygame's hook adds its default font (GPL, never used here) and its window icon, which would replace ours in the Dock
a.datas = [d for d in a.datas if os.path.basename(d[0]) not in ("freesansbold.ttf", "pygame_icon_mac.bmp")]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="BANDWIDTH", console=False, upx=False, target_arch="arm64")
coll = COLLECT(exe, a.binaries, a.datas, name="BANDWIDTH", upx=False)
app = BUNDLE(
    coll, name="BANDWIDTH.app", icon=icns, bundle_identifier="com.rigelopenlabs.bandwidth", version=version,
    info_plist={
        "CFBundleName": "BAND//WIDTH",
        "CFBundleDisplayName": "BAND//WIDTH",
        "CFBundleVersion": version,
        "LSMinimumSystemVersion": "14.0",                        # numpy's arm64 wheel
        "LSApplicationCategoryType": "public.app-category.games",
        "NSHumanReadableCopyright": "© 2026 Mesquite Tech S.A. de C.V. (Rigel Open Labs)",
    },
)
