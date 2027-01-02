# BAND//WIDTH

**A lateral platformer runner about WISP telecom technicians doing parkour on real infrastructure across Latin American and American cities.**

Built entirely in Python + Pygame with procedural art and audio. The only external asset is the font.

## Requirements

- Python 3.10+
- pygame
- numpy

## Installation

```bash
pip install pygame numpy
python bandwidth_game.py
```

Keep the `assets/` folder next to `bandwidth_game.py`: the game loads its font from there and does not start without it.

## Controls

| Key | Action |
|---|---|
| WASD / Arrow Keys | Move |
| SPACE | Jump / Double Jump |
| SHIFT | Sprint |
| E | Interact / Install Antenna |
| Q | Special Ability |
| ESC | Pause |
| H | Help |
| F | Toggle Fullscreen |
| TAB | Skip Dialog / Cutscene |

## Characters

| Character | Unlock | Special |
|---|---|---|
| Rico | Starter | Cable Whip — fiber lasso that pulls him to a pole up to 350 px ahead |
| Ing. Vero | Beat CDMX | Spectrum Scan — freeze nearby jammers for 3s |
| Don Aurelio | Beat São Paulo (level 15) | Señal Fantasma — ghost relay antenna: solid to stand on, jammers can't touch your signal for 5s |
| MorXel | Beat the game | Reboot Reality — reset all obstacles: trucks back to their start and off, jammers frozen for 4s |

## Cities (30 Levels)

1. Monterrey (1–3)
2. CDMX (4–6)
3. Guadalajara (7–9)
4. Rio de Janeiro (10–12)
5. São Paulo (13–15)
6. Dallas (16–18)
7. Bogotá (19–21)
8. Buenos Aires (22–24)
9. Miami (25–27)
10. Final Showdown (28–30)

## Easter Eggs

Type in the main menu (type it again to turn it off):
- **WISPA** → +25% speed boost
- **MICHELADA** → Perfect signal on all installs
- **CAMBALACHE** → Aurelio helper NPC appears by the first antenna and restores your health

## Visual effects

Options > Visual Effects: REDUCED turns off flashes, screen shake, trails and ambient motion. The setting is saved.
How the look is built: [docs/visual-upgrade.md](docs/visual-upgrade.md).

## Booth mode

For an unattended stand: today's board, any key starts, one 150 s turn across levels, initials, and back.

- **Start:** double-click `booth/bandwidth-stand.command` (macOS) or `booth/bandwidth-stand.bat` (Windows). The language is
  the `IDIOMA` line of each file. By hand: `python bandwidth_game.py --booth --lang=es`, or
  `/Applications/BANDWIDTH.app/Contents/MacOS/BANDWIDTH --booth --lang=es`.
- **Staff panel:** hold Ctrl+Shift+B for 2 s. Up/down and ENTER: go back, clear today's board (ENTER twice), close the game.
  Left/right shows the boards of previous days.
- **Stop:** "Close the game" in that panel; the launcher stops too. If the game closes any other way, it reopens after 5 s
  unless someone presses S in the launcher window. No other key stops it.
- **Without the app:** the launchers run this folder with its `venv`, or else with a Python that has pygame and numpy (on
  Windows, 3.10 to 3.13: pygame has no build for newer ones). If that is missing they say so and stop.
- **Any screen returns to the board** after 30 s without input. `F`, `F11`, Cmd+Q, Alt+F4 and the secret codes do nothing.
- **Gamepad:** stick or D-pad moves, A (Cross) jumps and locks the signal, B or X interact, Y is the special, the rest sprint.
  Not yet tried with a physical one.
- **Files:** only `~/bandwidth_booth.json`, the top 5 of each day. `~/bandwidth_save.json` is never opened.

## Self-check

```bash
python test_bandwidth.py   # level reachability, physics, timers, saves, final boss
python test_visual.py      # font, every screen and city draws, platform edges stay readable
python test_booth.py       # booth mode: clock, idle, board, storage, staff panel; off means unchanged
```

## macOS app

```bash
tools/release_macos.sh --dry   # signed, nothing sent to Apple: build/final/BANDWIDTH-macos-dry.dmg
tools/release_macos.sh         # notarized and stapled:         build/final/BANDWIDTH-macos.dmg
```

`DMG_NAME=<name>` writes `build/final/<name>.dmg` instead; a release that is already there is never overwritten.
The DMG also carries the stand launcher (`bandwidth-stand.command`) and the staff instructions in its LEEME. The
launcher is blocked once after download (Apple notarizes the app, not shell scripts); the LEEME says how to allow it.

It builds the committed HEAD for Apple Silicon, macOS 14 or newer. Needs python.org's Python 3.13, the Developer ID
certificate in the keychain and, for the second form, the `mesquite` notarytool profile. Build pins are in
[requirements-build.txt](requirements-build.txt); the first run creates `build/venv`, apart from your own venv.
`tools/check_app.py` runs on the signed app before anything is sent: no GPL font, every binary named in the notices,
no personal paths, and the real executable reaches level 1 with sound, its font and your save.

The app ships [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt) and [licenses/](licenses). Publishing the DMG
also means hosting the source archives listed in [docs/lgpl-sources.md](docs/lgpl-sources.md) beside it.

**Using your own version of an LGPL library.** Replace the file inside `BANDWIDTH.app`, keeping its name
(`Contents/Frameworks/pygame/__dot__dylibs/` for the libraries, `Contents/Frameworks/pygame/` and
`Contents/Resources/pygame/` for pygame's modules), then sign the app again:

```bash
codesign --force --deep --sign - /path/to/BANDWIDTH.app
```

## Credits

© 2026 BAND//WIDTH | Para WISPA, WISPMX & ABRINT

Font: [Outfit](https://github.com/Outfitio/Outfit-Fonts) Bold, copyright 2021 The Outfit Project Authors, under the
[SIL Open Font License 1.1](assets/fonts/OFL.txt).

## License

[PolyForm Strict 1.0.0](LICENSE.md). Copyright 2026 Mesquite Tech S.A. de C.V. (Rigel Open Labs).

- Free to play for noncommercial use.
- No redistribution, no modified versions and no commercial use without written permission.
- One [additional permission for LGPL components](LICENSE-EXCEPTION.md): for your own use you may replace the LGPL
  libraries shipped with the macOS app, and reverse engineer it to debug such changes.
- ISPs and event organizers who want to host, brand or show the game: please ask through https://github.com/mrhobbes79.

This license applies from this version on. This is a summary; [LICENSE.md](LICENSE.md) is what counts.
