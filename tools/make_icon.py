"""Draws the app icon from the game's own art.   usage: python tools/make_icon.py <out.iconset>

macOS grid: 1024 canvas, 824 squircle, transparent around it. Rico over the fiber-amber "//" of the title;
big flat shapes, so it still reads at 32 px.
"""
import os
import sys

os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pygame

import bandwidth_game as B


def icon():
    pygame.init()
    pygame.display.set_mode((1, 1))
    body = pygame.Rect(100, 100, 824, 824)
    art = pygame.Surface(body.size, pygame.SRCALPHA)
    for y in range(body.h):                                  # dusk over the city
        k = y / body.h
        art.fill([int(a + (b - a) * k) for a, b in zip((22, 26, 60), (92, 52, 110))], (0, y, body.w, 1))
    for x in (60, 330):                                      # the "//" of BAND//WIDTH
        pygame.draw.polygon(art, B.AMBER, [(x + 300, 0), (x + 430, 0), (x + 130, body.h), (x, body.h)])
    rico = B.Rico()
    rico.anim_state, rico.anim_frame = B.AnimState.IDLE, 0
    spr = B.ink_sprite(rico._paint, 80, 96, out=4, halo=False)          # 320 x 384
    spr = spr.subsurface(spr.get_bounding_rect())
    k = 1180 / spr.get_height()
    spr = pygame.transform.smoothscale(spr, (int(spr.get_width() * k), 1180))
    art.blit(spr, spr.get_rect(midtop=(body.w // 2, 90)))   # head and chest fill it; the legs run off the edge
    mask = pygame.Surface((body.w * 4, body.h * 4), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=185 * 4)
    art.blit(pygame.transform.smoothscale(mask, body.size), (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    canvas = pygame.Surface((1024, 1024), pygame.SRCALPHA)
    canvas.blit(art, body)
    return canvas


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    big = icon()
    for size in (16, 32, 128, 256, 512):
        for scale, tag in ((1, ""), (2, "@2x")):
            pygame.image.save(pygame.transform.smoothscale(big, (size * scale,) * 2),
                              f"{out}/icon_{size}x{size}{tag}.png")
