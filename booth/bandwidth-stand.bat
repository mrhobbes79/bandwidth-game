@echo off
rem BAND//WIDTH en un stand (Windows): doble clic. Necesita Python con pygame y numpy (o la carpeta venv del juego).
rem Para parar: Ctrl+Shift+B dos segundos en el juego, "Cerrar el juego". Si se cierra de otra forma, se reabre solo.
setlocal
set IDIOMA=es
cd /d "%~dp0.."
set PY=py -3
if exist "venv\Scripts\python.exe" set PY="venv\Scripts\python.exe"

:abrir
%PY% bandwidth_game.py --booth --lang=%IDIOMA%
if %errorlevel%==0 goto fin
echo.
echo El juego se cerro. Se abre otra vez en 5 segundos.
choice /c SA /n /t 5 /d A /m "Presiona S para detenerlo, A para abrirlo ya."
if errorlevel 2 goto abrir
if errorlevel 1 goto fin
goto abrir

:fin
echo Cerrado por el personal. Doble clic al lanzador para volver a abrirlo.
pause
