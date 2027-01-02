#!/usr/bin/env python3
"""Autochequeo de BAND//WIDTH, sin ventana ni sonido y sin tocar tu partida.

    venv/bin/python test_bandwidth.py      (~1 min)

Cubre: niveles alcanzables, sin teletransportes, tiempos de cooldown, guardado
y que el jefe se puede vencer jugando con teclas.
"""
import glob
import heapq
import json
import math
import os
import random
import sys
import tempfile
from multiprocessing import Pool

if "BW_TEST_HOME" not in os.environ:  # los procesos hijos reutilizan la misma carpeta
    os.environ["BW_TEST_HOME"] = tempfile.mkdtemp(prefix="bandwidth-test-")
os.environ["HOME"] = os.environ["USERPROFILE"] = os.environ["BW_TEST_HOME"]
os.environ["SDL_VIDEODRIVER"] = os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
sys.dont_write_bytecode = True
import pygame
import bandwidth_game as B

assert B.SAVE_FILE.startswith(os.environ["BW_TEST_HOME"]), "no usar la partida real"
DT = 1 / 60
STEP = 6          # frames por decisión del planificador
MAX_JUMP_PX = 30  # caída máxima 15 px; sprint 11 px más viento


class Keys(dict):
    def __getitem__(self, k):
        return self.get(k, False)


def keys_for(d):
    k = Keys({pygame.K_LSHIFT: True})
    if d:
        k[pygame.K_RIGHT if d > 0 else pygame.K_LEFT] = True
    return k


ACTIONS = [(d, j) for d in (1, -1, 0) for j in (False, True)]
KEYS = {d: keys_for(d) for d in (1, -1, 0)}


