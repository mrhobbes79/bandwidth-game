#!/usr/bin/env python3
"""Autochequeo del modo stand (--booth).   python test_booth.py   (~15 s)

Cubre: el reloj único, el regreso por inactividad desde cada pantalla, la tabla por día, las iniciales, el panel
del personal, el control, que la partida del dueño no se toca y que sin --booth nada cambia.
"""
import json, os, random, signal, subprocess, sys, tempfile, time
HOME = os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp(prefix="bw-booth-")
os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1", PYTHONDONTWRITEBYTECODE="1")
sys.dont_write_bytecode = True
import pygame
import bandwidth_game as B

assert B.SAVE_FILE.startswith(HOME) and B.BOOTH_FILE.startswith(HOME), "no usar los archivos reales"
S, K = B.GameState, pygame
GAME = os.path.abspath(B.__file__)
OWNER = '{"selected_language": "PT", "easter_eggs_found": ["WISPA"], "progression": {"completed_levels": {"3": 900}}}'


def send(g, *keys, up=True):
    for key in keys:
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
        if up:
            pygame.event.post(pygame.event.Event(pygame.KEYUP, key=key))
        g.handle_events()


def release(g, *keys):
    for key in keys:
        pygame.event.post(pygame.event.Event(pygame.KEYUP, key=key))
    g.handle_events()


def run(g, secs):
    for _ in range(round(secs * B.FPS)):
        g.update()


def booth(lang="ES", keep=False):
    if not keep and os.path.exists(B.BOOTH_FILE):
        os.remove(B.BOOTH_FILE)
    pygame.event.clear()
    return B.BoothGame(lang)


def playing(**k):
    g = booth(**k)
    send(g, K.K_SPACE)
    assert g.state == S.HELP and g.turn_left is None, "una tecla empieza; la ayuda no gasta reloj"
    send(g, K.K_SPACE)
    run(g, 0.9)
    send(g, K.K_SPACE)
    assert g.state == S.HELP, "dos toques seguidos no se saltan la ayuda"
    run(g, 5)
    send(g, K.K_x)
    assert g.state == S.PLAYING and g.turn_left == 150
    return g


def check_clock():
    """Un solo reloj de 150 s que corre jugando, apuntando, en pausa, en la ayuda y entre niveles."""
    g, spent = playing(), 0
    ip = g.current_level.install_points[0]
    g.current_level.competitors.clear()
    def spend(secs):
        nonlocal spent
        send(g, K.K_LSHIFT)                                                 # alguien sigue ahí; no hace nada en el juego
        run(g, secs)
        spent += secs
        assert abs(g.turn_left - (150 - spent)) < 0.05, (g.state, g.turn_left, spent)
        g.render()
    spend(20)
    g.player.x, g.player.y = ip.x, ip.y
    send(g, K.K_e)
    assert g.state == S.INSTALLING
    spend(20)
    send(g, K.K_SPACE)
    spend(3)
    assert g.state == S.PLAYING and ip.completed
    for key, state in ((K.K_ESCAPE, S.PAUSED), (K.K_h, S.HELP)):
        send(g, key)
        assert g.state == state
        spend(20)
        send(g, K.K_x)
        assert g.state == S.PLAYING
    g.player.score = 700
    g.level_damage_taken, left = False, g.turn_left
    g._complete_level()
    assert g.state == S.PLAYING and g.current_level_num == 2, "encadena sin menús"
    score = g.player.score
    assert score == 700 + int(left * 5) + B.NO_DAMAGE, "el puntaje se acumula"
    spend(1)
    for _ in range(2):
        g._complete_level()
    assert g.current_level_num == 4 and g.player.score > score
    while g.turn_left is not None:
        send(g, K.K_LSHIFT)
        run(g, 1 / B.FPS)
        spent += 1 / B.FPS
        assert spent < 150.1
    assert g.state == S.GAME_OVER and g.game_over_screen.title == "times_up" and spent > 149.9
    # sin vidas también termina el turno
    g = playing()
    g.player.lives = 1
    g.player.score = 300
    g.player.die()
    run(g, 2.2)
    assert g.state == S.GAME_OVER and g.turn_left is None and g.final == 300
    assert g.game_over_screen.title == "connection_lost"
    send(g, K.K_SPACE)
    assert g.state == S.GAME_OVER, "quien venía saltando no se brinca su puntaje"
    run(g, 1.5)
    send(g, K.K_RETURN)
    assert g.state == S.INITIALS


