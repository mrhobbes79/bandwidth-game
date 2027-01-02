#!/bin/bash
# usage: tools/release_macos.sh [--dry]
#
# Exports the committed HEAD, builds BANDWIDTH.app with PyInstaller, signs it with Developer ID, has Apple
# notarize it and writes build/final/BANDWIDTH-macos.dmg. --dry signs only: nothing is sent, and it writes
# ...-macos-dry.dmg. DMG_NAME=<name> picks another file name; a notarized file is never overwritten.
#
# Needs python.org's Python 3.13 on Apple Silicon (PYTHON=/path/to/python3), the signing identity in the keychain
# and, without --dry, the notarytool profile. The first run creates build/venv from requirements-build.txt.
#
# One entitlement (tools/entitlements.plist): library validation off, so that a player can use their own build of
# an LGPL library. See LICENSE-EXCEPTION.md.
set -euo pipefail

R=$(cd "$(dirname "$0")/.." && pwd -P)
IDENTITY=${SIGN_IDENTITY:-Developer ID Application: Mesquite Tech S.A. de C.V. (B7QUDTF6GV)}
PROFILE=${NOTARY_PROFILE:-mesquite}
PYTHON=${PYTHON:-/Library/Frameworks/Python.framework/Versions/3.13/bin/python3}
VENV="$R/build/venv"  # build only; the game's own venv/ is never touched
DMG_NAME=${DMG_NAME:-BANDWIDTH-macos}

dry=
case ${1:-} in
	"") ;;
	--dry) dry=1 ;;
	*) echo "usage: $0 [--dry]"; exit 2 ;;
esac
[ -n "$dry" ] || [ ! -e "$R/build/final/$DMG_NAME.dmg" ] || {
	echo "build/final/$DMG_NAME.dmg exists and may be the one people are using: set DMG_NAME=<another name>"; exit 2; }
