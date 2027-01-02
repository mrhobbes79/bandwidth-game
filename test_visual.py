#!/usr/bin/env python3
"""Autochequeo del dibujo: nada truena y lo jugable se lee.   python test_visual.py   (~20 s)

Complementa a test_bandwidth.py, que casi no dibuja.
"""
import ast, os, random, sys, tempfile
os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp(prefix="bw-visual-")
os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
sys.dont_write_bytecode = True
from multiprocessing import Pool
import numpy as np
import pygame
import bandwidth_game as B


class Keys(dict):
    def __getitem__(self, k):
        return self.get(k, False)


held = Keys()
pygame.key.get_pressed = lambda: held


def lum(c):
    f = lambda v: v / 3294.6 if v <= 10.3 else ((v / 255 + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def ratio(a, b):
    a, b = sorted((lum(a), lum(b)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def edge_contrast(g, plat):
    """Contraste entre el aire sobre la plataforma y su borde. Mediana de 5 puntos: un NPC puede tapar alguno."""
    out = []
    for k in (0.08, 0.29, 0.5, 0.71, 0.92):
        x, y = g.camera.world_to_screen(plat.rect.left + plat.rect.width * k, plat.rect.top)
        if 4 < x < B.WIDTH - 4 and B.HUD.STRIP_H + 24 < y < B.HEIGHT - 12:
            air = g.screen.get_at((x, y - 3))
            out.append(max(ratio(air, g.screen.get_at((x, y + d))) for d in range(6)))
    return sorted(out)[len(out) // 2] if len(out) > 2 else None


def door_mask(g, is_open):
    """Silueta de la puerta tomada de su propio dibujo."""
    sprite = B.exit_door(is_open)
    x, y = g.camera.world_to_screen(*g.exit_zone_rect.midbottom)
    s = pygame.Surface((B.WIDTH, B.HEIGHT), pygame.SRCALPHA)
    s.blit(sprite, (x - 58, y - 124))
    return pygame.surfarray.array_alpha(s) > 128


def outline(full, bare, mask, where=True):
    """Qué parte del contorno llega a 3:1: lo de afuera contra lo más contrastante a 4 px hacia adentro."""
    def lin(a):
        a = a.astype(float) / 255
        return np.where(a <= 0.03928, a / 12.92, ((a + 0.055) / 1.055) ** 2.4) @ [0.2126, 0.7152, 0.0722]
    edge = mask & ~(np.roll(mask, 1, 0) & np.roll(mask, -1, 0) & np.roll(mask, 1, 1) & np.roll(mask, -1, 1))
    edge[[0, -1]] = edge[:, [0, -1]] = False                                # el borde de la pantalla no es contorno
    x, y = np.nonzero(edge & where)
    behind, best = lin(bare[x, y]), np.zeros(len(x))
    for dx in range(-4, 5):
        for dy in range(-4, 5):
            if dx * dx + dy * dy <= 16:
                u, v = np.clip(x + dx, 0, B.WIDTH - 1), np.clip(y + dy, 0, B.HEIGHT - 1)
                ink = lin(full[u, v])
                best = np.maximum(best, mask[u, v] * (np.maximum(ink, behind) + 0.05) / (np.minimum(ink, behind) + 0.05))
    return best


def city_outlines(city):
    """Cada elemento jugable solo contra su ciudad, con la lluvia que le toca."""
    pygame.time.get_ticks = lambda: 4000
    found = {}
    for n in range(city * 3 + 1, min(30, city * 3 + 4)):
        random.seed(n)
        g = B.Game()
        g._start_level(n)
        lv = g.current_level
        g.hud.draw = lambda *a, **k: None
        lv.npcs.clear()
        for _ in range(90):
            g.weather.update(1 / 60, g.camera)
        g.weather.lightning_flash = 0
        every = {"plataforma": lv.platforms, "cable": lv.cables, "poste": lv.poles, "antena": lv.install_points,
                 "camión": lv.competitors, "inhibidor": lv.jammers}
        kept = {k: v[:] for k, v in every.items()}
        door, g._draw_exit = g._draw_exit, lambda s: None

        def shot(*names, player=False, leave=False):
            for k, v in every.items():
                v[:] = kept[k] if k in names else []
            g.player.alive = player
            g._draw_exit = door if leave else lambda s: None
            g.render()
            return pygame.surfarray.array3d(g.screen)

        for cam in [*range(0, lv.width - B.WIDTH, 900), lv.width - B.WIDTH]:
            g.camera.x, g.camera.y = cam, 290
            g.player.x, g.player.y, g.player.invincible_timer = cam + 640, 470, 0
            shot()                                                          # la cámara saltó: descartar el cuadro barrido
            empty, floor = shot(), shot("plataforma")
            views = {k: (shot(k), empty) for k in every if kept[k]}
            views["jugador"] = (shot(player=True), empty)
            if cam == lv.width - B.WIDTH:
                views["salida"] = (shot("plataforma", leave=True), floor)       # sin antenas pendientes = abierta
                views["salida cerrada"] = (shot("plataforma", "antena", leave=True), shot("plataforma", "antena"))
            for k, (full, bare) in views.items():
                mask = np.abs(full.astype(int) - bare).sum(-1) > 70
                near, top = np.zeros_like(mask), np.zeros_like(mask)                                  # solo lo que importa: canto, camioneta sin cable, anillos sin el alcance
                boxes = {"plataforma": [tuple(p.rect) for p in kept[k]] if k == "plataforma" else [],
                         "camión": [(c.x - 6, c.y - 60, 92, 66) for c in kept[k]] if k == "camión" else [],
                         "inhibidor": [(j.x - 68, j.y - 124, 136, 136) for j in kept[k]] if k == "inhibidor" else []}.get(k, [(0, 0, 9999, 1200)])
                for x, y, w, h in boxes:
                    sx, sy = g.camera.world_to_screen(x, y)
                    near[max(0, sx):max(0, sx + int(w)), max(0, sy):max(0, sy + h)] = True
                    if k == "plataforma":
                        top[max(0, sx):max(0, sx + int(w)), max(0, sy):max(0, sy + 8)] = True
                if k == "plataforma":
                    found.setdefault(k, []).append(outline(full, bare, near, top))
                elif mask.any():
                    found.setdefault(k, []).append(outline(full, bare, door_mask(g, k == "salida") if k.startswith("salida") else mask & near))
    return city, {k: 100 * (np.concatenate(v) >= 3).mean() for k, v in found.items()}


def check_outlines():
    with Pool() as pool:
        rows = pool.map(city_outlines, range(10), chunksize=1)
    for city, row in rows:
        print(f"   {B.CITY_DATA[city]['name']:<15}", "  ".join(f"{k} {v:.0f}%" for k, v in row.items()))
    low = [(B.CITY_DATA[c]["name"], k, round(v)) for c, row in rows for k, v in row.items() if v < 90]
    assert not low, f"menos de 90% del contorno a 3:1: {low}"


def run(level, cls, frames=100):
    random.seed(level)
    g = B.Game()
    g.selected_char_class = cls
    g._start_level(level)
    g.player.lives = 9
    worst = []
    held.clear()
    held.update({pygame.K_RIGHT: True, pygame.K_LSHIFT: True})
    for f in range(frames):
        if f % 25 == 0:
            g._handle_key_down(pygame.K_SPACE)
        if f == 40:
            g._handle_key_down(pygame.K_q)
        if f == 60:
            g.current_level.install_points[0].completed = True              # ráfaga de instalación
            ip = g.current_level.install_points[0]
            g.player.x, g.player.y = ip.x - 60, ip.y - 40
            g.camera.x, g.camera.y = max(0, ip.x - 640), max(0, min(480, ip.y - 360))
        g.update()
        if f == 80:
            g.player.character.special_active = False                       # las franjas de MorXel taparían la medición
        g.render()
        if f == 80:
            worst += [c for c in (edge_contrast(g, p) for p in g.current_level.platforms) if c]
    return g, worst


def check_font():
    """Todo el texto sale de la fuente del repo (la de pygame es GPL) y ninguna letra falta en ella."""
    with open(B.__file__, encoding="utf-8") as f:
        source = f.read()
    assert "Font(None" not in source and "SysFont" not in source, "usar get_font()"
    assert os.path.isabs(B.FONT_FILE) and os.path.isfile(os.path.join(os.path.dirname(B.FONT_FILE), "OFL.txt"))
    pygame.font.init()
    chars = {c for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Constant) and isinstance(n.value, str) for c in n.value}
    chars = sorted(c for c in chars if c.isprintable())
    look = lambda c: pygame.image.tobytes(pygame.font.Font(B.FONT_FILE, 28).render(c, True, B.WHITE), "RGBA")
    blank = look("\ue000")                                                  # el cuadro que sale cuando falta una letra
    missing = [c for c in chars if look(c) == blank]
    assert "ñ" in chars and not missing, f"sin dibujo en la fuente: {missing}"
    assert look("漢") == blank, "la prueba de arriba ya no detecta letras faltantes"
    plain, accent = (B.get_font(28).render(s, True, B.WHITE) for s in ("SI", "SÍ"))
    assert plain.rise == 0 < accent.rise == accent.get_height() - plain.get_height()
    keep, B.FONT_FILE = B.FONT_FILE, B.FONT_FILE + ".no"
    try:
        B.GameFont(28)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("sin el archivo debe tronar, no usar otra fuente")
    finally:
        B.FONT_FILE = keep


def check_credits():
    """La LGPL pide nombrar a pygame, su copyright y su licencia donde el juego ya muestra créditos."""
    for lang, lines in B.CreditsScreen.CREDITS_LINES.items():
        hits = [line for line in lines if "LGPL 2.1" in line]
        assert len(hits) == 1, f"{lang}: falta la línea de pygame"
        for part in ("pygame", "© 2000-2001 Pete Shinners", "THIRD-PARTY-NOTICES"):
            assert part in hits[0], f"{lang}: falta {part}"
        assert B.get_font(30).render(hits[0], True, B.WHITE).get_width() <= B.WIDTH - 40, f"{lang}: no cabe"


def check_loading():
    """La ciudad se hornea en pasos y cualquier avance se puede dibujar."""
    B.CityArt.cache, B.CityArt.active = {}, None
    g = B.Game()
    g._start_level(4)
    seen = 0
    while g._bake_step():
        g._render_loading(g.screen)
        seen += 1
    assert seen >= B.ParallaxBackground.STEPS and g.bake_progress == 1.0
    assert all(p._art is B.CityArt.active for p in g.current_level.platforms)
    g._start_level(5)                                                       # misma ciudad: solo plataformas
    sky = B.CityArt.active.sky
    g._finish_baking()
    assert B.CityArt.active.sky is sky, "la ciudad no se vuelve a hornear"


def check_screens():
    """Todas las pantallas, en los tres idiomas, con y sin progreso, completas y con efectos reducidos."""
    S = B.GameState
    for n, lang in enumerate(B.STRINGS):
        for done in (0, 14, 30):
            B.Motion.reduced = done == 14
            g = B.Game()
            B.current_language = lang
            for lv in range(1, done + 1):
                g.progression.complete_level(lv, 500)
            g.level_complete_screen.setup(1000, 800, 300, 2)
            g.level_complete_screen.display_timer = 5
            g.game_over_screen.timer = 2
            for state in (S.BOOT, S.LANG_SELECT, S.MAIN_MENU, S.OPTIONS, S.CITY_MAP, S.CHAR_SELECT, S.LEVEL_COMPLETE,
                          S.GAME_OVER, S.CREDITS, S.HELP):
                g.state = state
                g.render()
            g.state = S.CITY_MAP
            for city in range(10 if done == 30 and n == 0 else 1):
                g.city_map.selected = city
                g.render()
            g.cutscene.start(n)
            g.state = S.CUTSCENE
            g.render()
            g._start_level(1)
            for state, result in ((S.INSTALLING, None), (S.INSTALLING, "WEAK"), (S.PAUSED, None)):
                g.install_minigame.start()
                g.install_minigame.locked, g.install_minigame.result = bool(result), result
                g.state = state
                g.render()
    B.current_language, B.Motion.reduced = "ES", False


def check_neighbors():
    """Ningún vecino en el aire; el marco de ventana solo sobre una fachada."""
    for n in range(1, 31):
        level = B.LevelGenerator().generate(B.get_city_for_level(n), n)
        for npc in level.npcs:
            home = [p for p in level.platforms if p.rect.left < npc.x < p.rect.right and p.rect.top == npc.y]
            assert home, f"nivel {n}: vecino en el aire"
            assert not npc.in_window or isinstance(home[0], (B.Rooftop, B.WetConcrete)), n


def check_swap_warning():
    """Con los controles invertidos el aviso se ve en los tres idiomas, también con efectos reducidos."""
    for B.current_language in B.STRINGS:
        for B.Motion.reduced in (False, True):
            g = B.Game()
            g._start_level(30)
            g.boss_fight.hint_time = 0
            for on in (False, True):
                g.boss_fight.controls_swapped = on
                g.render()
                assert (g.screen.get_at((B.WIDTH // 2 - 120, B.HUD.STRIP_H + 4))[:3] == B.AMBER) is on
    B.current_language, B.Motion.reduced = "ES", False


if __name__ == "__main__":
    check_font()
    print("OK una sola fuente, con todas las letras")
    check_neighbors()
    check_swap_warning()
    print("OK vecinos con piso y aviso de controles invertidos")
    check_loading()
    print("OK carga por pasos")
    check_credits()
    print("OK créditos de pygame en los tres idiomas")
    check_screens()
    print("OK pantallas en", *B.STRINGS)
    check_outlines()
    print("OK 90% o más de cada contorno llega a 3:1 en las 10 ciudades")
    classes = list(B.CHARACTER_CLASSES.values())
    for reduced in (False, True):
        B.Motion.reduced = reduced
        for city in range(10):
            g, c = run(city * 3 + 1 if city < 9 else 28, classes[city % 4])
            # la tinta del contorno contra lo que haya detrás: 3:1 es el mínimo WCAG para gráficos
            assert not c or min(c) >= 3, f"ciudad {city}: borde de plataforma a {min(c):.1f}:1"
            if not reduced:
                print(f"OK ciudad {city} {B.CITY_DATA[city]['name']:<15} borde de plataforma mínimo {min(c):.1f}:1")
    for phase in (1, 2, 3, 4):
        g, _ = run(30, B.Rico, 5)
        b = g.boss_fight
        b.phase, b.glitch_active, b.flash_effect = phase, phase == 3, 8
        b._spawn_truck()
        b._spawn_fine_projectile()
        if phase == 4:
            b._start_antenna_phase()
        for _ in range(30):
            g.update()
            g.render()
    print("OK jefe: 4 fases")
    B.Motion.reduced = False
    g, _ = run(1, B.MorXel, 45)                                             # con el especial activo, el caso más ruidoso
    assert g.player.character.special_active
    random.seed(5)
    before = random.getstate()
    for _ in range(5):
        g.render()
    assert random.getstate() == before, "dibujar no debe gastar el azar del juego"
    print("OK dibujar no toca el azar de la partida")
