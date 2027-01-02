#!/bin/bash
# BAND//WIDTH en un stand (macOS): doble clic. Usa la app instalada y, si no hay, el código de esta carpeta.
# Para parar: Ctrl+Shift+B dos segundos en el juego, "Cerrar el juego". Si se cierra de otra forma, se reabre solo.
IDIOMA=es                                   # es, en o pt

here=$(cd "$(dirname "$0")" && pwd -P)
run=()
for app in "$here/BANDWIDTH.app" /Applications/BANDWIDTH.app "$HOME/Applications/BANDWIDTH.app"; do
	# Las versiones sin modo stand abrirían el juego normal, con la partida del dueño: se reconocen por esta carpeta
	if [ -d "$app/Contents/Resources/booth" ]; then run=("$app/Contents/MacOS/BANDWIDTH"); break; fi
done
if [ ${#run[@]} -eq 0 ] && [ -f "$here/../bandwidth_game.py" ]; then
	py="$here/../venv/bin/python"
	[ -x "$py" ] || py=$(command -v python3)
	if [ -z "$py" ] || ! "$py" -c "import pygame, numpy" >/dev/null 2>&1; then
		echo "Falta Python con pygame y numpy. Instala la app BANDWIDTH en Aplicaciones, o prepara la carpeta venv del juego."
		exit 1
	fi
	run=("$py" "$here/../bandwidth_game.py")
fi
if [ ${#run[@]} -eq 0 ]; then
	echo "No encuentro BANDWIDTH con modo stand en Aplicaciones, ni el código del juego junto a esta carpeta."
	exit 1
fi

caffeinate -di -w $$ &                      # la pantalla no se duerme mientras viva esta ventana
while :; do
	if "${run[@]}" --booth "--lang=$IDIOMA"; then
		echo; echo "Cerrado por el personal. Doble clic al lanzador para volver a abrirlo."
		exit 0
	fi
	open -b "${__CFBundleIdentifier:-com.apple.Terminal}"   # esta ventana al frente, para que la S llegue aquí
	echo; echo "El juego se cerró. Se abre otra vez en 5 segundos. S: parar."
	fin=$((SECONDS + 5))
	while [ $SECONDS -lt $fin ]; do         # solo la S: un visitante que sigue tecleando no detiene el stand
		read -rsn1 -t1 tecla && case $tecla in s|S) echo "Detenido."; exit 0 ;; esac
	done
done