[ -x "$PYTHON" ] || { echo "Python not found: set PYTHON=/path/to/python3 (python.org 3.13)"; exit 2; }
[ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
"$VENV/bin/pip" install --quiet --disable-pip-version-check --only-binary=:all: -r "$R/requirements-build.txt"

W=$(mktemp -d "${TMPDIR:-/tmp}/bw-release.XXXXXX") && W=$(cd "$W" && pwd -P)
mounted=
cleanup() {
	[ -z "$mounted" ] || hdiutil detach -quiet "$W/mnt"
	rm -rf "$W"
}
trap cleanup EXIT

# ─── Build ───────────────────────────────────────────────────────────────

mkdir -p "$W/src" "$W/home" "$W/stage" "$W/mnt"
commit=$(git -C "$R" rev-parse --short HEAD)
echo "Building $commit"
git -C "$R" archive HEAD | tar -x -C "$W/src"
env -u PYTHONPATH HOME="$W/home" "$VENV/bin/pyinstaller" --noconfirm --log-level WARN \
	--distpath "$W/dist" --workpath "$W/work" "$W/src/tools/BANDWIDTH.spec"
app="$W/stage/BANDWIDTH.app"
mv "$W/dist/BANDWIDTH.app" "$app"

# ─── Sign, check, notarize, package ──────────────────────────────────────

notarize() { # <file to send>
	local id status
	xcrun notarytool submit "$1" --keychain-profile "$PROFILE" --wait --output-format json >"$W/notary.json" || true
	id=$(plutil -extract id raw -o - "$W/notary.json") && status=$(plutil -extract status raw -o - "$W/notary.json") \
		|| { cat "$W/notary.json"; exit 1; }
	echo "Notarization of ${1##*/}: $status, submission $id"
	[ "$status" = Accepted ] || { xcrun notarytool log "$id" --keychain-profile "$PROFILE"; exit 1; }
}

sign=(--force --options runtime --timestamp --sign "$IDENTITY")
{
	find "$app/Contents/Frameworks" -type f \( -name '*.so' -o -name '*.dylib' \) -exec codesign "${sign[@]}" {} +  # Inner code first
	codesign "${sign[@]}" "$app/Contents/Frameworks/Python.framework"
	codesign "${sign[@]}" --entitlements "$W/src/tools/entitlements.plist" "$app"
} >"$W/sign.log" 2>&1 || { cat "$W/sign.log"; exit 1; }  # one line per file otherwise
codesign --verify --deep --strict "$app"

# Nothing is sent to Apple unless the signed app passes: contents, notices, sound, font, save
"$VENV/bin/python" -B "$W/src/tools/check_app.py" "$app"

# The app gets its own ticket, so that once copied out of the DMG it opens without internet
if [ -z "$dry" ]; then
	ditto -c -k --keepParent "$app" "$W/BANDWIDTH.zip"
	notarize "$W/BANDWIDTH.zip"
	xcrun stapler staple -q "$app"
fi

cp -R "$W/src/LICENSE.md" "$W/src/LICENSE-EXCEPTION.md" "$W/src/THIRD-PARTY-NOTICES.txt" "$W/src/licenses" "$W/stage/"
# The stand launcher. Not signed: Apple's notary issues no ticket for a shell script, so a downloaded copy is
# blocked once either way. The LEEME tells the staff how to allow it.
cp "$W/src/booth/bandwidth-stand.command" "$W/stage/"
cat >"$W/stage/LEEME.txt" <<'EOF'
BAND//WIDTH (macOS 14 o más nuevo, Apple Silicon)

1. Arrastra BANDWIDTH a Aplicaciones y ábrelo desde ahí.
2. F cambia a pantalla completa, H muestra la ayuda, ESC pausa.
3. Tu partida se guarda en el archivo bandwidth_save.json de tu carpeta de usuario.
   Si ya jugabas antes, aquí continúa.

Copyright 2026 Mesquite Tech S.A. de C.V. (Rigel Open Labs)
STAND EN UNA FERIA (modo stand: la tabla de hoy, cualquier tecla, un turno de 150 segundos, iniciales)

Preparar la Mac (una sola vez, antes de la feria)
1. Arrastra BANDWIDTH y bandwidth-stand.command a Aplicaciones.
2. Abre BANDWIDTH una vez con doble clic, acepta la pregunta de macOS y ciérralo.
3. Haz doble clic en bandwidth-stand.command. macOS lo va a bloquear una vez porque no puede verificar este
   tipo de archivo. Cierra el aviso con "Listo" u "OK". NO elijas "Mover a la basura".
4. Abre Ajustes del Sistema > Privacidad y seguridad, baja hasta el aviso de bandwidth-stand.command,
   presiona "Abrir de todos modos" y confirma. Desde entonces abre con doble clic.
   (Otra forma, en Terminal: xattr -d com.apple.quarantine /Applications/bandwidth-stand.command)
5. Haz la prueba completa de "Encender" y "Detener" en esa Mac antes de llevarla.

Encender
- Doble clic en bandwidth-stand.command (en Aplicaciones). Se abre una ventana de Terminal y el juego a
  pantalla completa. No cierres la ventana de Terminal: mientras esté abierta, la pantalla no se duerme.
- Idioma: español. Un visitante puede cambiarlo en la pantalla inicial con las flechas izquierda y derecha.
- Tras 30 segundos sin tocar nada, regresa solo a la tabla. F, F11 y Cmd+Q no hacen nada.

Panel del personal
- Mantén Control + Shift + B durante 2 segundos.
- Flechas arriba y abajo y ENTER: "Volver al juego", "Borrar la tabla de hoy" (pide ENTER dos veces),
  "Cerrar el juego". Flechas izquierda y derecha: tablas de días anteriores. ESC cierra el panel.

Detener
- En el panel, "Cerrar el juego". El lanzador también se detiene.
- Si el juego se cierra de otra forma, se vuelve a abrir en 5 segundos. Para evitarlo, presiona S en la
  ventana de Terminal, que pasa al frente. Ninguna otra tecla lo detiene.

Dónde se guardan las tablas
- En el archivo bandwidth_booth.json de la carpeta de usuario: los 5 mejores de cada día. Cópialo si quieres
  conservarlas. El modo stand nunca abre tu partida (bandwidth_save.json).
- El control (gamepad) no se ha probado todavía con un control físico.

Gratis para uso no comercial: LICENSE.md
Permiso adicional para las bibliotecas LGPL: LICENSE-EXCEPTION.md
Avisos de terceros: THIRD-PARTY-NOTICES.txt y la carpeta licenses

USAR TU PROPIA VERSIÓN DE UNA BIBLIOTECA LGPL (solo para uso propio)
1. Sustituye el archivo dentro de BANDWIDTH.app, con el mismo nombre:
     Contents/Frameworks/pygame/__dot__dylibs/   (bibliotecas .dylib)
     Contents/Frameworks/pygame/                 (módulos .so de pygame)
     Contents/Resources/pygame/                  (módulos .py de pygame)
2. Vuelve a firmar la app en tu Mac, desde Terminal:
     codesign --force --deep --sign - /Applications/BANDWIDTH.app
EOF
ln -s /Applications "$W/stage/Applications"

dmg="$W/$DMG_NAME${dry:+-dry}.dmg"
hdiutil create -quiet -volname "BANDWIDTH" -srcfolder "$W/stage" -format UDZO "$dmg"
codesign --timestamp --sign "$IDENTITY" "$dmg"
if [ -z "$dry" ]; then
	notarize "$dmg"
	xcrun stapler staple -q "$dmg"
fi

# ─── Verify what is shipped: the app inside the DMG ──────────────────────

hdiutil attach -quiet -nobrowse -readonly -mountpoint "$W/mnt" "$dmg"
mounted=1
shipped="$W/mnt/BANDWIDTH.app"
codesign --verify --deep --strict "$shipped"
codesign --verify --strict --verbose=2 "$dmg"
lipo "$shipped/Contents/MacOS/BANDWIDTH" -verify_arch arm64
[ -x "$W/mnt/bandwidth-stand.command" ]
if [ -z "$dry" ]; then
	spctl -a -vv "$shipped"
	spctl -a -t open --context context:primary-signature -vv "$dmg"
	xcrun stapler validate "$shipped"
	xcrun stapler validate "$dmg"
fi
hdiutil detach -quiet "$W/mnt"
mounted=

# The final proof, on what is about to be handed out. A failure keeps the accepted DMG, under a name nobody ships.
if [ -z "$dry" ] && ! "$VENV/bin/python" -B "$W/src/tools/check_app.py" --released "$dmg"; then
	mkdir -p "$R/build/final"
	mv -f "$dmg" "$R/build/final/$DMG_NAME-UNVERIFIED.dmg"
	echo "FINAL CHECK FAILED: do not hand out build/final/$DMG_NAME-UNVERIFIED.dmg"
	exit 1
fi

mkdir -p "$R/build/final"
out="$R/build/final/${dmg##*/}"
mv -f "$dmg" "$out"
echo "$out ($commit, $(stat -f %z "$out") bytes)"
shasum -a 256 "$out"
