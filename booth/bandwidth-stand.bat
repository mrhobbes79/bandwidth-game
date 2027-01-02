@echo off
rem BAND//WIDTH en un stand (Windows): doble clic. Usa la carpeta venv del juego o un Python 3.10 a 3.13 con pygame y numpy.
rem Para parar: Ctrl+Shift+B dos segundos en el juego, "Cerrar el juego". Si se cierra de otra forma, se reabre solo.
setlocal
set IDIOMA=es
cd /d "%~dp0.."
set PY=
if not exist "bandwidth_game.py" goto falta
if exist "venv\Scripts\python.exe" (
  set PY="venv\Scripts\python.exe"
  goto revisar
)
rem pygame no tiene version para Python 3.14 o mas nuevo
for %%v in (3.13 3.12 3.11 3.10) do if not defined PY py -%%v -c "import pygame, numpy" >nul 2>nul && set PY=py -%%v
if defined PY goto abrir
python -c "import sys, pygame, numpy; sys.exit(sys.version_info[:2] not in ((3,10),(3,11),(3,12),(3,13)))" >nul 2>nul && set PY=python
if defined PY goto abrir
goto falta

:revisar
%PY% -c "import pygame, numpy" >nul 2>nul || goto falta

:abrir
%PY% bandwidth_game.py --booth --lang=%IDIOMA%
if %errorlevel%==0 goto fin
echo.
echo El juego se cerro. Se abre otra vez en 5 segundos. S: parar.
choice /c SR /n /t 5 /d R >nul
if %errorlevel%==1 goto fin
goto abrir

:falta
echo No se puede abrir el juego. Hace falta, en la carpeta del juego:
echo  - bandwidth_game.py
echo  - la carpeta venv con pygame y numpy, o Python 3.10 a 3.13 (no mas nuevo) con pygame y numpy:
echo      py -3.13 -m pip install pygame numpy
pause
exit /b 1

:fin
echo Stand detenido. Doble clic al lanzador para volver a abrirlo.
pause
