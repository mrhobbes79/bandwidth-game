#!/usr/bin/env python3
"""Autochequeo del dibujo: nada truena y lo jugable se lee.   python test_visual.py   (~20 s)

Complementa a test_bandwidth.py, que casi no dibuja.
"""
import os, random, sys, tempfile
os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp(prefix="bw-visual-")
os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
sys.dont_write_bytecode = True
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


if __name__ == "__main__":
    check_loading()
    print("OK carga por pasos")
    check_screens()
    print("OK pantallas en", *B.STRINGS)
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