def check_idle():
    """30 s sin tocar nada regresan desde cualquier estado, con el idioma del lanzador."""
    for state in S:
        g = playing(lang="PT")
        if state == S.INITIALS:
            g.player.score = 900
            g._end_turn("times_up")
            g._after_turn()
        elif state == S.GAME_OVER:
            g._end_turn("times_up")
        elif state == S.BOSS_FIGHT:
            g._start_level(30)
        elif state == S.INSTALLING:
            g.install_minigame.start()
        elif state == S.ATTRACT:
            g._attract()
            send(g, K.K_LEFT)
        elif state == S.HELP:
            g.help_screen.previous_state = S.PLAYING
        elif state == S.CUTSCENE:
            g.cutscene.start(0)
        g.state, B.current_language = state, "EN"
        g.idle = 0
        g.player.lives = 99
        if state != S.GAME_OVER:
            run(g, 29)
            assert state not in (S.PLAYING, S.PAUSED, S.HELP, S.INSTALLING, S.INITIALS) or g.state != S.ATTRACT, state
            run(g, 1.1)
        else:
            run(g, 30.1)
        assert g.state == S.ATTRACT and B.current_language == "PT" and g.turn_left is None, state
        assert g._current_music_track is None, "el inicio es silencioso"
    # con el panel del personal abierto también
    g = playing()
    g.staff, g.staff_day = 0, g.board.today()
    run(g, 30.1)
    assert g.state == S.ATTRACT and g.staff is None
    # una tecla sostenida es alguien jugando; una atorada no detiene el stand para siempre
    g = playing()
    g.player.lives = 99
    send(g, K.K_RIGHT, up=False)
    run(g, 40)
    assert g.state == S.PLAYING and g.player.x > 200, "la tecla sostenida mueve y cuenta"
    release(g, K.K_RIGHT)
    send(g, K.K_h, K.K_h)
    send(g, K.K_z, up=False)
    g.state = S.HELP
    g.turn_left = None
    run(g, 151)
    assert g.state == S.ATTRACT


def check_release():
    """Soltar algo que se apretó en este turno es actividad: 30 s más. Lo que ya venía apretado de antes, no."""
    def hold(g, how, down):
        if how == "tecla":
            kind, k = (pygame.KEYDOWN if down else pygame.KEYUP), {"key": K.K_RIGHT}
        elif how == "boton":
            kind, k = (pygame.JOYBUTTONDOWN if down else pygame.JOYBUTTONUP), {"instance_id": 0, "button": 5}
        else:
            kind, k = pygame.JOYAXISMOTION, {"instance_id": 0, "axis": 0, "value": 0.9 if down else 0.0}
        pygame.event.post(pygame.event.Event(kind, **k))
        g.handle_events()
    for how in ("tecla", "boton", "palanca"):
        g = playing()
        g.player.lives = 99
        hold(g, how, True)
        run(g, 35)
        hold(g, how, False)
        run(g, 29)
        assert g.state == S.PLAYING, f"{how}: soltar tras 35 s lo sacó del turno"
        run(g, 1.1)
        assert g.state == S.ATTRACT, how
    g = booth()                                                             # la misma tecla que empezó el turno, sin soltarla
    send(g, K.K_SPACE, up=False)
    run(g, 35)
    assert g.state == S.HELP
    release(g, K.K_SPACE)
    run(g, 0.1)
    assert g.state == S.ATTRACT, "una tecla de antes del turno no es actividad"