def plan(p, level, goal, target, wind=0.0, max_states=60000):
    """Busca teclas que lleven a p (física real, sin postes ni cables) a goal(p).

    Deja a p en la meta y devuelve la lista de acciones, o None si no hay ruta.
    """
    def cell():
        return (int(p.x // 20), int(p.y // 20), int(p.vy // 5), int(p.vx // 6), p.can_double_jump)
    start = dict(p.__dict__)
    seen, heap, n = {cell()}, [(0, 0, start, ())], 0
    while heap and n < max_states:
        _, _, state, path = heapq.heappop(heap)
        for act in ACTIONS:
            p.__dict__.update(state)
            if act[1]:
                p.handle_key_down(pygame.K_SPACE, level.platforms, [], [])
            for _ in range(STEP):
                ox, oy = p.x, p.y
                p.handle_input(KEYS[act[0]])
                p.update(level.platforms, [], [], DT)
                p.vx += wind
                assert max(abs(p.x - ox), abs(p.y - oy)) <= MAX_JUMP_PX, f"teletransporte en {ox},{oy}"
            if goal(p):
                return path + (act,)
            if p.y > level.height or not -200 < p.x < level.width + 200 or cell() in seen:
                continue
            seen.add(cell())
            n += 1
            h = math.hypot(p.x - target[0], p.y - target[1])
            heapq.heappush(heap, (h / 8 + len(path), n, dict(p.__dict__), path + (act,)))
    p.__dict__.update(start)
    return None


def check_level(num):
    """Aparición -> cada antena -> salida, en cadena, dentro del tiempo."""
    pygame.display.init()
    level = B.LevelGenerator().generate(B.get_city_for_level(num), num)
    wind = B.CITY_DATA[level.city_idx]["weather"]["wind"] * 0.1
    p = B.Player(B.Rico, level.spawn_x, level.spawn_y)
    exit_rect = pygame.Rect(level.exit_x - 30, level.exit_y - 80, 60, 80)
    solids = [q.rect for q in level.platforms]
    if exit_rect.bottom != solids[-1].top or exit_rect.right > solids[-1].right \
            or exit_rect.collidelist(solids) >= 0:
        return f"nivel {num}: la salida no está de pie y libre sobre la última azotea"
    goals = [(f"antena {i + 1}", (ip.x, ip.y),
              lambda p, ip=ip: abs(p.x - ip.x) < 50 and abs(p.y - ip.y) < 60)
             for i, ip in enumerate(sorted(level.install_points, key=lambda ip: ip.x))]
    goals.append(("salida", exit_rect.midbottom,  # de pie en la azotea, no solo rozarla al saltar
                  lambda p: p.on_ground and p.y == exit_rect.bottom and p.get_rect().colliderect(exit_rect)))
    blocks = 0
    for name, target, goal in goals:
        path = plan(p, level, goal, target, wind)
        if path is None:
            return f"nivel {num}: {name} inalcanzable"
        blocks += len(path)
    secs = blocks * STEP * DT
    return None if secs < level.time_limit else f"nivel {num}: {secs:.0f}s > límite"


def random_walk(num):
    """Teclas al azar, con cables y postes: ningún frame puede mover al jugador de golpe."""
    pygame.display.init()
    level = B.LevelGenerator().generate(B.get_city_for_level(num), num)
    rnd, worst = random.Random(num), 0
    for _ in range(12):
        p, held = B.Player(B.Rico, rnd.randint(100, level.width - 100), 300), Keys()
        for f in range(600):
            if f % 10 == 0:
                held = keys_for(rnd.choice([-1, 1, 1]))
                if rnd.random() < 0.6:
                    p.handle_key_down(rnd.choice([pygame.K_SPACE, pygame.K_e]),
                                      level.platforms, level.cables, level.poles)
            busy, ox, oy = p.swinging or p.climbing, p.x, p.y
            p.handle_input(held)
            p.update(level.platforms, level.cables, level.poles, DT)
            if not busy:
                worst = max(worst, abs(p.x - ox), abs(p.y - oy))
    return worst


def check_swing():
    """Colgado sin tocar nada: oscila bajo el cable. Con la flecha fija: no da la vuelta."""
    for dx in (-50, -20, 20, 50):
        for held in (Keys(), keys_for(1)):
            cable = B.FiberCable(0, 0, 110, 10)
            p = B.Player(B.Rico, cable.mid_x + dx, cable.mid_y + 30)
            p.handle_key_down(pygame.K_e, [], [cable], [])
            start, sides = abs(cable.swing_angle), set()
            for _ in range(600):
                p.handle_input(held)
                p.update([], [cable], [], DT)
                sides.add(cable.swing_angle > 0)
                assert abs(cable.swing_angle) <= (math.pi / 2 if held else start) + 0.05, (dx, cable.swing_angle)
            assert held or len(sides) == 2, "no oscila"
    # soltarse dentro de una plataforma: sale poco a poco, no de golpe
    p, roof = B.Player(B.Rico, 200, 145), B.Platform(0, 100, 400, 50)
    for _ in range(10):
        oy = p.y
        p.update([roof], [], [], DT)
        assert abs(p.y - oy) < 20, f"empujón de {abs(p.y - oy):.0f}px"
    assert p.y == 100 and p.on_ground


def new_game():
    g = B.Game()
    g.state = B.GameState.MAIN_MENU
    return g


def check_timers():
    held = Keys()
    pygame.key.get_pressed = lambda: held
    g = new_game()
    for cls in B.CHARACTER_CLASSES.values():
        g.selected_char_class = cls
        g._start_level(1)
        for _ in range(60):
            g.update()
        if cls is B.Rico:  # sin poste al alcance, Q no gasta el cooldown
            poles, g.current_level.poles = g.current_level.poles, []
            g._handle_key_down(pygame.K_q)
            assert g.player.character.special_cooldown <= 0
            g.current_level.poles = poles
            g.player.x, g.player.y = poles[0].x - 200, poles[0].y - 60
        g._handle_key_down(pygame.K_q)
        c, frames = g.player.character, 0
        assert c.special_cooldown > 0, f"{c.name}: Q no activó el especial"
        while c.special_cooldown > 0 and frames < 9999:
            g.update()
            frames += 1
        assert abs(frames * DT - c.special_cooldown_max) < 0.1, (c.name, frames * DT)
    # combo: lo otorga una instalación EXCELLENT y dura 3 s de juego
    g._start_level(1)
    g.current_level.competitors.clear()  # un golpe de camión corta el combo, y eso está bien
    ip = g.current_level.install_points[0]
    g.player.x, g.player.y = ip.x, ip.y
    g._handle_key_down(pygame.K_e)
    g.install_minigame.signal_dbm = -50
    g._handle_key_down(pygame.K_SPACE)
    while g.state == B.GameState.INSTALLING:
        g.update()
    for frames in range(1, 999):
        assert g.player.combo_count == 1
        g.update()
        if not g.player.combo_count:
            break
    assert abs(frames * DT - 3) < 0.1, f"combo {frames * DT:.2f}s"
    # Vero: congela 3 s y mientras tanto el jammer no interfiere
    g.selected_char_class = B.Vero
    g._start_level(20)
    jammer = g.current_level.jammers[0]
    g.player.x, g.player.y = jammer.x - 60, jammer.y
    assert jammer.get_signal_penalty(g.player.x, g.player.y) > 0
    g._handle_key_down(pygame.K_q)
    assert jammer.frozen and jammer.get_signal_penalty(g.player.x, g.player.y) == 0
    for frames in range(1, 999):
        g.update()
        if not jammer.frozen:
            break
    assert abs(frames * DT - 3) < 0.1, f"congelado {frames * DT:.2f}s"
    # sin tiempo: una vida, no todas
    g.time_remaining = 0.01
    for _ in range(200):
        g.update()
    assert g.player.lives == 2 and g.player.alive and g.time_remaining > 60


def check_effects_setting():
    """El ajuste de efectos sobrevive a reiniciar y un guardado viejo o alterado sigue cargando."""
    save = B.SAVE_FILE
    old = '{"selected_language":"PT","progression":{"completed_levels":{"3":900}}%s}'
    for extra, reduced in (("", False), (',"reduced_effects":"si"', False), (',"reduced_effects":null', False),
                           (',"reduced_effects":true', True)):
        with open(save, "w") as f:
            f.write(old % extra)
        g = new_game()
        assert B.Motion.reduced is reduced and g.progression.completed_levels == {3: 900}, extra
        assert not glob.glob(save + ".bak-*")
    g.state = B.GameState.OPTIONS
    g.options_screen.selected = g.options_screen.items.index("effects")
    for want in (False, True):
        g._handle_key_down(pygame.K_RETURN)
        assert json.load(open(save))["reduced_effects"] is want
        B.Motion.reduced = not want                 # como si se cerrara el juego
        g = new_game()
        assert B.Motion.reduced is want and g.progression.completed_levels == {3: 900}
        g.state = B.GameState.OPTIONS
        g.options_screen.selected = g.options_screen.items.index("effects")
    os.remove(save)
    B.Motion.reduced = False


def check_save():
    save = B.SAVE_FILE
    enter = pygame.K_RETURN

    def clean():
        for f in glob.glob(save + "*"):
            os.remove(f)

    for bad in ('{"selected_language": "ES", "progr', '', '[1]', 'null', '{"progression": null}',
                '{"progression":{"completed_levels":null}}', '{"progression":{"completed_levels":{"x":1}}}',
                '{"progression":{"completed_levels":{"99":1}}}', '{"progression":{"achieved":5}}'):
        clean()
        with open(save, "w") as f:
            f.write(bad)
        g = new_game()
        g._start_level(1)
        g._complete_level()
        backups = glob.glob(save + ".bak-*")
        assert len(backups) == 1 and open(backups[0]).read() == bad, bad
        assert json.load(open(save))["progression"]["completed_levels"].keys() == {"1"}
    clean()
    with open(save, "w") as f:  # válido pero incompleto: se usa, no se aparta
        f.write('{"selected_language":"FR","progression":{"completed_levels":{"3":900},"achievements":{}}}')
    g = new_game()
    assert g.progression.completed_levels == {3: 900} and not glob.glob(save + ".bak-*")
    # Continuar aparece en la misma sesión del primer guardado
    clean()
    g = new_game()
    assert "continue_game" not in g.menu_screen.options
    g._start_level(1)
    g._complete_level()
    assert "continue_game" in g.menu_screen.options
    # Nueva partida: pide confirmar; ESC y Continuar devuelven lo guardado
    g.state = B.GameState.MAIN_MENU
    before = open(save).read()
    g.menu_screen.selected = g.menu_screen.options.index("start")
    g._handle_key_down(enter)
    assert g.state == B.GameState.MAIN_MENU and 1 in g.progression.completed_levels
    g._handle_key_down(enter)
    assert g.state == B.GameState.CHAR_SELECT and not g.progression.completed_levels
    g._handle_key_down(pygame.K_ESCAPE)
    g.menu_screen.selected = 0
    g._handle_key_down(enter)
    assert g.state == B.GameState.CITY_MAP and 1 in g.progression.completed_levels
    assert open(save).read() == before and not os.path.exists(save + ".tmp")
    # si no se puede escribir, el jugador se entera y el archivo anterior sigue intacto
    replace, os.replace = os.replace, lambda *a: (_ for _ in ()).throw(OSError("disco lleno"))
    try:
        g._start_level(2)
        g._complete_level()
        assert g.save_failed and open(save).read() == before
        g.render()
        assert g.screen.get_at((2, 2))[:3] == (170, 30, 40), "falta el aviso en pantalla"
    finally:
        os.replace = replace
    g._complete_level()
    assert not g.save_failed and "2" in json.load(open(save))["progression"]["completed_levels"]
    # partida nueva cuyo guardado falla: Continuar sigue con ella, no con la vieja
    g.state = B.GameState.MAIN_MENU
    g.menu_screen.selected = g.menu_screen.options.index("start")
    g._handle_key_down(enter)
    g._handle_key_down(enter)
    new = g.progression
    os.replace = lambda *a: (_ for _ in ()).throw(OSError("disco lleno"))
    try:
        g._start_level(1)
        g._complete_level()
    finally:
        os.replace = replace
    g.state = B.GameState.MAIN_MENU
    g.menu_screen.selected = g.menu_screen.options.index("continue_game")
    g._handle_key_down(enter)
    assert g.progression is new and list(new.completed_levels) == [1]
    # idioma: se guarda al cambiarlo, sin inventar ni perder progreso
    for start in (None, before):
        clean()
        if start:
            with open(save, "w") as f:
                f.write(start)
        B.current_language = "ES"
        g = new_game()
        g.state = B.GameState.OPTIONS
        g.options_screen.lang_index, g.options_screen.selected = 1, g.options_screen.items.index("language")
        g._handle_key_down(pygame.K_RIGHT)
        g = B.Game()
        assert B.current_language == "PT" and g.lang_screen.LANGS[g.lang_screen.selected][0] == "PT"
        assert g.menu_screen.has_save == bool(start) == bool(g.progression.completed_levels)
    B.current_language = "ES"
    clean()


def check_codes():
    """Los códigos se completan en el menú sin abrir la ayuda, y un guardado viejo conserva su efecto."""
    save, menu = B.SAVE_FILE, B.GameState.MAIN_MENU
    if os.path.exists(save):
        os.remove(save)
    codes = {"WISPA", "MICHELADA", "CAMBALACHE"}

    def type_word(g, word):
        g.state = menu
        for ch in word:
            g._handle_key_down(getattr(pygame, "K_" + ch.lower()))
            assert g.state == menu, f"{word}: la {ch} disparó otra cosa ({g.state})"

    def assert_effects(g):
        g._start_level(1)
        assert g.player.speed_mult == 1.25
        assert any(isinstance(n, B.AurelioHelper) for n in g.current_level.npcs)
        ip = g.current_level.install_points[0]
        g.player.x, g.player.y = ip.x, ip.y
        g._handle_key_down(pygame.K_e)
        assert g.state == B.GameState.INSTALLING and g.install_minigame.perfect

    for B.current_language in B.STRINGS:
        g = new_game()
        for code in sorted(codes):
            type_word(g, "qzmc" + code)  # con letras sueltas antes: el búfer conserva el código entero
            text = B.STRINGS[B.current_language]["code_" + code.lower()]
            assert g.menu_screen.flash_msg == f"{code}: {text}", g.menu_screen.flash_msg
        assert g.menu_screen.easter_found == codes
    assert_effects(g)
    for code in codes:  # escribirlo otra vez lo apaga
        type_word(g, code)
    assert not g.menu_screen.easter_found
    g.state = menu
    g._handle_key_down(pygame.K_h)
    assert g.state == B.GameState.HELP, "la H sola sigue abriendo la ayuda"

    with open(save, "w") as f:  # guardado de antes del cambio de nombres
        f.write('{"selected_language":"EN","progression":{"completed_levels":{"3":900}},'
                '"easter_eggs_found":["MIMOSA","CAMBIUM","WISPA"]}')
    g = new_game()
    assert g.menu_screen.easter_found == codes and g.progression.completed_levels == {3: 900}
    assert g.save_manager.save_settings("EN")  # aun sin pasar por el menú se escriben los nombres nuevos
    assert sorted(json.load(open(save))["easter_eggs_found"]) == sorted(codes)
    assert_effects(new_game())
    os.remove(save)
    B.current_language = "ES"


def check_boss_rules():
    """Pausa y ayuda regresan a la pelea; caer al vacío mata."""
    pygame.key.get_pressed = lambda: Keys()
    g = new_game()
    g._start_level(30)
    for key, state in ((pygame.K_ESCAPE, B.GameState.PAUSED), (pygame.K_h, B.GameState.HELP)):
        g._handle_key_down(key)
        assert g.state == state
        g.update()
        g.render()
        g._handle_key_down(key)
        assert g.state == B.GameState.BOSS_FIGHT, state
    g.player.x, g.player.y = -300, 900
    for _ in range(120):
        g.update()
    assert not g.player.alive and g.player.lives == 2


def fight_boss(seed=0, on_frame=None):
    """Vence al jefe solo con teclas sobre Game. Devuelve (ganó, vidas, segundos)."""
    held = Keys()
    pygame.key.get_pressed = lambda: held
    random.seed(seed)
    g = new_game()
    g._start_level(30)
    boss, frames, path, lives = g.boss_fight, 0, [], 3
    while g.state == B.GameState.BOSS_FIGHT and frames < 60 * 300:
        p, level = g.player, g.current_level
        if p.lives != lives:
            lives, path = p.lives, []
        d, jump = 0, False
        todo = [a for a in boss.antennas_to_install if not a["installed"]]
        on_roof = 1069 <= p.x <= 1220 and p.y <= 652
        if not p.alive:
            pass
        elif not path and frames % STEP == 0 and (todo or not on_roof):
            probe = B.Player(B.Rico)
            probe.__dict__.update(p.__dict__)
            probe.character = B.Rico()
            if todo:
                a = min(todo, key=lambda a: abs(a["x"] - p.x))
                path = plan(probe, level, lambda q: abs(q.x - a["x"]) < 40 and abs(q.y - a["y"]) < 40,
                            (a["x"], a["y"]))
            else:
                path = plan(probe, level, lambda q: q.on_ground and 1080 < q.x < 1210, (1140, 652))
            path = [(act[0], act[1] and i == 0) for act in path or () for i in range(STEP)]
        if path:
            d, jump = path.pop(0)
        elif on_roof and not todo:  # bajo el jefe: seguirlo y caerle encima
            aim = min(max(boss.boss_x, 1085), 1205)
            d = 0 if abs(aim - p.x) < 12 else (1 if aim > p.x else -1)
            jump = p.on_ground or (p.can_double_jump and p.vy > -1.5 and p.y > boss.boss_y - 75)
        if boss.phase == 4:
            g._handle_key_down(pygame.K_e)
        if jump:
            g._handle_key_down(pygame.K_SPACE)
        held.clear()
        held.update(keys_for(-d if boss.controls_swapped else d))
        g.update()
        frames += 1
        if on_frame:
            on_frame(g, frames)
    return g.state == B.GameState.CREDITS, g.player.lives, frames * DT


def check_boss():
    assert any(fight_boss(s)[0] for s in range(3)), "el jefe no se pudo vencer"


if __name__ == "__main__":
    with Pool() as pool:
        errors = [e for e in pool.map(check_level, range(1, 31), chunksize=1) if e]
        worst = max(pool.map(random_walk, range(1, 31), chunksize=1))
    assert not errors, "\n".join(errors)
    print("OK niveles: antenas y salida alcanzables en los 30")
    assert worst <= MAX_JUMP_PX, f"teletransporte de {worst:.0f}px"
    print(f"OK sin teletransportes: mayor movimiento en un frame {worst:.0f}px")
    for check in (check_swing, check_timers, check_effects_setting, check_save, check_codes,
                  check_boss_rules, check_boss):
        check()
        print("OK", check.__name__)
