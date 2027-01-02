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
	[ -z "$py" ] || run=("$py" "$here/../bandwidth_game.py")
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
	echo; echo "El juego se cerró. Se abre otra vez en 5 segundos."
	echo "Para detenerlo, presiona cualquier tecla en esta ventana."
	if read -r -s -n 1 -t 5; then echo "Detenido."; exit 0; fi
done