def check_board():
    """Top 5 por día; los empates no desplazan; otro día empieza vacío y el anterior se conserva."""
    day = ["2027-03-10"]
    real, B.BoothBoard.today = B.BoothBoard.__dict__["today"], staticmethod(lambda: day[0])
    try:
        g = booth()
        b = g.board
        for score in (100, 300, 200, 300, 50):
            b.add(score)[0] = f"P{score // 50}"
        assert [s for _, s in b.rows()] == [300, 300, 200, 100, 50]
        assert b.rank(300) == 3 and b.rank(50) is None and b.rank(0) is None and b.rank(51) == 5
        g.final = 50                                                        # el sexto no firma
        g._after_turn()
        assert g.state == S.ATTRACT and len(b.rows()) == 5
        g.final = 250
        g._after_turn()
        assert g.state == S.INITIALS and g.rank == 3 and json.load(open(B.BOOTH_FILE))[day[0]][2] == ["AAA", 250]
        send(g, K.K_SPACE, K.K_RETURN, K.K_z)
        run(g, 0.9)
        send(g, K.K_RETURN)
        assert g.state == S.INITIALS and g.entry[0] == "AAA" and g.cursor == 0, "recién abierta ignora las teclas"
        run(g, 0.2)
        send(g, K.K_SPACE, K.K_UP, K.K_UP, K.K_DOWN, K.K_RIGHT, K.K_DOWN, K.K_RIGHT, K.K_7)   # solo flechas, y luego tecleada
        assert g.entry[0] == "B97", g.entry
        send(g, K.K_BACKSPACE, K.K_o)
        assert g.entry[0] == "BO7"
        day[0] = "2027-03-11"                                               # medianoche mientras firma
        send(g, K.K_RETURN)
        assert g.signed is g.entry and g.signed_time == 8
        run(g, 8.1)
        assert g.signed_time < 0
        assert g.state == S.ATTRACT and not b.rows() and b.rows("2027-03-10")[2] == ["BO7", 250]
        g.render()
        b.add(10)
        again = B.BoothBoard()                                              # al reabrir, todo sigue ahí
        assert again.rows() == [["AAA", 10]] and again.rows("2027-03-10") == b.rows("2027-03-10")
        # panel: ver el día anterior y borrar solo el de hoy, con dos ENTER
        g = booth(keep=True)
        send(g, K.K_LCTRL, K.K_LSHIFT, K.K_b, up=False)
        assert g.state == S.ATTRACT, "el atajo no empieza un turno"
        run(g, 1.9)
        assert g.staff is None
        run(g, 0.2)
        assert g.staff == 0
        release(g, K.K_LCTRL, K.K_LSHIFT, K.K_b)
        send(g, K.K_LEFT)
        assert g.staff_day == "2027-03-10"
        g.render()
        send(g, K.K_DOWN, K.K_RETURN)
        assert g.staff_sure and g.staff_day == day[0] and g.board.rows(), "pedir borrar muestra primero la de hoy"
        send(g, K.K_LEFT)                                                   # volver a otro día cancela; borrar regresa a hoy
        assert not g.staff_sure and g.staff_day == "2027-03-10"
        send(g, K.K_RETURN)
        assert g.staff_sure and g.staff_day == day[0] and len(g.board.rows()) == 1 and len(g.board.rows("2027-03-10")) == 5
        send(g, K.K_DOWN, K.K_UP, K.K_RETURN)
        assert g.staff_sure and g.board.rows(), "moverse cancela el primer ENTER"
        send(g, K.K_RETURN)
        assert not g.board.rows() and list(json.load(open(B.BOOTH_FILE))) == ["2027-03-10"]
        send(g, K.K_LEFT, K.K_RETURN)
        assert not g.staff_sure and g.staff_day == day[0] and g.board.rows("2027-03-10"), "vacía no pide confirmar"
        send(g, K.K_UP, K.K_RETURN)
        assert g.staff is None and g.running
        # si no se puede escribir, el panel lo dice y el juego sigue
        replace, os.replace = os.replace, lambda *a: (_ for _ in ()).throw(OSError("disco lleno"))
        try:
            g.board.add(77)
            assert not g.board.saved and g.board.rows() == [["AAA", 77]]
            g.staff, g.staff_day = 0, day[0]
            g.render()
        finally:
            os.replace = replace
    finally:
        B.BoothBoard.today = real
    for bad in ('{"2027-03-1', "[]", "[1]", "null", '{"hoy": []}', '{"2027-13-01": []}', '{"2027-03-10": [["ANA"]]}', '{"2027-03-10": [["ANA", "x"]]}'):
        with open(B.BOOTH_FILE, "w") as f:
            f.write(bad)
        b = B.BoothBoard()
        old = [f for f in os.listdir(HOME) if ".bak-" in f]
        assert not b.days and b.saved and len(old) == 1 and open(f"{HOME}/{old[0]}").read() == bad, bad
        os.remove(f"{HOME}/{old[0]}")


def check_exits():
    """El visitante no puede salir ni cambiar la pantalla; el personal abre su panel desde cualquier lado."""
    modes, real = [], pygame.display.set_mode
    pygame.display.set_mode = lambda *a: modes.append(a) or real(*a)
    try:
        g = playing()
        assert modes[-1][1] == pygame.FULLSCREEN
        modes.clear()
        for key in (K.K_f, K.K_F11, K.K_ESCAPE, K.K_DOWN, K.K_ESCAPE, K.K_RETURN, K.K_f):
            send(g, key)
            pygame.event.post(pygame.event.Event(pygame.QUIT))
            g.handle_events()
        assert g.running and not modes
    finally:
        pygame.display.set_mode = real
    g._attract()
    for word in B.MainMenuScreen.CODES:
        for ch in word:
            send(g, getattr(K, "K_" + ch.lower()))
    assert not g.menu_screen.easter_found and g.player.speed_mult == 1
    for state in (S.ATTRACT, S.HELP, S.PLAYING, S.INSTALLING, S.PAUSED, S.GAME_OVER, S.INITIALS):
        g = playing()
        g.entry = ["AAA", 1]
        g.rank = 1
        g.state = state
        send(g, K.K_RCTRL, K.K_RSHIFT, K.K_b, up=False)
        run(g, 2.1)
        assert g.staff == 0 and g.entry[0] == "AAA", state
        g.render()
        release(g, K.K_RCTRL, K.K_RSHIFT, K.K_b)
        left = g.turn_left
        run(g, 1)
        assert g.turn_left == left
        send(g, K.K_UP)
        assert g.staff == 2
        send(g, K.K_RETURN)
        assert not g.running


def check_pad():
    """Un turno y las iniciales solo con el control."""
    g = booth()
    def post(kind, **k):
        pygame.event.post(pygame.event.Event(kind, instance_id=0, **k))
        g.handle_events()
    def press(b):
        post(pygame.JOYBUTTONDOWN, button=b)
        post(pygame.JOYBUTTONUP, button=b)
    assert not g.help_screen.pad
    press(5)
    run(g, 1.1)
    press(0)
    assert g.state == S.PLAYING and g.help_screen.pad
    run(g, 1)
    x = g.player.x
    post(pygame.JOYAXISMOTION, axis=0, value=0.9)
    post(pygame.JOYBUTTONDOWN, button=5)
    run(g, 0.5)
    assert g.player.x > x + 40 and g.player.sprinting
    post(pygame.JOYBUTTONUP, button=5)
    post(pygame.JOYAXISMOTION, axis=0, value=0.1)
    assert not g.held
    press(0)
    assert g.player.vy < 0
    post(pygame.JOYHATMOTION, hat=0, value=(-1, 0))
    assert g.held == {K.K_LEFT}
    post(pygame.JOYDEVICEREMOVED)
    assert not g.held, "desconectarlo suelta todo"
    g.player.score = 500
    g._end_turn("times_up")
    run(g, 2)
    press(0)
    press(0)
    assert g.state == S.INITIALS, "el botón de saltar no firma al abrirse"
    run(g, 1.1)
    post(pygame.JOYHATMOTION, hat=0, value=(0, 1))
    post(pygame.JOYHATMOTION, hat=0, value=(0, 0))
    press(0)
    assert g.state == S.ATTRACT and g.board.rows() == [["BAA", 500]]


def check_storage():
    """La partida del dueño queda idéntica y no aparece ningún otro archivo."""
    with open(B.SAVE_FILE, "w") as f:
        f.write(OWNER)
    stamp, opened = os.stat(B.SAVE_FILE).st_mtime_ns, []
    sys.addaudithook(lambda name, args: opened.append(str(args[0])) if name == "open" else None)
    g = booth()
    send(g, K.K_RIGHT, K.K_SPACE)
    run(g, 1.1)
    send(g, K.K_SPACE)
    g.player.score = 800
    g._complete_level()
    run(g, 1)
    g._end_turn("times_up")
    run(g, 7)
    assert g.state == S.INITIALS and not g.progression.completed_levels
    run(g, 1.1)
    send(g, K.K_a, K.K_RETURN)
    assert not [p for p in opened if B.SAVE_FILE in p] and any(B.BOOTH_FILE in p for p in opened)
    assert open(B.SAVE_FILE).read() == OWNER and os.stat(B.SAVE_FILE).st_mtime_ns == stamp
    assert sorted(os.listdir(HOME)) == ["bandwidth_booth.json", "bandwidth_save.json"]
    os.remove(B.BOOTH_FILE)
    os.remove(B.SAVE_FILE)


def check_off():
    """Sin --booth: el juego de siempre, con su partida, sus códigos, su menú, su F y su QUIT."""
    argv = sys.argv
    try:
        for args in ([], ["--lang=en"]):
            with open(B.SAVE_FILE, "w") as f:
                f.write(OWNER)
            sys.argv = ["x"] + args
            g = B.main()
            assert type(g) is B.Game and g.state == S.BOOT and B.current_language == "PT"
            assert g.progression.completed_levels == {3: 900} and g.menu_screen.easter_found == {"WISPA"}
            g.state = S.MAIN_MENU
            assert g.menu_screen.options == ["continue_game", "start", "select_char", "options", "quit"]
            run(g, 200)
            assert g.state == S.MAIN_MENU
            send(g, K.K_f)
            assert g.fullscreen
            g._start_level(4)
            assert g.time_remaining == g.current_level.time_limit
            run(g, 1)
            g._complete_level()
            assert g.state == S.LEVEL_COMPLETE and set(json.load(open(B.SAVE_FILE))["progression"]["completed_levels"]) == {"3", "4"}
            assert g.game_over_screen.options == ("retry", "main_menu") and g.pause_items == ("resume", "main_menu")
            assert type(g.help_screen) is B.HelpScreen and g.hud.time_size == 28
            pygame.event.post(pygame.event.Event(pygame.QUIT))
            g.handle_events()
            assert not g.running and not os.path.exists(B.BOOTH_FILE)
        for args, lang in ((["--booth"], "ES"), (["--booth", "--lang=pt"], "PT"), (["--lang=xx", "--booth"], "ES")):
            sys.argv = ["x"] + args
            g = B.main()
            assert type(g) is B.BoothGame and B.current_language == lang
    finally:
        sys.argv, B.current_language = argv, "ES"
        os.remove(B.SAVE_FILE)


def check_process():
    """El proceso real: se queda abierto y kill lo cierra con error, para que el lanzador lo reabra."""
    p = subprocess.Popen([sys.executable, GAME, "--booth", "--lang=en"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        time.sleep(4)
        assert p.poll() is None, p.stderr.read().decode()
        p.send_signal(signal.SIGTERM)
        assert p.wait(5) != 0
    finally:
        p.kill()
        p.stderr.close()


def check_monkey():
    """Teclas al azar: nunca se cierra, nunca truena, y al dejar de tocar vuelve al inicio en 30 s."""
    rnd = random.Random(7)
    g = booth()
    keys = [K.K_SPACE, K.K_RIGHT, K.K_LEFT, K.K_UP, K.K_DOWN, K.K_e, K.K_q, K.K_h, K.K_f, K.K_ESCAPE, K.K_RETURN, K.K_a, K.K_F11, K.K_LCTRL]
    seen = set()
    for i in range(6000):                                                   # 20 minutos de juego
        if rnd.random() < 0.5:
            send(g, rnd.choice(keys), up=rnd.random() < 0.7)
        elif g.held:
            release(g, rnd.choice(sorted(g.held)))
        run(g, 0.2)
        seen.add(g.state)
        if i % 100 == 0:
            g.render()
        assert g.running and (g.turn_left is None or g.turn_left <= 150)
    assert {S.ATTRACT, S.HELP, S.PLAYING, S.PAUSED, S.GAME_OVER} <= seen, seen
    release(g, *g.held)
    run(g, 30.1)
    assert g.state == S.ATTRACT


def check_copy():
    """Los textos nuevos caben a su tamaño en los tres idiomas."""
    pygame.init()
    for lang, strings in B.STRINGS.items():
        for key, size, room in (("today_board", 42, 306), ("any_key", 54, 600), ("any_button", 54, 600), ("initials", 36, 560), ("initials_hint", 30, 560),
                                ("staff_title", 50, 560), ("staff_back", 38, 552), ("staff_clear", 38, 552), ("staff_sure", 38, 552),
                                ("staff_close", 38, 552), ("board_unsaved", 33, 560)):
            assert B.get_font(size).render(strings[key], True, B.WHITE).get_width() <= room, (lang, key)
        B.current_language = lang
        for month in range(1, 13):
            name = B.BoothGame._day_name(f"2027-{month:02d}-09")
            assert "9" in name and B.get_font(42).render(name, True, B.WHITE).get_width() <= 306, name
    assert B.BoothGame._day_name("2027-03-10") == "10 de março"
    B.current_language = "ES"


def check_hud_score():
    """El puntaje del HUD llega siempre al real, suba o baje."""
    for start, real in ((0, 3450), (3439, 3450), (0, 5), (900, 0), (11, 0)):
        hud = B.HUD()
        hud.displayed_score = start
        for _ in range(240):
            hud.update(1 / 60, real)
        assert hud.displayed_score == real, (start, real, hud.displayed_score)


if __name__ == "__main__":
    for check in (check_copy, check_hud_score, check_clock, check_idle, check_release, check_board, check_exits, check_pad, check_storage, check_off,
                  check_process, check_monkey):
        check()
        print("OK", check.__name__, flush=True)
