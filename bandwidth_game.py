#!/usr/bin/env python3
"""BAND//WIDTH — A WISP Telecom Platformer Runner"""
import pygame
import numpy as np
import math
import random
import re
import json
import os
import sys
import time
import traceback
from dataclasses import dataclass, field
from enum import Enum, auto
from functools import lru_cache
from typing import List, Dict, Optional, Tuple

# Outfit Bold (SIL OFL 1.1): va junto al juego, desde el código o dentro del paquete (_MEIPASS).
FONT_FILE = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))),
                         "assets", "fonts", "Outfit-Bold.ttf")

class Text(pygame.Surface):
    rise = 0                                # lo que un acento de mayúscula sobresale por arriba de la caja

class GameFont(pygame.font.Font):
    """Outfit en la caja de la fuente que traía pygame: los tamaños y las posiciones del juego se miden con ella.

    La mayúscula queda centrada a 0.30 del tamaño y la caja mide 0.687; solo crece si un acento o una cola no cabe.
    Los dígitos ocupan todos el mismo ancho, para que los contadores no bailen, y el espacio es el de antes: el de
    Outfit junta las palabras a tamaño de HUD. Sin el archivo truena: no hay fuente de reserva.
    """
    def __init__(self, size):
        super().__init__(FONT_FILE, max(1, round(size * 0.72)))
        self.base, self.box_h = round(size * 0.554), round(size * 0.687)
        self.widths = dict.fromkeys("0123456789", round(size * 0.45)) | {" ": round(size * 0.19)}

    @lru_cache(maxsize=64)                  # más que los textos de cualquier pantalla; no se dibuja sobre el resultado
    def render(self, text, antialias, color):
        glyphs = self.metrics(text)
        base = max([self.base] + [m[3] for m in glyphs])
        height = base + max([self.box_h - self.base] + [-m[2] for m in glyphs])
        parts, x = [], 0
        for part in filter(None, re.split(r"([0-9 ])", text)):
            img = super().render(part, antialias, color)
            back = min(0, self.metrics(part)[0][0])                         # la j arranca antes de su origen
            w = self.widths.get(part, img.get_width() + back)
            parts.append((img, (x + back + (w - img.get_width() - back) // 2, base - self.get_ascent())))
            x += w
        out = Text((x, height), pygame.SRCALPHA)
        out.blits(parts)
        out.rise = base - self.base
        return out

# Una fuente por tamaño, compartida por todas las pantallas.
_FONT_CACHE: Dict[int, GameFont] = {}
def get_font(size: int) -> GameFont:
    f = _FONT_CACHE.get(size)
    if f is None:
        f = _FONT_CACHE[size] = GameFont(size)
    return f

def put(surface, txt, pos):
    """Copia un texto por su caja: con o sin acentos, todos quedan sobre el mismo renglón."""
    return surface.blit(txt, (pos[0], pos[1] - txt.rise))

def fit_text(text, size, color, max_w):
    """Render text, shrinking the font until it fits in max_w."""
    surf = get_font(size).render(text, True, color)
    while surf.get_width() > max_w and size > 12:
        size -= 1
        surf = get_font(size).render(text, True, color)
    return surf

def draw_hint(surface, text, center_y, center_x=None):
    """Centered hint on a dark backing, readable over any background."""
    txt = get_font(30).render(text, True, HUD.TEXT)
    box = txt.get_rect(center=(center_x or WIDTH // 2, center_y)).inflate(28, 16)
    back = pygame.Surface(box.size, pygame.SRCALPHA)
    back.fill((0x1A, 0x1A, 0x2E, 204))
    surface.blit(back, box)
    surface.blit(txt, (box.x + 14, box.y + 8))

# ============================================================
# SECTION 2: CONSTANTS, COLORS, PHYSICS
# ============================================================
WIDTH = 1280
HEIGHT = 720
FPS = 60
TILE = 32

# Physics constants
GRAVITY = 0.5
MAX_FALL = 15
JUMP_FORCE = -13
DOUBLE_JUMP_FORCE = -10
RUN_SPEED = 7
SPRINT_SPEED = 11
AIR_CONTROL = 0.7
WALL_SLIDE_SPEED = 3.0
COYOTE_TIME = 8
JUMP_BUFFER = 6
WET_FRICTION = 0.4

# Colors
SKY_DAY = (135, 206, 235)
SKY_NIGHT = (15, 15, 40)
CONCRETE = (180, 175, 170)
FIBER_CABLE = (255, 165, 0)
SIGNAL_GOOD = (0, 255, 120)
SIGNAL_BAD = (255, 50, 50)
DIALOG_BG = (20, 20, 35)
DIALOG_BORDER = (0, 220, 180)
UI_ACCENT = (180, 0, 255)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED = (255, 0, 0)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)
YELLOW = (255, 255, 0)
ORANGE = (255, 165, 0)
MAGENTA = (255, 0, 255)

# Scoring
INSTALL_EXCELLENT = 500
INSTALL_GOOD = 200
CABLE_SWING = 25
PERFECT_LANDING = 100
NO_DAMAGE = 300
BEAT_COMPETITOR = 400
JAMMER_DESTROYED = 250
TIME_BONUS_PER_SEC = 50
SPEED_RUN = 1000


class GameState(Enum):
    BOOT = auto()
    LANG_SELECT = auto()
    MAIN_MENU = auto()
    CHAR_SELECT = auto()
    CITY_MAP = auto()
    PLAYING = auto()
    PAUSED = auto()
    INSTALLING = auto()
    CUTSCENE = auto()
    LEVEL_COMPLETE = auto()
    GAME_OVER = auto()
    CREDITS = auto()
    BOSS_FIGHT = auto()
    HELP = auto()
    OPTIONS = auto()
    ATTRACT = auto()     # solo en el modo stand
    INITIALS = auto()    # solo en el modo stand


class AnimState(Enum):
    IDLE = auto()
    RUN = auto()
    JUMP = auto()
    FALL = auto()
    CLIMB = auto()
    INSTALL = auto()
    DEATH = auto()
    CABLE_SWING = auto()
    WALL_SLIDE = auto()
    SPECIAL = auto()


class SurfaceType(Enum):
    CONCRETE = auto()
    METAL = auto()
    WET = auto()
    GRATE = auto()
    CABLE = auto()
    ANTENNA = auto()


class BubbleType(Enum):
    SPEECH = auto()
    THOUGHT = auto()
    SHOUT = auto()
    RADIO = auto()


# ============================================================
# SECTION 3: LANGUAGE SYSTEM
# ============================================================
STRINGS = {
    "EN": {
        "title": "BAND//WIDTH",
        "save_failed": "Your progress could NOT be saved. Check disk space and permissions.",
        "boot_skip": "ENTER: skip",
        "menu_help": "H: Help",
        "map_hint": "ARROWS: choose   ENTER: play   ESC: back",
        "char_hint": "ARROWS: choose   ENTER: select   ESC: back",
        "subtitle": "A WISP Telecom Platformer",
        "levels_range": "Levels",
        "rival": "Rival",
        "hazard": "Hazard",
        "hz_heat": "Heat",
        "hz_smog": "Smog",
        "hz_drones": "Drones",
        "hz_vertical": "Heights",
        "hz_skyscrapers": "Skyscrapers",
        "hz_altitude": "Altitude",
        "hz_wind": "Wind",
        "hz_hurricane": "Hurricane",
        "hz_all": "Everything",
        "installs": "Installs",
        "time_bonus": "Time bonus",
        "no_damage_bonus": "No-damage bonus",
        "next_level": "Press ENTER for next level",
        "scoring": "SCORING",
        "sc_excellent": "Excellent install",
        "sc_good": "Good install",
        "sc_competitor": "Beat competitor",
        "sc_jammer": "Jammer destroyed",
        "options_hint": "LEFT/RIGHT to adjust  |  ENTER to select",
        "boss_name": "THE LORD OF SPECTRUM",
        "exit": "EXIT",
        "swapped": "CONTROLS REVERSED",
        "boss_hint_1": "Stomp him! Dodge the fines",
        "boss_hint_2": "Armored trucks: dodge them, never stomp",
        "boss_hint_3": "Interference! He is reversing your controls",
        "boss_hint_4": "Install the 5 antennas with E",
        "hp_cable": "Fiber cable: grab it with E and swing",
        "hp_pole": "Pole: grab it with E, climb up or down",
        "hp_antenna": "Antenna: press E and lock the signal",
        "hp_jammer": "Jammer: stomp it 3 times",
        "hp_truck": "Rival truck: roof +400, sides hurt",
        "hp_exit": "Exit: opens once every antenna is up",
        "hp_title": "ON THE ROOFTOPS",
        "phase": "Phase",
        "antennas": "Antennas",
        "desc_rico": "Cable Whip: pulls him to poles",
        "desc_vero": "Scan: freezes jammers",
        "desc_aurelio": "Ghost relay antenna",
        "desc_morxel": "Reboot: shuts obstacles down",
        "unlock_rico": "Available from start",
        "unlock_vero": "Complete Mexico City (level 6)",
        "unlock_aurelio": "Complete São Paulo (level 15)",
        "unlock_morxel": "Beat the final boss (level 30)",
        "code_wispa": "+25% speed!",
        "code_michelada": "perfect signal!",
        "code_cambalache": "Don Aurelio is here to help!",
        "aurelio_tip": "Lost, kid? Take a breather. Install every antenna, then head for the exit.",
        "confirm_new": "Starting over erases your progress. ENTER: confirm  |  other key: cancel",
        "save_damaged": "Your save file was damaged. It was set aside as a .bak copy.",
        "start": "NEW GAME",
        "continue_game": "CONTINUE",
        "select_char": "SELECT CHARACTER",
        "options": "OPTIONS",
        "quit": "QUIT",
        "paused": "PAUSED",
        "resume": "RESUME",
        "game_over": "GAME OVER",
        "level_complete": "LEVEL COMPLETE!",
        "excellent": "EXCELLENT!",
        "good": "GOOD",
        "weak": "WEAK SIGNAL",
        "lives": "LIVES",
        "score": "SCORE",
        "time_label": "TIME",
        "install_prompt": "Press E to install antenna",
        "skip": "Press ENTER to skip",
        "connection_lost": "CONNECTION LOST",
        "press_start": "Press ENTER to start",
        "language_select": "SELECT LANGUAGE",
        "controls": "CONTROLS",
        "back": "BACK",
        "city_cdmx": "Mexico City",
        "city_monterrey": "Monterrey",
        "city_guadalajara": "Guadalajara",
        "city_tijuana": "Tijuana",
        "city_dallas": "Dallas",
        "city_chicago": "Chicago",
        "city_rio": "Rio de Janeiro",
        "city_sao_paulo": "São Paulo",
        "city_bogota": "Bogotá",
        "city_buenos_aires": "Buenos Aires",
        "city_miami": "Miami",
        "city_final": "Final Showdown",
        "signal_strength": "SIGNAL STRENGTH",
        "installing": "INSTALLING...",
        "press_space_lock": "Press SPACE to lock signal",
        "retry": "RETRY",
        "main_menu": "MAIN MENU",
        "unlocked": "CHARACTER UNLOCKED!",
        "locked": "LOCKED",
        "speed": "SPEED",
        "jump_stat": "JUMP",
        "grip": "GRIP",
        "install_skill": "INSTALL",
        "special": "SPECIAL",
        "loading": "LOADING...",
        "checkpoint": "CHECKPOINT!",
        "bonus": "BONUS!",
        "perfect": "PERFECT!",
        "combo": "COMBO!",
        "rain_warning": "Rain incoming!",
        "wind_warning": "Strong winds!",
        "help_title": "CONTROLS & INSTRUCTIONS",
        "help_move": "WASD / Arrow Keys - Move",
        "help_jump": "SPACE - Jump / Double Jump",
        "help_sprint": "SHIFT - Sprint",
        "help_interact": "E - Interact / Install Antenna",
        "help_special": "Q - Special Ability",
        "help_pause": "ESC - Pause",
        "help_fullscreen": "F - Toggle Fullscreen",
        "help_skip": "TAB - Skip Dialog / Cutscene",
        "help_info": "H - This Help Screen",
        "help_howto_title": "HOW TO PLAY",
        "help_howto_1": "Run across rooftops, climb poles, and swing on fiber cables.",
        "help_howto_2": "Install antennas at marked locations — time your signal!",
        "help_howto_3": "Avoid competitors, RF jammers, and bad weather.",
        "help_howto_4": "Each character has a unique special ability (Q key).",
        "help_howto_5": "Reach the end of each level to advance to the next city.",
        "help_press_close": "Press H or ESC to close",
        "options_title": "OPTIONS",
        "opt_music_vol": "Music Volume",
        "opt_sfx_vol": "SFX Volume",
        "opt_language": "Language",
        "opt_fullscreen": "Fullscreen",
        "opt_screenshake": "Screen Shake",
        "opt_effects": "Visual Effects",
        "opt_full": "FULL",
        "opt_reduced": "REDUCED",
        "opt_on": "ON",
        "opt_off": "OFF",
        "opt_back": "Back to Menu",
        "opt_credits": "Credits",
        "today_board": "TODAY'S BOARD",
        "any_button": "PRESS ANY BUTTON",
        "staff_keys": "choose|accept|other days|back",
        "date": "{month} {day}",
        "months": "January February March April May June July August September October November December",
        "board_empty": "Empty board. First place is open.",
        "any_key": "PRESS ANY KEY",
        "today_rank": "TODAY",
        "initials": "ENTER YOUR INITIALS",
        "initials_hint": "Type or use the arrows. ENTER saves.",
        "times_up": "TIME'S UP",
        "staff_title": "BOOTH STAFF",
        "staff_back": "Back to the game",
        "staff_clear": "Clear today's board",
        "staff_sure": "ENTER again to clear",
        "staff_close": "Close the game",
        "board_unsaved": "The board is not being saved.",
    },
    "ES": {
        "title": "BAND//WIDTH",
        "save_failed": "NO se pudo guardar tu progreso. Revisa el espacio en disco y los permisos.",
        "boot_skip": "ENTER: saltar",
        "menu_help": "H: Ayuda",
        "map_hint": "FLECHAS: elegir   ENTER: jugar   ESC: volver",
        "char_hint": "FLECHAS: elegir   ENTER: aceptar   ESC: volver",
        "subtitle": "Un juego de plataformas WISP",
        "levels_range": "Niveles",
        "rival": "Rival",
        "hazard": "Peligro",
        "hz_heat": "Calor",
        "hz_smog": "Smog",
        "hz_drones": "Drones",
        "hz_vertical": "Alturas",
        "hz_skyscrapers": "Rascacielos",
        "hz_altitude": "Altitud",
        "hz_wind": "Viento",
        "hz_hurricane": "Huracán",
        "hz_all": "Todo",
        "installs": "Instalaciones",
        "time_bonus": "Bono de tiempo",
        "no_damage_bonus": "Bono sin daño",
        "next_level": "Presiona ENTER para el siguiente nivel",
        "scoring": "PUNTOS",
        "sc_excellent": "Instalación excelente",
        "sc_good": "Instalación buena",
        "sc_competitor": "Vencer al competidor",
        "sc_jammer": "Jammer destruido",
        "options_hint": "IZQ/DER para ajustar  |  ENTER para elegir",
        "boss_name": "EL SEÑOR DEL ESPECTRO",
        "exit": "SALIDA",
        "swapped": "CONTROLES INVERTIDOS",
        "boss_hint_1": "¡Písalo! Esquiva las multas",
        "boss_hint_2": "Camiones blindados: esquívalos, no se pisan",
        "boss_hint_3": "¡Interferencia! Te invierte los controles",
        "boss_hint_4": "Instala las 5 antenas con E",
        "hp_cable": "Cable de fibra: agárralo con E y colúmpiate",
        "hp_pole": "Poste: agárralo con E y sube o baja",
        "hp_antenna": "Antena: presiona E y fija la señal",
        "hp_jammer": "Jammer: písalo 3 veces",
        "hp_truck": "Camión rival: techo +400, los lados dañan",
        "hp_exit": "Salida: abre al instalar todas las antenas",
        "hp_title": "EN LAS AZOTEAS",
        "phase": "Fase",
        "antennas": "Antenas",
        "desc_rico": "Látigo: lo jala a los postes",
        "desc_vero": "Escaneo: congela jammers",
        "desc_aurelio": "Antena fantasma de relevo",
        "desc_morxel": "Reinicio: apaga obstáculos",
        "unlock_rico": "Disponible desde el inicio",
        "unlock_vero": "Completa CDMX (nivel 6)",
        "unlock_aurelio": "Completa São Paulo (nivel 15)",
        "unlock_morxel": "Vence al jefe final (nivel 30)",
        "code_wispa": "¡+25% de velocidad!",
        "code_michelada": "¡señal perfecta!",
        "code_cambalache": "¡Don Aurelio viene a ayudar!",
        "aurelio_tip": "¿Perdido, muchacho? Toma aire. Instala todas las antenas y luego busca la salida.",
        "confirm_new": "Empezar de nuevo borra tu progreso. ENTER: confirmar  |  otra tecla: cancelar",
        "save_damaged": "Tu partida guardada estaba dañada. Se apartó como copia .bak.",
        "start": "NUEVO JUEGO",
        "continue_game": "CONTINUAR",
        "select_char": "ELEGIR PERSONAJE",
        "options": "OPCIONES",
        "quit": "SALIR",
        "paused": "PAUSA",
        "resume": "REANUDAR",
        "game_over": "FIN DEL JUEGO",
        "level_complete": "¡NIVEL COMPLETO!",
        "excellent": "¡EXCELENTE!",
        "good": "BIEN",
        "weak": "SEÑAL DÉBIL",
        "lives": "VIDAS",
        "score": "PUNTAJE",
        "time_label": "TIEMPO",
        "install_prompt": "Presiona E para instalar antena",
        "skip": "Presiona ENTER para saltar",
        "connection_lost": "CONEXIÓN PERDIDA",
        "press_start": "Presiona ENTER para iniciar",
        "language_select": "SELECCIONAR IDIOMA",
        "controls": "CONTROLES",
        "back": "VOLVER",
        "city_cdmx": "Ciudad de México",
        "city_monterrey": "Monterrey",
        "city_guadalajara": "Guadalajara",
        "city_tijuana": "Tijuana",
        "city_dallas": "Dallas",
        "city_chicago": "Chicago",
        "city_rio": "Río de Janeiro",
        "city_sao_paulo": "São Paulo",
        "city_bogota": "Bogotá",
        "city_buenos_aires": "Buenos Aires",
        "city_miami": "Miami",
        "city_final": "Enfrentamiento Final",
        "signal_strength": "FUERZA DE SEÑAL",
        "installing": "INSTALANDO...",
        "press_space_lock": "Presiona ESPACIO para fijar señal",
        "retry": "REINTENTAR",
        "main_menu": "MENÚ PRINCIPAL",
        "unlocked": "¡PERSONAJE DESBLOQUEADO!",
        "locked": "BLOQUEADO",
        "speed": "VELOCIDAD",
        "jump_stat": "SALTO",
        "grip": "AGARRE",
        "install_skill": "INSTALACIÓN",
        "special": "ESPECIAL",
        "loading": "CARGANDO...",
        "checkpoint": "¡PUNTO DE CONTROL!",
        "bonus": "¡BONUS!",
        "perfect": "¡PERFECTO!",
        "combo": "¡COMBO!",
        "rain_warning": "¡Lluvia en camino!",
        "wind_warning": "¡Vientos fuertes!",
        "help_title": "CONTROLES E INSTRUCCIONES",
        "help_move": "WASD / Flechas - Mover",
        "help_jump": "ESPACIO - Saltar / Doble Salto",
        "help_sprint": "SHIFT - Correr",
        "help_interact": "E - Interactuar / Instalar Antena",
        "help_special": "Q - Habilidad Especial",
        "help_pause": "ESC - Pausa",
        "help_fullscreen": "F - Pantalla Completa",
        "help_skip": "TAB - Saltar Diálogo / Escena",
        "help_info": "H - Esta Pantalla de Ayuda",
        "help_howto_title": "CÓMO JUGAR",
        "help_howto_1": "Corre por techos, sube postes y colúmpiate en cables de fibra.",
        "help_howto_2": "Instala antenas en los puntos marcados — ¡sincroniza la señal!",
        "help_howto_3": "Evita competidores, jammers RF y mal clima.",
        "help_howto_4": "Cada personaje tiene una habilidad especial única (tecla Q).",
        "help_howto_5": "Llega al final de cada nivel para avanzar a la siguiente ciudad.",
        "help_press_close": "Presiona H o ESC para cerrar",
        "options_title": "OPCIONES",
        "opt_music_vol": "Volumen Música",
        "opt_sfx_vol": "Volumen Efectos",
        "opt_language": "Idioma",
        "opt_fullscreen": "Pantalla Completa",
        "opt_screenshake": "Vibración de Pantalla",
        "opt_effects": "Efectos Visuales",
        "opt_full": "COMPLETOS",
        "opt_reduced": "REDUCIDOS",
        "opt_on": "SÍ",
        "opt_off": "NO",
        "opt_back": "Volver al Menú",
        "opt_credits": "Créditos",
        "today_board": "TABLA DE HOY",
        "any_button": "PRESIONA CUALQUIER BOTÓN",
        "staff_keys": "elegir|aceptar|otros días|volver",
        "date": "{day} de {month}",
        "months": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
        "board_empty": "Tabla vacía. El primer lugar está libre.",
        "any_key": "PRESIONA CUALQUIER TECLA",
        "today_rank": "HOY",
        "initials": "INGRESA TUS INICIALES",
        "initials_hint": "Escribe o usa las flechas. ENTER guarda.",
        "times_up": "SE ACABÓ EL TIEMPO",
        "staff_title": "PERSONAL DEL STAND",
        "staff_back": "Volver al juego",
        "staff_clear": "Borrar la tabla de hoy",
        "staff_sure": "ENTER otra vez para borrar",
        "staff_close": "Cerrar el juego",
        "board_unsaved": "La tabla no se está guardando.",
    },
    "PT": {
        "title": "BAND//WIDTH",
        "save_failed": "NÃO foi possível salvar seu progresso. Verifique o espaço em disco e as permissões.",
        "boot_skip": "ENTER: pular",
        "menu_help": "H: Ajuda",
        "map_hint": "SETAS: escolher   ENTER: jogar   ESC: voltar",
        "char_hint": "SETAS: escolher   ENTER: confirmar   ESC: voltar",
        "subtitle": "Um jogo de plataforma WISP",
        "levels_range": "Níveis",
        "rival": "Rival",
        "hazard": "Perigo",
        "hz_heat": "Calor",
        "hz_smog": "Poluição",
        "hz_drones": "Drones",
        "hz_vertical": "Alturas",
        "hz_skyscrapers": "Arranha-céus",
        "hz_altitude": "Altitude",
        "hz_wind": "Vento",
        "hz_hurricane": "Furacão",
        "hz_all": "Tudo",
        "installs": "Instalações",
        "time_bonus": "Bônus de tempo",
        "no_damage_bonus": "Bônus sem dano",
        "next_level": "Pressione ENTER para o próximo nível",
        "scoring": "PONTOS",
        "sc_excellent": "Instalação excelente",
        "sc_good": "Instalação boa",
        "sc_competitor": "Vencer concorrente",
        "sc_jammer": "Jammer destruído",
        "options_hint": "ESQ/DIR para ajustar  |  ENTER para escolher",
        "boss_name": "O SENHOR DO ESPECTRO",
        "exit": "SAÍDA",
        "swapped": "CONTROLES INVERTIDOS",
        "boss_hint_1": "Pise nele! Desvie das multas",
        "boss_hint_2": "Caminhões blindados: desvie, não pise",
        "boss_hint_3": "Interferência! Ele inverte os controles",
        "boss_hint_4": "Instale as 5 antenas com E",
        "hp_cable": "Cabo de fibra: agarre com E e balance",
        "hp_pole": "Poste: agarre com E e suba ou desça",
        "hp_antenna": "Antena: aperte E e trave o sinal",
        "hp_jammer": "Jammer: pise 3 vezes",
        "hp_truck": "Caminhão rival: teto +400, os lados ferem",
        "hp_exit": "Saída: abre com todas as antenas",
        "hp_title": "NOS TELHADOS",
        "phase": "Fase",
        "antennas": "Antenas",
        "desc_rico": "Chicote: puxa até os postes",
        "desc_vero": "Scan: congela jammers",
        "desc_aurelio": "Antena fantasma de relé",
        "desc_morxel": "Reinício: desliga obstáculos",
        "unlock_rico": "Disponível desde o início",
        "unlock_vero": "Complete CDMX (nível 6)",
        "unlock_aurelio": "Complete São Paulo (nível 15)",
        "unlock_morxel": "Vença o chefe final (nível 30)",
        "code_wispa": "+25% de velocidade!",
        "code_michelada": "sinal perfeito!",
        "code_cambalache": "Don Aurelio veio ajudar!",
        "aurelio_tip": "Perdido, garoto? Respire fundo. Instale todas as antenas e depois procure a saída.",
        "confirm_new": "Recomeçar apaga seu progresso. ENTER: confirmar  |  outra tecla: cancelar",
        "save_damaged": "Seu jogo salvo estava danificado. Foi guardado como cópia .bak.",
        "start": "NOVO JOGO",
        "continue_game": "CONTINUAR",
        "select_char": "ESCOLHER PERSONAGEM",
        "options": "OPÇÕES",
        "quit": "SAIR",
        "paused": "PAUSADO",
        "resume": "RETOMAR",
        "game_over": "FIM DE JOGO",
        "level_complete": "NÍVEL COMPLETO!",
        "excellent": "EXCELENTE!",
        "good": "BOM",
        "weak": "SINAL FRACO",
        "lives": "VIDAS",
        "score": "PONTUAÇÃO",
        "time_label": "TEMPO",
        "install_prompt": "Pressione E para instalar antena",
        "skip": "Pressione ENTER para pular",
        "connection_lost": "CONEXÃO PERDIDA",
        "press_start": "Pressione ENTER para iniciar",
        "language_select": "SELECIONAR IDIOMA",
        "controls": "CONTROLES",
        "back": "VOLTAR",
        "city_cdmx": "Cidade do México",
        "city_monterrey": "Monterrey",
        "city_guadalajara": "Guadalajara",
        "city_tijuana": "Tijuana",
        "city_dallas": "Dallas",
        "city_chicago": "Chicago",
        "city_rio": "Rio de Janeiro",
        "city_sao_paulo": "São Paulo",
        "city_bogota": "Bogotá",
        "city_buenos_aires": "Buenos Aires",
        "city_miami": "Miami",
        "city_final": "Confronto Final",
        "signal_strength": "FORÇA DO SINAL",
        "installing": "INSTALANDO...",
        "press_space_lock": "Pressione ESPAÇO para travar sinal",
        "retry": "TENTAR NOVAMENTE",
        "main_menu": "MENU PRINCIPAL",
        "unlocked": "PERSONAGEM DESBLOQUEADO!",
        "locked": "BLOQUEADO",
        "speed": "VELOCIDADE",
        "jump_stat": "PULO",
        "grip": "ADERÊNCIA",
        "install_skill": "INSTALAÇÃO",
        "special": "ESPECIAL",
        "loading": "CARREGANDO...",
        "checkpoint": "CHECKPOINT!",
        "bonus": "BÔNUS!",
        "perfect": "PERFEITO!",
        "combo": "COMBO!",
        "rain_warning": "Chuva chegando!",
        "wind_warning": "Ventos fortes!",
        "help_title": "CONTROLES E INSTRUÇÕES",
        "help_move": "WASD / Setas - Mover",
        "help_jump": "ESPAÇO - Pular / Pulo Duplo",
        "help_sprint": "SHIFT - Correr",
        "help_interact": "E - Interagir / Instalar Antena",
        "help_special": "Q - Habilidade Especial",
        "help_pause": "ESC - Pausar",
        "help_fullscreen": "F - Tela Cheia",
        "help_skip": "TAB - Pular Diálogo / Cena",
        "help_info": "H - Esta Tela de Ajuda",
        "help_howto_title": "COMO JOGAR",
        "help_howto_1": "Corra pelos telhados, suba postes e balance nos cabos de fibra.",
        "help_howto_2": "Instale antenas nos pontos marcados — sincronize o sinal!",
        "help_howto_3": "Evite concorrentes, jammers RF e mau tempo.",
        "help_howto_4": "Cada personagem tem uma habilidade especial única (tecla Q).",
        "help_howto_5": "Chegue ao final de cada nível para avançar para a próxima cidade.",
        "help_press_close": "Pressione H ou ESC para fechar",
        "options_title": "OPÇÕES",
        "opt_music_vol": "Volume Música",
        "opt_sfx_vol": "Volume Efeitos",
        "opt_language": "Idioma",
        "opt_fullscreen": "Tela Cheia",
        "opt_screenshake": "Vibração de Tela",
        "opt_effects": "Efeitos Visuais",
        "opt_full": "COMPLETOS",
        "opt_reduced": "REDUZIDOS",
        "opt_on": "SIM",
        "opt_off": "NÃO",
        "opt_back": "Voltar ao Menu",
        "opt_credits": "Créditos",
        "today_board": "RANKING DE HOJE",
        "any_button": "APERTE QUALQUER BOTÃO",
        "staff_keys": "escolher|aceitar|outros dias|voltar",
        "date": "{day} de {month}",
        "months": "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro",
        "board_empty": "Ranking vazio. O primeiro lugar está livre.",
        "any_key": "APERTE QUALQUER TECLA",
        "today_rank": "HOJE",
        "initials": "INSIRA SUAS INICIAIS",
        "initials_hint": "Digite ou use as setas. ENTER salva.",
        "times_up": "ACABOU O TEMPO",
        "staff_title": "EQUIPE DO ESTANDE",
        "staff_back": "Voltar ao jogo",
        "staff_clear": "Apagar o ranking de hoje",
        "staff_sure": "ENTER de novo para apagar",
        "staff_close": "Fechar o jogo",
        "board_unsaved": "O ranking não está sendo salvo.",
    },
}

current_language = "ES"


def t(key):
    """Get translated string for current language."""
    return STRINGS.get(current_language, STRINGS["ES"]).get(key, key)


# ============================================================
# SECTION 4: AUDIO ENGINE
# ============================================================
class AudioEngine:
    """Procedural audio generation using numpy and pygame."""

    def __init__(self):
        self.sample_rate = 22050
        self.sounds = {}
        self.initialized = False
        self.music_volume = 0.5
        self.sfx_volume = 0.7
        self._current_music_channel = None
        try:
            pygame.mixer.init(frequency=self.sample_rate, size=-16, channels=2, buffer=1024)
            pygame.mixer.set_num_channels(16)
            self._music_channel = pygame.mixer.Channel(0)
            self._generate_all()
            self.initialized = True
        except Exception:
            self.initialized = False

    def _make_sound(self, samples):
        """Convert numpy float array to pygame Sound."""
        samples = np.clip(samples, -1.0, 1.0)
        int_samples = (samples * 32767).astype(np.int16)
        # Make stereo by duplicating mono channel
        stereo = np.column_stack((int_samples, int_samples))
        sound = pygame.sndarray.make_sound(stereo)
        return sound

    def _envelope(self, length, attack=0.05, decay=0.1, sustain_level=0.7, release=0.2):
        """Generate ADSR envelope."""
        total = int(self.sample_rate * length)
        env = np.zeros(total)
        a = int(self.sample_rate * attack)
        d = int(self.sample_rate * decay)
        r = int(self.sample_rate * release)
        s = total - a - d - r
        if s < 0:
            s = 0
        idx = 0
        for i in range(min(a, total)):
            env[idx] = i / max(a, 1)
            idx += 1
        for i in range(min(d, total - idx)):
            env[idx] = 1.0 - (1.0 - sustain_level) * (i / max(d, 1))
            idx += 1
        for i in range(min(s, total - idx)):
            env[idx] = sustain_level
            idx += 1
        for i in range(min(r, total - idx)):
            env[idx] = sustain_level * (1.0 - i / max(r, 1))
            idx += 1
        return env

    def _sine(self, freq, duration):
        """Generate sine wave."""
        t = np.linspace(0, duration, int(self.sample_rate * duration), endpoint=False)
        return np.sin(2 * np.pi * freq * t)

    def _noise(self, duration):
        """Generate white noise."""
        return np.random.uniform(-1, 1, int(self.sample_rate * duration))

    def _generate_jump(self):
        dur = 0.15
        t = np.linspace(0, dur, int(self.sample_rate * dur), endpoint=False)
        freq = np.linspace(300, 800, len(t))
        phase = np.cumsum(2 * np.pi * freq / self.sample_rate)
        samples = np.sin(phase)
        env = self._envelope(dur, attack=0.01, decay=0.02, sustain_level=0.6, release=0.05)
        min_len = min(len(samples), len(env))
        samples = samples[:min_len] * env[:min_len] * 0.5
        self.sounds["jump"] = self._make_sound(samples)

    def _generate_land(self):
        dur = 0.1
        noise = self._noise(dur) * 0.4
        low_freq = self._sine(80, dur) * 0.6
        min_len = min(len(noise), len(low_freq))
        combined = noise[:min_len] + low_freq[:min_len]
        env = self._envelope(dur, attack=0.005, decay=0.03, sustain_level=0.2, release=0.04)
        min_len2 = min(len(combined), len(env))
        combined = combined[:min_len2] * env[:min_len2]
        self.sounds["land"] = self._make_sound(combined)

    def _generate_cable_grab(self):
        dur = 0.2
        t = np.linspace(0, dur, int(self.sample_rate * dur), endpoint=False)
        freq_mod = np.sin(2 * np.pi * 15 * t) * 200
        base_freq = 600
        phase = np.cumsum(2 * np.pi * (base_freq + freq_mod) / self.sample_rate)
        samples = np.sin(phase) * 0.5
        metallic = np.sin(2 * np.pi * 1200 * t) * 0.3
        combined = samples + metallic
        env = self._envelope(dur, attack=0.005, decay=0.05, sustain_level=0.4, release=0.08)
        min_len = min(len(combined), len(env))
        combined = combined[:min_len] * env[:min_len]
        self.sounds["cable_grab"] = self._make_sound(combined)

    def _generate_install_done(self):
        dur = 0.6
        total_samples = int(self.sample_rate * dur)
        samples = np.zeros(total_samples)
        notes = [523, 659, 784, 1047]
        note_dur = dur / len(notes)
        for idx_n, freq in enumerate(notes):
            start = int(idx_n * note_dur * self.sample_rate)
            end = int((idx_n + 1) * note_dur * self.sample_rate)
            seg_len = end - start
            seg_t = np.linspace(0, note_dur, seg_len, endpoint=False)
            seg = np.sin(2 * np.pi * freq * seg_t)
            seg_env = np.exp(-3 * seg_t / note_dur)
            samples[start:end] += seg * seg_env * 0.5
        self.sounds["install_done"] = self._make_sound(samples)

    def _generate_death(self):
        dur = 0.5
        t = np.linspace(0, dur, int(self.sample_rate * dur), endpoint=False)
        freq = np.linspace(500, 80, len(t))
        phase = np.cumsum(2 * np.pi * freq / self.sample_rate)
        samples = np.sin(phase) * 0.5
        buzz = self._noise(dur) * 0.2
        min_len = min(len(samples), len(buzz))
        combined = samples[:min_len] + buzz[:min_len]
        env = self._envelope(dur, attack=0.01, decay=0.1, sustain_level=0.5, release=0.2)
        min_len2 = min(len(combined), len(env))
        combined = combined[:min_len2] * env[:min_len2]
        self.sounds["death"] = self._make_sound(combined)

    def _generate_thunder(self):
        dur = 0.8
        noise = self._noise(dur)
        t = np.linspace(0, dur, int(self.sample_rate * dur), endpoint=False)
        low_rumble = np.sin(2 * np.pi * 40 * t) * 0.5
        combined = noise * 0.4 + low_rumble
        env = np.exp(-3 * t / dur)
        combined = combined * env * 0.7
        self.sounds["thunder"] = self._make_sound(combined)

    def _generate_rain_loop(self):
        dur = 2.0
        noise = self._noise(dur)
        total = len(noise)
        filtered = np.zeros(total)
        alpha = 0.05
        filtered[0] = noise[0] * alpha
        for i in range(1, total):
            filtered[i] = filtered[i - 1] * (1 - alpha) + noise[i] * alpha
        filtered = filtered / max(np.max(np.abs(filtered)), 0.001) * 0.15
        self.sounds["rain_loop"] = self._make_sound(filtered)

    def _generate_menu_select(self):
        dur = 0.08
        t = np.linspace(0, dur, int(self.sample_rate * dur), endpoint=False)
        samples = np.sin(2 * np.pi * 1000 * t)
        env = np.exp(-20 * t)
        samples = samples * env * 0.4
        self.sounds["menu_select"] = self._make_sound(samples)

    def _generate_excellent_chime(self):
        dur = 0.9
        total_samples = int(self.sample_rate * dur)
        samples = np.zeros(total_samples)
        arpeggio = [523, 659, 784, 1047, 1319]
        note_dur = dur / len(arpeggio)
        for idx_n, freq in enumerate(arpeggio):
            start = int(idx_n * note_dur * self.sample_rate)
            end = min(int((idx_n + 1.5) * note_dur * self.sample_rate), total_samples)
            seg_len = end - start
            seg_t = np.linspace(0, seg_len / self.sample_rate, seg_len, endpoint=False)
            seg = np.sin(2 * np.pi * freq * seg_t) * 0.3
            harmonic = np.sin(2 * np.pi * freq * 2 * seg_t) * 0.1
            seg_env = np.exp(-2 * seg_t)
            combined_seg = (seg + harmonic) * seg_env
            actual_end = min(start + seg_len, total_samples)
            actual_len = actual_end - start
            samples[start:actual_end] += combined_seg[:actual_len]
        samples = np.clip(samples, -1.0, 1.0)
        self.sounds["excellent_chime"] = self._make_sound(samples)

    def _generate_footstep(self):
        dur = 0.06
        noise = self._noise(dur) * 0.3
        t = np.linspace(0, dur, int(self.sample_rate * dur), endpoint=False)
        thud = np.sin(2 * np.pi * 120 * t) * 0.3
        combined = noise + thud[:len(noise)]
        env = np.exp(-30 * t[:len(combined)])
        combined = combined * env
        self.sounds["footstep"] = self._make_sound(combined)

    def _generate_music_menu(self):
        """Generate a chill looping menu track — synth pad + arpeggio."""
        dur = 8.0
        sr = self.sample_rate
        total = int(sr * dur)
        samples = np.zeros(total, dtype=np.float64)
        t = np.linspace(0, dur, total, endpoint=False)
        # Warm pad chord: Cm7 (C3, Eb3, G3, Bb3)
        pad_freqs = [130.81, 155.56, 196.0, 233.08]
        for f in pad_freqs:
            samples += np.sin(2 * np.pi * f * t) * 0.06
            samples += np.sin(2 * np.pi * f * 2 * t) * 0.02  # octave harmonic
        # Slow LFO tremolo on pad
        lfo = 0.7 + 0.3 * np.sin(2 * np.pi * 0.25 * t)
        samples *= lfo
        # Arpeggio pattern: C4, Eb4, G4, Bb4, C5 repeating
        arp_notes = [261.63, 311.13, 392.0, 466.16, 523.25, 466.16, 392.0, 311.13]
        note_dur = 0.5
        note_samples = int(sr * note_dur)
        for i, freq in enumerate(arp_notes * int(dur / (len(arp_notes) * note_dur) + 1)):
            start = i * note_samples
            if start >= total:
                break
            end = min(start + note_samples, total)
            seg_len = end - start
            seg_t = np.linspace(0, seg_len / sr, seg_len, endpoint=False)
            # Triangle-ish wave for arpeggio
            arp_wave = np.sin(2 * np.pi * freq * seg_t) * 0.08
            arp_wave += np.sin(2 * np.pi * freq * 3 * seg_t) * 0.02
            # Note envelope
            arp_env = np.exp(-3.0 * seg_t / note_dur)
            samples[start:end] += arp_wave * arp_env
        # Bass note pulsing (C2)
        bass = np.sin(2 * np.pi * 65.41 * t) * 0.07
        bass_env = 0.5 + 0.5 * np.sin(2 * np.pi * 0.5 * t)
        samples += bass * bass_env
        # Fade in/out for seamless loop
        fade = int(sr * 0.3)
        samples[:fade] *= np.linspace(0, 1, fade)
        samples[-fade:] *= np.linspace(1, 0, fade)
        samples = np.clip(samples, -1.0, 1.0)
        self.sounds["music_menu"] = self._make_sound(samples)

    def _generate_music_gameplay(self):
        """Generate an energetic looping gameplay track — driving beat + synth lead."""
        dur = 6.0
        sr = self.sample_rate
        total = int(sr * dur)
        samples = np.zeros(total, dtype=np.float64)
        t = np.linspace(0, dur, total, endpoint=False)
        # Kick drum pattern: 4 beats per bar, 120 BPM => beat every 0.5s
        beat_interval = 0.5
        beat_samples = int(sr * beat_interval)
        for b in range(int(dur / beat_interval)):
            start = b * beat_samples
            kick_len = min(int(sr * 0.12), total - start)
            if kick_len <= 0:
                break
            kick_t = np.linspace(0, 0.12, kick_len, endpoint=False)
            kick_freq = np.linspace(150, 40, kick_len)
            kick_phase = np.cumsum(2 * np.pi * kick_freq / sr)
            kick = np.sin(kick_phase)
            kick *= np.exp(-25 * kick_t) * 0.15
            end = min(start + kick_len, total)
            samples[start:end] += kick[:end - start]
        # Hi-hat on offbeats
        offbeat_interval = 0.25
        offbeat_samples = int(sr * offbeat_interval)
        for b in range(int(dur / offbeat_interval)):
            if b % 2 == 0:
                continue  # skip on-beats, hats on offbeats only
            start = b * offbeat_samples
            hat_len = min(int(sr * 0.04), total - start)
            if hat_len <= 0:
                break
            hat = np.random.uniform(-1, 1, hat_len) * 0.04
            hat *= np.exp(-60 * np.linspace(0, 0.04, hat_len))
            end = min(start + hat_len, total)
            samples[start:end] += hat[:end - start]
        # Bass line: alternating root and fifth (C2, G2)
        bass_notes = [65.41, 98.0, 65.41, 82.41]  # C2, G2, C2, E2
        bass_note_dur = dur / len(bass_notes)
        bass_note_samps = int(sr * bass_note_dur)
        for i, freq in enumerate(bass_notes):
            start = i * bass_note_samps
            end = min(start + bass_note_samps, total)
            seg_len = end - start
            seg_t = np.linspace(0, seg_len / sr, seg_len, endpoint=False)
            bass = np.sin(2 * np.pi * freq * seg_t) * 0.1
            bass += np.sin(2 * np.pi * freq * 2 * seg_t) * 0.04  # harmonic
            bass_env = np.ones(seg_len)
            release = int(sr * 0.05)
            if seg_len > release:
                bass_env[-release:] *= np.linspace(1, 0, release)
            samples[start:end] += bass * bass_env
        # Synth lead melody: simple repeating motif
        melody_notes = [523.25, 587.33, 659.25, 587.33, 523.25, 392.0, 440.0, 392.0]
        mel_note_dur = dur / len(melody_notes)
        mel_note_samps = int(sr * mel_note_dur)
        for i, freq in enumerate(melody_notes):
            start = i * mel_note_samps
            end = min(start + mel_note_samps, total)
            seg_len = end - start
            seg_t = np.linspace(0, seg_len / sr, seg_len, endpoint=False)
            # Saw-ish wave
            lead = np.sin(2 * np.pi * freq * seg_t) * 0.05
            lead += np.sin(2 * np.pi * freq * 2 * seg_t) * 0.025
            lead += np.sin(2 * np.pi * freq * 3 * seg_t) * 0.012
            mel_env = np.exp(-2.0 * seg_t / mel_note_dur)
            samples[start:end] += lead * mel_env
        # Fade in/out for loop
        fade = int(sr * 0.2)
        samples[:fade] *= np.linspace(0, 1, fade)
        samples[-fade:] *= np.linspace(1, 0, fade)
        samples = np.clip(samples, -1.0, 1.0)
        self.sounds["music_gameplay"] = self._make_sound(samples)

    def _generate_music_boss(self):
        """Generate intense boss fight track — heavy bass + dissonant chords."""
        dur = 5.0
        sr = self.sample_rate
        total = int(sr * dur)
        samples = np.zeros(total, dtype=np.float64)
        t = np.linspace(0, dur, total, endpoint=False)
        # Heavy kick: 140 BPM
        beat_interval = 60.0 / 140
        beat_samples = int(sr * beat_interval)
        for b in range(int(dur / beat_interval)):
            start = b * beat_samples
            kick_len = min(int(sr * 0.1), total - start)
            if kick_len <= 0:
                break
            kick_t = np.linspace(0, 0.1, kick_len, endpoint=False)
            kick_freq = np.linspace(200, 30, kick_len)
            kick_phase = np.cumsum(2 * np.pi * kick_freq / sr)
            kick = np.sin(kick_phase)
            kick *= np.exp(-20 * kick_t) * 0.2
            end = min(start + kick_len, total)
            samples[start:end] += kick[:end - start]
        # Dissonant power chord drone: C2 + Db2 (semitone clash)
        samples += np.sin(2 * np.pi * 65.41 * t) * 0.08
        samples += np.sin(2 * np.pi * 69.30 * t) * 0.06  # Db2
        samples += np.sin(2 * np.pi * 130.81 * t) * 0.04  # C3
        # Pulsing distortion effect
        pulse = 0.6 + 0.4 * np.sin(2 * np.pi * 2.0 * t)
        samples *= pulse
        # Noise hits on every other beat
        for b in range(0, int(dur / beat_interval), 2):
            start = b * beat_samples
            noise_len = min(int(sr * 0.06), total - start)
            if noise_len <= 0:
                break
            noise = np.random.uniform(-1, 1, noise_len) * 0.06
            noise *= np.exp(-40 * np.linspace(0, 0.06, noise_len))
            end = min(start + noise_len, total)
            samples[start:end] += noise[:end - start]
        fade = int(sr * 0.15)
        samples[:fade] *= np.linspace(0, 1, fade)
        samples[-fade:] *= np.linspace(1, 0, fade)
        samples = np.clip(samples, -1.0, 1.0)
        self.sounds["music_boss"] = self._make_sound(samples)

    def _generate_all(self):
        self._generate_jump()
        self._generate_land()
        self._generate_cable_grab()
        self._generate_install_done()
        self._generate_death()
        self._generate_thunder()
        self._generate_rain_loop()
        self._generate_menu_select()
        self._generate_excellent_chime()
        self._generate_footstep()
        self._generate_music_menu()
        self._generate_music_gameplay()
        self._generate_music_boss()

    def play_sound(self, name):
        """Play a sound effect by name."""
        if self.initialized and name in self.sounds:
            channel = pygame.mixer.find_channel(True)
            if channel and channel != self._music_channel:
                channel.set_volume(self.sfx_volume)
                channel.play(self.sounds[name])

    def play_music(self, track_name):
        """Play a music track on loop."""
        self.stop_music()
        key = f"music_{track_name}"
        if self.initialized and key in self.sounds:
            self._music_channel.play(self.sounds[key], loops=-1)
            self._music_channel.set_volume(self.music_volume)

    def stop_music(self):
        """Stop currently playing music."""
        if hasattr(self, '_music_channel') and self._music_channel:
            self._music_channel.stop()

    def set_music_volume(self, vol):
        """Set music volume (0.0 to 1.0)."""
        self.music_volume = max(0.0, min(1.0, vol))
        if hasattr(self, '_music_channel') and self._music_channel:
            self._music_channel.set_volume(self.music_volume)

    def set_sfx_volume(self, vol):
        """Set SFX volume (0.0 to 1.0)."""
        self.sfx_volume = max(0.0, min(1.0, vol))
        for name, snd in self.sounds.items():
            if not name.startswith("music_"):
                snd.set_volume(self.sfx_volume)


# ============================================================
# SECTION 4B: VISUAL KIT
# Todo lo caro se hornea una vez por ciudad; por cuadro solo se copian superficies.
# Nada aquí usa el módulo random global: la simulación no cambia por dibujar.
# ============================================================
KEY = (255, 0, 255)           # color clave de las franjas de fondo
INK = (26, 26, 46)            # contorno de todo lo jugable
HORIZON = 620                 # fila de pantalla del horizonte
VIEW_DEG = 26.0               # grados de cielo entre el horizonte y el borde superior
WORLD_BOTTOM = 1200


class Motion:
    """Ajuste 'Efectos': reducidos = sin estelas, deriva, destellos ni partículas de ambiente."""
    reduced = False


# sun: (azimut -1..1 en pantalla, elevación en grados)   alt: metros sobre el mar
# haze: densidad de bruma   tint/k: color que dirige el cielo físico y cuánto
# clouds: (cobertura, y, alto) por capa   walls: (material, color)   arch: siluetas de fondo
CITY_LOOK = {
    0: dict(lum=0.5, sun=(-0.62, 8.5), alt=540, turb=2.2, haze=1.0, expo=12, tint=((64, 104, 196), (255, 178, 128)), k=0.46,
            light=(1.0, 0.80, 0.56), clouds=((0.50, 118, 150), (0.40, 262, 190)), ambient="polvo", amb_col=(255, 214, 150),
            walls=(("stucco", (196, 118, 84)), ("block", (160, 152, 144)), ("stucco", (222, 176, 112)), ("brick", (168, 92, 70)), ("stucco", (206, 196, 178))),
            roof=(176, 92, 66), arch="industrial", glass=(120, 150, 180)),
    1: dict(lum=0.46, sun=(0.45, 15), alt=2240, turb=6.0, haze=1.7, expo=13, tint=((150, 158, 172), (226, 204, 176)), k=0.45,
            light=(1.0, 0.90, 0.74), clouds=((0.62, 110, 150), (0.30, 280, 150)), ambient="smog", amb_col=(214, 200, 180),
            walls=(("stucco", (170, 84, 74)), ("brick", (136, 74, 62)), ("stucco", (214, 190, 150)), ("block", (150, 146, 140)), ("stucco", (92, 124, 120))),
            roof=(150, 82, 66), arch="colonial", glass=(140, 156, 166)),
    2: dict(lum=0.42, sun=(-0.5, 19.5), alt=1560, turb=1.6, haze=0.75, expo=11, tint=((74, 140, 214), (214, 226, 232)), k=0.35,
            light=(1.0, 0.95, 0.84), clouds=((0.52, 120, 170), (0.46, 250, 190)), ambient="hojas", amb_col=(150, 120, 214),
            walls=(("stucco", (232, 214, 178)), ("stucco", (212, 150, 90)), ("concrete", (190, 186, 178)), ("brick", (176, 104, 74)), ("stucco", (240, 236, 224))),
            roof=(190, 104, 70), arch="tech", glass=(96, 156, 190)),
    3: dict(lum=0.42, sun=(0.55, 18), alt=10, turb=2.6, haze=1.05, expo=11, tint=((58, 158, 214), (206, 236, 236)), k=0.50,
            light=(1.0, 0.94, 0.80), clouds=((0.55, 120, 170), (0.55, 230, 220)), ambient="gaviotas", amb_col=(255, 255, 255),
            walls=(("brick", (196, 98, 66)), ("stucco", (244, 200, 92)), ("stucco", (92, 178, 170)), ("stucco", (236, 136, 124)), ("brick", (176, 84, 60))),
            roof=(188, 96, 64), arch="morro", glass=(110, 180, 200)),
    4: dict(lum=0.38, sun=(0.3, 4), alt=760, turb=4.5, haze=1.5, expo=15, tint=((92, 98, 134), (214, 164, 150)), k=0.55,
            light=(0.94, 0.82, 0.78), clouds=((0.72, 110, 170), (0.52, 250, 190)), ambient="llovizna", amb_col=(200, 206, 230),
            walls=(("concrete", (150, 150, 158)), ("concrete", (126, 128, 140)), ("glass", (96, 112, 136)), ("block", (138, 134, 134)), ("stucco", (176, 164, 156))),
            roof=(112, 112, 124), arch="torres", glass=(130, 150, 176)),
    5: dict(lum=0.44, sun=(-0.4, 6), alt=130, turb=1.8, haze=0.85, expo=13, tint=((70, 96, 190), (255, 160, 100)), k=0.45,
            light=(1.0, 0.78, 0.54), clouds=((0.42, 110, 120), (0.32, 300, 120)), ambient="polvo", amb_col=(255, 206, 150),
            walls=(("brick", (158, 84, 64)), ("concrete", (190, 182, 170)), ("glass", (84, 120, 156)), ("brick", (132, 70, 56)), ("stucco", (214, 196, 168))),
            roof=(132, 116, 104), arch="corporativo", glass=(100, 140, 180)),
    6: dict(lum=0.42, sun=(0.5, 19), alt=2600, turb=2.4, haze=1.6, expo=12, tint=((92, 132, 176), (204, 216, 222)), k=0.45,
            light=(0.96, 0.95, 0.92), clouds=((0.66, 110, 180), (0.62, 260, 230)), ambient="neblina", amb_col=(230, 238, 244),
            walls=(("brick", (170, 78, 54)), ("brick", (150, 68, 50)), ("brick", (188, 98, 70)), ("stucco", (222, 208, 184)), ("brick", (138, 66, 52))),
            roof=(146, 76, 58), arch="andino", glass=(150, 172, 186)),
    7: dict(lum=0.46, sun=(-0.35, 11), alt=25, turb=1.8, haze=0.9, expo=10, tint=((84, 130, 210), (240, 200, 186)), k=0.45,
            light=(1.0, 0.88, 0.72), clouds=((0.50, 100, 120), (0.42, 250, 170)), ambient="hojas", amb_col=(214, 176, 90),
            walls=(("stucco", (222, 210, 188)), ("stucco", (72, 132, 176)), ("stucco", (226, 170, 60)), ("stucco", (196, 76, 66)), ("concrete", (186, 180, 170))),
            roof=(110, 116, 124), arch="porteno", glass=(130, 156, 178)),
    8: dict(lum=0.42, sun=(0.6, 5), alt=2, turb=2.0, haze=0.8, expo=16, tint=((70, 92, 186), (255, 140, 168)), k=0.50,
            light=(1.0, 0.74, 0.70), clouds=((0.46, 110, 160), (0.52, 250, 210)), ambient="destellos", amb_col=(120, 255, 236),
            walls=(("stucco", (246, 214, 206)), ("stucco", (164, 226, 214)), ("stucco", (250, 236, 200)), ("stucco", (244, 168, 180)), ("stucco", (206, 220, 244))),
            roof=(210, 190, 190), arch="artdeco", glass=(110, 200, 214)),
    9: dict(lum=0.055, sun=(0.42, 3), alt=600, turb=3.0, haze=1.2, expo=9, tint=((26, 18, 66), (232, 70, 130)), k=0.86,
            light=(1.0, 0.56, 0.72), clouds=((0.60, 110, 190), (0.55, 250, 230)), ambient="brasas", amb_col=(255, 110, 190), stars=True,
            walls=(("concrete", (92, 84, 116)), ("glass", (70, 70, 120)), ("concrete", (76, 68, 98)), ("block", (88, 80, 104)), ("glass", (92, 66, 124))),
            roof=(96, 74, 120), arch="torres", glass=(150, 110, 210)),
}


# ---- ruido y luz ----------------------------------------------------------
def _noise(shape, cells, rng):
    """Ruido de valor que repite en todos sus ejes (2D o 3D)."""
    g = rng.random(cells, dtype=np.float32)
    for ax, (n, c) in enumerate(zip(shape, cells)):
        pos = np.arange(n, dtype=np.float32) * c / n
        i = pos.astype(int)
        f = pos - i
        f = (f * f * (3 - 2 * f)).reshape([-1 if k == ax else 1 for k in range(len(shape))])
        lo = np.take(g, i % c, axis=ax)
        g = lo + (np.take(g, (i + 1) % c, axis=ax) - lo) * f
    return g


def _fbm(shape, cells, rng, octaves=5):
    out, amp = 0, 0.5
    for o in range(octaves):
        out = out + amp * _noise(shape, [max(1, min(c << o, n)) for c, n in zip(cells, shape)], rng)
        amp *= 0.5
    return out / (1 - 0.5 ** octaves)


def _lin(c):
    return (np.asarray(c, dtype=np.float32) / 255.0) ** 2.2


def _rgb8(lin):
    return (np.clip(lin, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)


def _pbr(height, albedo, rough, metal, sun, light, ambient=0.42):
    """GGX con luz fija: la cámara es ortográfica y el sol no se mueve, así que hornearlo es exacto."""
    gx, gy = np.gradient(height)
    inv = 1 / np.sqrt(gx * gx + gy * gy + 1)
    nx, ny, nz = -gx * inv, -gy * inv, inv
    lx, ly, lz = sun
    ndl = np.clip(nx * lx + ny * ly + nz * lz, 0, 1)
    hl = math.sqrt(lx * lx + ly * ly + (lz + 1) ** 2)
    hx, hy, hz = lx / hl, ly / hl, (lz + 1) / hl
    ndh = np.clip(nx * hx + ny * hy + nz * hz, 0, 1)
    a2 = np.clip(rough, 0.08, 1) ** 4
    d = a2 / (math.pi * (ndh * ndh * (a2 - 1) + 1) ** 2)
    fres = (1 - hz) ** 5
    alb = _lin(albedo) if not isinstance(albedo, np.ndarray) else albedo
    f0 = 0.04 * (1 - metal) + alb * metal
    spec = d[..., None] * (f0 + (1 - f0) * fres) * 0.25
    sky = (0.62 - 0.38 * ny)[..., None] * np.array([0.72, 0.82, 1.0], np.float32) * ambient
    sunc = np.array(light, np.float32) * 1.9
    return alb * (1 - metal * 0.6) * (ndl[..., None] * sunc / 1.6 + sky) + spec * sunc * ndl[..., None]


# ---- cielo: dispersión simple de Rayleigh + Mie + ozono, integrada en 96x54 ----
def _sky_light(look, nx=96, ny=54):
    re, ra = 6360e3, 6420e3
    az = np.linspace(-1, 1, nx) * math.radians(VIEW_DEG * WIDTH / HORIZON / 2)
    el = np.radians(np.maximum((1 - np.linspace(0, HEIGHT, ny) / HORIZON) * VIEW_DEG, 0.25))
    saz, sel = look["sun"][0] * az[-1], math.radians(look["sun"][1])
    dirs = np.stack(np.broadcast_arrays(np.sin(az)[:, None] * np.cos(el), np.sin(el)[None], np.cos(az)[:, None] * np.cos(el)), -1)
    sun = np.array([math.sin(saz) * math.cos(sel), math.sin(sel), math.cos(saz) * math.cos(sel)])
    b_r, b_m = np.array([5.8e-6, 13.5e-6, 33.1e-6]), 21e-6 * look["turb"] / 2
    b_o = np.array([0.65e-6, 1.88e-6, 0.085e-6])
    org = np.array([0, re + look["alt"] + 50.0, 0])

    def exit_len(o, d):
        b = (o * d).sum(-1)
        return -b + np.sqrt(np.maximum(b * b - (o * o).sum(-1) + ra * ra, 0))

    def dens(p):
        h = np.maximum(np.sqrt((p * p).sum(-1)) - re, 0)
        return np.exp(-h / 8000), np.exp(-h / 1200), np.maximum(0, 1 - np.abs(h - 25000) / 15000)

    def rays(dirs):
        n, m = 16, 6
        seg = exit_len(org, dirs)[..., None] / n
        pts = org + dirs[..., None, :] * (seg * (np.arange(n) + 0.5))[..., None]
        dr, dm, do = dens(pts)
        odr, odm, odo = (np.cumsum(x * seg, -1) for x in (dr, dm, do))
        ls = exit_len(pts, sun)[..., None] / m
        lp = pts[..., None, :] + sun * (ls * (np.arange(m) + 0.5))[..., None]
        lr, lm, lo = ((x * ls).sum(-1) for x in dens(lp))
        tau = (odr + lr)[..., None] * b_r + (odm + lm)[..., None] * b_m * 1.1 + (odo + lo)[..., None] * b_o
        tr = np.exp(-tau)
        mu = (dirs * sun).sum(-1)[..., None]
        g = 0.76
        ph_r = 3 / (16 * math.pi) * (1 + mu * mu)
        ph_m = 3 / (8 * math.pi) * ((1 - g * g) * (1 + mu * mu)) / ((2 + g * g) * (1 + g * g - 2 * g * mu) ** 1.5)
        s = seg[..., None]
        return ((tr * dr[..., None] * s).sum(-2) * b_r * ph_r + (tr * dm[..., None] * s).sum(-2) * b_m * ph_m).astype(np.float32)

    return np.concatenate([rays(d) for d in np.array_split(dirs, 4)])       # por tramos: un cuarto de la memoria


def _upscale(a, w, h):
    for ax, n in ((0, w), (1, h)):
        pos = np.linspace(0, a.shape[ax] - 1, n, dtype=np.float32)
        i = np.minimum(pos.astype(int), a.shape[ax] - 2)
        f = (pos - i).reshape([-1 if k == ax else 1 for k in range(a.ndim)])
        lo = np.take(a, i, axis=ax)
        a = lo + (np.take(a, i + 1, axis=ax) - lo) * f
    return a


def _bake_sky(look, rng):
    """Devuelve (superficie opaca, color de la bruma tomado del propio horizonte, color del aire lejano)."""
    phys = np.clip(1 - np.exp(-_sky_light(look) * look["expo"]), 0, 1) ** (1 / 2.2) * 0.90
    v = np.clip(np.linspace(0, HEIGHT / HORIZON, phys.shape[1]), 0, 1)[None, :, None] ** 1.35
    top, bot = np.array(look["tint"][0], np.float32) / 255, np.array(look["tint"][1], np.float32) / 255
    k = look["k"]
    lum = phys.mean(-1, keepdims=True)
    art = (top + (bot - top) * v) * (0.78 + 0.44 * lum)
    col = np.clip(phys * (1 - k) + art * k, 0.01, 1)
    # luminancia objetivo: cielo claro de día (o muy oscuro de noche) para que lo jugable se recorte
    mean = float((_lin(col[:, 12:42] * 255) @ np.array([0.2126, 0.7152, 0.0722], np.float32)).mean())
    col = _upscale(col ** (math.log(look["lum"]) / math.log(mean)), len(col), HEIGHT)
    haze = col[:, HORIZON - 40:HORIZON - 4].mean((0, 1)) * 0.5 + bot * 0.5      # la física propone, la ciudad afina
    far_air = np.clip(col[:, 250:400].mean((0, 1)) * 255, 0, 255)
    y = np.arange(HEIGHT, dtype=np.float32)[None, :]
    w = np.clip((y - HORIZON + 190) / 190, 0, 1)[..., None] ** 1.6
    sx, sy = WIDTH / 2 * (1 + look["sun"][0]), HORIZON * (1 - look["sun"][1] / VIEW_DEG)
    lt = np.array(look["light"], np.float32)
    low = max(0.0, 1 - look["sun"][1] / 18)                                   # bajo: durazno; alto: blanco
    surf = pygame.Surface((WIDTH, HEIGHT)).convert()
    for x0 in range(0, WIDTH, 160):                                           # por franjas: el pico de memoria es de 160 columnas
        x = np.arange(x0, x0 + 160, dtype=np.float32)
        pos = x * (len(col) - 1) / (WIDTH - 1)
        i = np.minimum(pos.astype(int), len(col) - 2)
        c = col[i] + (col[i + 1] - col[i]) * (pos - i).astype(np.float32)[:, None, None]
        c = c * (1 - w * 0.8) + haze * w * 0.8
        r = np.sqrt((x[:, None] - sx) ** 2 + (y - sy) ** 2).astype(np.float32)
        c = np.minimum(c, 0.93) + (0.12 * np.exp(-r / 150))[..., None] * lt
        if look.get("stars"):
            st = rng.random(r.shape, dtype=np.float32) > 0.9993
            c = c + (st * np.clip(1 - y / 420, 0, 1))[..., None] * 0.8
        disc = np.clip(54.5 - r, 0, 1)[..., None]
        face = np.array([1.0, 0.99, 0.94], np.float32) - np.array([0.0, 0.20, 0.34], np.float32) * low * np.clip((y - sy + 54) / 108, 0, 1)[..., None]
        c = c * (1 - disc) + face * disc
        lum = c.mean(-1, keepdims=True)
        c = lum + (c - lum) * 1.18
        c = c * 255 + rng.random((*r.shape, 1), dtype=np.float32) * 1.6 - 0.8   # evita bandas
        surf.blit(pygame.surfarray.make_surface(np.clip(c, 0, 255).astype(np.uint8)), (x0, 0))
    return surf, np.float32(np.clip(haze * 255, 0, 255)), np.float32(far_air)


# ---- nubes: volumen 3D con absorción y autosombra, integrado una sola vez ----
def _bake_clouds(look, cover, height, haze, rng, far):
    w, h, d = 480, max(24, height // 3), 24
    dens = np.full((w, h, d), -1.0, np.float32)
    yy, zz = np.arange(h, dtype=np.float32)[None, :, None], (np.arange(d, dtype=np.float32)[None, None, :] - d / 2) * 1.6
    x = 0.0
    while x < w - 30:                                                       # cúmulos: racimos de esferas
        half = rng.uniform(16, 60) * (0.6 if far else 1.0) * (0.6 + cover)
        tall = min(h * 0.62, half * rng.uniform(0.5, 0.95))
        for _ in range(int(9 + half / 3)):
            u = rng.uniform(-1, 1)
            r = tall * rng.uniform(0.26, 0.46) * (1.15 - 0.6 * abs(u))
            cx, cy = int(x + half * (1 + u)), h * 0.90 - rng.uniform(0, 1) ** 1.3 * tall * (1 - u * u) - r * 0.35
            ix = np.arange(int(cx - r - 1), int(cx + r + 2))
            f = 1 - ((ix - cx)[:, None, None] ** 2 + (yy - cy) ** 2 + (zz - rng.uniform(-5, 5)) ** 2) / (r * r)
            dens[ix % w] = np.maximum(dens[ix % w], f)
        x += half * 2 + rng.uniform(10, 150) * (1.15 - cover)
    bill = np.abs(_fbm((w, h, d), (40, max(3, h // 12), 3), rng, 3) * 2 - 1)
    base = h * 0.90 - 5 * _fbm((w, 1), (24, 1), rng, 3)[:, :, None]
    dens = np.clip((dens - 0.05 - bill * 0.75) * 4, 0, 1) * np.clip((base - yy) / 4, 0, 1) * 1.3
    side = 1 if look["sun"][0] < 0 else -1
    tau = 0
    for s in range(1, 8):                                                   # marcha hacia el sol
        sh = np.roll(dens, (side * s, s, 0), (0, 1, 2))
        sh[:, :s] = 0
        tau = tau + sh
    lit = np.exp(-tau * 0.17)
    trans = np.exp(-np.cumsum(dens, 2) * 0.5)
    a = np.concatenate([np.ones((w, h, 1), np.float32), trans[..., :-1]], 2) - trans
    alpha = 1 - trans[..., -1]
    shade = np.clip((a * lit).sum(2) / np.maximum(alpha, 1e-3) * 1.15, 0, 1)[..., None]
    sun_c = np.array(look["light"], np.float32) * 255 * 0.5 + 255 * 0.5
    dark = haze * 0.52 + np.array(look["tint"][0], np.float32) * 0.42
    col = dark + (sun_c - dark) * shade
    mix = 0.40 if far else 0.12
    col = col * (1 - mix) + haze * mix
    edge = np.clip((alpha - 0.08) / 0.5, 0, 1) * (0.78 if far else 0.95)
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    px = pygame.surfarray.pixels3d(surf)
    px[:] = np.clip(col, 0, 255)
    del px
    pa = pygame.surfarray.pixels_alpha(surf)
    pa[:] = edge * 255
    del pa
    return pygame.transform.smoothscale(surf, (w * 3, h * 3)).convert_alpha()


# ---- materiales -----------------------------------------------------------
_MATS = {}


def _material(kind, color, light, size=256):
    """Textura repetible de 256 px con altura, albedo, rugosidad y metal ya iluminada."""
    key = (kind, color, light)
    if key in _MATS:
        return _MATS[key]
    rng = np.random.default_rng(sum(map(ord, kind)) * 7 + sum(color))
    n = _fbm((size, size), (6, 6), rng, 6)
    fine = _noise((size, size), (128, 128), rng)
    x, y = np.meshgrid(np.arange(size), np.arange(size), indexing="ij")
    alb = np.broadcast_to(_lin(color), (size, size, 3)).copy()
    rough, metal, hgt = 0.85, 0.0, n * 5 + fine * 0.9
    if kind == "brick":
        row = y // 8
        bx = (x + (row % 2) * 10) % 20
        joint = np.minimum(np.minimum(y % 8, 1.5), np.minimum(bx, 1.5)) / 1.5
        tone = rng.random((14, 33))[((x + (row % 2) * 10) // 20) % 14, row % 33]
        alb = alb * (0.72 + 0.5 * tone)[..., None] * (0.55 + 0.45 * joint)[..., None]
        hgt = joint * 1.6 + fine * 0.8 + n * 1.5
    elif kind == "block":
        row = y // 16
        bx = (x + (row % 2) * 16) % 32
        joint = np.minimum(np.minimum(y % 16, 1.5), np.minimum(bx, 1.5)) / 1.5
        alb = alb * (0.80 + 0.34 * rng.random((9, 17))[((x + (row % 2) * 16) // 32) % 9, row % 17])[..., None] * (0.7 + 0.3 * joint)[..., None]
        hgt = joint * 1.3 + fine * 1.3 + n * 2
    elif kind == "concrete":
        seam = np.minimum(np.minimum(x % 64, y % 64), 2) / 2
        alb = alb * (0.80 + 0.36 * n + 0.10 * fine)[..., None] * (0.72 + 0.28 * seam)[..., None]
        hgt = n * 6 + fine * 0.8 + seam * 1.2
    elif kind == "stucco":
        big = _fbm((size, size), (3, 3), rng, 4)
        patch = np.clip((big - 0.60) * 14, 0, 1)                            # resanes y descarapelados
        alb = alb * (0.90 + 0.20 * n)[..., None] * (1 - 0.16 * patch)[..., None]
        hgt = n * 2.2 + fine * 0.8 - patch * 1.4
    elif kind == "glass":
        seam = np.minimum(np.minimum(x % 32, y % 22), 2) / 2
        pane = rng.random((9, 13))[x // 32 % 9, y // 22 % 13]
        alb = alb * (0.55 + 0.7 * pane)[..., None] * (0.45 + 0.55 * seam)[..., None]
        rough, metal, hgt = 0.22, 0.35, seam * 1.2 + n * 0.8
    elif kind == "sheet":                                                  # lámina acanalada
        alb = alb * (0.8 + 0.3 * n)[..., None]
        rough, metal, hgt = 0.42, 0.7, np.sin(x * math.pi / 4) * 1.5 + n * 2
    elif kind == "steel":
        rust = np.clip((n - 0.56) * 7, 0, 1)
        alb = alb * (1 - rust[..., None]) * (0.85 + 0.25 * n)[..., None] + _lin((126, 74, 46)) * rust[..., None]
        rough, metal, hgt = 0.38 + 0.4 * rust, 0.5, n * 2.5 + fine * 0.35
    sun = (-0.60, -0.58, 0.55)
    out = _MATS[key] = _rgb8(_pbr(hgt, alb, rough * np.ones((size, size), np.float32), metal, sun, light))
    return out


def _tex(kind, color, look, w, h, seed=0, down=1):
    """Recorte w x h del material; down=2..3 lo reduce para edificios lejanos."""
    if down > 1:
        big = pygame.surfarray.make_surface(_tex(kind, color, look, w * down, h * down, seed))
        return pygame.surfarray.array3d(pygame.transform.smoothscale(big, (w, h)))
    m = _material(kind, tuple(color), tuple(look["light"]))
    ix = (np.arange(w) + seed * 37) % 256
    iy = (np.arange(h) + seed * 53) % 256
    return m[ix][:, iy]


def _tex_surf(*a):
    return pygame.surfarray.make_surface(_tex(*a))


def _mul(surf, factor):
    """Multiplica RGB por un arreglo (w,h) o (w,1): luz y sombra horneadas."""
    px = pygame.surfarray.pixels3d(surf)
    f = np.asarray(factor, np.float32)
    px[:] = np.clip(px * (f[..., None] if f.ndim == 2 else f), 0, 255)


def _fog(surf, haze, amount):
    """Perspectiva aérea: mezcla hacia el color del horizonte. amount: escalar o por fila."""
    px = pygame.surfarray.pixels3d(surf)
    a = np.broadcast_to(np.asarray(amount, np.float32), (surf.get_height(),))[None, :, None]
    a = a * (px != KEY).any(-1)[..., None]
    px[:] = px * (1 - a) + haze * a


def _rect_a(surf, color, rect):
    s = pygame.Surface(rect[2:], pygame.SRCALPHA)
    s.fill(color)
    surf.blit(s, rect[:2])


def _glow(radius, color, power=2.0):
    """Resplandor aditivo (se copia con BLEND_RGB_ADD)."""
    r = np.hypot(*np.meshgrid(np.arange(-radius, radius), np.arange(-radius, radius), indexing="ij")) / radius
    return pygame.surfarray.make_surface((np.clip(1 - r, 0, 1) ** power)[..., None] * np.array(color)).convert()


# ---- sprites: el dibujo vectorial de siempre, a 4x, con tinta, sombra y luz de borde ----
SS = 4


class _Pen:
    """Mismas funciones que pygame.draw, escaladas por SS."""
    last = None

    def __getattr__(self, name):
        fn = getattr(pygame.draw, name)

        def call(s, c, *a, **k):
            a = [self._up(v) for v in a]
            k = {n: v * SS for n, v in k.items()}
            return fn(s, c, *a, **k)
        return call

    def _up(self, v):
        if isinstance(v, pygame.Rect):
            v = tuple(v)
        return tuple(self._up(q) for q in v) if isinstance(v, (tuple, list)) else v * SS

    def arc(self, s, c, rect, a, b, width=1):
        r = pygame.Rect(self._up(tuple(rect)))
        if width <= 0:
            return
        pts = [(r.centerx + math.cos(a + (b - a) * i / 16) * r.w / 2, r.centery - math.sin(a + (b - a) * i / 16) * r.h / 2) for i in range(17)]
        for p in pts:
            pygame.draw.circle(s, c, p, width * SS / 2)
        pygame.draw.lines(s, c, False, pts, width * SS)

    def _thick(self, s, c, p, q, w):
        (x1, y1), (x2, y2) = p, q
        ln = math.hypot(x2 - x1, y2 - y1) or 1
        nx, ny = -(y2 - y1) / ln * w / 2, (x2 - x1) / ln * w / 2
        pygame.draw.polygon(s, c, [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)])
        pygame.draw.circle(s, c, p, w / 2)
        pygame.draw.circle(s, c, q, w / 2)

    def line(self, s, c, a, b, width=1):
        p, q, w = self._up(tuple(a)), self._up(tuple(b)), width * SS
        # Extremidades: el código dibuja color y luego un núcleo oscuro; aquí la tinta va por fuera
        if self.last and self.last[0] == (p, q) and width == 2 and self.last[2] >= 4:
            c0, w0 = self.last[1:]
            self._thick(s, INK, p, q, (w0 + 2) * SS)
            self._thick(s, c0, p, q, w0 * SS)
            self.last = None
            return
        self._thick(s, c, p, q, w)
        self.last = ((p, q), c, width)


PEN = _Pen()


def _grow(mask, r):
    out = mask.copy()
    for i in range(12):
        dx, dy = round(math.cos(i * math.pi / 6) * r), round(math.sin(i * math.pi / 6) * r)
        out |= np.roll(mask, (dx, dy), (0, 1))
    return out


def ink_sprite(paint, w, h, light=(1.0, 0.86, 0.66), weight=1.7, out=1, halo=True):
    """paint(surface) dibuja con PEN en coordenadas 1x sobre un lienzo 4x; sale un sprite a escala `out` (hasta 4)."""
    big = pygame.Surface((w * SS, h * SS), pygame.SRCALPHA)
    PEN.last = None
    paint(big)
    alpha = pygame.surfarray.array_alpha(big)
    m = alpha > 100
    px = pygame.surfarray.pixels3d(big)
    col = px.astype(np.float32)
    dark = m & ~np.roll(m, (-3 * SS // 2 - 2, -SS), (0, 1)) | (m & ~np.roll(m, (-2, -SS * 2), (0, 1)))
    rim = m & ~np.roll(m, (SS + 1, SS + 1), (0, 1))
    grad = np.linspace(1.10, 0.86, h * SS, dtype=np.float32)[None, :, None]
    col *= grad
    col[dark] *= 0.70
    col[rim] = col[rim] * 0.40 + np.array(light, np.float32) * 255 * 0.60
    col[~m] = INK
    px[:] = np.clip(col, 0, 255)
    del px
    pa = pygame.surfarray.pixels_alpha(big)
    ink = _grow(m, SS * weight)
    if halo and CityArt.night() and out == 1:                               # de noche la tinta no recorta: hilo claro por fuera
        rim = _grow(ink, SS * 1.5)
        px = pygame.surfarray.pixels3d(big)
        px[rim & ~ink] = (255, 232, 244)
        del px
        ink = rim
    pa[:] = np.where(m, alpha, np.where(ink, 255, 0))
    del pa
    return pygame.transform.smoothscale(big, (int(w * out), int(h * out))).convert_alpha()


def _ambient_kit(kind, col):
    """(cantidad, sprite, modo de copia, velocidad base) de las motas de ambiente de cada ciudad."""
    dim = tuple(int(c * 0.42) for c in col)
    if kind == "hojas":                                                     # jacarandas y tipas
        s = pygame.Surface((7, 5), pygame.SRCALPHA)
        pygame.draw.ellipse(s, (*[c // 2 for c in col], 255), (0, 0, 7, 5))
        pygame.draw.ellipse(s, (*col, 255), (1, 1, 5, 3))
        return 22, s.convert_alpha(), 0, (34, -16)
    if kind == "gaviotas":
        s = pygame.Surface((15, 6), pygame.SRCALPHA)
        for x0, x1, x2 in ((7, 4, 0), (7, 10, 14)):
            pygame.draw.lines(s, INK, False, [(x0, 5), (x1, 1), (x2, 3)], 2)
        return 6, s.convert_alpha(), 0, (40, 2)
    if kind in ("neblina", "smog"):                                         # jirones grandes y muy tenues
        g = pygame.transform.smoothscale(_glow(40, tuple(int(c * 0.10) for c in col), 1.4), (260, 60))
        return 9, g.convert(), pygame.BLEND_RGB_ADD, (14, 0)
    if kind == "brasas":
        return 40, _glow(5, tuple(int(c * 0.7) for c in col), 1.3), pygame.BLEND_RGB_ADD, (10, 26)
    return (20 if kind == "llovizna" else 34), _glow(5, dim, 1.3), pygame.BLEND_RGB_ADD, (14, 4)


# ---- estado visual de la ciudad en curso ----------------------------------
class CityArt:
    """Capas horneadas de una ciudad. Se guarda la última: reintentar un nivel no rehornea."""
    cache = {}
    active = None

    @classmethod
    def current(cls):
        return cls.active or cls.get(0)

    @classmethod
    def night(cls):
        return cls.current().look["lum"] < 0.1

    @classmethod
    def get(cls, idx):
        if idx not in cls.cache:
            cls.cache = {idx: cls(idx)}   # una sola ciudad en memoria
        return cls.cache[idx]

    def __init__(self, idx):
        self.look = look = CITY_LOOK[idx]
        self.idx = idx
        self.steps, self.clouds = None, []
        self.sky = self.ridge = self.far = self.mid = self.near = self.floor = None
        self.haze = self.far_air = np.float32(look["tint"][1])                # provisional hasta hornear el cielo
        n, self.mote, self.amb_flag, self.amb_v = _ambient_kit(look["ambient"], look["amb_col"])
        self.motes = np.random.default_rng(idx + 50).random((n, 5), dtype=np.float32)

    def fog_at(self, depth):
        """Fracción de bruma a una profundidad 0..1 (Beer-Lambert)."""
        return 1 - math.exp(-self.look["haze"] * depth * 1.6)


# ---- cachés y partículas --------------------------------------------------
_SPRITES = {}


def _cached(key, make):
    key = (key, CityArt.night())                                            # de noche los sprites llevan otro contorno
    spr = _SPRITES.get(key)
    if spr is None:
        spr = _SPRITES[key] = make()
    return spr


class _Still:
    """Cámara nula para pintar sprites."""
    x = y = 0

    def world_to_screen(self, x, y):
        return (x, y)


_STILL = _Still()


def _flat(color):
    s = pygame.Surface((WIDTH, HEIGHT)).convert()
    s.fill(color)
    return s


def ring(surface, color, pos, r, rim=True):
    """Anillo de color entre tintas y, por fuera, un filo claro: se lee sobre cielo claro, rosa o nocturno."""
    if rim:
        pygame.draw.circle(surface, (255, 240, 246), pos, r + 4, 2)
    pygame.draw.circle(surface, INK, pos, r + 2, 5)
    pygame.draw.circle(surface, color, pos, r, 2)


def _soft_shadow():
    s = pygame.Surface((40, 9), pygame.SRCALPHA)
    for i in range(4):
        pygame.draw.ellipse(s, (20, 16, 40, 40 + i * 26), (i * 4, i, 40 - i * 8, 9 - i * 2))
    return s.convert_alpha()


def _wind_streak(d):
    w = 190
    a = np.linspace(0, 1, w, dtype=np.float32) ** 2 * 70
    a = a if d > 0 else a[::-1]
    return pygame.surfarray.make_surface(np.repeat(a[:, None], 2, 1)[..., None] * np.array([1, 1, 1])).convert()


class FxLayer:
    """Efectos solo visuales: 192 partículas reciclables, estela del jugador y motas de ambiente.

    ponytail: numpy en CPU con tope de 192; una GPU real exigiría moderngl y otro contexto de video.
    """
    N = 192

    def __init__(self):
        self.p = np.zeros((self.N, 7), np.float32)                          # x y vx vy vida vida_max tipo
        self.i = 0
        self.rng = np.random.default_rng(1)
        self.trail = []
        self.ground, self.fall, self.done, self.tick = True, 0.0, None, 0
        self._puffs = {}

    def emit(self, kind, x, y, n, speed, up, life):
        if Motion.reduced and kind != 2:
            n = min(n, 3)
        ang = self.rng.uniform(0, 2 * math.pi, n)
        v = self.rng.uniform(0.3, 1, n) * speed
        idx = (self.i + np.arange(n)) % self.N
        self.i = (self.i + n) % self.N
        lf = self.rng.uniform(0.6, 1, n) * life
        self.p[idx] = np.stack([np.full(n, x), np.full(n, y), np.cos(ang) * v, np.sin(ang) * v * 0.45 - up, lf, lf, np.full(n, kind)], 1)

    def update(self, player, level):
        p, self.tick = self.p, self.tick + 1
        p[:, 0] += p[:, 2]
        p[:, 1] += p[:, 3]
        p[:, 2] *= 0.95
        p[:, 3] += np.where(p[:, 6] == 0, -0.01, 0.10)
        p[:, 4] -= 1 / FPS
        # aterrizaje
        player.squash = max(0, getattr(player, "squash", 0) - 1)
        if player.on_ground and not self.ground and self.fall > 5:
            k = min(1.0, self.fall / MAX_FALL)
            self.emit(0, player.x, player.y - 2, int(6 + 10 * k), 2.2 + 2.6 * k, 0.4, 0.5)
            player.squash = 8 * k
        elif player.on_ground and player.sprinting and abs(player.vx) > 8 and self.tick % 5 == 0:
            self.emit(0, player.x - math.copysign(10, player.vx), player.y - 2, 2, 1.0, 0.5, 0.35)
        self.ground, self.fall = player.on_ground, player.vy
        # estela: desenfoque de movimiento del personaje, no de la pantalla
        fast = math.hypot(player.vx, player.vy) > 9.5 or player.swinging or getattr(player.character, "lasso_target", None)
        if fast and player.alive and not Motion.reduced and self.tick % 2 == 0:
            self.trail.append((player.x, player.y, player.character.sprite()))
        elif self.trail and self.tick % 2 == 0:
            self.trail.pop(0)
        del self.trail[:-5]
        # antena recién instalada
        done = {id(ip) for ip in level.install_points if ip.completed}
        if self.done is not None:
            for ip in level.install_points:
                if id(ip) in done - self.done:
                    self.emit(1, ip.x, ip.y - 54, 26, 6, 1.6, 0.7)
                    self.emit(2, ip.x, ip.y - 54, 3, 0, 0, 1.1)
        self.done = done

    def draw(self, surface, camera):
        for i, (x, y, spr) in enumerate(self.trail):
            g = _cached(("ghost", id(spr)), lambda: self._ghost(spr))
            g.set_alpha(22 + i * 20)
            sx, sy = camera.world_to_screen(x, y)
            surface.blit(g, (sx - 40, sy - 83))
        for x, y, vx, vy, life, full, kind in self.p[self.p[:, 4] > 0].tolist():
            sx, sy = camera.world_to_screen(x, y)
            k = life / full
            if kind == 0:
                self.puff(surface, sx, sy, 5 + (1 - k) * 11, k)
            elif kind == 1:
                self.streak(surface, sx, sy, vx, vy, SIGNAL_GOOD, k)
            else:
                r = int(12 + (1 - k) * 90)
                pygame.draw.circle(surface, INK, (sx, sy), r + 1, 5)
                pygame.draw.circle(surface, SIGNAL_GOOD, (sx, sy), r, max(1, int(3 * k)))

    def ambient(self, surface, camera, art):
        """Motas sin estado: cada posición es función de (tiempo, índice), como en un vertex shader."""
        if Motion.reduced:
            return
        t, m = pygame.time.get_ticks() / 1000.0, art.motes
        z = 0.4 + m[:, 2] * 0.8
        vx, vy = art.amb_v
        x = (m[:, 0] * 1700 + t * vx * (0.7 + m[:, 3]) - camera.x * z) % 1700 - 300
        y = 330 + (m[:, 1] * 420 - t * vy * (0.6 + m[:, 4]) + np.sin(t * 0.8 + m[:, 0] * 40) * 12 - camera.y * z * 0.5) % 380
        on = np.sin(t * 1.4 + m[:, 1] * 60) > -0.3
        surface.blits([(art.mote, (int(a), int(b)), None, art.amb_flag) for a, b in zip(x[on], y[on])], False)

    def _ghost(self, spr):
        g = spr.copy()
        g.fill((60, 235, 200, 0), special_flags=pygame.BLEND_RGB_ADD)
        return g

    def puff(self, surface, x, y, r, k):
        r, lv = max(3, min(18, int(r))), max(1, int(k * 6))
        s = self._puffs.get((r, lv))
        if s is None:
            s = pygame.Surface((r * 2 + 2, r * 2 + 2), pygame.SRCALPHA)
            for i in range(3):
                pygame.draw.circle(s, (244, 230, 208, int(26 * lv * (0.5 + i * 0.25))), (r + 1 - i, r + 1 - i), max(1, r - i * r // 4))
            s = self._puffs[(r, lv)] = s.convert_alpha()
        surface.blit(s, (x - r, y - r))

    def streak(self, surface, x, y, vx, vy, color, k):
        x2, y2 = x - vx * 3.2, y - vy * 3.2
        pygame.draw.line(surface, INK, (x, y), (x2, y2), 4)
        pygame.draw.line(surface, tuple(int(c * k + 255 * (1 - k) * 0.4) for c in color), (x, y), (x2, y2), 2)
        surface.blit(_cached(("ember", color), lambda: _glow(9, tuple(int(c * 0.5) for c in color))), (x - 9, y - 9), special_flags=pygame.BLEND_RGB_ADD)


FX = FxLayer()


# ============================================================
# SECTION 5: BASE CLASSES
# ============================================================
@dataclass
class Vec2:
    x: float = 0.0
    y: float = 0.0

    def add(self, other):
        return Vec2(self.x + other.x, self.y + other.y)

    def sub(self, other):
        return Vec2(self.x - other.x, self.y - other.y)

    def mul(self, scalar):
        return Vec2(self.x * scalar, self.y * scalar)

    def length(self):
        return math.sqrt(self.x * self.x + self.y * self.y)

    def normalize(self):
        ln = self.length()
        if ln < 0.0001:
            return Vec2(0, 0)
        return Vec2(self.x / ln, self.y / ln)

    def to_tuple(self):
        return (self.x, self.y)

    def to_int_tuple(self):
        return (int(self.x), int(self.y))


class Camera:
    """Smooth camera with target tracking and screen shake."""

    def __init__(self, width, height):
        self.x = 0.0
        self.y = 0.0
        self.target_x = 0.0
        self.target_y = 0.0
        self.width = width
        self.height = height
        self.lerp_speed = 0.08
        self.shake_amount = 0.0
        self.shake_decay = 0.9
        self.shake_offset_x = 0.0
        self.shake_offset_y = 0.0
        self.bounds_left = 0
        self.bounds_top = 0
        self.bounds_right = 5000
        self.bounds_bottom = 2000
        self.shake_enabled = True

    def set_bounds(self, left, top, right, bottom):
        self.bounds_left = left
        self.bounds_top = top
        self.bounds_right = right
        self.bounds_bottom = bottom

    def set_target(self, tx, ty):
        self.target_x = tx - self.width // 2
        self.target_y = ty - self.height // 2

    def shake(self, amount):
        if not self.shake_enabled or Motion.reduced:
            return
        self.shake_amount = max(self.shake_amount, amount)

    def update(self):
        self.x += (self.target_x - self.x) * self.lerp_speed
        self.y += (self.target_y - self.y) * self.lerp_speed
        if self.x < self.bounds_left:
            self.x = self.bounds_left
        if self.y < self.bounds_top:
            self.y = self.bounds_top
        if self.x > self.bounds_right - self.width:
            self.x = self.bounds_right - self.width
        if self.y > self.bounds_bottom - self.height:
            self.y = self.bounds_bottom - self.height
        if self.shake_amount > 0.5:
            self.shake_offset_x = random.uniform(-self.shake_amount, self.shake_amount)
            self.shake_offset_y = random.uniform(-self.shake_amount, self.shake_amount)
            self.shake_amount *= self.shake_decay
        else:
            self.shake_amount = 0.0
            self.shake_offset_x = 0.0
            self.shake_offset_y = 0.0

    def world_to_screen(self, wx, wy):
        sx = wx - self.x + self.shake_offset_x
        sy = wy - self.y + self.shake_offset_y
        return (int(sx), int(sy))

    def screen_to_world(self, sx, sy):
        wx = sx + self.x - self.shake_offset_x
        wy = sy + self.y - self.shake_offset_y
        return (wx, wy)


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    color: Tuple[int, int, int]
    size: float
    particle_type: str = "dust"


class ParticleSystem:
    """Manages and renders particles of various types."""

    def __init__(self):
        self.particles: List[Particle] = []

    def emit_rain(self, x, y, count=5):
        for _ in range(count):
            px = x + random.uniform(-WIDTH // 2, WIDTH // 2)
            py = y + random.uniform(-50, 0)
            vx = random.uniform(-0.5, -1.5)
            vy = random.uniform(8, 14)
            life = random.uniform(0.3, 0.7)
            shade = random.randint(100, 180)
            color = (shade, shade, 255)
            self.particles.append(Particle(px, py, vx, vy, life, life, color, 1.5, "rain"))

    def emit_spark(self, x, y, count=8):
        for _ in range(count):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(2, 6)
            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed
            life = random.uniform(0.2, 0.5)
            color = random.choice([(255, 255, 100), (255, 200, 50), (255, 150, 0), (255, 255, 255)])
            self.particles.append(Particle(x, y, vx, vy, life, life, color, random.uniform(1, 3), "spark"))

    def emit_dust(self, x, y, count=4):
        for _ in range(count):
            vx = random.uniform(-1.5, 1.5)
            vy = random.uniform(-2, -0.5)
            life = random.uniform(0.3, 0.6)
            shade = random.randint(150, 200)
            color = (shade, shade, shade - 20)
            self.particles.append(Particle(x, y, vx, vy, life, life, color, random.uniform(2, 5), "dust"))

    def emit_signal(self, x, y, color=SIGNAL_GOOD, count=1):
        for _ in range(count):
            life = random.uniform(0.5, 1.0)
            self.particles.append(Particle(x, y, 0, 0, life, life, color, 5, "signal"))

    def update(self, dt):
        to_remove = []
        for i, p in enumerate(self.particles):
            p.x += p.vx
            p.y += p.vy
            p.life -= dt
            if p.particle_type == "dust":
                p.vy -= 0.05
                p.size *= 0.98
            elif p.particle_type == "spark":
                p.vy += 0.15
                p.size *= 0.95
            elif p.particle_type == "signal":
                p.size += 2.0
            if p.life <= 0:
                to_remove.append(i)
        for i in reversed(to_remove):
            if i < len(self.particles):
                self.particles.pop(i)

    def draw(self, surface, camera):
        for p in self.particles:
            k = max(0.0, min(1.0, p.life / p.max_life))
            sx, sy = camera.world_to_screen(p.x, p.y)
            if sx < -50 or sx > WIDTH + 50 or sy < -50 or sy > HEIGHT + 50:
                continue
            if p.particle_type == "rain":                                   # estela = velocidad: desenfoque gratis
                near = p.color[0] > 140
                pygame.draw.line(surface, (206, 220, 240) if near else (150, 168, 200), (sx, sy),
                                 (sx + int(p.vx * 2.4), sy + int(p.vy * (2.6 if near else 1.6))), 1)
            elif p.particle_type == "spark":
                FX.streak(surface, sx, sy, p.vx, p.vy, p.color, k)
            elif p.particle_type == "dust":
                FX.puff(surface, sx, sy, p.size * 2, k)
            elif p.particle_type == "signal":
                r = max(2, int(p.size))
                pygame.draw.circle(surface, INK, (sx, sy), r + 1, 4)
                pygame.draw.circle(surface, p.color, (sx, sy), r, 2)


# ============================================================
# SECTION 6: PLATFORMS & SURFACES
# ============================================================
class Platform:
    """Base platform class. draw() copia un sprite horneado la primera vez que se ve."""

    def __init__(self, x, y, w, h, surface_type=SurfaceType.CONCRETE):
        self.rect = pygame.Rect(x, y, w, h)
        self.surface_type = surface_type
        self.friction = 1.0
        if surface_type == SurfaceType.WET:
            self.friction = WET_FRICTION
        elif surface_type == SurfaceType.METAL:
            self.friction = 0.9
        elif surface_type == SurfaceType.GRATE:
            self.friction = 0.85

    def draw(self, surface, camera):
        sx, sy = camera.world_to_screen(self.rect.x, self.rect.y)
        if sx > WIDTH + 40 or sx + self.rect.width < -40:
            return
        self.ready(CityArt.current())
        for part, ox, oy in self._parts:
            surface.blit(part, (sx + ox, sy + oy))

    def ready(self, art):
        if getattr(self, "_art", None) is not art:
            self._art, self._parts = art, self._paint(art)

    def _rng(self):
        return random.Random(self.rect.x * 13 + self.rect.y * 7)

    def _paint(self, art):
        w, h = self.rect.size
        slab = _tex_surf("concrete", (170, 164, 158), art.look, w, h).convert()
        _edge(slab, art)
        return [(slab, 0, 0)]


def _edge(slab, art, top=None):
    """Lenguaje común de lo pisable: tinta, filo claro arriba, sombra abajo."""
    w, h = slab.get_size()
    f = np.linspace(1.08, 0.66, h, dtype=np.float32)[None, :]
    _mul(slab, np.broadcast_to(f, (w, h)))
    pygame.draw.rect(slab, INK, (0, 0, w, h), 2)
    lt = top or tuple(int(c * 255 * 0.35 + 255 * 0.65) for c in art.look["light"])
    pygame.draw.rect(slab, lt, (2, 2, w - 4, 3))
    pygame.draw.line(slab, tuple(int(c * 0.62) for c in lt), (2, 5), (w - 3, 5))


def _facade(plat, art, h):
    """Fachada bajo la losa: material, ventanas, instalaciones y bruma hacia la calle."""
    look, rng = art.look, plat._rng()
    w = plat.rect.width
    mat, col = rng.choice(look["walls"])
    s = _tex_surf(mat, col, look, w, h, rng.randint(0, 6)).convert()
    ww, wh = 18, 24
    n = max(1, (w - 14) // 38)
    gap = w / n
    warm = (255, 208, 128)
    frame = tuple(int(c * 0.42) for c in col)
    for fl in range(0, max(1, min(9, (h - 26) // 52))):
        y = 22 + fl * 52
        band = tuple(min(255, int(c * 1.10)) for c in col)
        pygame.draw.rect(s, band, (0, y + 38, w, 3))
        pygame.draw.rect(s, tuple(int(c * 0.6) for c in col), (0, y + 41, w, 2))
        for i in range(n):
            x = int(gap * (i + 0.5) - ww / 2)
            lit = rng.random() < 0.3
            pygame.draw.rect(s, frame, (x - 2, y - 2, ww + 4, wh + 4))
            for k in range(wh):                                             # reflejo del cielo en el vidrio
                t = k / wh
                g = [int(a * (0.75 - 0.4 * t) + b * 0.16) for a, b in zip(look["glass"], art.haze)]
                pygame.draw.line(s, [int(a * (1.0 - 0.25 * t)) for a in warm] if lit else g, (x, y + k), (x + ww - 1, y + k))
            pygame.draw.line(s, frame, (x + ww // 2, y), (x + ww // 2, y + wh - 1), 2)
            pygame.draw.rect(s, (228, 216, 200), (x - 4, y + wh + 2, ww + 8, 3))
            r = rng.random()
            if r < 0.22:                                                    # minisplit
                pygame.draw.rect(s, (206, 204, 198), (x - 1, y + wh + 6, 20, 10), border_radius=2)
                pygame.draw.circle(s, (120, 122, 126), (x + 6, y + wh + 11), 4, 1)
                pygame.draw.line(s, frame, (x + 19, y + wh + 12), (x + 22, y + wh + 30))
            elif r < 0.42:                                                  # protección de herrería
                for bx in range(x, x + ww + 1, 4):
                    pygame.draw.line(s, (40, 40, 48), (bx, y), (bx, y + wh))
            elif r < 0.52:                                                  # ropa tendida
                pygame.draw.line(s, frame, (x - 8, y + wh + 7), (x + ww + 8, y + wh + 7))
                for j, cc in enumerate(((206, 84, 84), (238, 232, 220), (84, 132, 176))):
                    pygame.draw.rect(s, cc, (x - 5 + j * 10, y + wh + 7, 8, 10))
    side = np.ones((w, h), np.float32)
    lit_left = look["sun"][0] < 0
    ramp = np.clip(np.arange(w, dtype=np.float32) / 12, 0, 1)
    side *= (1.0 - 0.34 * (1 - (ramp[::-1] if lit_left else ramp)))[:, None]
    side *= (0.52 + 0.48 * np.clip(np.arange(h, dtype=np.float32) / 26, 0, 1))[None, :] * 0.86   # sombra de la losa
    _mul(s, side)
    x = 0 if lit_left else w - 2
    _rect_a(s, (*[int(c * 255) for c in look["light"]], 110), (x, 0, 2, h))
    for x in (0, w - 2):
        pygame.draw.rect(s, INK, (x, 0, 2, h))
    _fog(s, art.haze, np.clip(0.12 + (np.arange(h, dtype=np.float32) - 40) / 430, 0.10, 0.90))
    return s


def _legs(plat, art, xs, half, depth=230, lattice=True):
    """Estructura decorativa bajo una plataforma metálica; se disuelve en la bruma."""
    w = plat.rect.width
    s = pygame.Surface((w, depth), pygame.SRCALPHA)
    c = tuple(int(a * 0.42 + b * 0.58) for a, b in zip(art.haze, (58, 58, 78)))
    for cx in xs:
        for sg in (-1, 1):
            pygame.draw.line(s, c, (cx + sg * half, 0), (cx + sg * half * 1.5, depth), 3)
        if lattice:
            for i, y in enumerate(range(0, depth, 26)):
                a, b = (-1, 1) if i % 2 else (1, -1)
                pygame.draw.line(s, c, (cx + a * half * 1.1, y), (cx + b * half * 1.2, y + 26), 2)
                pygame.draw.line(s, c, (cx - half * 1.1, y), (cx + half * 1.1, y), 1)
    pa = pygame.surfarray.pixels_alpha(s)
    pa[:] = pa * np.linspace(1, 0, depth, dtype=np.float32)[None, :] ** 0.8
    del pa
    return s.convert_alpha()


class Rooftop(Platform):
    """Wide rooftop platform with concrete surface and random details."""

    def __init__(self, x, y, w, h=24):
        super().__init__(x, y, w, h, SurfaceType.CONCRETE)
        self.details = []
        num_details = max(1, w // 120)
        for _ in range(num_details):
            dx = random.randint(10, max(11, w - 40))
            detail_type = random.choice(["tinaco", "vent", "pipe"])
            self.details.append((dx, detail_type))

    def _paint(self, art):
        w, h = self.rect.size
        look = art.look
        slab = _tex_surf("concrete", tuple(int(a * 0.5 + b * 0.5) for a, b in zip(look["roof"], (168, 162, 156))), look, w, h, self.rect.x % 5).convert()
        coat = _tex_surf("stucco", look["roof"], look, w, 13, 2)            # impermeabilizante que escurre
        slab.blit(coat, (0, 0))
        rng = self._rng()
        for x in range(3, w - 6, 9):
            pygame.draw.rect(slab, look["roof"], (x, 12, 6, rng.randint(1, 9)), border_radius=3)
        _edge(slab, art)
        back = self._paint_back(art, w)
        return [(back, 0, 4 - back.get_height()), (_facade(self, art, max(60, WORLD_BOTTOM - self.rect.bottom)), 0, h), (slab, 0, 0)]

    def _paint_back(self, art, w):
        """Todo lo que está detrás del jugador: pretil y equipos, con un velo de bruma y sin tinta."""
        H = 46
        s = pygame.Surface((w, H), pygame.SRCALPHA)
        look = art.look
        wall = _tex_surf("block", (150, 142, 136), look, w, 13).convert()
        _mul(wall, np.full((w, 13), 0.8, np.float32))
        s.blit(wall, (0, H - 13))
        pygame.draw.rect(s, (206, 196, 184), (0, H - 15, w, 3))
        for dx, kind in self.details:
            if kind == "tinaco":
                pygame.draw.rect(s, (44, 46, 58), (dx, H - 38, 24, 28), border_radius=5)
                pygame.draw.ellipse(s, (60, 62, 74), (dx + 1, H - 42, 22, 9))
                for y in range(H - 32, H - 14, 6):
                    pygame.draw.line(s, (30, 32, 42), (dx + 1, y), (dx + 22, y))
                pygame.draw.rect(s, (132, 134, 150), (dx + 4, H - 36, 4, 23), border_radius=2)
                pygame.draw.lines(s, (150, 118, 96), False, [(dx + 24, H - 18), (dx + 33, H - 18), (dx + 33, H - 4)], 3)
            elif kind == "vent":
                pygame.draw.rect(s, (168, 168, 172), (dx, H - 30, 26, 18), border_radius=2)
                pygame.draw.circle(s, (84, 88, 98), (dx + 9, H - 21), 7)
                pygame.draw.circle(s, (130, 134, 142), (dx + 9, H - 21), 7, 1)
                for y in range(H - 27, H - 14, 3):
                    pygame.draw.line(s, (112, 114, 122), (dx + 18, y), (dx + 24, y))
            else:
                pygame.draw.line(s, (142, 136, 134), (dx + 3, H - 6), (dx + 3, H - 26), 5)
                pygame.draw.arc(s, (142, 136, 134), (dx + 1, H - 33, 16, 14), 0.2, math.pi, 5)
        for x in range(6, w - 6, 27):                                       # varillas de la losa futura
            if (x * 7 + self.rect.x) % 4 == 0:
                pygame.draw.line(s, (122, 82, 64), (x, H - 15), (x + 1, H - 24), 2)
        px, pa = pygame.surfarray.pixels3d(s), pygame.surfarray.pixels_alpha(s)
        px[:] = px * 0.74 + art.haze * 0.26
        del px, pa
        return s.convert_alpha()


class MetalGrate(Platform):
    """Narrow metal grate platform with grid pattern."""

    def __init__(self, x, y, w, h=12):
        super().__init__(x, y, w, h, SurfaceType.GRATE)

    def _paint(self, art):
        w, h = self.rect.size
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        s.fill((30, 32, 44, 236))
        for x in range(-h, w, 8):                                           # rejilla en rombo
            pygame.draw.line(s, (120, 130, 146), (x, h), (x + h, 0), 1)
            pygame.draw.line(s, (84, 92, 108), (x, 0), (x + h, h), 1)
        bar = _tex_surf("steel", (150, 158, 172), art.look, w, 7).convert()
        s.blit(bar, (0, 0))
        s.blit(bar, (0, h - 5))
        for x in range(6, w - 4, 26):
            pygame.draw.circle(s, INK, (x, h - 3), 2)
        lt = tuple(int(c * 255 * 0.35 + 255 * 0.65) for c in art.look["light"])
        pygame.draw.rect(s, INK, (0, 0, w, h), 2)
        pygame.draw.rect(s, lt, (2, 2, w - 4, 3))
        return [(_legs(self, art, (14, w - 14), 6), 0, h), (s.convert_alpha(), 0, 0)]


class FiberCable:
    """Swingable fiber optic cable between two points."""

    def __init__(self, x1, y1, x2, y2):
        self.x1 = x1
        self.y1 = y1
        self.x2 = x2
        self.y2 = y2
        self.length = math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)
        self.mid_x = (x1 + x2) / 2
        self.mid_y = (y1 + y2) / 2
        self.swing_angle = 0.0
        self.angular_vel = 0.0
        self.attached_player = None
        self.cable_length = 60.0
        self.glow_phase = random.uniform(0, math.pi * 2)

    def get_grab_rect(self):
        """Rectangle around the cable for grab detection."""
        min_x = min(self.x1, self.x2) - 10
        min_y = min(self.y1, self.y2) - 10
        w = abs(self.x2 - self.x1) + 20
        h = abs(self.y2 - self.y1) + 20
        return pygame.Rect(int(min_x), int(min_y), int(w), int(h))

    def attach(self, player):
        self.attached_player = player
        dx = player.x - self.mid_x
        dy = player.y - self.mid_y
        self.swing_angle = math.atan2(dx, dy)
        self.cable_length = max(40, math.sqrt(dx * dx + dy * dy))
        self.angular_vel = 0.0

    def detach(self):
        """Detach player, returning velocity from swing."""
        vx = self.angular_vel * self.cable_length * math.cos(self.swing_angle)
        vy = self.angular_vel * self.cable_length * -math.sin(self.swing_angle)
        self.attached_player = None
        self.angular_vel = 0.0
        return (vx, vy - 3)  # conserva la inercia, con un brinquito

    def update(self):
        if self.attached_player is not None:
            gravity_torque = -GRAVITY * math.sin(self.swing_angle) / max(self.cable_length, 1)
            self.angular_vel += gravity_torque * 0.5
            self.angular_vel *= 0.995
            self.swing_angle += self.angular_vel
            px = self.mid_x + math.sin(self.swing_angle) * self.cable_length
            py = self.mid_y + math.cos(self.swing_angle) * self.cable_length
            self.attached_player.x = px
            self.attached_player.y = py
        self.glow_phase += 0.05

    def draw(self, surface, camera):
        sx1, sy1 = camera.world_to_screen(self.x1, self.y1)
        sx2, sy2 = camera.world_to_screen(self.x2, self.y2)
        if max(sx1, sx2) < -50 or min(sx1, sx2) > WIDTH + 50:
            return
        if getattr(self, "_spr", None) is None:
            w, h = int(abs(self.x2 - self.x1)) + 24, int(abs(self.y2 - self.y1)) + 24
            ox, oy = min(self.x1, self.x2) - 12, min(self.y1, self.y2) - 12
            a, b = (self.x1 - ox, self.y1 - oy), (self.x2 - ox, self.y2 - oy)

            def paint(s):
                PEN._thick(s, (255, 150, 20), PEN._up(a), PEN._up(b), 6 * SS)
                PEN._thick(s, (255, 226, 130), PEN._up((a[0], a[1] - 0.8)), PEN._up((b[0], b[1] - 0.8)), 1.6 * SS)
                for p in (a, b):
                    PEN.circle(s, (255, 176, 40), p, 6)
                    PEN.circle(s, INK, p, 2.2)
            self._spr = ink_sprite(paint, w, h)
            self._halo = _glow(26, (90, 48, 6), 1.8)
        surface.blit(self._spr, (min(sx1, sx2) - 12, min(sy1, sy2) - 12))
        t = 0.5 if Motion.reduced else self.glow_phase * 0.22 % 1            # paquete de luz viajando
        px, py = sx1 + (sx2 - sx1) * t, sy1 + (sy2 - sy1) * t
        surface.blit(self._halo, (px - 26, py - 26), special_flags=pygame.BLEND_RGB_ADD)
        pygame.draw.circle(surface, WHITE, (px, py), 3)
        if self.attached_player is not None:
            smx, smy = camera.world_to_screen(self.mid_x, self.mid_y)
            spx, spy = camera.world_to_screen(self.attached_player.x, self.attached_player.y)
            pygame.draw.line(surface, INK, (smx, smy), (spx, spy - 34), 5)
            pygame.draw.line(surface, (255, 214, 96), (smx, smy), (spx, spy - 34), 2)


class TelecomPole:
    """Climbable telecom pole with crossbars and insulators."""

    def __init__(self, x, y, height=200):
        self.x = x
        self.y = y
        self.height = height
        self.width = 16
        self.rect = pygame.Rect(x - self.width // 2, y - height, self.width, height)
        self.surface_type = SurfaceType.METAL
        self.crossbar_positions = []
        num_bars = max(1, height // 60)
        for i in range(num_bars):
            bar_y = y - height + 40 + i * (height - 50) // max(num_bars, 1)
            self.crossbar_positions.append(bar_y)

    def get_climb_rect(self):
        return pygame.Rect(self.rect.x - 8, self.rect.y, self.rect.width + 16, self.rect.height)

    def draw(self, surface, camera):
        sx, sy = camera.world_to_screen(self.rect.x, self.rect.y)
        if sx > WIDTH + 50 or sx + self.rect.width < -50:
            return
        art = CityArt.current()
        if getattr(self, "_art", None) is not art:
            self._art = art
            h, cx = self.rect.height, 40

            def paint(s):
                PEN.polygon(s, (104, 78, 66), [(cx - 6, 16), (cx + 6, 16), (cx + 8, h + 12), (cx - 8, h + 12)])
                PEN.polygon(s, (158, 126, 102), [(cx - 5, 16), (cx - 2, 16), (cx - 3, h + 12), (cx - 7, h + 12)])
                for i, y in enumerate(range(30, h + 6, 14)):                # peldaños: aquí se trepa
                    d = 1 if i % 2 else -1
                    PEN._thick(s, (222, 226, 232), PEN._up((cx + d * 5, y)), PEN._up((cx + d * 13, y)), 2.4 * SS)
                for by in self.crossbar_positions:
                    y = by - self.rect.y + 12
                    PEN.rect(s, (112, 84, 70), (cx - 31, y, 62, 6))
                    for ix in (-26, -14, 14, 26):
                        PEN.rect(s, (92, 176, 160), (cx + ix - 3, y - 7, 6, 7))
                PEN.polygon(s, (120, 100, 88), [(cx - 8, 16), (cx, 6), (cx + 8, 16)])
            self._spr = ink_sprite(paint, 80, h + 14, art.look["light"])
        surface.blit(self._spr, (sx + self.rect.width // 2 - 40, sy - 12))


class TowerStrut(Platform):
    """Angled metal beam with criss-cross pattern."""

    def __init__(self, x1, y1, x2, y2, thickness=16):
        min_x = min(x1, x2)
        min_y = min(y1, y2)
        w = max(abs(x2 - x1), thickness)
        h = max(abs(y2 - y1), thickness)
        super().__init__(min_x, min_y, w, h, SurfaceType.METAL)
        self.x1 = x1
        self.y1 = y1
        self.x2 = x2
        self.y2 = y2
        self.thickness = thickness
        self.angle = math.atan2(y2 - y1, x2 - x1)
        self.length = math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)

    def _paint(self, art):
        """Viga de celosía: cordones claros, alma oscura, para que el canto pisable mande."""
        w, h = self.rect.size
        s = _tex_surf("steel", (92, 96, 118), art.look, w, h).convert()
        pygame.draw.rect(s, (40, 40, 60), (0, 5, w, h - 9))
        n = max(2, w // 22)
        for i in range(n):
            a, b = i * w / n, (i + 1) * w / n
            pygame.draw.aaline(s, (150, 156, 178), (a, 5), (b, h - 4))
            pygame.draw.line(s, (150, 156, 178), (a, h - 4), (b, 5), 2)
            pygame.draw.circle(s, (196, 200, 214), (int(a), h - 4), 2)
        _edge(s, art)
        return [(_legs(self, art, (w // 2,), 13), 0, h), (s, 0, 0)]


class WetConcrete(Platform):
    """Rooftop with rain puddles and reduced friction."""

    def __init__(self, x, y, w, h=24):
        super().__init__(x, y, w, h, SurfaceType.WET)
        self.friction = WET_FRICTION
        self.puddles = []
        num_puddles = max(1, w // 80)
        for _ in range(num_puddles):
            px = random.randint(10, max(11, w - 30))
            pw = random.randint(15, 40)
            self.puddles.append((px, pw))

    def _paint(self, art):
        """Mojado = filo frío y charcos que reflejan el cielo; el seco siempre tiene filo cálido."""
        w, h = self.rect.size
        s = _tex_surf("concrete", (92, 116, 156), art.look, w, h, 3).convert()
        shine = np.clip(1.5 - np.arange(h, dtype=np.float32) / 7, 0.86, 1.5)
        _mul(s, np.broadcast_to(shine[None, :], (w, h)))
        rng = self._rng()
        for _ in range(w // 16):                                            # escurrimientos
            x, ln = rng.randint(4, w - 5), rng.randint(6, h - 6)
            pygame.draw.line(s, (150, 186, 224), (x, 6), (x, 6 + ln), 1)
            pygame.draw.circle(s, (206, 228, 246), (x, 6 + ln), 1)
        _edge(s, art, (206, 236, 255))
        for px, pw in self.puddles:
            pygame.draw.ellipse(s, tuple(int(v) for v in art.haze), (px, 2, min(pw, w - px - 4), 7))
            pygame.draw.ellipse(s, (240, 250, 255), (px + 3, 3, max(4, min(pw, w - px - 4) // 2), 3))
        self._ring = [None] * 8
        for i in range(8):
            r = pygame.Surface((26, 10), pygame.SRCALPHA)
            pygame.draw.ellipse(r, (236, 248, 255, 200 - i * 24), (12 - i * 1.6, 4 - i * 0.6, 2 + i * 3.2, 2 + i * 1.2), 1)
            self._ring[i] = r
        return [(_facade(self, art, max(60, WORLD_BOTTOM - self.rect.bottom)), 0, h), (s, 0, 0)]

    def draw(self, surface, camera):
        super().draw(surface, camera)
        if getattr(self, "_ring", None) and not Motion.reduced:
            sx, sy = camera.world_to_screen(self.rect.x, self.rect.y)
            for px, pw in self.puddles:
                if -40 < sx + px < WIDTH + 10:
                    i = int((pygame.time.get_ticks() / 900.0 + px * 0.13) % 1.0 * 8)
                    surface.blit(self._ring[i], (sx + px + pw // 3 - 13, sy))


class AntennaMount(Platform):
    """Small platform at top of pole/tower for antenna installation."""

    def __init__(self, x, y, w=40, h=10):
        super().__init__(x, y, w, h, SurfaceType.ANTENNA)

    def _paint(self, art):
        w, h = self.rect.size
        s = _tex_surf("steel", (104, 118, 142), art.look, w, h, 1).convert()
        for x in range(-h, w, 16):                                          # franja de seguridad
            pygame.draw.polygon(s, (232, 186, 44), [(x, h - 3), (x + 8, h - 3), (x + 14, h - 10), (x + 6, h - 10)])
        pygame.draw.line(s, INK, (0, h - 11), (w, h - 11), 1)
        for x in range(10, w - 4, 24):
            pygame.draw.circle(s, (206, 212, 224), (x, 9), 2)
        _edge(s, art)
        return [(_legs(self, art, (w // 2,), 5), 0, h), (s, 0, 0)]


# ============================================================
# SECTION 7: CHARACTERS
# ============================================================
_VR = random.Random(3)   # azar de dibujo, separado del de juego


class CharacterBase:
    """Base class for all playable characters."""

    def __init__(self):
        self.speed = 7
        self.jump_power = 12
        self.grip = 7
        self.install_skill = 6
        self.special_name = "NONE"
        self.special_cooldown_max = 5.0
        self.special_cooldown = 0.0
        self.special_duration_max = 1.0
        self.special_duration = 0.0
        self.special_active = False
        self.anim_state = AnimState.IDLE
        self.anim_frame = 0
        self.anim_timer = 0
        self.facing_right = True
        self.name = "Base"
        self.colors = {}

    def activate_special(self):
        if self.special_cooldown <= 0:
            self.special_active = True
            self.special_duration = self.special_duration_max
            self.special_cooldown = self.special_cooldown_max
            return True
        return False

    def update_special(self, dt, **kwargs):
        if self.special_active:
            self.special_duration -= dt
            if self.special_duration <= 0:
                self.special_active = False
                self.special_duration = 0
        if self.special_cooldown > 0:
            self.special_cooldown -= dt

    def update_animation(self, dt):
        self.anim_timer += dt
        if self.anim_timer > 0.1:
            self.anim_timer = 0
            self.anim_frame = (self.anim_frame + 1) % 8

    def draw(self, surface, x, y, camera):
        sx, sy = camera.world_to_screen(x, y)
        surface.blit(self.sprite(), (sx - 40, sy - 83))                      # las botas pisan la losa

    def sprite(self):
        live = self.anim_state == AnimState.RUN or isinstance(self, MorXel)
        key = ("char", CityArt.current().idx, self.name, self.anim_state, self.anim_frame if live else 0, self.facing_right)
        return _cached(key, lambda: ink_sprite(self._paint, 80, 96, CityArt.current().look["light"]))

    def _paint(self, s):
        skin = self.colors.get("skin", self.colors.get("wireframe"))
        PEN.rect(s, INK, (34, 45, 12, 9))                                   # cuello: antes la cabeza flotaba
        PEN.rect(s, tuple(int(v * 0.8) for v in skin), (36, 45, 8, 9))
        self._draw(s, 40, 72, _STILL)

    def _draw(self, surface, x, y, camera):
        pass


class Rico(CharacterBase):
    """Rico - The starter character. Sarcastic cable tech with fiber lasso."""

    WHIP_REACH = 350  # px, 0.5 s de lazo a 15 px/frame alcanzan 450

    def __init__(self):
        super().__init__()
        self.name = "Rico"
        self.speed = 7
        self.jump_power = 12
        self.grip = 7
        self.install_skill = 6
        self.special_name = "CABLE_WHIP"
        self.special_cooldown_max = 5.0
        self.special_duration_max = 0.5
        self.lasso_x = 0.0
        self.lasso_y = 0.0
        self.lasso_active = False
        self.lasso_target = None
        self.colors = {
            "hat": (230, 210, 40),
            "hat_band": (200, 180, 30),
            "skin": (210, 180, 140),
            "vest": (50, 80, 160),
            "vest_pocket": (40, 65, 130),
            "pants": (120, 90, 60),
            "boots": (80, 60, 40),
            "goggles": (200, 200, 220),
            "goggle_rim": (100, 100, 100),
            "belt": (90, 70, 50),
            "outline": (30, 30, 30),
        }

    def activate_special(self):
        if self.special_cooldown <= 0:
            self.special_active = True
            self.special_duration = self.special_duration_max
            self.special_cooldown = self.special_cooldown_max
            self.lasso_active = True
            return True
        return False

    def update_special(self, dt, **kwargs):
        super().update_special(dt)
        if self.lasso_active and not self.special_active:
            self.lasso_active = False
            self.lasso_target = None

    def _draw(self, surface, x, y, camera):
        sx, sy = camera.world_to_screen(x, y)
        f = 1 if self.facing_right else -1
        c = self.colors
        outline = c["outline"]
        bob = 0
        leg_phase = 0
        if self.anim_state == AnimState.RUN:
            bob = int(math.sin(self.anim_frame * 0.8) * 2)
            leg_phase = self.anim_frame * 0.8
        elif self.anim_state == AnimState.JUMP:
            bob = -2
        elif self.anim_state == AnimState.FALL:
            bob = 2
        head_x = sx
        head_y = sy - 32 + bob
        PEN.circle(surface, c["skin"], (head_x, head_y), 10)
        PEN.circle(surface, outline, (head_x, head_y), 10, 2)
        hat_rect = pygame.Rect(head_x - 13, head_y - 14, 26, 10)
        PEN.ellipse(surface, c["hat"], hat_rect)
        PEN.arc(surface, c["hat"], (head_x - 12, head_y - 18, 24, 16), 0, math.pi, 0)
        PEN.ellipse(surface, c["hat"], (head_x - 10, head_y - 20, 20, 14))
        PEN.rect(surface, c["hat_band"], (head_x - 10, head_y - 10, 20, 3))
        PEN.ellipse(surface, outline, hat_rect, 2)
        gx = head_x + f * 4
        gy = head_y - 1
        PEN.circle(surface, c["goggles"], (gx, gy), 5)
        PEN.circle(surface, c["goggle_rim"], (gx, gy), 5, 2)
        PEN.circle(surface, (50, 50, 60), (gx + f, gy), 2)
        eye_x = head_x + f * 5
        eye_y = head_y - 1
        mouth_y = head_y + 4
        if self.anim_state == AnimState.DEATH:
            PEN.line(surface, outline, (eye_x - 2, head_y - 2), (eye_x + 2, head_y + 2), 2)
            PEN.line(surface, outline, (eye_x - 2, head_y + 2), (eye_x + 2, head_y - 2), 2)
        if self.anim_state != AnimState.DEATH:
            PEN.line(surface, outline, (head_x + f * 2, mouth_y), (head_x + f * 6, mouth_y), 2)
        body_top = sy - 20 + bob
        body_bottom = sy - 4 + bob
        body_x = sx
        PEN.rect(surface, c["vest"], (body_x - 8, body_top, 16, body_bottom - body_top))
        PEN.rect(surface, outline, (body_x - 8, body_top, 16, body_bottom - body_top), 2)
        pocket_y = body_top + 8
        PEN.rect(surface, c["vest_pocket"], (body_x - 6 + (0 if f > 0 else 4), pocket_y, 5, 5))
        PEN.rect(surface, outline, (body_x - 6 + (0 if f > 0 else 4), pocket_y, 5, 5), 1)
        belt_y = body_bottom - 3
        PEN.rect(surface, c["belt"], (body_x - 9, belt_y, 18, 4))
        PEN.rect(surface, (200, 180, 50), (body_x - 1, belt_y, 3, 4))
        tool_x = body_x + f * 9
        PEN.rect(surface, (100, 100, 110), (tool_x - 2, belt_y - 2, 4, 8))
        arm_y = body_top + 3
        if self.anim_state == AnimState.INSTALL:
            arm_end_x = body_x + f * 18
            arm_end_y = arm_y - 5
            PEN.line(surface, c["skin"], (body_x + f * 8, arm_y), (arm_end_x, arm_end_y), 5)
            PEN.line(surface, outline, (body_x + f * 8, arm_y), (arm_end_x, arm_end_y), 2)
            PEN.circle(surface, c["skin"], (arm_end_x, arm_end_y), 3)
        elif self.anim_state == AnimState.CABLE_SWING:
            arm_end_x = body_x + f * 14
            arm_end_y = arm_y - 10
            PEN.line(surface, c["skin"], (body_x + f * 8, arm_y), (arm_end_x, arm_end_y), 5)
            PEN.line(surface, outline, (body_x + f * 8, arm_y), (arm_end_x, arm_end_y), 2)
        else:
            arm_swing = math.sin(leg_phase) * 6 if self.anim_state == AnimState.RUN else 0
            arm_end_y_val = arm_y + 14 + int(arm_swing)
            PEN.line(surface, c["skin"], (body_x + f * 8, arm_y),
                             (body_x + f * 10, arm_end_y_val), 5)
            PEN.line(surface, outline, (body_x + f * 8, arm_y),
                             (body_x + f * 10, arm_end_y_val), 2)
            back_arm_x = body_x - f * 8
            back_swing = -arm_swing
            PEN.line(surface, c["skin"], (back_arm_x, arm_y),
                             (back_arm_x - f * 2, arm_y + 14 + int(back_swing)), 4)
            PEN.line(surface, outline, (back_arm_x, arm_y),
                             (back_arm_x - f * 2, arm_y + 14 + int(back_swing)), 2)
        hip_y = body_bottom + bob
        if self.anim_state == AnimState.RUN:
            l1_swing = math.sin(leg_phase) * 8
            l2_swing = math.sin(leg_phase + math.pi) * 8
            foot1_x = body_x + int(l1_swing)
            foot2_x = body_x + int(l2_swing)
            PEN.line(surface, c["pants"], (body_x - 3, hip_y), (foot1_x - 3, hip_y + 14), 5)
            PEN.line(surface, c["pants"], (body_x + 3, hip_y), (foot2_x + 3, hip_y + 14), 5)
            PEN.line(surface, outline, (body_x - 3, hip_y), (foot1_x - 3, hip_y + 14), 2)
            PEN.line(surface, outline, (body_x + 3, hip_y), (foot2_x + 3, hip_y + 14), 2)
            PEN.rect(surface, c["boots"], (foot1_x - 6, hip_y + 12, 8, 5))
            PEN.rect(surface, c["boots"], (foot2_x, hip_y + 12, 8, 5))
        elif self.anim_state == AnimState.JUMP:
            PEN.line(surface, c["pants"], (body_x - 4, hip_y), (body_x - 8, hip_y + 10), 5)
            PEN.line(surface, c["pants"], (body_x + 4, hip_y), (body_x + 8, hip_y + 10), 5)
            PEN.line(surface, outline, (body_x - 4, hip_y), (body_x - 8, hip_y + 10), 2)
            PEN.line(surface, outline, (body_x + 4, hip_y), (body_x + 8, hip_y + 10), 2)
            PEN.rect(surface, c["boots"], (body_x - 11, hip_y + 8, 8, 5))
            PEN.rect(surface, c["boots"], (body_x + 5, hip_y + 8, 8, 5))
        else:
            PEN.line(surface, c["pants"], (body_x - 3, hip_y), (body_x - 4, hip_y + 14), 5)
            PEN.line(surface, c["pants"], (body_x + 3, hip_y), (body_x + 4, hip_y + 14), 5)
            PEN.line(surface, outline, (body_x - 3, hip_y), (body_x - 4, hip_y + 14), 2)
            PEN.line(surface, outline, (body_x + 3, hip_y), (body_x + 4, hip_y + 14), 2)
            PEN.rect(surface, c["boots"], (body_x - 7, hip_y + 12, 8, 5))
            PEN.rect(surface, c["boots"], (body_x + 1, hip_y + 12, 8, 5))

    def draw_special_effect(self, surface, x, y, camera):
        if self.lasso_active:
            sx, sy = camera.world_to_screen(x, y)
            f = 1 if self.facing_right else -1
            progress = 1.0 - self.special_duration / self.special_duration_max
            reach = self.WHIP_REACH * progress
            lx = sx + f * reach
            ly = sy - 20
            pygame.draw.line(surface, FIBER_CABLE, (sx + f * 10, sy - 18), (int(lx), int(ly)), 3)
            pygame.draw.circle(surface, (255, 200, 50), (int(lx), int(ly)), 8, 2)


class Vero(CharacterBase):
    """Ing. Vero - RF engineer. Precise, exasperated. Spectrum scan ability."""

    def __init__(self):
        super().__init__()
        self.name = "Ing. Vero"
        self.speed = 6
        self.jump_power = 11
        self.grip = 6
        self.install_skill = 10
        self.special_name = "SPECTRUM_SCAN"
        self.special_cooldown_max = 8.0
        self.special_duration_max = 3.0
        self.scan_radius = 0.0
        self.scan_max_radius = 250.0
        self.colors = {
            "hat": (240, 240, 245),
            "hat_visor": (180, 180, 190),
            "skin": (230, 210, 190),
            "glasses": (180, 180, 220),
            "glasses_rim": (80, 80, 100),
            "hair": (50, 30, 20),
            "vest": (140, 60, 180),
            "vest_detail": (120, 40, 160),
            "pants": (30, 30, 35),
            "boots": (60, 60, 65),
            "outline": (30, 30, 30),
        }

    def activate_special(self):
        if self.special_cooldown <= 0:
            self.special_active = True
            self.special_duration = self.special_duration_max
            self.special_cooldown = self.special_cooldown_max
            self.scan_radius = 0.0
            return True
        return False

    def update_special(self, dt, **kwargs):
        super().update_special(dt)
        if self.special_active:
            self.scan_radius = min(self.scan_max_radius,
                                   self.scan_radius + self.scan_max_radius * dt * 2)

    def _draw(self, surface, x, y, camera):
        sx, sy = camera.world_to_screen(x, y)
        f = 1 if self.facing_right else -1
        c = self.colors
        outline = c["outline"]
        bob = 0
        leg_phase = 0
        if self.anim_state == AnimState.RUN:
            bob = int(math.sin(self.anim_frame * 0.8) * 2)
            leg_phase = self.anim_frame * 0.8
        head_x = sx
        head_y = sy - 32 + bob
        PEN.circle(surface, c["skin"], (head_x, head_y), 10)
        PEN.circle(surface, outline, (head_x, head_y), 10, 2)
        tail_x = head_x - f * 8
        PEN.line(surface, c["hair"], (tail_x, head_y - 2), (tail_x - f * 6, head_y + 12), 4)
        PEN.line(surface, outline, (tail_x, head_y - 2), (tail_x - f * 6, head_y + 12), 2)
        PEN.arc(surface, c["hair"], (head_x - 10, head_y - 12, 20, 10), 0, math.pi, 3)
        hat_w = 24
        hat_h = 12
        PEN.ellipse(surface, c["hat"], (head_x - hat_w // 2, head_y - 16, hat_w, hat_h))
        PEN.ellipse(surface, c["hat"], (head_x - 10, head_y - 20, 20, 14))
        PEN.ellipse(surface, outline, (head_x - hat_w // 2, head_y - 16, hat_w, hat_h), 2)
        visor_pts = [(head_x + f * 8, head_y - 8), (head_x + f * 14, head_y - 6),
                     (head_x + f * 12, head_y - 4)]
        PEN.polygon(surface, c["hat_visor"], visor_pts)
        gx = head_x + f * 3
        gy = head_y - 1
        PEN.rect(surface, c["glasses"], (gx - 6, gy - 3, 6, 6))
        PEN.rect(surface, c["glasses"], (gx + 1, gy - 3, 6, 6))
        PEN.rect(surface, c["glasses_rim"], (gx - 6, gy - 3, 6, 6), 1)
        PEN.rect(surface, c["glasses_rim"], (gx + 1, gy - 3, 6, 6), 1)
        PEN.line(surface, c["glasses_rim"], (gx, gy - 1), (gx + 1, gy - 1), 1)
        PEN.circle(surface, (40, 40, 50), (gx - 3, gy), 2)
        PEN.circle(surface, (40, 40, 50), (gx + 4, gy), 2)
        mouth_y = head_y + 4
        if self.anim_state == AnimState.IDLE:
            PEN.line(surface, outline, (head_x + f * 1, mouth_y),
                             (head_x + f * 5, mouth_y + 1), 2)
        else:
            PEN.line(surface, outline, (head_x + f * 1, mouth_y),
                             (head_x + f * 5, mouth_y), 2)
        body_top = sy - 20 + bob
        body_bottom = sy - 4 + bob
        PEN.rect(surface, c["vest"], (sx - 8, body_top, 16, body_bottom - body_top))
        PEN.rect(surface, outline, (sx - 8, body_top, 16, body_bottom - body_top), 2)
        PEN.line(surface, c["vest_detail"], (sx, body_top), (sx, body_bottom), 1)
        id_x = sx - f * 5
        PEN.rect(surface, (220, 220, 230), (id_x - 3, body_top + 3, 6, 8))
        PEN.rect(surface, outline, (id_x - 3, body_top + 3, 6, 8), 1)
        arm_y = body_top + 3
        if self.anim_state == AnimState.IDLE:
            clip_x = sx + f * 14
            clip_y = arm_y + 2
            PEN.line(surface, c["skin"], (sx + f * 8, arm_y), (clip_x, clip_y), 5)
            PEN.line(surface, outline, (sx + f * 8, arm_y), (clip_x, clip_y), 2)
            PEN.rect(surface, (180, 160, 140), (clip_x - 2, clip_y - 6, 8, 10))
            PEN.rect(surface, outline, (clip_x - 2, clip_y - 6, 8, 10), 1)
            for ln in range(3):
                PEN.line(surface, (100, 100, 110), (clip_x, clip_y - 4 + ln * 3),
                                 (clip_x + 4, clip_y - 4 + ln * 3), 1)
        else:
            arm_swing = math.sin(leg_phase) * 6 if self.anim_state == AnimState.RUN else 0
            PEN.line(surface, c["skin"], (sx + f * 8, arm_y),
                             (sx + f * 10, arm_y + 14 + int(arm_swing)), 5)
            PEN.line(surface, outline, (sx + f * 8, arm_y),
                             (sx + f * 10, arm_y + 14 + int(arm_swing)), 2)
        back_arm_y = arm_y
        back_swing = -math.sin(leg_phase) * 6 if self.anim_state == AnimState.RUN else 0
        PEN.line(surface, c["skin"], (sx - f * 8, back_arm_y),
                         (sx - f * 10, back_arm_y + 14 + int(back_swing)), 4)
        PEN.line(surface, outline, (sx - f * 8, back_arm_y),
                         (sx - f * 10, back_arm_y + 14 + int(back_swing)), 2)
        hip_y = body_bottom + bob
        if self.anim_state == AnimState.RUN:
            l1 = math.sin(leg_phase) * 8
            l2 = math.sin(leg_phase + math.pi) * 8
            PEN.line(surface, c["pants"], (sx - 3, hip_y), (sx - 3 + int(l1), hip_y + 14), 5)
            PEN.line(surface, c["pants"], (sx + 3, hip_y), (sx + 3 + int(l2), hip_y + 14), 5)
            PEN.line(surface, outline, (sx - 3, hip_y), (sx - 3 + int(l1), hip_y + 14), 2)
            PEN.line(surface, outline, (sx + 3, hip_y), (sx + 3 + int(l2), hip_y + 14), 2)
            PEN.rect(surface, c["boots"], (sx - 6 + int(l1), hip_y + 12, 8, 5))
            PEN.rect(surface, c["boots"], (sx + int(l2), hip_y + 12, 8, 5))
        else:
            PEN.line(surface, c["pants"], (sx - 3, hip_y), (sx - 4, hip_y + 14), 5)
            PEN.line(surface, c["pants"], (sx + 3, hip_y), (sx + 4, hip_y + 14), 5)
            PEN.line(surface, outline, (sx - 3, hip_y), (sx - 4, hip_y + 14), 2)
            PEN.line(surface, outline, (sx + 3, hip_y), (sx + 4, hip_y + 14), 2)
            PEN.rect(surface, c["boots"], (sx - 7, hip_y + 12, 8, 5))
            PEN.rect(surface, c["boots"], (sx + 1, hip_y + 12, 8, 5))

    def draw_special_effect(self, surface, x, y, camera):
        if self.special_active and self.scan_radius > 5:
            sx, sy = camera.world_to_screen(x, y)
            rad = int(self.scan_radius)
            alpha = max(30, int(150 * (self.special_duration / self.special_duration_max)))
            ring_surf = pygame.Surface((rad * 2 + 4, rad * 2 + 4), pygame.SRCALPHA)
            pygame.draw.circle(ring_surf, (0, 200, 255, alpha), (rad + 2, rad + 2), rad, 3)
            pygame.draw.circle(ring_surf, (0, 255, 200, alpha // 2), (rad + 2, rad + 2), rad - 5, 2)
            surface.blit(ring_surf, (sx - rad - 2, sy - rad - 2))


class DonAurelio(CharacterBase):
    """Don Aurelio - Old-school veteran. Ghost relay ability."""

    def __init__(self):
        super().__init__()
        self.name = "Don Aurelio"
        self.speed = 5
        self.jump_power = 10
        self.grip = 10
        self.install_skill = 10
        self.special_name = "SENAL_FANTASMA"
        self.special_cooldown_max = 10.0
        self.special_duration_max = 5.0
        self.ghost_x = 0.0
        self.ghost_y = 0.0
        self.ghost_placed = False
        self.ghost_platform = None  # el pie de la antena fantasma es sólido mientras dura
        self.colors = {
            "hair": (180, 180, 190),
            "skin": (170, 140, 110),
            "eyebrows": (140, 140, 150),
            "shirt": (60, 130, 70),
            "shirt_button": (220, 200, 150),
            "pants": (180, 170, 130),
            "belt": (100, 80, 50),
            "shoes": (90, 70, 50),
            "outline": (30, 30, 30),
        }

    def activate_special(self):
        if self.special_cooldown <= 0:
            self.special_active = True
            self.special_duration = self.special_duration_max
            self.special_cooldown = self.special_cooldown_max
            self.ghost_placed = True
            return True
        return False

    def place_ghost(self, x, y):
        self.ghost_x = x
        self.ghost_y = y
        self.ghost_platform = Platform(int(x) - 40, math.ceil(y), 80, 10)

    def update_special(self, dt, **kwargs):
        super().update_special(dt)
        if not self.special_active:
            self.ghost_placed = False
            self.ghost_platform = None

    def _draw(self, surface, x, y, camera):
        sx, sy = camera.world_to_screen(x, y)
        f = 1 if self.facing_right else -1
        c = self.colors
        outline = c["outline"]
        bob = 0
        leg_phase = 0
        if self.anim_state == AnimState.RUN:
            bob = int(math.sin(self.anim_frame * 0.8) * 2)
            leg_phase = self.anim_frame * 0.8
        head_x = sx
        head_y = sy - 32 + bob
        PEN.circle(surface, c["skin"], (head_x, head_y), 11)
        PEN.circle(surface, outline, (head_x, head_y), 11, 2)
        hair_pts = []
        for spike in range(7):
            angle = math.pi + spike * math.pi / 7
            bx = head_x + int(math.cos(angle) * 10)
            by = head_y + int(math.sin(angle) * 10)
            tx = head_x + int(math.cos(angle + 0.15) * (16 + _VR.randint(-1, 1)))
            ty = head_y + int(math.sin(angle + 0.15) * (16 + _VR.randint(-1, 1)))
            PEN.line(surface, c["hair"], (bx, by), (tx, ty), 3)
        eb_y = head_y - 5
        PEN.line(surface, c["eyebrows"], (head_x - 6, eb_y), (head_x - 1, eb_y - 3), 3)
        PEN.line(surface, c["eyebrows"], (head_x + 1, eb_y - 3), (head_x + 6, eb_y), 3)
        eye_y = head_y - 1
        PEN.circle(surface, (240, 240, 240), (head_x - 4, eye_y), 3)
        PEN.circle(surface, (240, 240, 240), (head_x + 4, eye_y), 3)
        PEN.circle(surface, (30, 30, 30), (head_x - 4 + f, eye_y), 2)
        PEN.circle(surface, (30, 30, 30), (head_x + 4 + f, eye_y), 2)
        mouth_y = head_y + 5
        if self.anim_state == AnimState.IDLE:
            PEN.arc(surface, outline, (head_x - 4, mouth_y - 2, 8, 6), math.pi, 2 * math.pi, 2)
        else:
            PEN.line(surface, outline, (head_x - 3, mouth_y), (head_x + 3, mouth_y), 2)
        body_top = sy - 20 + bob
        body_bottom = sy - 2 + bob
        bh = body_bottom - body_top
        PEN.rect(surface, c["shirt"], (sx - 10, body_top, 20, bh))
        PEN.rect(surface, outline, (sx - 10, body_top, 20, bh), 2)
        for btn_i in range(3):
            btn_y = body_top + 4 + btn_i * 5
            PEN.circle(surface, c["shirt_button"], (sx, btn_y), 2)
        PEN.rect(surface, c["belt"], (sx - 11, body_bottom - 4, 22, 5))
        PEN.rect(surface, outline, (sx - 11, body_bottom - 4, 22, 5), 1)
        for gadget in range(3):
            gx_off = -8 + gadget * 7
            PEN.rect(surface, (100, 100, 110), (sx + gx_off, body_bottom - 8, 5, 6))
            PEN.rect(surface, (80, 80, 90), (sx + gx_off, body_bottom - 8, 5, 6), 1)
        arm_y = body_top + 3
        arm_swing = math.sin(leg_phase) * 6 if self.anim_state == AnimState.RUN else 0
        PEN.line(surface, c["skin"], (sx + f * 10, arm_y),
                         (sx + f * 12, arm_y + 16 + int(arm_swing)), 5)
        PEN.line(surface, outline, (sx + f * 10, arm_y),
                         (sx + f * 12, arm_y + 16 + int(arm_swing)), 2)
        PEN.line(surface, c["skin"], (sx - f * 10, arm_y),
                         (sx - f * 12, arm_y + 16 - int(arm_swing)), 4)
        PEN.line(surface, outline, (sx - f * 10, arm_y),
                         (sx - f * 12, arm_y + 16 - int(arm_swing)), 2)
        hip_y = body_bottom + bob
        if self.anim_state == AnimState.RUN:
            l1 = math.sin(leg_phase) * 7
            l2 = math.sin(leg_phase + math.pi) * 7
            PEN.line(surface, c["pants"], (sx - 4, hip_y), (sx - 4 + int(l1), hip_y + 14), 6)
            PEN.line(surface, c["pants"], (sx + 4, hip_y), (sx + 4 + int(l2), hip_y + 14), 6)
            PEN.line(surface, outline, (sx - 4, hip_y), (sx - 4 + int(l1), hip_y + 14), 2)
            PEN.line(surface, outline, (sx + 4, hip_y), (sx + 4 + int(l2), hip_y + 14), 2)
            PEN.rect(surface, c["shoes"], (sx - 7 + int(l1), hip_y + 12, 9, 5))
            PEN.rect(surface, c["shoes"], (sx + 1 + int(l2), hip_y + 12, 9, 5))
        else:
            PEN.line(surface, c["pants"], (sx - 4, hip_y), (sx - 5, hip_y + 14), 6)
            PEN.line(surface, c["pants"], (sx + 4, hip_y), (sx + 5, hip_y + 14), 6)
            PEN.line(surface, outline, (sx - 4, hip_y), (sx - 5, hip_y + 14), 2)
            PEN.line(surface, outline, (sx + 4, hip_y), (sx + 5, hip_y + 14), 2)
            PEN.rect(surface, c["shoes"], (sx - 8, hip_y + 12, 9, 5))
            PEN.rect(surface, c["shoes"], (sx + 2, hip_y + 12, 9, 5))

    def draw_special_effect(self, surface, x, y, camera):
        if self.ghost_placed and self.special_active:
            gsx, gsy = camera.world_to_screen(self.ghost_x, self.ghost_y)
            ghost_surf = pygame.Surface((60, 80), pygame.SRCALPHA)
            alpha = max(40, int(180 * (self.special_duration / self.special_duration_max)))
            pygame.draw.rect(ghost_surf, (0, 255, 150, alpha), (25, 20, 10, 50))
            pygame.draw.polygon(ghost_surf, (0, 255, 150, alpha),
                                [(20, 20), (30, 5), (40, 20)])
            for ring_i in range(3):
                r = 15 + ring_i * 10
                ring_alpha = max(20, alpha // (ring_i + 1))
                pygame.draw.circle(ghost_surf, (0, 255, 120, ring_alpha), (30, 25), r, 2)
            surface.blit(ghost_surf, (gsx - 30, gsy - 70))
            plat_alpha = max(60, int(200 * (self.special_duration / self.special_duration_max)))
            plat_surf = pygame.Surface((80, 10), pygame.SRCALPHA)
            pygame.draw.rect(plat_surf, (0, 255, 150, plat_alpha), (0, 0, 80, 10))
            pygame.draw.rect(plat_surf, (0, 200, 100, plat_alpha), (0, 0, 80, 10), 2)
            surface.blit(plat_surf, (gsx - 40, gsy))


class MorXel(CharacterBase):
    """MorXel - Glitchy digital entity. Reality reboot ability."""

    def __init__(self):
        super().__init__()
        self.name = "MorXel"
        self.speed = 9
        self.jump_power = 15
        self.grip = 8
        self.install_skill = 8
        self.special_name = "REBOOT_REALITY"
        self.special_cooldown_max = 15.0
        self.special_duration_max = 4.0
        self.glitch_offset = 0
        self.frame_count = 0
        self.colors = {
            "primary_r": (255, 50, 50),
            "primary_g": (50, 255, 50),
            "primary_b": (50, 50, 255),
            "wireframe": (0, 255, 200),
            "pixel": (255, 255, 255),
            "outline": (0, 200, 180),
        }

    def activate_special(self):
        if self.special_cooldown <= 0:
            self.special_active = True
            self.special_duration = self.special_duration_max
            self.special_cooldown = self.special_cooldown_max
            return True
        return False

    def _draw(self, surface, x, y, camera):
        sx, sy = camera.world_to_screen(x, y)
        self.frame_count += 1
        f = 1 if self.facing_right else -1
        glitch_r = _VR.randint(-2, 2) if self.frame_count % 3 == 0 else 0
        glitch_g = _VR.randint(-2, 2) if self.frame_count % 5 == 0 else 0
        bob = 0
        leg_phase = 0
        if self.anim_state == AnimState.RUN:
            bob = int(math.sin(self.anim_frame * 0.8) * 2)
            leg_phase = self.anim_frame * 0.8
        head_x = sx
        head_y = sy - 32 + bob
        c = self.colors
        PEN.circle(surface, c["primary_r"], (head_x + glitch_r, head_y), 10)
        PEN.circle(surface, c["primary_g"], (head_x + glitch_g, head_y + 1), 9)
        PEN.circle(surface, c["primary_b"], (head_x, head_y - 1), 9)
        PEN.circle(surface, c["wireframe"], (head_x, head_y), 10, 2)
        for wire_a in range(0, 360, 45):
            rad = math.radians(wire_a)
            wx1 = head_x + int(math.cos(rad) * 8)
            wy1 = head_y + int(math.sin(rad) * 8)
            wx2 = head_x + int(math.cos(rad + 0.5) * 10)
            wy2 = head_y + int(math.sin(rad + 0.5) * 10)
            PEN.line(surface, c["wireframe"], (wx1, wy1), (wx2, wy2), 1)
        hat_color = c["wireframe"]
        PEN.lines(surface, hat_color, False, [
            (head_x - 12, head_y - 8),
            (head_x - 8, head_y - 16),
            (head_x, head_y - 18),
            (head_x + 8, head_y - 16),
            (head_x + 12, head_y - 8),
        ], 2)
        PEN.line(surface, hat_color, (head_x - 8, head_y - 16), (head_x + 8, head_y - 16), 1)
        PEN.line(surface, hat_color, (head_x - 4, head_y - 17), (head_x + 4, head_y - 17), 1)
        eye_color_1 = (255, 0, 0) if self.frame_count % 10 < 5 else (0, 255, 0)
        eye_color_2 = (0, 0, 255) if self.frame_count % 8 < 4 else (255, 255, 0)
        PEN.rect(surface, eye_color_1, (head_x - 6, head_y - 3, 4, 4))
        PEN.rect(surface, eye_color_2, (head_x + 2, head_y - 3, 4, 4))
        if self.frame_count % 15 < 3:
            PEN.line(surface, c["pixel"], (head_x - 3, head_y + 4), (head_x + 3, head_y + 4), 2)
        body_top = sy - 20 + bob
        body_bottom = sy - 2 + bob
        bh = body_bottom - body_top
        body_color = _VR.choice([c["primary_r"], c["primary_g"], c["primary_b"]])
        PEN.rect(surface, body_color, (sx - 8, body_top, 16, bh))
        PEN.rect(surface, c["wireframe"], (sx - 8, body_top, 16, bh), 2)
        for gy_off in range(0, bh, 4):
            if _VR.random() < 0.3:
                seg_x = sx - 8 + _VR.randint(0, 12)
                seg_w = _VR.randint(2, 4)
                PEN.rect(surface, c["pixel"], (seg_x, body_top + gy_off, seg_w, 2))
        arm_y = body_top + 3
        arm_color = c["wireframe"]
        arm_swing = math.sin(leg_phase) * 6 if self.anim_state == AnimState.RUN else 0
        PEN.line(surface, arm_color, (sx + f * 8, arm_y),
                         (sx + f * 12, arm_y + 14 + int(arm_swing)), 3)
        PEN.line(surface, arm_color, (sx - f * 8, arm_y),
                         (sx - f * 12, arm_y + 14 - int(arm_swing)), 3)
        if _VR.random() < 0.2:
            px = sx + _VR.randint(-10, 10)
            py = sy + _VR.randint(-35, 15)
            psize = _VR.randint(2, 4)
            PEN.rect(surface, _VR.choice([c["primary_r"], c["primary_g"], c["primary_b"]]),
                             (px, py, psize, psize))
        hip_y = body_bottom + bob
        leg_color = c["wireframe"]
        if self.anim_state == AnimState.RUN:
            l1 = math.sin(leg_phase) * 8
            l2 = math.sin(leg_phase + math.pi) * 8
            PEN.line(surface, leg_color, (sx - 3, hip_y), (sx - 3 + int(l1), hip_y + 14), 3)
            PEN.line(surface, leg_color, (sx + 3, hip_y), (sx + 3 + int(l2), hip_y + 14), 3)
            foot_col = _VR.choice([c["primary_r"], c["primary_g"], c["primary_b"]])
            PEN.rect(surface, foot_col, (sx - 6 + int(l1), hip_y + 12, 8, 5))
            PEN.rect(surface, foot_col, (sx + int(l2), hip_y + 12, 8, 5))
        else:
            PEN.line(surface, leg_color, (sx - 3, hip_y), (sx - 4, hip_y + 14), 3)
            PEN.line(surface, leg_color, (sx + 3, hip_y), (sx + 4, hip_y + 14), 3)
            PEN.rect(surface, c["wireframe"], (sx - 7, hip_y + 12, 8, 5))
            PEN.rect(surface, c["wireframe"], (sx + 1, hip_y + 12, 8, 5))

    def draw_special_effect(self, surface, x, y, camera):
        if self.special_active and Motion.reduced:
            pygame.draw.rect(surface, self.colors["wireframe"], (0, HUD.STRIP_H, WIDTH, HEIGHT - HUD.STRIP_H), 6)
        elif self.special_active:
            glitch_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            num_glitches = _VR.randint(3, 8)
            for _ in range(num_glitches):
                gy = _VR.randint(0, HEIGHT)
                gh = _VR.randint(2, 20)
                gx_shift = _VR.randint(-30, 30)
                color = _VR.choice([(255, 0, 0, 40), (0, 255, 0, 40), (0, 0, 255, 40)])
                pygame.draw.rect(glitch_surf, color, (gx_shift, gy, WIDTH, gh))
            for _ in range(_VR.randint(5, 15)):
                px = _VR.randint(0, WIDTH)
                py = _VR.randint(0, HEIGHT)
                ps = _VR.randint(2, 8)
                pygame.draw.rect(glitch_surf, (255, 255, 255, 60), (px, py, ps, ps))
            surface.blit(glitch_surf, (0, 0))


CHARACTER_CLASSES = {
    "Rico": Rico,
    "Ing. Vero": Vero,
    "Don Aurelio": DonAurelio,
    "MorXel": MorXel,
}

CHARACTER_UNLOCK = {
    "Rico": True,
    "Ing. Vero": False,
    "Don Aurelio": False,
    "MorXel": False,
}


# ============================================================
# SECTION 8: PLAYER CLASS
# ============================================================
class Player:
    """Full player class wrapping a character with physics and input."""

    def __init__(self, character_class, x=100, y=400):
        self.character = character_class()
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.width = 20
        self.height = 48
        self.on_ground = False
        self.on_wall = False
        self.wall_dir = 0
        self.can_double_jump = True
        self.coyote_timer = 0
        self.jump_buffer_timer = 0
        self.facing_right = True
        self.sprinting = False
        self.climbing = False
        self.swinging = False
        self.current_cable = None
        self.current_pole = None
        self.lives = 3
        self.max_lives = 3
        self.health = 100
        self.score = 0
        self.invincible_timer = 0
        self.invincible_duration = 90
        self.alive = True
        self.respawn_x = x
        self.respawn_y = y
        self.anim_state = AnimState.IDLE
        self.footstep_timer = 0
        self.combo_count = 0
        self.combo_timer = 0
        self.speed_mult = 1.0

    def get_rect(self):
        return pygame.Rect(int(self.x - self.width // 2), math.ceil(self.y) - self.height,
                           self.width, self.height)  # ceil: medio píxel de caída ya toca el suelo

    def get_feet_rect(self):
        return pygame.Rect(int(self.x - self.width // 2), int(self.y - 4),
                           self.width, 8)

    def set_checkpoint(self, x, y):
        self.respawn_x = x
        self.respawn_y = y

    def take_damage(self, amount=25):
        if self.invincible_timer > 0 or not self.alive:
            return
        self.health -= amount
        self.invincible_timer = self.invincible_duration
        self.combo_count = 0
        self.combo_timer = 0
        if self.health <= 0:
            self.die()

    def die(self):
        if not self.alive:
            return
        self.alive = False
        self.lives -= 1
        self.character.anim_state = AnimState.DEATH
        self.anim_state = AnimState.DEATH
        self.vy = JUMP_FORCE * 0.5
        self.vx = 0

    def respawn(self):
        if self.lives > 0:
            self.alive = True
            self.health = 100
            self.x = self.respawn_x
            self.y = self.respawn_y
            self.vx = 0
            self.vy = 0
            self.invincible_timer = self.invincible_duration
            self.on_ground = False
            self.climbing = False
            self.swinging = False
            self.current_cable = None
            self.current_pole = None
            self.character.lasso_target = None
            self.character.anim_state = AnimState.IDLE
            self.anim_state = AnimState.IDLE

    def handle_input(self, keys):
        if not self.alive:
            return
        if self.climbing:
            self._handle_climb_input(keys)
            return
        if self.swinging:
            self._handle_swing_input(keys)
            return
        move_speed = self.character.speed
        if keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]:
            self.sprinting = True
            move_speed = SPRINT_SPEED
        else:
            self.sprinting = False
        move_speed *= self.speed_mult
        accel = move_speed if self.on_ground else move_speed * AIR_CONTROL
        if keys[pygame.K_LEFT] or keys[pygame.K_a]:
            self.vx -= accel * 0.6
            self.facing_right = False
            self.character.facing_right = False
        elif keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            self.vx += accel * 0.6
            self.facing_right = True
            self.character.facing_right = True
        else:
            if self.on_ground:
                self.vx *= 0.7  # snappier ground stop
            else:
                self.vx *= 0.92  # less air drag
        self.vx = max(-move_speed, min(move_speed, self.vx))
        if keys[pygame.K_SPACE] or keys[pygame.K_UP] or keys[pygame.K_w]:
            self.jump_buffer_timer = JUMP_BUFFER

    def handle_key_down(self, key, platforms, cables, poles):
        if not self.alive:
            return
        if key == pygame.K_SPACE or key == pygame.K_UP or key == pygame.K_w:
            self._try_jump()
        if key == pygame.K_e:
            self._try_grab(cables, poles)

    def whip_to_pole(self, poles):
        """Cable Whip: jala al jugador hacia el poste más cercano al frente."""
        side = 1 if self.facing_right else -1
        near = [p for p in poles if 0 <= (p.x - self.x) * side <= self.character.WHIP_REACH
                and p.rect.top - 100 < self.y < p.rect.bottom + 100]
        if not near or self.climbing or self.swinging:
            return False
        self.character.lasso_target = min(near, key=lambda p: abs(p.x - self.x))
        return True

    def _update_whip(self, pole):
        ty = max(pole.rect.top + self.height, min(pole.rect.bottom, self.y))
        dx, dy = pole.x - self.x, ty - self.y
        frac = min(1.0, 15 / max(1.0, math.hypot(dx, dy)))
        self.x += dx * frac
        self.y += dy * frac
        self.vx = self.vy = 0
        if frac == 1.0:
            self.character.lasso_target = None
            self.climbing = True
            self.current_pole = pole

    def _try_jump(self):
        if self.climbing:
            self.climbing = False
            self.current_pole = None
            self.vy = JUMP_FORCE * 0.8
            self.vx = (-1 if self.facing_right else 1) * 5
            self.coyote_timer = 0
            return
        if self.swinging and self.current_cable:
            vx_add, vy_add = self.current_cable.detach()
            self.vx += vx_add
            self.vy += vy_add
            self.swinging = False
            self.current_cable = None
            self.can_double_jump = True
            return
        if self.on_ground or self.coyote_timer > 0:
            self.vy = JUMP_FORCE
            self.jump_buffer_timer = 0
            self.on_ground = False
            self.coyote_timer = 0
            self.can_double_jump = True
            return
        if self.on_wall:
            wall_jump_vx = -self.wall_dir * 8
            self.vx = wall_jump_vx
            self.vy = JUMP_FORCE * 0.9
            self.on_wall = False
            self.can_double_jump = True
            self.facing_right = self.wall_dir < 0
            self.character.facing_right = self.facing_right
            return
        if self.can_double_jump:
            self.vy = DOUBLE_JUMP_FORCE
            self.jump_buffer_timer = 0
            self.can_double_jump = False
            return

    def _try_grab(self, cables, poles):
        player_rect = self.get_rect()
        for cable in cables:
            grab_rect = cable.get_grab_rect()
            if player_rect.colliderect(grab_rect):
                cable.attach(self)
                self.current_cable = cable
                self.swinging = True
                self.vx = 0
                self.vy = 0
                self.on_ground = False
                return
        for pole in poles:
            climb_rect = pole.get_climb_rect()
            if player_rect.colliderect(climb_rect):
                self.climbing = True
                self.current_pole = pole
                self.x = pole.x
                self.vy = 0
                self.vx = 0
                return

    def _handle_climb_input(self, keys):
        climb_speed = 3.0 * (self.character.grip / 10.0)
        if keys[pygame.K_UP] or keys[pygame.K_w]:
            self.y -= climb_speed
        if keys[pygame.K_DOWN] or keys[pygame.K_s]:
            self.y += climb_speed
        if self.current_pole:
            pole_top = self.current_pole.rect.y
            pole_bottom = self.current_pole.rect.y + self.current_pole.rect.height
            self.y = max(pole_top + self.height, min(pole_bottom, self.y))

    def _handle_swing_input(self, keys):
        # Solo se toma impulso en la parte baja del arco: así no se da la vuelta al cable
        if self.current_cable and abs(self.current_cable.swing_angle) < math.pi / 4:
            swing_force = 0.002  # menor que la gravedad: balancearse, no girar como hélice
            if keys[pygame.K_LEFT] or keys[pygame.K_a]:
                self.current_cable.angular_vel -= swing_force
            if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
                self.current_cable.angular_vel += swing_force

    def update(self, platforms, cables, poles, dt=1.0):
        if not self.alive:
            # Cadáver: caída amortiguada hasta un piso virtual para evitar fall infinito
            self.vy = min(self.vy + GRAVITY, MAX_FALL)
            self.y += self.vy
            if self.y > 3000:
                self.y = 3000
                self.vy = 0
            return
        if self.invincible_timer > 0:
            self.invincible_timer -= 1
        if self.combo_timer > 0:
            self.combo_timer -= dt
            if self.combo_timer <= 0:
                self.combo_count = 0
        self.character.update_special(dt)
        self.character.update_animation(dt)
        if getattr(self.character, 'lasso_target', None):
            self._update_whip(self.character.lasso_target)
            return
        if self.climbing:
            self._update_climb_state()
            return
        if self.swinging:
            if self.current_cable:
                self.current_cable.update()
            self.character.anim_state = AnimState.CABLE_SWING
            self.anim_state = AnimState.CABLE_SWING
            return
        was_on_ground = self.on_ground
        self.vy += GRAVITY
        if self.vy > MAX_FALL:
            self.vy = MAX_FALL
        self.on_ground = False
        self.on_wall = False
        # Resolución de colisión axis-separated (evita teleports en esquinas)
        self.x += self.vx
        self._resolve_collisions_axis(platforms, 'x')
        self.y += self.vy
        self._resolve_collisions_axis(platforms, 'y')
        if was_on_ground and not self.on_ground:
            self.coyote_timer = COYOTE_TIME
        if self.coyote_timer > 0:
            self.coyote_timer -= 1
        if self.jump_buffer_timer > 0:
            self.jump_buffer_timer -= 1
            if self.on_ground:
                self._try_jump()
                self.jump_buffer_timer = 0
        if self.on_ground:
            self.can_double_jump = True
        self._update_anim_state()
        self.footstep_triggered = self._update_footsteps()

    def _update_climb_state(self):
        self.character.anim_state = AnimState.CLIMB
        self.anim_state = AnimState.CLIMB
        if self.current_pole:
            if not self.get_rect().colliderect(self.current_pole.get_climb_rect()):
                self.climbing = False
                self.current_pole = None

    def _resolve_collisions_axis(self, platforms, axis):
        # Resuelve colisiones eje por eje. axis='x' después de mover X, axis='y' después de mover Y.
        # Un aterrizaje nunca penetra más de esto; si se soltó de un cable dentro de una
        # plataforma, sale en varios frames en vez de saltar de golpe
        max_push = MAX_FALL + 1
        player_rect = self.get_rect()
        for plat in platforms:
            if isinstance(plat, FiberCable) or isinstance(plat, TelecomPole):
                continue
            prect = plat.rect if hasattr(plat, 'rect') else plat
            if not player_rect.colliderect(prect):
                continue
            if axis == 'x':
                pen_left = player_rect.right - prect.left
                pen_right = prect.right - player_rect.left
                if min(pen_left, pen_right) > abs(self.vx) + 1:
                    continue  # ya estaba dentro (p. ej. al soltar un cable): lo saca el eje Y
                if pen_left < pen_right:
                    self.x = prect.left - self.width // 2
                    self.vx = 0
                    if not self.on_ground and self.vy > 0:
                        self.on_wall = True
                        self.wall_dir = 1
                        self.vy = min(self.vy, WALL_SLIDE_SPEED)
                else:
                    self.x = prect.right + self.width // 2
                    self.vx = 0
                    if not self.on_ground and self.vy > 0:
                        self.on_wall = True
                        self.wall_dir = -1
                        self.vy = min(self.vy, WALL_SLIDE_SPEED)
            else:  # axis == 'y'
                if player_rect.bottom - prect.top < prect.bottom - player_rect.top:
                    # Aterrizando sobre el platform
                    self.y = max(prect.top, self.y - max_push)
                    self.vy = 0
                    self.on_ground = True
                    friction = plat.friction if hasattr(plat, 'friction') else 1.0
                    self.vx *= friction
                else:
                    # Golpe de cabeza: top del jugador = bottom del platform → y = bottom + height
                    self.y = min(prect.bottom + self.height, self.y + max_push)
                    self.vy = 0
            player_rect = self.get_rect()

    def _resolve_collisions(self, platforms):
        # Compatibilidad: resolución legacy en un solo paso (mantiene API para llamadores externos)
        self._resolve_collisions_axis(platforms, 'x')
        self._resolve_collisions_axis(platforms, 'y')

    def _update_anim_state(self):
        if self.on_wall:
            self.anim_state = AnimState.WALL_SLIDE
            self.character.anim_state = AnimState.WALL_SLIDE
        elif not self.on_ground:
            if self.vy < 0:
                self.anim_state = AnimState.JUMP
                self.character.anim_state = AnimState.JUMP
            else:
                self.anim_state = AnimState.FALL
                self.character.anim_state = AnimState.FALL
        elif abs(self.vx) > 0.5:
            self.anim_state = AnimState.RUN
            self.character.anim_state = AnimState.RUN
        else:
            self.anim_state = AnimState.IDLE
            self.character.anim_state = AnimState.IDLE

    def _update_footsteps(self):
        if self.on_ground and abs(self.vx) > 1.0:
            self.footstep_timer += abs(self.vx)
            if self.footstep_timer > 30:
                self.footstep_timer = 0
                return True  # signal to play footstep
        else:
            self.footstep_timer = 0
        return False

    def draw(self, surface, camera):
        if not self.alive:
            return
        if self.invincible_timer > 0 and (self.invincible_timer // 4) % 2 == 0:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        if self.on_ground:
            surface.blit(_cached(("shadow",), _soft_shadow), (sx - 20, sy - 4))
        squash = getattr(self, "squash", 0)
        if squash > 0 and not Motion.reduced:                               # aplastarse al caer: solo el dibujo
            spr = self.character.sprite()
            k = squash / 8 * 0.22
            w, h = int(80 * (1 + k)), int(96 * (1 - k))
            surface.blit(pygame.transform.scale(spr, (w, h)), (sx - w // 2, sy - 83 + int(85 * k)))
        else:
            self.character.draw(surface, self.x, self.y, camera)
        if hasattr(self.character, 'draw_special_effect'):
            self.character.draw_special_effect(surface, self.x, self.y, camera)


# ============================================================
# SECTION 9: DIALOG SYSTEM
# ============================================================

class SpeechBubble:
    """A floating speech bubble with text."""

    def __init__(self, text, speaker_x, speaker_y, bubble_type=BubbleType.SPEECH, duration=3.0):
        self.text = text
        self.speaker_x = speaker_x
        self.speaker_y = speaker_y
        self.bubble_type = bubble_type
        self.duration = duration
        self.timer = duration
        self.font = None
        self.visible = True

    def update(self, dt, speaker_x=None, speaker_y=None):
        if speaker_x is not None:
            self.speaker_x = speaker_x
        if speaker_y is not None:
            self.speaker_y = speaker_y
        self.timer -= dt
        if self.timer <= 0:
            self.visible = False

    def draw(self, surface, camera):
        if not self.visible:
            return
        if self.font is None:
            self.font = get_font(24)
        sx, sy = camera.world_to_screen(self.speaker_x, self.speaker_y)
        text_surface = self.font.render(self.text, True, WHITE)
        tw = text_surface.get_width()
        th = text_surface.get_height()
        pad = 8
        bw = tw + pad * 2
        bh = th + pad * 2
        bx = sx - bw // 2
        by = sy - 70
        if bx < 5:
            bx = 5
        if bx + bw > WIDTH - 5:
            bx = WIDTH - bw - 5
        if by < HUD.STRIP_H + 5:
            by = HUD.STRIP_H + 5
        bubble_surf = pygame.Surface((bw + 4, bh + 4), pygame.SRCALPHA)
        alpha = min(255, int(255 * min(1.0, self.timer / 0.5)))
        if self.bubble_type == BubbleType.SPEECH:
            pygame.draw.rect(bubble_surf, (*DIALOG_BG, alpha), (2, 2, bw, bh), border_radius=6)
            pygame.draw.rect(bubble_surf, (*DIALOG_BORDER, alpha), (2, 2, bw, bh), 2, border_radius=6)
            tail_pts = [(bw // 2 - 4 + 2, bh + 2), (bw // 2 + 2, bh + 12), (bw // 2 + 4 + 2, bh + 2)]
            pygame.draw.polygon(bubble_surf, (*DIALOG_BG, alpha), tail_pts)
            pygame.draw.lines(bubble_surf, (*DIALOG_BORDER, alpha), False, tail_pts, 2)
        elif self.bubble_type == BubbleType.THOUGHT:
            pygame.draw.ellipse(bubble_surf, (*DIALOG_BG, alpha), (2, 2, bw, bh))
            pygame.draw.ellipse(bubble_surf, (*DIALOG_BORDER, alpha), (2, 2, bw, bh), 2)
            cx = bw // 2 + 2
            pygame.draw.circle(bubble_surf, (*DIALOG_BG, alpha), (cx, bh + 6), 4)
            pygame.draw.circle(bubble_surf, (*DIALOG_BORDER, alpha), (cx, bh + 6), 4, 1)
            pygame.draw.circle(bubble_surf, (*DIALOG_BG, alpha), (cx + 3, bh + 12), 3)
            pygame.draw.circle(bubble_surf, (*DIALOG_BORDER, alpha), (cx + 3, bh + 12), 3, 1)
        elif self.bubble_type == BubbleType.SHOUT:
            spike_points = []
            num_spikes = 12
            for i in range(num_spikes):
                angle = 2 * math.pi * i / num_spikes
                r_inner = min(bw, bh) // 2
                r_outer = r_inner + 8
                r = r_outer if i % 2 == 0 else r_inner
                px = bw // 2 + 2 + int(math.cos(angle) * r * bw / max(bw, bh))
                py = bh // 2 + 2 + int(math.sin(angle) * r * bh / max(bw, bh))
                spike_points.append((px, py))
            if len(spike_points) >= 3:
                pygame.draw.polygon(bubble_surf, (*DIALOG_BG, alpha), spike_points)
                pygame.draw.polygon(bubble_surf, (*DIALOG_BORDER, alpha), spike_points, 2)
        elif self.bubble_type == BubbleType.RADIO:
            pygame.draw.rect(bubble_surf, (*DIALOG_BG, alpha), (2, 2, bw, bh), border_radius=4)
            dash_len = 6
            gap_len = 4
            perimeter_points = []
            for edge_x in range(0, bw, dash_len + gap_len):
                pygame.draw.line(bubble_surf, (*DIALOG_BORDER, alpha),
                                 (edge_x + 2, 2), (min(edge_x + dash_len + 2, bw + 2), 2), 2)
                pygame.draw.line(bubble_surf, (*DIALOG_BORDER, alpha),
                                 (edge_x + 2, bh + 2), (min(edge_x + dash_len + 2, bw + 2), bh + 2), 2)
            for edge_y in range(0, bh, dash_len + gap_len):
                pygame.draw.line(bubble_surf, (*DIALOG_BORDER, alpha),
                                 (2, edge_y + 2), (2, min(edge_y + dash_len + 2, bh + 2)), 2)
                pygame.draw.line(bubble_surf, (*DIALOG_BORDER, alpha),
                                 (bw + 2, edge_y + 2), (bw + 2, min(edge_y + dash_len + 2, bh + 2)), 2)
        text_alpha_surf = text_surface.copy()
        text_alpha_surf.set_alpha(alpha)
        bubble_surf.blit(text_alpha_surf, (pad + 2, pad + 2))
        surface.blit(bubble_surf, (bx - 2, by - 2))


# ============================================================
# SECTION 10: OBSTACLES
# ============================================================
class WeatherSystem:
    """Dynamic weather with rain, lightning, heat shimmer, and wind."""

    def __init__(self):
        self.raining = False
        self.rain_intensity = 0.0
        self.target_rain = 0.0
        self.lightning_timer = 0.0
        self.lightning_flash = 0
        self.thunder_delay = 0.0
        self.thunder_pending = False
        self.wind_speed = 0.0
        self.wind_target = 0.0
        self.particles = ParticleSystem()
        self.dark_overlay_alpha = 0

    def set_rain(self, intensity):
        self.target_rain = max(0.0, min(1.0, intensity))
        self.raining = intensity > 0

    def set_wind(self, speed):
        self.wind_target = speed

    def update(self, dt, camera):
        if self.rain_intensity < self.target_rain:
            self.rain_intensity = min(self.target_rain, self.rain_intensity + 0.01)
        elif self.rain_intensity > self.target_rain:
            self.rain_intensity = max(self.target_rain, self.rain_intensity - 0.01)
        if self.rain_intensity > 0.1:
            count = int(self.rain_intensity * 15)
            self.particles.emit_rain(camera.x + WIDTH // 2, camera.y, count)
        if self.rain_intensity > 0.5:
            self.lightning_timer -= dt
            if self.lightning_timer <= 0:
                self.lightning_flash = 8
                self.thunder_delay = random.uniform(0.3, 1.5)
                self.thunder_pending = True
                self.lightning_timer = random.uniform(5.0, 15.0)
        if self.lightning_flash > 0:
            self.lightning_flash -= 1
        if self.thunder_pending:
            self.thunder_delay -= dt
            if self.thunder_delay <= 0:
                self.thunder_pending = False
        self.wind_speed += (self.wind_target - self.wind_speed) * 0.02
        self.dark_overlay_alpha = int(self.rain_intensity * 60)
        self.particles.update(dt)

    def apply_to_player(self, player):
        if abs(self.wind_speed) > 0.1:
            player.vx += self.wind_speed * 0.1
        if self.lightning_flash == 7:
            if random.random() < 0.1:
                player.vx *= 0.3
                player.vy = 0

    def draw(self, surface, camera):
        self.particles.draw(surface, camera)
        if self.dark_overlay_alpha > 0:
            veil = _cached(("veil",), lambda: _flat((8, 12, 40)))
            veil.set_alpha(self.dark_overlay_alpha)
            surface.blit(veil, (0, 0))
        if self.lightning_flash > 0:
            white = _cached(("flash",), lambda: _flat((235, 240, 255)))
            white.set_alpha(min(40 if Motion.reduced else 255, self.lightning_flash * 30))
            surface.blit(white, (0, 0))

    def draw_wind_particles(self, surface, camera):
        if abs(self.wind_speed) > 1.0 and not Motion.reduced:
            t, d = pygame.time.get_ticks() / 1000.0, 1 if self.wind_speed > 0 else -1
            streak = _cached(("wind", d), lambda: _wind_streak(d))
            for i in range(int(6 + abs(self.wind_speed) * 8)):              # posición = f(tiempo, índice)
                x = (i * 397 + d * t * (700 + i % 5 * 160)) % (WIDTH + 200) - 200
                surface.blit(streak, (x, 110 + (i * 149) % 560 + math.sin(t * 2 + i) * 8), special_flags=pygame.BLEND_RGB_ADD)


class Competitor:
    """Competitor truck entity (Tolmox/Big Telco/Escuro/Megacobre, all fictional)."""

    def __init__(self, x, y, brand="Tolmox"):
        self.x = float(x)
        self.y = float(y)
        self.brand = brand
        self.width = 80
        self.height = 50
        self.speed = 2.0
        self.direction = 1
        self.patrol_left = x - 200
        self.patrol_right = x + 200
        self.flash_timer = 0
        self.blocking = False

    def get_rect(self):
        return pygame.Rect(int(self.x), int(self.y - self.height), self.width, self.height)

    def update(self, dt):
        self.x += self.speed * self.direction
        if self.x <= self.patrol_left:
            self.direction = 1
        elif self.x >= self.patrol_right:
            self.direction = -1
        self.flash_timer += dt * 5
        if self.flash_timer > 2 * math.pi:
            self.flash_timer -= 2 * math.pi

    def _route(self, camera):
        x0, sy = camera.world_to_screen(int(self.patrol_left), int(self.y))
        return x0, x0 + int(self.patrol_right - self.patrol_left) + self.width, sy

    def draw_pylons(self, surface, camera):
        """Detrás de los edificios. La ruta mide lo mismo aunque la azotea sea corta: la camioneta va en teleférico."""
        art, (x0, x1, sy) = CityArt.current(), self._route(camera)
        for x in (x0, x1):
            if -40 < x < WIDTH + 40:
                surface.blit(_cached(("pylon", art.idx), lambda: self._pylon(art)), (x - 22, sy - 122))

    def draw(self, surface, camera):
        x0, x1, sy = self._route(camera)
        if x0 > WIDTH + 40 or x1 < -40:
            return
        sx = x0 + int(self.x) - int(self.patrol_left)
        self.draw_van(surface, sx, sy, self.direction, [(x0, sy - 114), (x1, sy - 114)], self.brand)
        if math.sin(self.flash_timer) > 0 or Motion.reduced:                # torreta: el color de peligro
            bx = sx + (62 if self.direction > 0 else 18)
            surface.blit(_cached(("beacon",), lambda: _glow(24, (255, 120, 20), 1.8)), (bx - 24, sy - 84), special_flags=pygame.BLEND_RGB_ADD)

    @classmethod
    def draw_van(cls, surface, sx, sy, direction, anchors, brand):
        """Camioneta con la esquina inferior izquierda en (sx, sy), colgada del cable que une los anclajes."""
        c = cls._steel(CityArt.current())
        for p in anchors:
            pygame.draw.line(surface, c, p, (sx + 40, sy - 98), 3)
        spr = _cached(("truck", brand, direction), lambda: ink_sprite(lambda s: cls._van(s, direction, brand), 100, 110))
        surface.blit(spr, (sx - 10, sy - 106))

    @staticmethod
    def _steel(art):
        return tuple(int(a * 0.30 + b * 0.70) for a, b in zip(art.haze, INK))

    @classmethod
    def _pylon(cls, art):
        """Torre del teleférico: silueta con bruma, como todo lo que no se pisa."""
        s, c = pygame.Surface((44, 400), pygame.SRCALPHA), cls._steel(art)
        for d in (-1, 1):
            pygame.draw.line(s, c, (22 + d * 5, 6), (22 + d * 13, 400), 3)
        for i, y in enumerate(range(8, 400, 22)):
            d, k = (1 if i % 2 else -1), 5 + y / 50
            pygame.draw.line(s, c, (22 - d * k, y), (22 + d * k, y + 22), 2)
        pygame.draw.rect(s, c, (6, 4, 32, 5), border_radius=2)
        pygame.draw.circle(s, c, (22, 8), 7)
        pa = pygame.surfarray.pixels_alpha(s)
        pa[:] = pa * np.clip(np.linspace(1.5, 0, 400, dtype=np.float32), 0, 1)[None, :]
        del pa
        return s.convert_alpha()

    # Un color por rival, inventado: lejos de los azules, rojos y morados de los operadores reales
    LIVERIES = {"Tolmox": (118, 140, 58), "Megacobre": (186, 108, 62), "Escuro": (34, 136, 132), "Big Telco": (216, 160, 48)}

    @classmethod
    def _van(cls, s, direction, brand):
        """Camioneta de servicio vista de lado; x crece hacia el frente y se espeja."""
        armored = brand not in cls.LIVERIES                                 # los del jefe: dañan también por arriba
        c = (70, 58, 92) if armored else cls.LIVERIES[brand]
        for x in (22, 78):                                                  # horquilla y polea del teleférico
            PEN._thick(s, (92, 98, 118), PEN._up((x, 50)), PEN._up((50, 12)), 3 * SS)
        PEN.circle(s, (112, 118, 138), (50, 10), 7)
        PEN.circle(s, INK, (50, 10), 2.5)
        s = s.subsurface((0, 38 * SS, 100 * SS, 72 * SS))
        fwd = direction > 0
        X = (lambda x, w=0: 10 + x) if fwd else (lambda x, w=0: 90 - x - w)
        P = lambda pts: [(X(x), y) for x, y in pts]
        dark = tuple(int(v * 0.6) for v in c)
        PEN.polygon(s, c, P([(2, 20), (52, 20), (54, 60), (2, 60)]))
        PEN.polygon(s, c, P([(52, 24), (66, 26), (76, 42), (79, 46), (79, 60), (52, 60)]))
        PEN.polygon(s, (176, 220, 236), P([(56, 29), (65, 30), (72, 42), (56, 42)]))
        PEN.polygon(s, (236, 248, 252), P([(58, 30), (61, 30), (66, 41), (62, 41)]))
        PEN.rect(s, (244, 240, 230), (X(4, 34), 29, 34, 16))
        PEN.rect(s, (246, 244, 240), (X(2, 77), 52, 77, 8))
        for i in range(8):                                                  # franja roja y blanca: solo la llevan los camiones
            PEN.polygon(s, (214, 42, 48), P([(2 + i * 10, 60), (7 + i * 10, 60), (10 + i * 10, 52), (5 + i * 10, 52)]))
        PEN.polygon(s, INK, P([(47, 27), (38.5, 45), (55.5, 45)]))          # triángulo de peligro
        PEN.polygon(s, (255, 214, 60), P([(47, 30.5), (41.3, 43.3), (52.7, 43.3)]))
        PEN.rect(s, INK, (X(46, 2), 34, 2, 5))
        PEN.rect(s, INK, (X(46, 2), 40.3, 2, 1.8))
        PEN.rect(s, (255, 244, 190), (X(75, 5), 47, 5, 5))
        if armored:                                                         # picos: aquí no se aterriza
            for x in range(2, 54, 10):
                PEN.polygon(s, (255, 92, 92), P([(x, 20), (x + 10, 20), (x + 5, 4)]))
        else:                                                               # escalera
            for y in (13, 17):
                PEN.rect(s, (198, 204, 212), (X(4, 46), y, 46, 2))
            for x in range(6, 50, 7):
                PEN.rect(s, (198, 204, 212), (X(x, 2), 13, 2, 6))
        PEN.rect(s, (255, 122, 24), (X(57, 9), 17, 9, 7))
        for x in (16, 64):
            PEN.circle(s, (34, 34, 44), (X(x), 61), 8)
            PEN.circle(s, (158, 164, 176), (X(x), 61), 4)
        txt = get_font(17 * SS).render(brand, True, INK)
        k = min(1, 32 * SS / txt.get_width())
        txt = pygame.transform.smoothscale(txt, (int(txt.get_width() * k), int(txt.get_height() * k)))
        r = txt.get_rect(center=((X(4, 34) + 17) * SS, 37.5 * SS))
        s.blit(txt, r)


class RFJammer:
    """Stationary RF jammer obstacle with pulsing aura."""

    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.width = 30
        self.height = 40
        self.health = 3
        self.alive = True
        self.pulse_phase = random.uniform(0, math.pi * 2)
        self.effect_radius = 150
        self.frozen = False
        self.freeze_timer = 0.0

    def get_rect(self):
        return pygame.Rect(self.x - self.width // 2, self.y - self.height,
                           self.width, self.height)

    def get_stomp_rect(self):
        return pygame.Rect(self.x - self.width // 2, self.y - self.height - 5,
                           self.width, 10)

    def hit(self):
        if self.frozen:
            self.health -= 2
        else:
            self.health -= 1
        if self.health <= 0:
            self.alive = False

    def freeze(self, duration=3.0):
        self.frozen = True
        self.freeze_timer = duration

    def is_in_range(self, px, py):
        dx = px - self.x
        dy = py - self.y
        dist = math.sqrt(dx * dx + dy * dy)
        return dist < self.effect_radius

    def get_signal_penalty(self, px, py):
        if self.frozen or not self.alive:
            return 0.0
        dx = px - self.x
        dy = py - self.y
        dist = math.sqrt(dx * dx + dy * dy)
        if dist >= self.effect_radius:
            return 0.0
        return (1.0 - dist / self.effect_radius) * 20.0

    def update(self, dt):
        if not self.alive:
            return
        self.pulse_phase += 0.06
        if self.frozen:
            self.freeze_timer -= dt
            if self.freeze_timer <= 0:
                self.frozen = False

    def draw(self, surface, camera):
        if not self.alive:
            return
        sx, sy = camera.world_to_screen(self.x, self.y)
        if sx < -100 or sx > WIDTH + 100:
            return
        frozen = self.frozen
        if not frozen:                                                      # alcance real de la interferencia
            surface.blit(_cached(("jam_range", self.effect_radius), self._range), (sx - self.effect_radius - 2, sy - self.effect_radius - 2))
        self.draw_box(surface, sx, sy)
        if not frozen:
            radii = [14 + int((self.pulse_phase * 7 + i * 15) % 45) for i in range(3)]
            for r in radii:                                                 # solo el mayor lleva filo claro: la caja se sigue viendo
                ring(surface, (255, 96, 100), (sx, sy - 55), r, r == max(radii))

    def draw_box(self, surface, sx, sy):
        surface.blit(_cached(("jammer", self.frozen, self.health), lambda: ink_sprite(self._box, 60, 76)), (sx - 30, sy - 70))

    def _range(self):
        r = self.effect_radius
        s = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
        for i in range(0, 72, 2):
            a = [(r + 2 + math.cos(k * math.pi / 36) * r, r + 2 + math.sin(k * math.pi / 36) * r) for k in (i, i + 1)]
            pygame.draw.line(s, (*INK, 130), *a, 4)
            pygame.draw.line(s, (255, 176, 176, 200), *a, 2)
        return s.convert_alpha()

    def _box(self, s):
        body, dark = ((150, 206, 244), (86, 140, 190)) if self.frozen else ((104, 108, 128), (62, 64, 82))
        PEN.rect(s, body, (15, 30, 30, 40), border_radius=3)
        for i in range(3):
            PEN.rect(s, dark, (19, 38 + i * 6, 22, 2))
        PEN.rect(s, (176, 180, 194), (28, 17, 4, 14))
        PEN.circle(s, (236, 248, 255) if self.frozen else (255, 60, 70), (30, 15), 5)
        for i in range(self.health):
            PEN.rect(s, (255, 90, 90), (19 + i * 8, 61, 6, 4))


# ============================================================
# SECTION 11: ANTENNA INSTALLATION MINIGAME
# ============================================================
class InstallationMinigame:
    """Antenna installation minigame with signal meter."""

    def __init__(self, install_skill=6):
        self.active = False
        self.signal_dbm = -70.0
        self.signal_phase = random.uniform(0, math.pi * 2)
        self.signal_speed = 0.05
        self.noise_amount = 5.0
        self.locked = False
        self.locked_dbm = 0.0
        self.result = None
        self.result_timer = 0.0
        self.install_skill = install_skill
        self.bar_fill = 0.0
        self.oscillation_amp = 20.0 - install_skill * 0.8
        self.oscillation_speed = 0.03 + (10 - install_skill) * 0.005
        self.perfect = False
        self.trace = []

    def start(self, install_skill=6, jammer_penalty=0.0, perfect=False):
        self.active = True
        self.trace = []
        self.perfect = perfect
        if perfect:
            self.signal_dbm = -50.0
        self.locked = False
        self.result = None
        self.result_timer = 0.0
        self.install_skill = install_skill
        self.oscillation_amp = 20.0 - install_skill * 0.8 + jammer_penalty
        self.oscillation_speed = 0.03 + (10 - install_skill) * 0.005
        self.signal_phase = random.uniform(0, math.pi * 2)
        self.bar_fill = 0.0
        self.noise_amount = 5.0 + jammer_penalty * 0.5

    def lock_signal(self):
        if not self.locked and self.active:
            self.locked = True
            self.locked_dbm = self.signal_dbm
            if self.locked_dbm >= -65:
                self.result = "EXCELLENT"
            elif self.locked_dbm >= -75:
                self.result = "GOOD"
            else:
                self.result = "WEAK"
            self.result_timer = 2.0
            return self.result
        return None

    def update(self, dt):
        if not self.active:
            return
        if not self.locked:
            self.signal_phase += self.oscillation_speed
            base = -70.0
            oscillation = math.sin(self.signal_phase) * self.oscillation_amp
            noise = random.uniform(-self.noise_amount, self.noise_amount)
            self.signal_dbm = base + oscillation + noise
            self.signal_dbm = -50.0 if self.perfect else max(-90.0, min(-50.0, self.signal_dbm))
            norm = (self.signal_dbm - (-90)) / ((-50) - (-90))
            self.bar_fill = max(0.0, min(1.0, norm))
        else:
            self.result_timer -= dt
            if self.result_timer <= 0:
                self.active = False

    def get_score(self):
        if self.result == "EXCELLENT":
            return INSTALL_EXCELLENT
        elif self.result == "GOOD":
            return INSTALL_GOOD
        return 50

    def draw(self, surface):
        """Analizador de espectro: la traza de los últimos segundos y el medidor con sus tres zonas."""
        if not self.active:
            return
        veil = _cached(("ink_veil",), lambda: _flat(INK))
        veil.set_alpha(110)
        surface.blit(veil, (0, 0))
        px, py, pw, ph = WIDTH // 2 - 330, 150, 660, 440
        plate(surface, (px, py, pw, ph), AMBER, 244)
        write(surface, t("signal_strength"), 40, CREAM, px + 30, py + 24, max_w=360)
        zone = SIGNAL_GOOD if self.bar_fill > 0.625 else YELLOW if self.bar_fill > 0.375 else (255, 90, 90)
        write(surface, f"{self.signal_dbm:.1f} dBm", 48, zone, px + pw - 30, py + 20, 1)
        x0, w = px + 30, pw - 60
        # traza: -90 abajo, -50 arriba
        gy, gh = py + 72, 130
        for lo, hi, c in ((0.0, 0.375, (74, 38, 58)), (0.375, 0.625, (78, 74, 44)), (0.625, 1.0, (26, 84, 74))):
            pygame.draw.rect(surface, c, (x0, gy + round(gh * (1 - hi)), w, round(gh * (hi - lo)) + 1))
        for k in range(1, 12):
            pygame.draw.line(surface, (92, 98, 128), (x0 + w * k // 12, gy), (x0 + w * k // 12, gy + gh - 1))
        if not self.locked:
            self.trace = (self.trace + [self.bar_fill])[-140:]
        if len(self.trace) > 1:
            pts = [(x0 + w - 1 - (len(self.trace) - 1 - i) * w / 139, gy + gh - 4 - v * (gh - 8)) for i, v in enumerate(self.trace)]
            pygame.draw.lines(surface, INK, False, pts, 6)
            pygame.draw.lines(surface, HUD.TEXT, False, pts, 2)
        pygame.draw.rect(surface, INK, (x0 - 3, gy - 3, w + 6, gh + 6), 3)
        # medidor
        my, mh = py + 246, 46
        zones = ((0.0, 0.375, (240, 98, 98), t("weak")), (0.375, 0.625, (232, 196, 44), t("good")), (0.625, 1.0, (24, 196, 112), t("excellent")))
        for lo, hi, c, name in zones:
            r = pygame.Rect(x0 + round(w * lo), my, round(w * hi) - round(w * lo), mh)
            pygame.draw.rect(surface, c, r)
            pygame.draw.rect(surface, tuple(min(255, int(v * 1.25) + 20) for v in c), (r.x, r.y, r.w, 4))
            write(surface, name, 26, INK, r.centerx, my + 16, 0.5, r.w - 12)
        pygame.draw.rect(surface, INK, (x0 - 3, my - 3, w + 6, mh + 6), 3)
        for text, frac in (("-90", 0.0), ("-75", 0.375), ("-65", 0.625), ("-50", 1.0)):
            pygame.draw.line(surface, INK, (x0 + w * frac, my - 3), (x0 + w * frac, my + mh + 3), 3)
            write(surface, text, 24, MUTED, x0 + int(w * frac), my + mh + 10, frac)
        nx = x0 + int(w * self.bar_fill)
        for grow, c in ((4, INK), (0, WHITE)):                              # aguja: tinta y blanco sobre cualquier zona
            pygame.draw.polygon(surface, c, [(nx - 13 - grow, my - 20 - grow), (nx + 13 + grow, my - 20 - grow), (nx, my + 3 + grow * 1.6)])
            pygame.draw.rect(surface, c, (nx - 2 - grow // 2, my - 8, 4 + grow, mh + 14))
        if not self.locked:
            write(surface, t("press_space_lock"), 34, AMBER, WIDTH // 2, py + ph - 62, 0.5, w)
        else:
            text, c = {"EXCELLENT": (t("excellent"), SIGNAL_GOOD), "GOOD": (t("good"), YELLOW)}.get(self.result, (t("weak"), (255, 110, 110)))
            headline(surface, f"{text}  +{self.get_score()}", 64, c, WIDTH // 2, py + ph - 84, 0.5, w)


# ============================================================
# SECTION 12: NPC CLIENTS
# ============================================================
NPC_LINES = {
    "EN": [
        "My videos won't load in 4K!",
        "Can you come right now? It's 11:47 pm",
        "My neighbor gets better signal, I saw it on social media",
        "Does the WiFi reach the bathroom? It's important",
        "I used to pay less and had... well, the same, but I complain anyway",
        "When is fiber coming? I've been asking for 3 years",
        "My son says he needs 1 Gbps for his video games",
        "That antenna doesn't cause cancer, right?",
        "My video calls drop every 5 minutes!",
        "I want 100 megs but at the 10 meg price",
        "My router restarts by itself at 3 am",
        "Why does the Internet slow down when it rains?",
        "Can you put the antenna out of sight? It's kind of ugly",
        "My brother-in-law says antennas scare the pigeons away",
        "My movie app says my connection is slow, is it?",
        "My neighbor steals my WiFi, can you lock it?",
        "Why don't I get 100 megs on WiFi if my plan is 100?",
        "Hey, what if I wrap the router in foil?",
        "My grandson says we need mesh, what's that?",
        "Can I connect the washing machine to the WiFi?",
        "What time is the Internet fastest?",
        "Can you come on Sunday at 7 am?",
        "No signal in the back room, the one 50 meters away",
        "My dog barks at the router, is it the radiation?",
        "I want Internet with no cables, no antenna and no bill",
    ],
    "ES": [
        "¡Los videos no cargan en 4K!",
        "¿Puede venir ahorita? Son las 11:47 pm",
        "Mi vecino tiene mejor señal, lo vi en redes",
        "¿El WiFi llega al baño? Es importante",
        "Antes pagaba menos y tenía... bueno, lo mismo, pero me quejo igual",
        "¿Cuándo van a poner fibra? Llevo 3 años preguntando",
        "Mi hijo dice que necesita 1 Gbps para sus videojuegos",
        "La antena esa no da cáncer, ¿verdad?",
        "¡Se me cae la videollamada cada 5 minutos!",
        "Quiero velocidad de 100 megas pero pagar plan de 10",
        "Mi router se reinicia solo a las 3 am",
        "¿Por qué el Internet se pone lento cuando llueve?",
        "¿Pueden poner la antena donde no se vea? Es que es fea",
        "Mi cuñado dice que las antenas espantan a las palomas",
        "Mi app de películas dice que mi conexión es lenta, ¿será?",
        "El vecino se roba mi WiFi, ¿pueden ponerle seguridad?",
        "¿Por qué no me llegan los 100 megas por WiFi si mi plan es de 100?",
        "Oiga, ¿y si pongo papel aluminio en el router?",
        "Mi nieto dice que necesitamos mesh, ¿qué es eso?",
        "¿Se puede conectar la lavadora al WiFi?",
        "¿A qué hora es más rápido el Internet?",
        "¿Pueden venir el domingo a las 7 am?",
        "La señal no llega al cuarto del fondo, el de 50 metros",
        "Mi perro le ladra al router, ¿será la radiación?",
        "Quiero Internet sin cables, sin antena y sin pagar",
    ],
    "PT": [
        "Os vídeos não carregam em 4K!",
        "Pode vir agora? São 11:47 da noite",
        "Meu vizinho tem sinal melhor, vi nas redes",
        "O WiFi chega no banheiro? É importante",
        "Antes eu pagava menos e tinha... bom, o mesmo, mas reclamo igual",
        "Quando vão colocar fibra? Pergunto há 3 anos",
        "Meu filho diz que precisa de 1 Gbps para os jogos dele",
        "Essa antena não dá câncer, né?",
        "Minha chamada de vídeo cai a cada 5 minutos!",
        "Quero 100 megas pagando o plano de 10",
        "Meu roteador reinicia sozinho às 3 da manhã",
        "Por que a Internet fica lenta quando chove?",
        "Dá para esconder a antena? É que ela é feia",
        "Meu cunhado diz que as antenas espantam os pombos",
        "Meu app de filmes diz que minha conexão é lenta, será?",
        "O vizinho rouba meu WiFi, dá para pôr segurança?",
        "Por que não chegam 100 megas no WiFi se meu plano é de 100?",
        "Ei, e se eu puser papel-alumínio no roteador?",
        "Meu neto diz que precisamos de mesh, o que é isso?",
        "Dá para ligar a máquina de lavar no WiFi?",
        "A que horas a Internet é mais rápida?",
        "Podem vir no domingo às 7 da manhã?",
        "O sinal não chega no quarto dos fundos, o de 50 metros",
        "Meu cachorro late para o roteador, será a radiação?",
        "Quero Internet sem cabos, sem antena e sem pagar",
    ],
}


class NPCClient:
    """NPC client that appears near install points with dialog."""

    def __init__(self, x, y, in_window=False):
        self.x = x
        self.y = y
        self.in_window = in_window
        self.window_dy = 0  # la ventana se dibuja en la fachada, bajo la losa
        self.line = random.choice(NPC_LINES[current_language])
        self.skin_color = random.choice([
            (210, 180, 140), (180, 140, 100), (230, 200, 170),
            (160, 120, 80), (200, 170, 130), (240, 220, 200),
        ])
        self.shirt_color = random.choice([
            (200, 50, 50), (50, 50, 200), (50, 180, 50),
            (200, 200, 50), (200, 100, 50), (150, 50, 200),
            (50, 200, 200), (200, 100, 150),
        ])
        self.pants_color = random.choice([
            (40, 40, 80), (80, 80, 40), (60, 60, 60), (100, 70, 40),
        ])
        self.hair_color = random.choice([
            (30, 20, 10), (80, 50, 20), (150, 100, 50),
            (20, 20, 20), (60, 60, 60),
        ])
        self.has_spoken = False
        self.speak_distance = 80
        self.bubble = None
        self.wave_phase = random.uniform(0, math.pi * 2)
        self.hair_style = random.choice(["short", "long", "bald", "spiky"])
        self.poses = {}

    def check_proximity(self, player_x, player_y):
        dx = player_x - self.x
        dy = player_y - self.y
        dist = math.sqrt(dx * dx + dy * dy)
        if dist < self.speak_distance and not self.has_spoken:
            self.has_spoken = True
            self.bubble = SpeechBubble(self.line, self.x, self.y - 30 + self.window_dy * self.in_window, BubbleType.SPEECH, 4.0)
            return True
        return False

    def reset_dialog(self):
        self.has_spoken = False
        self.line = random.choice(NPC_LINES[current_language])

    def update(self, dt):
        self.wave_phase += 0.03
        if self.bubble:
            self.bubble.update(dt, self.x, self.y - 30 + self.window_dy * self.in_window)
            if not self.bubble.visible:
                self.bubble = None

    def draw(self, surface, camera):
        sx, sy = camera.world_to_screen(self.x, self.y)
        if sx < -60 or sx > WIDTH + 60:
            return
        self._blit(surface, sx, sy)
        if self.bubble:
            self.bubble.draw(surface, camera)

    def _blit(self, surface, sx, sy):
        i = 0 if Motion.reduced else int(self.wave_phase / (math.pi / 4)) % 8   # 8 poses de saludo
        if i not in self.poses:
            self.poses[i] = self._pose(i)
        surface.blit(self.poses[i], (sx - 30, sy - 60 + self.window_dy * self.in_window))

    def _pose(self, i):
        keep, self.wave_phase = self.wave_phase, i * math.pi / 4
        spr = ink_sprite(lambda s: (self._draw_in_window if self.in_window else self._draw_on_roof)(s, 30, 60), 60, 70,
                         CityArt.current().look["light"])
        self.wave_phase = keep
        return spr

    def _draw_on_roof(self, surface, sx, sy):
        outline = (30, 30, 30)
        head_y = sy - 36
        arm_wave = math.sin(self.wave_phase) * 4
        PEN.circle(surface, self.skin_color, (sx, head_y), 8)
        PEN.circle(surface, outline, (sx, head_y), 8, 2)
        if self.hair_style == "short":
            PEN.arc(surface, self.hair_color, (sx - 8, head_y - 10, 16, 12), 0, math.pi, 4)
        elif self.hair_style == "long":
            PEN.arc(surface, self.hair_color, (sx - 8, head_y - 10, 16, 12), 0, math.pi, 4)
            PEN.line(surface, self.hair_color, (sx - 7, head_y), (sx - 9, head_y + 10), 3)
            PEN.line(surface, self.hair_color, (sx + 7, head_y), (sx + 9, head_y + 10), 3)
        elif self.hair_style == "spiky":
            for spike in range(5):
                sa = math.pi * 0.3 + spike * math.pi * 0.1
                PEN.line(surface, self.hair_color,
                                 (sx + int(math.cos(sa) * 6), head_y + int(math.sin(sa) * 6)),
                                 (sx + int(math.cos(sa) * 12), head_y + int(math.sin(sa) * 12) - 4), 2)
        PEN.circle(surface, outline, (sx - 3, head_y - 1), 2)
        PEN.circle(surface, outline, (sx + 3, head_y - 1), 2)
        PEN.line(surface, outline, (sx - 2, head_y + 3), (sx + 2, head_y + 3), 1)
        body_top = sy - 26
        body_bot = sy - 10
        PEN.rect(surface, self.shirt_color, (sx - 7, body_top, 14, body_bot - body_top))
        PEN.rect(surface, outline, (sx - 7, body_top, 14, body_bot - body_top), 2)
        PEN.line(surface, self.skin_color, (sx - 7, body_top + 3),
                         (sx - 12, body_top + 10 + int(arm_wave)), 4)
        PEN.line(surface, outline, (sx - 7, body_top + 3),
                         (sx - 12, body_top + 10 + int(arm_wave)), 2)
        PEN.line(surface, self.skin_color, (sx + 7, body_top + 3),
                         (sx + 12, body_top + 10 - int(arm_wave)), 4)
        PEN.line(surface, outline, (sx + 7, body_top + 3),
                         (sx + 12, body_top + 10 - int(arm_wave)), 2)
        PEN.line(surface, self.pants_color, (sx - 3, body_bot), (sx - 4, sy - 2), 5)
        PEN.line(surface, self.pants_color, (sx + 3, body_bot), (sx + 4, sy - 2), 5)
        PEN.line(surface, outline, (sx - 3, body_bot), (sx - 4, sy - 2), 2)
        PEN.line(surface, outline, (sx + 3, body_bot), (sx + 4, sy - 2), 2)
        PEN.rect(surface, (60, 50, 40), (sx - 6, sy - 4, 5, 4))
        PEN.rect(surface, (60, 50, 40), (sx + 1, sy - 4, 5, 4))

    def _draw_in_window(self, surface, sx, sy):
        outline = (30, 30, 30)
        win_w = 36
        win_h = 40
        PEN.rect(surface, (60, 70, 90), (sx - win_w // 2, sy - win_h, win_w, win_h))
        PEN.rect(surface, (180, 160, 120), (sx - win_w // 2 - 3, sy - win_h - 3,
                                                     win_w + 6, win_h + 6), 3)
        PEN.line(surface, (180, 160, 120), (sx, sy - win_h), (sx, sy), 2)
        head_y = sy - win_h // 2 - 4
        PEN.circle(surface, self.skin_color, (sx, head_y), 7)
        PEN.circle(surface, outline, (sx, head_y), 7, 2)
        if self.hair_style != "bald":
            PEN.arc(surface, self.hair_color, (sx - 7, head_y - 9, 14, 10), 0, math.pi, 3)
        PEN.circle(surface, outline, (sx - 2, head_y - 1), 1)
        PEN.circle(surface, outline, (sx + 2, head_y - 1), 1)
        body_y = head_y + 8
        PEN.rect(surface, self.shirt_color, (sx - 6, body_y, 12, 12))
        arm_wave = math.sin(self.wave_phase) * 3
        PEN.line(surface, self.skin_color, (sx + 6, body_y + 2),
                         (sx + 12, body_y - 2 + int(arm_wave)), 3)
        PEN.line(surface, outline, (sx + 6, body_y + 2),
                         (sx + 12, body_y - 2 + int(arm_wave)), 1)


class AurelioHelper(NPCClient):
    """CAMBALACHE: Don Aurelio waits by the first antenna; talking to him restores health."""

    def __init__(self, x, y):
        super().__init__(x, y)
        self.line = t("aurelio_tip")
        self.sprite = DonAurelio()

    def _blit(self, surface, sx, sy):
        self.sprite.draw(surface, sx, sy, _STILL)


# ============================================================
# SECTION 13: CITY & LEVEL DATA
# ============================================================
CITY_DATA = {
    0: {
        "name": "Monterrey",
        "name_key": "city_monterrey",
        "levels": (1, 3),
        "sky_top": (200, 220, 255),
        "sky_bot": (255, 200, 150),
        "weather": {"heat": True, "rain": 0.0, "wind": 0.5},
        "competitor": "Tolmox",
        "special": "heat",
        "level_width": 3200,
        "time_limit": 180,
        "landmark": "cerro_silla",
    },
    1: {
        "name": "CDMX",
        "name_key": "city_cdmx",
        "levels": (4, 6),
        "sky_top": (160, 170, 180),
        "sky_bot": (200, 195, 185),
        "weather": {"heat": False, "rain": 0.4, "wind": 0.3},
        "competitor": "Megacobre",
        "special": "smog",
        "level_width": 3600,
        "time_limit": 180,
        "landmark": "cdmx_skyline",
    },
    2: {
        "name": "Guadalajara",
        "name_key": "city_guadalajara",
        "levels": (7, 9),
        "sky_top": (120, 180, 240),
        "sky_bot": (200, 220, 240),
        "weather": {"heat": True, "rain": 0.2, "wind": 0.4},
        "competitor": "Tolmox",
        "special": "drones",
        "level_width": 3600,
        "time_limit": 170,
        "landmark": "gdl_cathedral",
    },
    3: {
        "name": "Rio de Janeiro",
        "name_key": "city_rio",
        "levels": (10, 12),
        "sky_top": (80, 200, 255),
        "sky_bot": (140, 230, 200),
        "weather": {"heat": True, "rain": 0.6, "wind": 0.6},
        "competitor": "Escuro",
        "special": "vertical",
        "level_width": 3800,
        "time_limit": 170,
        "landmark": "cristo",
    },
    4: {
        "name": "Sao Paulo",
        "name_key": "city_sao_paulo",
        "levels": (13, 15),
        "sky_top": (150, 160, 180),
        "sky_bot": (190, 185, 175),
        "weather": {"heat": False, "rain": 0.3, "wind": 0.3},
        "competitor": "Escuro",
        "special": "skyscrapers",
        "level_width": 4000,
        "time_limit": 160,
        "landmark": "sp_skyline",
    },
    5: {
        "name": "Dallas",
        "name_key": "city_dallas",
        "levels": (16, 18),
        "sky_top": (200, 210, 240),
        "sky_bot": (240, 200, 160),
        "weather": {"heat": True, "rain": 0.1, "wind": 0.8},
        "competitor": "Big Telco",
        "special": "heat",
        "level_width": 4000,
        "time_limit": 160,
        "landmark": "dallas_skyline",
    },
    6: {
        "name": "Bogota",
        "name_key": "city_bogota",
        "levels": (19, 21),
        "sky_top": (100, 140, 180),
        "sky_bot": (160, 180, 200),
        "weather": {"heat": False, "rain": 0.5, "wind": 0.4},
        "competitor": "Escuro",
        "special": "altitude",
        "level_width": 4200,
        "time_limit": 150,
        "landmark": "bogota_skyline",
    },
    7: {
        "name": "Buenos Aires",
        "name_key": "city_buenos_aires",
        "levels": (22, 24),
        "sky_top": (130, 170, 220),
        "sky_bot": (200, 210, 230),
        "weather": {"heat": False, "rain": 0.2, "wind": 1.2},
        "competitor": "Escuro",
        "special": "wind",
        "level_width": 4200,
        "time_limit": 150,
        "landmark": "obelisco",
    },
    8: {
        "name": "Miami",
        "name_key": "city_miami",
        "levels": (25, 27),
        "sky_top": (60, 180, 255),
        "sky_bot": (180, 240, 255),
        "weather": {"heat": True, "rain": 0.3, "wind": 0.6},
        "competitor": "Big Telco",
        "special": "hurricane",
        "level_width": 4500,
        "time_limit": 140,
        "landmark": "miami_skyline",
    },
    9: {
        "name": "Final",
        "name_key": "city_final",
        "levels": (28, 30),
        "sky_top": (30, 20, 50),
        "sky_bot": (80, 40, 100),
        "weather": {"heat": True, "rain": 0.7, "wind": 1.5},
        "competitor": "Tolmox",
        "special": "all",
        "level_width": 5000,
        "time_limit": 120,
        "landmark": "final_tower",
    },
}


def get_city_for_level(level_num):
    """Return city index for a given level number (1-30)."""
    for cidx, cdata in CITY_DATA.items():
        if cdata["levels"][0] <= level_num <= cdata["levels"][1]:
            return cidx
    return 0


# ============================================================
# SECTION 14: LEVEL GENERATOR
# ============================================================
class Level:
    """Container for all entities in a level."""

    def __init__(self):
        self.platforms = []
        self.cables = []
        self.poles = []
        self.competitors = []
        self.jammers = []
        self.npcs = []
        self.install_points = []
        self.width = 3200
        self.height = 1200
        self.spawn_x = 100
        self.spawn_y = 400
        self.exit_x = 3100
        self.exit_y = 400
        self.city_idx = 0
        self.level_num = 1
        self.time_limit = 180


class InstallPoint:
    """An antenna installation point in the level."""

    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.completed = False
        self.result = None
        self.pulse_phase = random.uniform(0, math.pi * 2)

    def get_rect(self):
        return pygame.Rect(self.x - 20, self.y - 60, 40, 60)

    def update(self, dt):
        self.pulse_phase += 0.05

    def draw(self, surface, camera):
        sx, sy = camera.world_to_screen(self.x, self.y)
        if sx < -60 or sx > WIDTH + 60:
            return
        self.draw_mast(surface, sx, sy, self.completed, self.pulse_phase)

    @classmethod
    def draw_mast(cls, surface, sx, sy, completed, phase):
        spr = _cached(("mount", completed), lambda: ink_sprite(lambda s: cls._mast(s, completed), 64, 84))
        surface.blit(spr, (sx - 32, sy - 80))
        now = 0.6 if Motion.reduced else phase
        if not completed:
            pulse = abs(math.sin(now)) * 0.5 + 0.5
            r = int(17 + pulse * 9)
            ring(surface, (214, 120, 255), (sx, sy - 54), r)
            surface.blit(_cached(("key_e",), cls._keycap), (sx - 14, sy - 118 - int(pulse * 3)))
        else:                                                               # enlace vivo: ondas que suben
            for i in range(3):
                k = int((now * 0.35 + i / 3) % 1 * 10)
                arc = _cached(("wave", k), lambda: cls._wave(k / 10))
                surface.blit(arc, (sx - 40, sy - 104), special_flags=pygame.BLEND_RGB_ADD)

    @staticmethod
    def _mast(s, completed):
        body = (150, 236, 176) if completed else (214, 220, 232)
        PEN.rect(s, (96, 102, 120), (22, 74, 20, 7))
        PEN.rect(s, body, (30, 22, 5, 54))
        PEN.rect(s, body, (18, 34, 28, 4))
        for x in (15, 42):                                                  # sectoriales
            PEN.rect(s, (246, 248, 252), (x, 22, 7, 26))
            PEN.rect(s, (150, 160, 180), (x + 4, 23, 2, 24))
        PEN.circle(s, (246, 248, 252), (32, 26), 8)
        PEN.circle(s, SIGNAL_GOOD if completed else (180, 60, 255), (32, 26), 4)
        PEN.rect(s, body, (31, 8, 3, 12))

    @staticmethod
    def _keycap():
        s = pygame.Surface((28, 30), pygame.SRCALPHA)
        pygame.draw.rect(s, (214, 120, 255), (0, 0, 28, 28), border_radius=6)
        pygame.draw.rect(s, INK, (2, 2, 24, 22), border_radius=5)
        txt = get_font(24).render("E", True, WHITE)
        s.blit(txt, (14 - txt.get_width() // 2, 5))
        return s.convert_alpha()

    @staticmethod
    def _wave(k):
        s = pygame.Surface((80, 80))
        c = tuple(int(v * (1 - k) * 0.9) for v in SIGNAL_GOOD)
        pygame.draw.arc(s, c, (40 - 8 - k * 30, 50 - 8 - k * 30, 16 + k * 60, 16 + k * 60), math.pi * 0.2, math.pi * 0.8, 3)
        return s.convert()


class LevelGenerator:
    """Procedurally generates levels from city data."""

    def __init__(self):
        self.rng = random.Random()

    def generate(self, city_idx, level_num):
        self.rng.seed(level_num * 1000 + city_idx * 77)
        city = CITY_DATA.get(city_idx, CITY_DATA[0])
        level = Level()
        level.city_idx = city_idx
        level.level_num = level_num
        level.width = city["level_width"] + (level_num % 3) * 400
        level.height = 1200
        level.time_limit = city["time_limit"] - (level_num % 3) * 10
        level.spawn_x = 100
        level.spawn_y = 400
        level.exit_x = level.width - 40  # más a la izquierda chocaría con otras plataformas
        difficulty = min(1.0, level_num / 30.0)
        ground_y = 650
        level.exit_y = ground_y  # de pie sobre la última azotea
        level.platforms.append(Rooftop(0, ground_y, 300, 40))
        cursor_x = 300
        platform_idx = 0
        while cursor_x < level.width - 300:
            gap = self.rng.randint(40, int(80 + difficulty * 100))
            cursor_x += gap
            plat_w = self.rng.randint(80, 250 - int(difficulty * 80))
            plat_w = max(60, plat_w)
            height_var = self.rng.randint(-120, 80)
            plat_y = ground_y + height_var
            plat_y = max(200, min(800, plat_y))
            plat_type = self.rng.choice(["rooftop", "metal", "wet", "tower", "antenna"])
            if city["weather"]["rain"] > 0.3 and self.rng.random() < 0.3:
                plat_type = "wet"
            if plat_type == "rooftop":
                p = Rooftop(cursor_x, plat_y, plat_w, 30 + self.rng.randint(0, 20))
            elif plat_type == "metal":
                p = MetalGrate(cursor_x, plat_y, plat_w, 20)
            elif plat_type == "wet":
                p = WetConcrete(cursor_x, plat_y, plat_w, 30)
            elif plat_type == "tower":
                p = TowerStrut(cursor_x, plat_y, cursor_x + plat_w, plat_y, 16)
            else:
                p = AntennaMount(cursor_x, plat_y, plat_w, 24)
            level.platforms.append(p)
            if self.rng.random() < 0.25 and platform_idx > 0:
                cable_start_x = cursor_x - gap // 2 - 30
                cable_end_x = cursor_x + 30
                cable_y = plat_y - self.rng.randint(30, 80)
                cable = FiberCable(cable_start_x, cable_y, cable_end_x, cable_y + self.rng.randint(-20, 20))
                level.cables.append(cable)
            if self.rng.random() < 0.2:
                pole_x = cursor_x + plat_w // 2
                pole_y = plat_y
                pole = TelecomPole(pole_x, pole_y, height=self.rng.randint(100, 180))
                level.poles.append(pole)
            cursor_x += plat_w
            platform_idx += 1
        level.platforms.append(Rooftop(level.width - 300, ground_y, 300, 40))
        num_install = 1 + (level_num - 1) % 3
        install_spacing = (level.width - 400) / (num_install + 1)
        for ii in range(num_install):
            ix = int(200 + install_spacing * (ii + 1))
            best_plat = None
            best_dist = 99999
            for p in level.platforms:
                px_center = p.rect.centerx
                d = abs(px_center - ix)
                if d < best_dist:
                    best_dist = d
                    best_plat = p
            if best_plat:
                ip = InstallPoint(best_plat.rect.centerx, best_plat.rect.y)
                level.install_points.append(ip)
        num_competitors = int(1 + difficulty * 2)
        comp_spacing = level.width / (num_competitors + 1)
        for ci in range(num_competitors):
            cx = int(comp_spacing * (ci + 1))
            cy = ground_y
            for p in level.platforms:
                if p.rect.left <= cx <= p.rect.right:
                    cy = p.rect.y
                    break
            comp = Competitor(cx, cy, city["competitor"])
            comp.speed = 1.5 + difficulty * 2.0
            level.competitors.append(comp)
        num_jammers = int(difficulty * 3)
        jammer_spacing = level.width / (num_jammers + 2)
        for ji in range(num_jammers):
            jx = int(jammer_spacing * (ji + 1) + 300)
            jy = ground_y - 20
            for p in level.platforms:
                if p.rect.left <= jx <= p.rect.right:
                    jy = p.rect.y
                    break
            level.jammers.append(RFJammer(jx, jy))
        num_npcs = self.rng.randint(2, 4)
        npc_spacing = level.width / (num_npcs + 1)
        for ni in range(num_npcs):
            nx = int(npc_spacing * (ni + 1))
            # la plataforma más cercana (sin gastar azar): en el aire parecían un apoyo
            home = min(level.platforms, key=lambda p: max(p.rect.left - nx, nx - p.rect.right, 0))
            nx, ny = max(home.rect.left + 28, min(home.rect.right - 28, nx)), home.rect.top
            in_win = self.rng.random() < 0.3 and isinstance(home, (Rooftop, WetConcrete))   # ventana solo en fachada
            npc = NPCClient(nx, ny, in_window=in_win)
            npc.window_dy = max(home.rect.height, 40) + 64                  # su globo queda bajo el filo de la losa
            level.npcs.append(npc)
        return level


# ============================================================
# SECTION 15: PARALLAX BACKGROUND SYSTEM
# ============================================================
class ParallaxBackground:
    """Fondo por capas: cielo, nubes, sierra, ciudad lejana, ciudad media y primer plano, ya con bruma."""

    def __init__(self, city_idx=0):
        self.city_idx = city_idx
        self.landmark = CITY_DATA.get(city_idx, CITY_DATA[0])["landmark"]
        self.far_buildings = self._generate_far_layer()
        self.mid_buildings = self._generate_mid_layer()
        self.near_details = self._generate_near_layer()
        self.last_x = None

    def _generate_far_layer(self):
        rng, out, x = random.Random(self.city_idx * 111 + 7), [], 0
        while x < 2900:
            w, h = rng.randint(40, 120), rng.randint(60, 200)
            out.append((x, w, h, rng.random(), rng.randint(0, 1 << 30)))
            x += w + rng.choice([-14, -6, 4, 26])
        return out

    def _generate_mid_layer(self):
        rng, out, x = random.Random(self.city_idx * 222 + 13), [], 0
        while x < 3900:
            w, h = rng.randint(52, 128), rng.randint(70, 250)
            out.append((x, w, h, rng.random(), rng.randint(0, 1 << 30)))
            x += w + rng.choice([-10, 6, 18, 46])
        return out

    def _generate_near_layer(self):
        rng, out, x = random.Random(self.city_idx * 333 + 19), [], 0
        while x < 4900:
            out.append((x, rng.choice(["pole", "pole", "tree", "tree", "dish"])))
            x += rng.randint(90, 230)
        return out

    # ---- horneado -----------------------------------------------------
    STEPS = 7

    def bake(self):
        """Hornea la ciudad pieza por pieza y entrega el avance 0..1. Quien la retome sigue donde se quedó."""
        art = self.art = CityArt.active = CityArt.get(self.city_idx)
        if art.steps is None:
            art.steps = self._layers(art)
        yield from art.steps

    def _layers(self, art):
        look, rng = art.look, np.random.default_rng(self.city_idx * 991 + 5)
        art.sky, art.haze, art.far_air = _bake_sky(look, rng)
        yield 1 / self.STEPS
        for i, (cover, y, hh) in enumerate(look["clouds"]):
            art.clouds.append((_bake_clouds(look, cover, hh, art.haze, rng, i == 0), y, (0.03, 0.08)[i], (3.0, 7.0)[i]))
            yield (2 + i) / self.STEPS
        art.ridge = self._bake_ridge(art)
        yield 4 / self.STEPS
        art.far = self._bake_buildings(art, self.far_buildings, 3000, 300, 0.95, far=True)
        yield 5 / self.STEPS
        art.mid = self._bake_buildings(art, self.mid_buildings, 4000, 330, 0.62, far=False)
        yield 6 / self.STEPS
        g = np.linspace(0, 1, 150, dtype=np.float32) ** 1.6
        art.floor = pygame.Surface((WIDTH, 150), pygame.SRCALPHA)             # niebla del vacío
        art.floor.fill(tuple(int(v) for v in art.haze))
        pa = pygame.surfarray.pixels_alpha(art.floor)
        pa[:] = (g * 235)[None, :]
        del pa
        art.near, art.near_blur = self._bake_near(art)
        yield 1.0

    def _bake_ridge(self, art):
        """Sierra: perfil por puntos + ruido, relieve iluminado como un mapa de alturas."""
        w, h = WIDTH + 260, 420
        rng = np.random.default_rng(self.city_idx * 17 + 3)
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        px, pa = pygame.surfarray.pixels3d(surf), pygame.surfarray.pixels_alpha(surf)
        x, y = np.arange(w), np.arange(h, dtype=np.float32)[None, :]
        profiles = RIDGES[self.landmark]
        side = 1 if art.look["sun"][0] < 0 else -1
        for pts, rough, depth, rock, green in profiles:
            line = np.interp(x, [p[0] * w for p in pts], [p[1] * h for p in pts]).astype(np.float32)
            line = line - (_fbm((w, 1), (14, 1), rng, 6)[:, 0] - 0.5) * rough * 2
            line = line + np.abs(_fbm((w, 1), (60, 1), rng, 4)[:, 0] * 2 - 1) * rough * 0.55      # crestas quebradas
            below = np.clip(y - line[:, None], 0, None)
            # espolones que bajan de la cresta: ruido estirado a lo largo de la pendiente
            spur = _fbm((w, h), (26, 3), rng, 6)
            sh = np.clip((np.roll(line, 26) - line) * 0.10 * side, -9, 9)
            hgt = np.abs(spur * 2 - 1) * 34 + _fbm((w, h), (60, 34), rng, 3) * 9
            hgt = hgt + np.roll(hgt, 7, 0) * 0.3 + sh[:, None]
            gx, gy = np.gradient(hgt)
            facet = np.gradient(line)[:, None] * side * 0.34
            fog_far, light = art.fog_at(depth), np.array(art.look["light"], np.float32)
            air = np.float32(art.far_air * 0.62 + art.haze * 0.38)            # lo muy lejano se tiñe de cielo
            for x0 in range(0, w, 220):                                      # por franjas: menos memoria de golpe
                k = slice(x0, x0 + 220)
                bl, dy = below[k], y - line[k, None]
                lit = np.clip(0.50 + facet[k] + (gx[k] * side + gy[k] * 0.5) * 0.24, 0.10, 1.15)[..., None]
                veg = np.clip((bl - 26) / 90 + (spur[k] - 0.5) * 1.6, 0, 1)[..., None]
                alb = np.array(rock, np.float32) * (1 - veg) + np.array(green, np.float32) * veg
                col = alb * (lit * light * 1.25 + 0.30 * np.array([0.72, 0.84, 1.15], np.float32) * (1.1 - lit))
                fog = np.clip(fog_far + (bl / h) * 0.75, 0, 0.97)[..., None]
                t = np.clip(bl / h * 1.5, 0, 1)[..., None]
                col = col * (1 - fog) + (air * (1 - t) + art.haze * t) * fog
                crest = np.clip(1 - np.abs(dy - 1) / 1.6, 0, 1)[..., None] * np.clip(0.4 + facet[k] * 2, 0, 1)[..., None]
                col = col + crest * light * 70
                cover = np.clip(dy + 0.5, 0, 1)
                px[k] = np.clip(px[k] * (1 - cover[..., None]) + col * cover[..., None], 0, 255)
                pa[k] = np.maximum(pa[k], cover * 255)
        del px, pa
        mark = LANDMARKS.get(self.landmark)
        if mark:
            m = _paint_landmark(art, mark)
            surf.blit(m, (w // 2 - 50 - m.get_width() // 2, 372 - 340))
        return surf.convert_alpha()

    def _bake_buildings(self, art, items, period, h, depth, far):
        """Franja opaca con color clave: se copia tan rápido como un rectángulo."""
        look, key = art.look, KEY
        strip = pygame.Surface((period, h)).convert()
        strip.fill(key)
        for x, bw, bh, kind, seed in items:
            rng = random.Random(seed)
            b = paint_backdrop(look, rng, bw, bh, kind, far)
            _fog(b, art.haze, np.clip(art.fog_at(depth) + np.linspace(1, 0, b.get_height())[::-1] ** 2 * 0.42, 0, 0.96))
            b.set_colorkey(key)
            strip.blit(b, (x, h - b.get_height()))
        strip.set_colorkey(key, pygame.RLEACCEL)
        return strip

    def _bake_near(self, art):
        """Siluetas cercanas y una copia con desenfoque horizontal para cuando la cámara corre."""
        h = 170
        s = pygame.Surface((5000, h), pygame.SRCALPHA)
        c = tuple(int(a * 0.24 + b * 0.76) for a, b in zip(art.haze, INK))
        poles = [x for x, k in self.near_details if k == "pole"]
        for a, b in zip(poles, poles[1:]):
            for dy, sag in ((26, 22), (31, 25), (44, 18)):
                pygame.draw.aalines(s, c, False, [(a + (b - a) * i / 24, dy + math.sin(i / 24 * math.pi) * sag) for i in range(25)])
        for x, kind in self.near_details:
            rng = random.Random(x)
            if kind == "pole":
                pygame.draw.polygon(s, c, [(x - 3, 14), (x + 3, 14), (x + 5, h), (x - 5, h)])
                for y, r in ((24, 24), (42, 16)):
                    pygame.draw.rect(s, c, (x - r, y, r * 2, 4))
                    for ix in range(-r + 2, r, 11):
                        pygame.draw.rect(s, c, (x + ix, y - 6, 4, 6))
                pygame.draw.rect(s, c, (x + 4, 52, 13, 22), border_radius=3)       # transformador
            elif kind == "tree":
                top = rng.randint(58, 84)
                pygame.draw.polygon(s, c, [(x - 3, h), (x + 3, h), (x + 1, top), (x - 1, top)])
                for _ in range(26):
                    a, r = rng.uniform(0, 6.28), rng.uniform(0, 1) ** 0.5
                    pygame.draw.circle(s, c, (x + math.cos(a) * r * 34, top + math.sin(a) * r * 20), rng.randint(6, 12))
            else:
                pygame.draw.rect(s, c, (x - 2, 104, 4, h))
                pygame.draw.circle(s, c, (x + 4, 96), 17, draw_top_right=False)
                pygame.draw.aaline(s, c, (x + 4, 96), (x + 18, 80))
        s = s.convert_alpha()
        blur = pygame.transform.smoothscale(pygame.transform.smoothscale(s, (5000 // 14, h)), (5000, h)).convert_alpha()
        return s, blur

    # ---- por cuadro: solo copias --------------------------------------
    def draw(self, surface, camera, wait=True):
        """wait=False dibuja las capas que ya estén: así se arma la ciudad mientras carga."""
        for _ in self.bake() if wait else ():
            pass
        art = CityArt.get(self.city_idx)
        cx = camera.x
        lift = (camera.y - 290) if camera.height == HEIGHT else 0
        now = 0 if Motion.reduced else pygame.time.get_ticks() / 1000.0
        if art.sky is None:
            art.sky_draft = getattr(art, "sky_draft", None) or self._draft(art.look)
        surface.blit(art.sky or art.sky_draft, (0, 0))
        for surf, y, par, drift in art.clouds:
            w = surf.get_width()
            x = -int(cx * par + now * drift) % w
            for px in (x - w, x):
                if px < WIDTH and px + w > 0:
                    surface.blit(surf, (px, y - 20 - int(lift * par * 0.5)))
        if art.ridge:
            surface.blit(art.ridge, (-min(260, int(cx * 0.05)), HORIZON - 372 - int(lift * 0.04)))
        if art.far:
            self._scroll(surface, art.far, cx * 0.2, HORIZON - 262 - int(lift * 0.08))
            if CITY_DATA[self.city_idx]["weather"].get("heat") and not Motion.reduced:   # calor: solo tiembla lo lejano
                for i, y in enumerate(range(HORIZON - 190, HORIZON - 40, 5)):
                    off = round(math.sin(now * 5 + i * 0.9) * 0.4 + math.sin(now * 3.1 + i * 0.37) * 0.8)
                    if off:
                        surface.blit(surface.subsurface((0, y, WIDTH, 5)).copy(), (off, y))
        if art.mid:
            self._scroll(surface, art.mid, cx * 0.5, HORIZON - 236 - int(lift * 0.16))
        dx = 0 if self.last_x is None else abs(cx - self.last_x)
        self.last_x = cx
        if art.near:
            near = art.near_blur if dx > 8.5 and not Motion.reduced else art.near
            self._scroll(surface, near, cx * 0.8, HEIGHT - 150 - int(lift * 0.3))
            surface.blit(art.floor, (0, HEIGHT - 150))

    @staticmethod
    def _draft(look):
        """Degradado con los dos colores de la ciudad: lo que se ve mientras se hornea el cielo."""
        s = pygame.Surface((1, 2))
        s.set_at((0, 0), look["tint"][0])
        s.set_at((0, 1), look["tint"][1])
        return pygame.transform.smoothscale(s, (WIDTH, HEIGHT)).convert()

    @staticmethod
    def _scroll(surface, strip, off, y):
        w = strip.get_width()
        x = -(int(off) % w)
        surface.blit(strip, (x, y))
        if x + w < WIDTH:
            surface.blit(strip, (x + w, y))


# Perfiles de cerros (x, y en fracción de capa), rugosidad, profundidad, roca, vegetación
RIDGES = {
    "cerro_silla": [
        ([(0, .62), (.08, .50), (.16, .56), (.27, .43), (.36, .54), (.47, .47), (.60, .55), (.72, .46), (.84, .53), (.93, .42), (1, .5)],
         26, 0.88, (150, 128, 130), (104, 116, 112)),
        ([(0, .92), (.16, .84), (.25, .66), (.31, .42), (.352, .20), (.372, .125), (.388, .13), (.402, .19), (.42, .29), (.442, .335), (.462, .325),
          (.482, .25), (.50, .13), (.514, .075), (.528, .09), (.552, .21), (.60, .40), (.66, .57), (.76, .76), (.90, .86), (1, .92)],
         17, 0.66, (140, 112, 108), (84, 102, 84)),
    ],
    "cdmx_skyline": [([(0, .66), (.10, .56), (.20, .34), (.26, .22), (.31, .33), (.44, .58), (.58, .56), (.66, .42), (.71, .38), (.76, .42), (.80, .40), (.90, .58), (1, .66)],
                      9, 0.95, (176, 176, 190), (120, 130, 140))],                                  # volcán y mujer dormida
    "gdl_cathedral": [([(0, .74), (.2, .70), (.38, .62), (.52, .70), (.7, .60), (.86, .66), (1, .72)], 12, 0.80, (150, 140, 130), (96, 128, 92))],
    "cristo": [([(0, .74), (.08, .60), (.16, .66), (.24, .50), (.33, .62), (.50, .70), (.70, .60), (1, .72)], 12, 0.85, (110, 128, 124), (76, 128, 104)),
               ([(0, .98), (.13, .94), (.17, .60), (.195, .44), (.22, .43), (.25, .60), (.29, .92), (.36, .84), (.42, .60), (.455, .37), (.475, .33), (.50, .38), (.56, .66),
                 (.66, .84), (.78, .70), (.88, .82), (1, .78)], 9, 0.40, (112, 118, 104), (52, 118, 74))],   # Pan de Azúcar y Corcovado
    "sp_skyline": [([(0, .80), (.3, .76), (.6, .80), (1, .77)], 8, 0.92, (120, 120, 132), (104, 112, 118))],
    "dallas_skyline": [([(0, .85), (.5, .84), (1, .86)], 3, 0.92, (150, 130, 110), (130, 128, 100))],
    "bogota_skyline": [([(0, .36), (.10, .28), (.22, .40), (.34, .30), (.46, .20), (.55, .27), (.68, .16), (.80, .28), (.92, .20), (1, .30)], 18, 0.62, (112, 116, 108), (62, 104, 76)),
                       ([(0, .70), (.15, .60), (.30, .66), (.42, .46), (.50, .37), (.58, .47), (.72, .66), (.86, .58), (1, .68)], 14, 0.38, (112, 104, 90), (48, 92, 60))],
    "obelisco": [([(0, .86), (.5, .87), (1, .86)], 2, 0.95, (140, 146, 150), (120, 134, 130))],
    "miami_skyline": [([(0, .885), (.5, .885), (1, .885)], 0.6, 0.55, (70, 150, 190), (60, 140, 186))],     # el mar
    "final_tower": [([(0, .58), (.12, .44), (.22, .54), (.34, .36), (.46, .52), (.60, .40), (.74, .54), (.88, .38), (1, .50)], 24, 0.60, (96, 70, 120), (76, 52, 104))],
}

# Hitos: (profundidad, piezas). Lienzo de 560x340 con la base en y=340 y el eje en x=280.
# P polígono, R rectángulo, C círculo, W retícula de ventanas (x, y, ancho, alto, paso x, paso y), M espejo de lo anterior
LANDMARKS = {
    "cerro_silla": (0.30, [("R", (214, 104, 62), (78, 92, 16, 248)), ("R", (158, 70, 52), (88, 92, 6, 248))]),        # Faro del Comercio
    "cdmx_skyline": (0.34, [
        ("R", (150, 158, 172), (262, 118, 36, 222)), ("R", (164, 172, 186), (266, 84, 28, 36)), ("R", (150, 158, 172), (270, 58, 20, 28)), ("R", (120, 128, 142), (275, 44, 10, 16)),
        ("P", (170, 176, 188), [(279, 46), (281, 46), (280, 2)]), ("W", (92, 116, 140), (265, 90, 30, 246, 5, 7)),
        ("R", (186, 168, 142), (388, 214, 92, 126)), ("C", (150, 104, 78), (434, 206, 34)), ("R", (186, 168, 142), (394, 206, 80, 12)), ("P", (150, 104, 78), [(430, 174), (438, 174), (434, 150)]),
        ("P", (86, 74, 76), [(408, 340), (408, 268), (418, 246), (434, 236), (450, 246), (460, 268), (460, 340)]),
        ("R", (190, 178, 158), (150, 150, 9, 190)), ("R", (206, 194, 170), (144, 142, 21, 9)), ("P", (236, 190, 70), [(154, 142), (140, 122), (150, 126), (154, 104), (158, 126), (168, 122)])]),
    "gdl_cathedral": (0.30, [
        ("R", (222, 198, 150), (206, 210, 148, 130)), ("P", (206, 180, 132), [(236, 210), (324, 210), (280, 176)]), ("C", (210, 150, 70), (280, 190, 26)),
        ("R", (228, 206, 160), (208, 128, 30, 100)), ("P", (236, 178, 62), [(205, 130), (241, 130), (223, 22)]), ("P", (188, 128, 44), [(223, 130), (241, 130), (223, 22)]),
        ("R", (150, 116, 84), (217, 142, 12, 22)), ("R", (150, 116, 84), (217, 176, 12, 22)), ("M",),
        ("P", (112, 80, 60), [(268, 340), (268, 268), (280, 250), (292, 268), (292, 340)]), ("C", (120, 150, 176), (280, 226, 11))]),
    "cristo": (0.22, [("P", (238, 236, 226), [(279, 128), (283, 82), (285, 72), (295, 72), (297, 82), (301, 128)]), ("P", (238, 236, 226), [(248, 72), (290, 67), (332, 72), (332, 78), (290, 82), (248, 78)]),
        ("C", (238, 236, 226), (290, 60, 8)), ("R", (178, 176, 168), (278, 126, 24, 12))]),
    "sp_skyline": (0.36, [
        ("R", (190, 186, 190), (250, 150, 60, 190)), ("R", (204, 200, 204), (260, 92, 40, 60)), ("R", (190, 186, 190), (268, 58, 24, 36)), ("P", (150, 146, 156), [(277, 60), (283, 60), (280, 8)]),
        ("W", (112, 116, 140), (254, 98, 52, 240, 7, 9)), ("P", (176, 170, 172), [(96, 200), (130, 190), (166, 200), (204, 192), (236, 202), (236, 340), (96, 340)]), ("W", (116, 116, 134), (98, 204, 136, 132, 200, 6)),
        ("P", (214, 206, 190), [(398, 340), (430, 120), (438, 120), (412, 340)]), ("P", (214, 206, 190), [(478, 340), (446, 120), (438, 120), (464, 340)]), ("R", (214, 206, 190), (404, 250, 68, 8)),
        ("F", (240, 212, 120), (438, 128, 340, 300, 9)), ("F", (240, 212, 120), (438, 128, 536, 300, 9))]),
    "dallas_skyline": (0.34, [
        ("P", (112, 134, 160), [(300, 340), (300, 86), (322, 50), (350, 40), (372, 66), (372, 340)]), ("W", (150, 196, 214), (303, 92, 66, 244, 9, 8)), ("L", (110, 255, 170), [(300, 340), (300, 86), (322, 50), (350, 40), (372, 66), (372, 340)]),
        ("R", (150, 142, 140), (196, 138, 6, 202)), ("R", (150, 142, 140), (212, 138, 6, 202)), ("R", (176, 166, 158), (204, 130, 6, 210)), ("C", (126, 132, 150), (207, 112, 30)), ("D", (255, 226, 150), (207, 112, 30)),
        ("P", (140, 126, 124), [(410, 340), (410, 170), (442, 120), (474, 170), (474, 340)]), ("W", (190, 170, 140), (414, 176, 56, 160, 8, 9))]),
    "bogota_skyline": (0.24, [("R", (244, 240, 230), (308, 124, 40, 22)), ("P", (176, 84, 60), [(304, 126), (352, 126), (342, 112), (314, 112)]), ("R", (244, 240, 230), (300, 96, 13, 50)), ("P", (176, 84, 60), [(298, 98), (315, 98), (306, 80)]),
        ("R", (164, 148, 140), (420, 92, 40, 248)), ("W", (108, 112, 128), (424, 98, 32, 240, 6, 200)), ("R", (200, 60, 60), (438, 66, 3, 28))]),
    "obelisco": (0.26, [("P", (236, 230, 216), [(266, 340), (271, 64), (289, 64), (294, 340)]), ("P", (196, 188, 178), [(280, 64), (289, 64), (294, 340), (280, 340)]), ("P", (240, 236, 224), [(271, 64), (289, 64), (280, 34)]),
        ("R", (92, 96, 108), (277, 74, 6, 8)), ("R", (206, 196, 178), (398, 224, 118, 116)), ("C", (98, 146, 132), (457, 214, 32)), ("P", (98, 146, 132), [(451, 184), (463, 184), (457, 146)]), ("R", (206, 196, 178), (422, 206, 70, 20)),
        ("R", (214, 204, 188), (70, 196, 96, 144)), ("P", (92, 96, 112), [(66, 198), (170, 198), (152, 162), (84, 162)]), ("W", (120, 116, 118), (76, 206, 84, 130, 14, 18))]),
    "miami_skyline": (0.26, [
        ("R", (252, 214, 204), (108, 152, 96, 188)), ("R", (252, 230, 220), (144, 92, 24, 248)), ("R", (120, 232, 216), (152, 76, 8, 150)), ("W", (110, 150, 176), (112, 166, 88, 170, 15, 18)),
        ("R", (196, 236, 226), (228, 120, 84, 220)), ("P", (196, 236, 226), [(228, 122), (312, 122), (296, 96), (244, 96)]), ("R", (255, 120, 170), (266, 70, 8, 110)), ("W", (110, 150, 176), (234, 134, 72, 202, 13, 16)),
        ("R", (250, 236, 196), (338, 170, 104, 170)), ("R", (255, 176, 120), (338, 186, 104, 4)), ("R", (255, 176, 120), (338, 224, 104, 4)), ("R", (255, 176, 120), (338, 262, 104, 4)), ("W", (110, 150, 176), (344, 194, 92, 140, 15, 19)),
        ("T", (56, 96, 84), (64, 340, 150)), ("T", (56, 96, 84), (478, 340, 176)), ("T", (56, 96, 84), (516, 340, 128))]),
    "final_tower": (0.10, [
        ("P", (70, 48, 104), [(222, 340), (252, 96), (308, 96), (338, 340)]), ("P", (46, 30, 78), [(280, 96), (308, 96), (338, 340), (280, 340)]), ("W", (232, 90, 190), (240, 116, 80, 220, 17, 22)),
        ("P", (96, 64, 136), [(236, 98), (324, 98), (308, 72), (252, 72)]), ("R", (112, 76, 156), (268, 44, 24, 30)), ("P", (140, 100, 184), [(276, 46), (284, 46), (280, 0)]),
        ("L", (255, 96, 200), [(236, 98), (324, 98), (308, 72), (252, 72), (236, 98)]), ("D", (120, 255, 230), (280, 86, 40)), ("C", (255, 70, 90), (280, 6, 6))]),
}


def _paint_landmark(art, mark):
    """Interpreta la lista de piezas a 2x, la ilumina del lado del sol y la mete en la bruma."""
    depth, parts = mark
    big = pygame.Surface((1120, 680), pygame.SRCALPHA)
    D = pygame.draw
    up = lambda p: (p[0] * 2, p[1] * 2)
    for op, *a in parts:
        if op == "P":
            D.polygon(big, a[0], [up(p) for p in a[1]])
        elif op == "R":
            D.rect(big, a[0], [v * 2 for v in a[1]])
        elif op == "C":
            D.circle(big, a[0], up(a[1]), a[1][2] * 2)
        elif op == "D":                                                     # esfera de luces
            cx, cy, r = a[1]
            for i in range(-3, 4):
                for j in range(-5, 6):
                    y, x = i / 4 * r, math.sin(j / 5 * 1.45) * math.sqrt(max(0, 1 - (i / 4) ** 2)) * r
                    D.circle(big, a[0], up((cx + x, cy + y)), 2)
        elif op == "L":
            D.lines(big, a[0], False, [up(p) for p in a[1]], 3)
        elif op == "F":                                                     # abanico de tirantes
            x0, y0, x1, y1, n = a[1]
            for i in range(n):
                k = i / n
                D.aaline(big, a[0], up((x0, y0 + k * 110)), up((x0 + (x1 - x0) * (1 - k * 0.8), y1 - 50)))
        elif op == "W":
            x, y, w, h, sx, sy = a[1]
            for yy in range(y, y + h - 3, sy):
                for xx in range(x, x + w - 2, sx) if sx < w else (x,):
                    D.rect(big, a[0], (xx * 2, yy * 2, 2 * max(2, int(min(sx, w + 4) * 0.55)), 2 * max(2, int(min(sy, h + 6) * 0.5))))
        elif op == "T":                                                     # palmera
            x, y, h = a[1]
            pts = [(x + (i / 12) ** 2 * h * 0.10, y - i / 12 * h) for i in range(13)]
            D.lines(big, a[0], False, [up(p) for p in pts], 9)
            tx, ty = pts[-1]
            for ang in (-170, -145, -115, -70, -35, -8, 14, 165):
                r, q = math.radians(ang), []
                for i in range(9):
                    q.append(up((tx + math.cos(r) * i * 5.4, ty + math.sin(r) * i * 5.4 + (i / 8) ** 2 * 26)))
                D.lines(big, a[0], False, q, 7)
        elif op == "M":
            half = big.subsurface((0, 0, 560, 680)).copy()
            big.blit(pygame.transform.flip(half, True, False), (560, 0))
    s = pygame.transform.smoothscale(big, (560, 340))
    px = pygame.surfarray.pixels3d(s)
    k = np.linspace(1.16, 0.80, 560, dtype=np.float32)
    k = (k if art.look["sun"][0] < 0 else k[::-1])[:, None, None] * np.array(art.look["light"], np.float32) * 1.05
    fog = np.clip(art.fog_at(depth) + np.linspace(0, 1, 340, dtype=np.float32) ** 2 * 0.35, 0, 0.92)[None, :, None]
    air = np.array(art.far_air) * 0.5 + art.haze * 0.5
    px[:] = np.clip(px * k * (1 - fog) + air * fog, 0, 255)
    del px
    return s


def paint_backdrop(look, rng, w, h, kind, far):
    """Edificio de fondo: material + ventanas + remate. Sin contorno: la tinta es solo de lo jugable."""
    mat, col = rng.choice(look["walls"])
    industrial = look["arch"] == "industrial"
    if industrial and kind < 0.16:
        return _paint_nave(look, rng, max(w, 110), min(h, 96))
    if industrial and kind < 0.24:
        return _paint_chimney(look, rng, h + 60)
    office = kind > (0.72 if look["arch"] in ("tech", "corporativo", "torres") else 0.86)
    if office:
        mat, col, h = "glass", look["glass"], int(h * 1.18)
    crown = 26
    s = pygame.Surface((w, h + crown)).convert()
    s.fill(KEY)
    body = _tex_surf(mat, col, look, w, h, rng.randint(0, 6), 3 if far else 2).convert()
    shade = np.ones((w, h), np.float32) * 0.92
    lit_left = look["sun"][0] < 0
    edge = np.linspace(1.12, 0.74, w, dtype=np.float32)
    shade *= (edge if lit_left else edge[::-1])[:, None]
    if not office:
        _windows(body, look, rng, w, h, 5 if far else 7, 8 if far else 10, 13 if far else 17, 17 if far else 22)
    else:                                                                   # el vidrio refleja el cielo
        shade = shade * np.linspace(1.35, 0.8, h, dtype=np.float32)[None, :]
    _mul(body, shade)
    s.blit(body, (0, crown))
    ledge = tuple(min(255, int(c * 1.12)) for c in col)
    pygame.draw.rect(s, ledge, (0, crown - 3, w, 4))
    dark = tuple(int(c * 0.5) for c in col)
    arch, light = look["arch"], tuple(min(255, int(c * 1.18)) for c in col)
    if not office and rng.random() < {"colonial": 0.35, "porteno": 0.40, "andino": 0.55, "artdeco": 0.50, "morro": 0.60}.get(arch, 0):
        if arch in ("colonial", "porteno"):                                 # cúpula con linterna
            tone, r = ((178, 112, 74) if arch == "colonial" else (104, 142, 134)), min(20, w // 3)
            pygame.draw.circle(s, tone, (w // 2, crown - 2), r, draw_top_left=True, draw_top_right=True)
            pygame.draw.circle(s, tuple(min(255, int(c * 1.3)) for c in tone), (w // 2 - r // 3, crown - 2), r // 2, draw_top_left=True)
            pygame.draw.rect(s, light, (w // 2 - 3, max(0, crown - r - 7), 6, 7))
        elif arch == "andino":                                              # techo a dos aguas de teja
            pygame.draw.polygon(s, (150, 70, 52), [(0, crown), (w // 2, crown - 20), (w - 1, crown)])
            pygame.draw.polygon(s, (190, 98, 70), [(0, crown), (w // 2, crown - 20), (w // 2, crown)])
        elif arch == "artdeco":                                             # remate escalonado y aleta de neón
            for i in range(3):
                pygame.draw.rect(s, light, (w // 2 - 22 + i * 7, crown - 6 - i * 6, 44 - i * 14, 8))
            pygame.draw.rect(s, rng.choice([(110, 255, 232), (255, 120, 186), (255, 206, 110)]), (w // 2 - 2, 2, 4, min(h, 90)))
        else:                                                               # casas apiladas del morro
            for i in range(0, w - 14, 17):
                c = rng.choice(look["walls"])[1]
                hh = rng.randint(10, 24)
                pygame.draw.rect(s, c, (i, crown - hh, 17, hh))
                pygame.draw.rect(s, tuple(int(v * 0.6) for v in c), (i, crown - hh, 17, 3))
                pygame.draw.rect(s, (70, 84, 98), (i + 6, crown - hh + 6, 5, 5))
        return s
    top = rng.random()
    if top < 0.35 and w > 44:                                               # tinaco
        tx = rng.randint(6, w - 22)
        pygame.draw.rect(s, (54, 56, 66), (tx, crown - 17, 15, 14), border_radius=3)
        pygame.draw.rect(s, (96, 98, 110), (tx + 2, crown - 16, 3, 12))
    elif top < 0.60:                                                        # antena
        ax = rng.randint(6, w - 6)
        pygame.draw.line(s, dark, (ax, crown - 3), (ax, 2), 2)
        for i in range(3):
            pygame.draw.line(s, dark, (ax - 6 + i * 2, 5 + i * 5), (ax + 6 - i * 2, 5 + i * 5), 1)
    elif top < 0.80 and w > 50:                                             # cuarto de azotea
        rx = rng.randint(4, w - 34)
        s.blit(_tex_surf(mat, col, look, 28, 15, 2), (rx, crown - 17))
        pygame.draw.rect(s, dark, (rx + 10, crown - 12, 7, 10))
    else:                                                                   # varillas
        for rx in range(4, w - 2, max(9, w // 6)):
            pygame.draw.line(s, dark, (rx, crown - 3), (rx, crown - 10), 1)
    return s


def _windows(s, look, rng, w, h, ww, wh, sx, sy):
    glass = look["glass"]
    warm = (255, 214, 136)
    m = (w - 6) % sx // 2 + 3
    for y in range(9, h - wh - 2, sy):
        for x in range(m + 2, w - ww - 2, sx):
            r = rng.random()
            g = 0.32 + 0.34 * rng.random()
            c = tuple(int(a * (0.8 + 0.2 * rng.random())) for a in warm) if r < 0.22 else tuple(int(a * g) for a in glass)
            pygame.draw.rect(s, c, (x, y, ww, wh))
            pygame.draw.rect(s, tuple(int(v * 0.55) for v in c), (x, y, ww, max(1, wh // 5)))
            pygame.draw.line(s, (226, 214, 200), (x - 1, y + wh), (x + ww, y + wh))


def _paint_nave(look, rng, w, h):
    """Nave industrial con techo diente de sierra."""
    s = pygame.Surface((w, h + 26)).convert()
    s.fill(KEY)
    s.blit(_tex_surf("sheet", (150, 146, 142), look, w, h, 1), (0, 26))
    n = max(2, w // 40)
    for i in range(n):
        x0, x1 = i * w // n, (i + 1) * w // n
        pygame.draw.polygon(s, (112, 100, 98), [(x0, 27), (x0, 6), (x1, 27)])
        pygame.draw.polygon(s, (196, 208, 214), [(x0, 25), (x0, 9), (x0 + 7, 13), (x0 + 7, 25)])
    pygame.draw.rect(s, (92, 78, 72), (w // 3, h - 6, 30, 32))
    for x in range(8, w - 12, 18):
        pygame.draw.rect(s, (74, 84, 96), (x, 40, 11, 8))
    return s


def _paint_chimney(look, rng, h):
    """Chimenea de acería con franjas."""
    s = pygame.Surface((44, h)).convert()
    s.fill(KEY)
    t = _tex_surf("brick", (166, 96, 74), look, 44, h)
    m = pygame.Surface((44, h))
    m.fill(KEY)
    pygame.draw.polygon(m, (1, 1, 1), [(14, 4), (30, 4), (36, h), (8, h)])
    m.set_colorkey((1, 1, 1))
    _mul(t, np.linspace(1.25, 0.55, 44, dtype=np.float32)[:, None])
    for y in (16, 40, 64):
        pygame.draw.rect(t, (214, 206, 196), (0, y, 44, 11))
    s.blit(t, (0, 0))
    s.blit(m, (0, 0))
    pygame.draw.rect(s, (90, 70, 66), (11, 0, 22, 6))
    return s


# ============================================================
# SECTION 16: HUD
# ============================================================
class HUD:
    """Heads-up display showing signal, score, time, lives, etc."""

    STRIP_H = 92
    TEXT = (250, 250, 250)

    def __init__(self):
        self.font_large = None
        self.font_medium = None
        self.font_small = None
        self.displayed_score = 0
        self.score_lerp_speed = 5.0
        self.score_format, self.time_size, self.city_y = "", 28, 38         # el modo stand los agranda
        self.low_time_flash = 0.0

    def _init_fonts(self):
        if self.font_large is None:
            self.font_large = get_font(36)
            self.font_medium = get_font(28)
            self.font_small = get_font(22)

    def update(self, dt, actual_score):
        self.low_time_flash += dt * 4
        diff = actual_score - self.displayed_score
        if abs(diff) < 2:
            self.displayed_score = actual_score
        else:
            # Al menos un punto por paso: truncado a cero, se quedaba hasta 11 puntos atrás para siempre
            self.displayed_score += int(diff * min(1.0, self.score_lerp_speed * dt)) or (1 if diff > 0 else -1)

    def _draw_signal_bars(self, surface, signal_level):
        sx, sy = 72, 10
        num_bars = 4
        bar_w = 10
        bar_gap = 4
        for i in range(num_bars):
            bh = 8 + i * 6
            bx = sx + i * (bar_w + bar_gap)
            by = sy + 30 - bh
            threshold = (i + 1) / num_bars
            if signal_level >= threshold:
                if signal_level > 0.7:
                    bc = SIGNAL_GOOD
                elif signal_level > 0.4:
                    bc = YELLOW
                else:
                    bc = SIGNAL_BAD
            else:
                bc = (60, 60, 70)
            pygame.draw.rect(surface, bc, (bx, by, bar_w, bh), border_radius=2)
            pygame.draw.rect(surface, (40, 40, 50), (bx, by, bar_w, bh), 1, border_radius=2)

    def _draw_score(self, surface):
        self._init_fonts()
        txt = self.font_medium.render(f"{t('score')}: {self.displayed_score:{self.score_format}}", True, self.TEXT)
        put(surface, txt, (WIDTH - txt.get_width() - 90, 36))

    def _draw_time(self, surface, time_remaining):
        self._init_fonts()
        mins = int(time_remaining) // 60
        secs = int(time_remaining) % 60
        time_str = f"{mins:02d}:{secs:02d}"
        if time_remaining < 30:
            flash = abs(math.sin(self.low_time_flash))
            color = (255, int(50 + 100 * flash), int(50 * flash))
        else:
            color = self.TEXT
        txt = get_font(self.time_size).render(f"{t('time_label')}: {time_str}", True, color)
        put(surface, txt, (WIDTH // 2 - txt.get_width() // 2, 10))

    def _draw_lives(self, surface, lives):
        for i in range(lives):
            hx = 150 + i * 26
            hy = 28
            pts = []
            for ang_step in range(20):
                a = ang_step / 20.0 * math.pi * 2
                r_heart = 8
                rx = r_heart * (16 * math.sin(a) ** 3) / 16.0
                ry = -r_heart * (13 * math.cos(a) - 5 * math.cos(2 * a) -
                                 2 * math.cos(3 * a) - math.cos(4 * a)) / 16.0
                pts.append((hx + int(rx), hy + int(ry)))
            if len(pts) >= 3:
                pygame.draw.polygon(surface, (220, 40, 60), pts)
                pygame.draw.polygon(surface, (180, 30, 50), pts, 2)

    def _draw_portrait(self, surface, character):
        plate(surface, (14, 22, 46, 46), alpha=255)
        surface.blit(hero(type(character), 1), (19, 27), (22, 20, 36, 38))

    def _draw_city_level(self, surface, city_name, level_num):
        self._init_fonts()
        txt = self.font_small.render(f"{city_name} - {level_num}", True, self.TEXT)
        put(surface, txt, (WIDTH // 2 - txt.get_width() // 2, self.city_y))

    def _draw_special_cooldown(self, surface, cooldown, max_cooldown):
        cx, cy = WIDTH - 46, self.STRIP_H // 2
        radius = 18
        pygame.draw.circle(surface, (40, 40, 50), (cx, cy), radius)
        if max_cooldown > 0 and cooldown > 0:
            frac = cooldown / max_cooldown
            end_angle = math.pi * 2 * (1.0 - frac)
            if end_angle > 0.01:
                pts = [(cx, cy)]
                for step in range(int(end_angle * 10) + 1):
                    a = -math.pi / 2 + step / (end_angle * 10) * end_angle
                    pts.append((cx + int(math.cos(a) * radius), cy + int(math.sin(a) * radius)))
                if len(pts) >= 3:
                    pygame.draw.polygon(surface, UI_ACCENT, pts)
        else:
            pygame.draw.circle(surface, UI_ACCENT, (cx, cy), radius)
        pygame.draw.circle(surface, WHITE, (cx, cy), radius, 2)
        self._init_fonts()
        q_txt = self.font_small.render("Q", True, WHITE)
        surface.blit(q_txt, (cx - q_txt.get_width() // 2, cy - q_txt.get_height() // 2))

    def draw(self, surface, player, time_remaining, city_name, level_num, signal_level=0.8,
             install_points=None, camera=None, exit_rect=None):
        strip = pygame.Surface((WIDTH, self.STRIP_H), pygame.SRCALPHA)
        strip.fill((0x1A, 0x1A, 0x2E, 204))
        surface.blit(strip, (0, 0))
        self._draw_health(surface, player.health)
        self._draw_signal_bars(surface, signal_level)
        self._draw_score(surface)
        if time_remaining is not None:
            self._draw_time(surface, time_remaining)
        self._draw_lives(surface, player.lives)
        self._draw_portrait(surface, player.character)
        if time_remaining is not None:                                      # con el jefe, el centro es de su barra
            self._draw_city_level(surface, city_name, level_num)
        self._draw_special_cooldown(surface, player.character.special_cooldown,
                                     player.character.special_cooldown_max)
        if install_points and camera is not None:
            self._draw_waypoint(surface, player, install_points, camera, exit_rect)
        if player.combo_count >= 2:
            self._draw_combo(surface, player.combo_count)

    def _draw_health(self, surface, health):
        bx, by, bw, bh = 72, 58, 150, 14
        frac = max(0.0, min(1.0, health / 100))
        color = SIGNAL_GOOD if frac > 0.5 else YELLOW if frac > 0.25 else SIGNAL_BAD
        pygame.draw.rect(surface, (40, 40, 50), (bx, by, bw, bh), border_radius=4)
        if frac > 0:
            pygame.draw.rect(surface, color, (bx, by, int(bw * frac), bh), border_radius=4)
        pygame.draw.rect(surface, self.TEXT, (bx, by, bw, bh), 1, border_radius=4)

    def _draw_waypoint(self, surface, player, install_points, camera, exit_rect=None):
        # Flecha hacia el InstallPoint pendiente más cercano; sin pendientes, hacia la salida.
        targets = [(ip.x, ip.y) for ip in install_points if not getattr(ip, 'completed', False)]
        if not targets and exit_rect:
            targets = [exit_rect.center]
        if not targets:
            return
        near_x, near_y = min(targets, key=lambda p: (p[0] - player.x) ** 2 + (p[1] - player.y) ** 2)
        # Convertir a coords de pantalla
        cam_x = getattr(camera, 'x', 0)
        cam_y = getattr(camera, 'y', 0)
        tx_screen = near_x - cam_x
        ty_screen = near_y - cam_y
        # Solo mostrar la flecha si el objetivo está fuera del viewport visible (~80% del frame)
        margin = 80
        leaving = all(ip.completed for ip in install_points)
        side = 20 if leaving else margin                                    # la puerta está pegada al borde del nivel
        if side < tx_screen < WIDTH - side and margin < ty_screen < HEIGHT - margin:
            return
        cx, cy = WIDTH / 2, HEIGHT / 2
        dx = tx_screen - cx
        dy = ty_screen - cy
        ang = math.atan2(dy, dx)
        edge_x = cx + math.cos(ang) * (WIDTH / 2 - 60)
        edge_y = max(self.STRIP_H + 30, cy + math.sin(ang) * (HEIGHT / 2 - 60))
        edge_x, edge_y = max(70, min(WIDTH - 70, edge_x)), max(self.STRIP_H + 60, min(HEIGHT - 60, edge_y))
        push = 0 if Motion.reduced else 3 * math.sin(pygame.time.get_ticks() / 200)
        at = lambda r, a: (edge_x + r * math.cos(ang + a), edge_y + r * math.sin(ang + a))
        for c, g in ((INK, 5), (CREAM, 0)):                                 # punta clara con tinta, y dentro qué hay allá
            pygame.draw.polygon(surface, c, [at(50 + push + g * 1.5, 0), at(33 + push + g, 0.5 + g * 0.02), at(33 + push + g, -0.5 - g * 0.02)])
        pygame.draw.circle(surface, INK, (edge_x, edge_y), 31)
        pygame.draw.circle(surface, SIGNAL_GOOD if leaving else (214, 120, 255), (edge_x, edge_y), 28)
        pygame.draw.circle(surface, (44, 46, 74), (edge_x, edge_y), 24)
        icon = _cached(("way_icon", leaving, t("exit")), lambda: pygame.transform.smoothscale(
            exit_door(True).subsurface((10, 32, 80, 94)) if leaving else mast_art(False, 1).subsurface((8, 2, 48, 82)), (34, 40) if leaving else (24, 41)))
        surface.blit(icon, icon.get_rect(center=(edge_x, edge_y)))

    def _draw_combo(self, surface, combo_count):
        self._init_fonts()
        txt = self.font_medium.render(f"x{combo_count} {t('combo')}", True, (255, 220, 80))
        put(surface, txt, (WIDTH // 2 - txt.get_width() // 2, 64))


# ---- kit de pantallas: el mismo lenguaje del juego (tinta, filo claro, bruma) -------
_MENU_CAM = Camera(WIDTH, HEIGHT)
AMBER = (255, 190, 70)        # lo elegido: el color de la fibra
CREAM = (255, 244, 224)
MUTED = (186, 190, 210)


def write(surface, text, size, color, x, y, align=0.0, max_w=WIDTH):
    """Texto con el borde superior en y; align 0 izquierda, 0.5 centro, 1 derecha."""
    txt = fit_text(text, size, color, max_w)
    return put(surface, txt, (x - int(txt.get_width() * align), y))


def headline(surface, text, size, color, x, y, align=0.0, max_w=WIDTH):
    """Rótulo grande con contorno de tinta, como los sprites."""
    def make():
        big = get_font(size * SS).render(text, True, color)
        k = min(1.0, max_w * SS / big.get_width())
        rise = round(big.rise * k / SS)
        big = pygame.transform.smoothscale(big, (int(big.get_width() * k), int(big.get_height() * k)))
        return ink_sprite(lambda s: s.blit(big, (5 * SS, 5 * SS)), big.get_width() // SS + 10, big.get_height() // SS + 10,
                          weight=3, halo=False), rise
    spr, rise = _cached(("headline", text, size, color, max_w), make)
    return surface.blit(spr, (x - int(spr.get_width() * align), y - rise))


def plate(surface, rect, lip=(112, 116, 146), alpha=230):
    """Placa oscura con tinta y filo claro arriba: una losa del juego, pero para leer."""
    def make():
        s = pygame.Surface(rect[2:], pygame.SRCALPHA)
        s.fill((*INK, alpha))
        pygame.draw.rect(s, INK, (0, 0, rect[2], rect[3]), 2)
        pygame.draw.rect(s, lip, (2, 2, rect[2] - 4, 3))
        return s.convert_alpha()
    surface.blit(_cached(("plate", rect[2], rect[3], lip, alpha), make), rect[:2])


def menu_list(surface, items, selected, x, y, w, step=54, size=36, panel=True):
    """Lista de opciones; la elegida es una banda color fibra con texto de tinta."""
    if panel:
        plate(surface, (x, y, w, step * len(items) + 16))
    for i, text in enumerate(items):
        oy = y + 10 + i * step
        if i == selected:
            pygame.draw.rect(surface, INK, (x - 10, oy, w + 20, step - 4))
            pygame.draw.rect(surface, AMBER, (x - 8, oy + 2, w + 16, step - 8))
            pygame.draw.rect(surface, (255, 232, 170), (x - 8, oy + 2, w + 16, 3))
            pygame.draw.polygon(surface, INK, [(x + 6, oy + step // 2 - 11), (x + 18, oy + step // 2 - 2), (x + 6, oy + step // 2 + 7)])
        write(surface, text, size, INK if i == selected else HUD.TEXT, x + 32, oy + step // 2 - 2 - size // 3, max_w=w - 44)


def backdrop(surface, shade=0, city=None):
    """La ciudad en curso detrás de cualquier pantalla, con un velo de tinta opcional."""
    idx = CityArt.current().idx if city is None else city
    bg = _cached(("backdrop", idx), lambda: ParallaxBackground(idx))
    _MENU_CAM.x, _MENU_CAM.y = 900, 290
    bg.draw(surface, _MENU_CAM, wait=False)
    art = CityArt.get(idx)
    FX.ambient(surface, _MENU_CAM, art)
    if shade:
        veil = _cached(("ink_veil",), lambda: _flat(INK))
        veil.set_alpha(shade)
        surface.blit(veil, (0, 0))
    return art


def hero(cls, scale=2.2, state=AnimState.IDLE, frame=0, locked=False):
    """Personaje en grande. Bloqueado = solo su silueta."""
    art = CityArt.current()

    def make():
        c = cls()
        c.anim_state, c.anim_frame = state, frame
        spr = ink_sprite(c._paint, 80, 96, art.look["light"], out=scale)
        if locked:
            spr.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MULT)
            spr.fill((58, 62, 96, 0), special_flags=pygame.BLEND_RGBA_ADD)
        return spr
    return _cached(("hero", cls, art.idx, scale, state, frame, locked), make)


def stand(surface, spr, scale, x, y):
    """Copia un sprite de personaje con las botas en (x, y)."""
    surface.blit(spr, (x - int(40 * scale), y - int(83 * scale)))


def beam(w, h, angle=0):
    """Viga de celosía grande para que posen los personajes."""
    art = CityArt.current()

    def make():
        s = _tex_surf("steel", (92, 96, 118), art.look, w, h).convert_alpha()
        n = max(1, round(w / h / 1.1))
        for i in range(n):
            a, b = i * w / n, (i + 1) * w / n
            for y0, y1 in ((10, h - 6), (h - 6, 10)):
                pygame.draw.line(s, INK, (a, y0), (b, y1), 8)
                pygame.draw.line(s, (132, 138, 164), (a, y0), (b, y1), 4)
        for i in range(n + 1):
            pygame.draw.circle(s, INK, (i * w / n, h - 7), 6)
            pygame.draw.circle(s, (196, 200, 214), (i * w / n, h - 7), 3)
        _edge(s, art)
        return pygame.transform.rotozoom(s, angle, 1).convert_alpha() if angle else s
    return _cached(("beam", art.idx, w, h, angle), make)


def fiber(surface, p, q, thick=12):
    """Cable de fibra grande entre dos puntos, con su paquete de luz."""
    x0, y0 = min(p[0], q[0]) - 12, min(p[1], q[1]) - 12

    def make():
        w, h = abs(q[0] - p[0]) + 24, abs(q[1] - p[1]) + 24
        s = pygame.Surface((w * 2, h * 2), pygame.SRCALPHA)
        a, b = ((p[0] - x0) * 2, (p[1] - y0) * 2), ((q[0] - x0) * 2, (q[1] - y0) * 2)
        for c, t2, dy in ((INK, thick + 5, 0), ((255, 150, 20), thick, 0), ((255, 226, 130), thick * 0.3, -thick * 0.3)):
            PEN._thick(s, c, (a[0], a[1] + dy), (b[0], b[1] + dy), t2 * 2)
        return pygame.transform.smoothscale(s, (w, h)).convert_alpha()
    surface.blit(_cached(("fiber", p, q, thick), make), (x0, y0))
    k = 0.5 if Motion.reduced else pygame.time.get_ticks() / 3200.0 % 1
    x, y = p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k
    surface.blit(_cached(("fiber_glow",), lambda: _glow(44, (130, 76, 14), 1.8)), (x - 44, y - 44), special_flags=pygame.BLEND_RGB_ADD)
    pygame.draw.circle(surface, WHITE, (x, y), thick // 2)


def exit_door(is_open):
    """Puerta de la azotea con letrero; 100x130 con la base en y=124."""
    def paint(s):
        PEN.rect(s, (150, 146, 156), (16, 38, 68, 86))
        PEN.rect(s, (240, 236, 226) if is_open else (176, 176, 188), (20, 42, 60, 82))
        PEN.rect(s, INK, (24, 46, 52, 78))
        if is_open:
            PEN.rect(s, (255, 226, 150), (27, 49, 46, 75))
            PEN.polygon(s, (0, 190, 100), [(27, 49), (42, 57), (42, 124), (27, 124)])
            PEN.circle(s, CREAM, (38, 90), 2)
            PEN.polygon(s, (232, 190, 110), [(42, 124), (73, 124), (73, 104)])
        else:
            PEN.rect(s, (104, 108, 130), (27, 49, 46, 75))
            PEN.rect(s, (74, 78, 98), (33, 56, 34, 24))
            PEN.circle(s, CREAM, (67, 90), 2.5)
        PEN.rect(s, CREAM, (14, 119, 72, 5))                                # umbral claro: separa la puerta de la losa
        PEN.rect(s, INK, (8, 12, 84, 26))
        PEN.rect(s, SIGNAL_GOOD if is_open else (150, 154, 176), (10, 14, 80, 22))
        txt = fit_text(t("exit"), (23 if current_language == "PT" else 25) * SS, INK, 72 * SS)
        s.blit(txt, txt.get_rect(center=(50 * SS, 25.5 * SS)))
    return _cached(("exit", is_open, t("exit")), lambda: ink_sprite(paint, 100, 130))


def swap_icon(surface, x, y, k=1.0):
    """Dos flechas encontradas: izquierda es derecha."""
    for dy, d in ((-6, 1), (6, -1)):
        pts = [(x - 13 * d * k, y + (dy - 2) * k), (x + 3 * d * k, y + (dy - 2) * k), (x + 3 * d * k, y + (dy - 6) * k), (x + 14 * d * k, y + dy * k),
               (x + 3 * d * k, y + (dy + 6) * k), (x + 3 * d * k, y + (dy + 2) * k), (x - 13 * d * k, y + (dy + 2) * k)]
        pygame.draw.polygon(surface, INK, pts)


def padlock(surface, x, y, color=MUTED):
    pygame.draw.arc(surface, color, (x - 13, y - 24, 26, 34), 0, math.pi, 5)
    pygame.draw.rect(surface, color, (x - 18, y - 6, 36, 28), border_radius=4)
    pygame.draw.circle(surface, INK, (x, y + 5), 4)
    pygame.draw.rect(surface, INK, (x - 2, y + 6, 4, 9))


def mast_art(completed, scale=2.2):
    return _cached(("mast_big", completed, scale), lambda: ink_sprite(lambda s: InstallPoint._mast(s, completed), 64, 84, out=scale))


def star(surface, x, y, r, lit):
    pts = lambda k: [(x + math.cos(-math.pi / 2 + i * math.pi / 5) * k * (1 if i % 2 == 0 else 0.45),
                      y + math.sin(-math.pi / 2 + i * math.pi / 5) * k * (1 if i % 2 == 0 else 0.45)) for i in range(10)]
    pygame.draw.polygon(surface, INK, pts(r + 5))
    pygame.draw.polygon(surface, AMBER if lit else (70, 74, 100), pts(r))
    if lit:
        pygame.draw.polygon(surface, (255, 236, 180), [(a, b - r * 0.08) for a, b in pts(r * 0.5)])


# ============================================================
# SECTION 17: CUTSCENE MANAGER
# ============================================================
CUTSCENE_DIALOGS = {
    "EN": {
        0: [
            ("Rico", "Monterrey... 40 degrees and rising. Time to install antennas."),
            ("Rico", "The Tolmox crew is already around. We have to be quick."),
        ],
        1: [
            ("Rico", "Mexico City. Smog, traffic and impatient customers."),
            ("Vero", "My data says Megacobre rules this area. Time to change that."),
        ],
        2: [
            ("Rico", "Guadalajara! Land of tequila and... surveillance drones?"),
            ("Rico", "This gets more interesting every day."),
        ],
        3: [
            ("Rico", "Rio de Janeiro! Vertical installs up in the favelas."),
            ("Rico", "Tropical rain won't stop us."),
            ("Vero", "Watch out for Escuro, they are strong here."),
        ],
        4: [
            ("Rico", "São Paulo, the city that never sleeps. Skyscrapers as far as you can see."),
            ("Vero", "My sources say Escuro has a regional boss on level 15."),
            ("Rico", "All right, let's do it."),
        ],
        5: [
            ("Rico", "Dallas, Texas. The heat and Big Telco, a double challenge."),
            ("Aurelio", "Bah, I've worked in worse conditions."),
        ],
        6: [
            ("Rico", "Bogotá, 2,600 meters up. The air is thin here."),
            ("Vero", "Altitude affects signal propagation. Careful."),
        ],
        7: [
            ("Rico", "Buenos Aires! Wind, tango and the Obelisk."),
            ("Rico", "The wind is going to make installs harder."),
        ],
        8: [
            ("Rico", "Miami! Sun, beach and... hurricanes?"),
            ("Vero", "Level 27 has a hurricane warning. Get everything ready."),
            ("Rico", "Great, just what I needed."),
        ],
        9: [
            ("Rico", "This is it. The final battle for the spectrum."),
            ("Vero", "The Lord of Spectrum controls everything from here."),
            ("Rico", "Let's give it all we've got. For the WISPs!"),
        ],
    },
    "ES": {
        0: [
            ("Rico", "Monterrey... 40 grados y subiendo. Hora de instalar antenas."),
            ("Rico", "Los de Tolmox ya andan por aquí. Hay que ser rápidos."),
        ],
        1: [
            ("Rico", "Ciudad de México. Smog, tráfico y clientes impacientes."),
            ("Vero", "Según mis datos, Megacobre domina esta zona. Hora de cambiar eso."),
        ],
        2: [
            ("Rico", "¡Guadalajara! Tierra del tequila y... ¿drones de vigilancia?"),
            ("Rico", "Esto se pone más interesante cada día."),
        ],
        3: [
            ("Rico", "¡Río de Janeiro! Instalaciones verticales en las favelas."),
            ("Rico", "La lluvia tropical no nos detiene."),
            ("Vero", "Cuidado con Escuro, son fuertes aquí."),
        ],
        4: [
            ("Rico", "São Paulo, la ciudad que nunca duerme. Rascacielos hasta donde alcanza la vista."),
            ("Vero", "Mis fuentes dicen que Escuro tiene un jefe regional en el nivel 15."),
            ("Rico", "Pues va, a darle."),
        ],
        5: [
            ("Rico", "Dallas, Texas. El calor y Big Telco, doble reto."),
            ("Aurelio", "Bah, he trabajado en peores condiciones."),
        ],
        6: [
            ("Rico", "Bogotá, 2600 metros de altitud. El aire está delgado aquí."),
            ("Vero", "La altitud afecta la propagación de señal. Cuidado."),
        ],
        7: [
            ("Rico", "¡Buenos Aires! Viento, tango y el Obelisco."),
            ("Rico", "El viento va a complicar las instalaciones."),
        ],
        8: [
            ("Rico", "¡Miami! Sol, playa y... ¿huracanes?"),
            ("Vero", "El nivel 27 tiene alerta de huracán. Preparen todo."),
            ("Rico", "Genial, justo lo que necesitaba."),
        ],
        9: [
            ("Rico", "Esto es. La batalla final por el espectro."),
            ("Vero", "El Señor del Espectro controla todo desde aquí."),
            ("Rico", "Vamos a darle con todo. ¡Por los WISPs!"),
        ],
    },
    "PT": {
        0: [
            ("Rico", "Monterrey... 40 graus e subindo. Hora de instalar antenas."),
            ("Rico", "O pessoal da Tolmox já está por aqui. Temos que ser rápidos."),
        ],
        1: [
            ("Rico", "Cidade do México. Poluição, trânsito e clientes impacientes."),
            ("Vero", "Segundo meus dados, a Megacobre domina esta área. Hora de mudar isso."),
        ],
        2: [
            ("Rico", "Guadalajara! Terra da tequila e... drones de vigilância?"),
            ("Rico", "Isto fica mais interessante a cada dia."),
        ],
        3: [
            ("Rico", "Rio de Janeiro! Instalações verticais nas favelas."),
            ("Rico", "A chuva tropical não nos detém."),
            ("Vero", "Cuidado com a Escuro, eles são fortes aqui."),
        ],
        4: [
            ("Rico", "São Paulo, a cidade que nunca dorme. Arranha-céus até onde a vista alcança."),
            ("Vero", "Minhas fontes dizem que a Escuro tem um chefe regional no nível 15."),
            ("Rico", "Então vamos nessa."),
        ],
        5: [
            ("Rico", "Dallas, Texas. O calor e a Big Telco, desafio duplo."),
            ("Aurelio", "Bah, já trabalhei em condições piores."),
        ],
        6: [
            ("Rico", "Bogotá, 2600 metros de altitude. O ar é rarefeito aqui."),
            ("Vero", "A altitude afeta a propagação do sinal. Cuidado."),
        ],
        7: [
            ("Rico", "Buenos Aires! Vento, tango e o Obelisco."),
            ("Rico", "O vento vai complicar as instalações."),
        ],
        8: [
            ("Rico", "Miami! Sol, praia e... furacões?"),
            ("Vero", "O nível 27 tem alerta de furacão. Preparem tudo."),
            ("Rico", "Ótimo, era só o que faltava."),
        ],
        9: [
            ("Rico", "É isso. A batalha final pelo espectro."),
            ("Vero", "O Senhor do Espectro controla tudo daqui."),
            ("Rico", "Vamos com tudo. Pelos WISPs!"),
        ],
    },
}


class CutsceneManager:
    """Plays story cutscenes between cities with typewriter text."""

    def __init__(self):
        self.active = False
        self.panels = []
        self.current_panel = 0
        self.char_index = 0
        self.char_timer = 0.0
        self.char_speed = 0.03
        self.panel_timer = 0.0
        self.panel_duration = 3.0
        self.text_complete = False
        self.city_idx = 0
        self.font_large = None
        self.font_medium = None

    def start(self, city_idx):
        self.active = True
        self.city_idx = city_idx
        self.panels = CUTSCENE_DIALOGS[current_language].get(city_idx, [("Rico", "...")])
        self.current_panel = 0
        self.char_index = 0
        self.char_timer = 0.0
        self.panel_timer = 0.0
        self.text_complete = False

    def skip(self):
        if not self.text_complete:
            self.text_complete = True
            speaker, text = self.panels[self.current_panel]
            self.char_index = len(text)
        else:
            self.current_panel += 1
            if self.current_panel >= len(self.panels):
                self.active = False
                return True
            self.char_index = 0
            self.char_timer = 0.0
            self.panel_timer = 0.0
            self.text_complete = False
        return False

    def update(self, dt):
        if not self.active or self.current_panel >= len(self.panels):
            self.active = False
            return
        speaker, text = self.panels[self.current_panel]
        if not self.text_complete:
            self.char_timer += dt
            if self.char_timer >= self.char_speed:
                self.char_timer = 0.0
                self.char_index += 1
                if self.char_index >= len(text):
                    self.char_index = len(text)
                    self.text_complete = True
        else:
            self.panel_timer += dt
            if self.panel_timer >= self.panel_duration:
                self.current_panel += 1
                if self.current_panel >= len(self.panels):
                    self.active = False
                    return
                self.char_index = 0
                self.char_timer = 0.0
                self.panel_timer = 0.0
                self.text_complete = False

    def draw(self, surface):
        if not self.active or self.current_panel >= len(self.panels):
            return
        if self.font_large is None:
            self.font_large = get_font(40)
            self.font_medium = get_font(28)
        city = CITY_DATA.get(self.city_idx, CITY_DATA[0])
        backdrop(surface, 40, self.city_idx)
        speaker, text = self.panels[self.current_panel]
        panel_w = 860
        panel_h = 180
        panel_x = WIDTH // 2 - panel_w // 2
        panel_y = HEIGHT - panel_h - 64
        plate(surface, (panel_x, panel_y, panel_w, panel_h))
        portrait_x = panel_x + 20
        portrait_size = 150
        who = {"Vero": Vero, "Aurelio": DonAurelio}.get(speaker, Rico)
        spr = hero(who, 3)                                                  # de medio cuerpo, asomado sobre la placa
        surface.blit(spr, (portrait_x + portrait_size // 2 - 120, panel_y + panel_h - 212), (0, 0, 240, 210))
        name_text = self.font_large.render(speaker, True, AMBER)
        put(surface, name_text, (portrait_x + portrait_size + 15, panel_y + 18))
        visible_text = text[:self.char_index]
        words = visible_text.split(' ')
        line = ""
        lines = []
        max_line_w = panel_w - portrait_size - 60
        for word in words:
            test = line + (" " if line else "") + word
            test_surf = self.font_medium.render(test, True, WHITE)
            if test_surf.get_width() > max_line_w and line:
                lines.append(line)
                line = word
            else:
                line = test
        if line:
            lines.append(line)
        text_x = portrait_x + portrait_size + 15
        text_y = panel_y + 55
        for li, ln in enumerate(lines):
            ln_surf = self.font_medium.render(ln, True, WHITE)
            put(surface, ln_surf, (text_x, text_y + li * 28))
        if not self.text_complete:
            cursor_x = text_x
            if lines:
                last_line_surf = self.font_medium.render(lines[-1], True, WHITE)
                cursor_x = text_x + last_line_surf.get_width() + 2
            cursor_y = text_y + (len(lines) - 1) * 28 if lines else text_y
            if int(time.time() * 3) % 2 == 0:
                pygame.draw.rect(surface, WHITE, (cursor_x, cursor_y, 2, 22))
        draw_hint(surface, t("skip"), HEIGHT - 32)
        headline(surface, t(city["name_key"]), 72, CREAM, WIDTH // 2, 34, 0.5)


# ============================================================
# SECTION 18: PROGRESSION SYSTEM
# ============================================================
ACHIEVEMENTS = {
    "rf_wizard": {"name": "RF Wizard", "desc": "10 EXCELLENT installs in a row", "count": 10},
    "speed_runner": {"name": "Speed Runner", "desc": "Complete a level under time bonus", "count": 1},
    "no_damage": {"name": "No Damage", "desc": "Complete a level without taking damage", "count": 1},
    "jammer_hunter": {"name": "Jammer Hunter", "desc": "Destroy 50 jammers", "count": 50},
    "cable_master": {"name": "Cable Master", "desc": "Swing on 100 cables", "count": 100},
    "all_cities": {"name": "World Tour", "desc": "Complete all 10 cities", "count": 10},
}


class ProgressionManager:
    """Tracks character unlocks, completed levels, scores, achievements."""

    def __init__(self):
        self.unlocked_characters = ["Rico"]
        self.completed_levels = {}
        self.hi_scores = {}
        self.achievements = {k: 0 for k in ACHIEVEMENTS}
        self.achieved = set()
        self.excellent_streak = 0
        self.total_jammers = 0
        self.total_cables = 0

    def is_unlocked(self, char_name):
        return char_name in self.unlocked_characters

    def unlock_character(self, char_name):
        if char_name not in self.unlocked_characters:
            self.unlocked_characters.append(char_name)
            return True
        return False

    def complete_level(self, level_num, score, no_damage=False, under_time=False):
        self.completed_levels[level_num] = max(self.completed_levels.get(level_num, 0), score)
        self.hi_scores[level_num] = max(self.hi_scores.get(level_num, 0), score)
        if level_num >= 6 and "Ing. Vero" not in self.unlocked_characters:
            self.unlock_character("Ing. Vero")
        if level_num >= 15 and "Don Aurelio" not in self.unlocked_characters:
            self.unlock_character("Don Aurelio")
        if level_num >= 30 and "MorXel" not in self.unlocked_characters:
            self.unlock_character("MorXel")
        if no_damage:
            self.achievements["no_damage"] = max(self.achievements["no_damage"], 1)
            if self.achievements["no_damage"] >= ACHIEVEMENTS["no_damage"]["count"]:
                self.achieved.add("no_damage")
        if under_time:
            self.achievements["speed_runner"] = max(self.achievements["speed_runner"], 1)
            if self.achievements["speed_runner"] >= ACHIEVEMENTS["speed_runner"]["count"]:
                self.achieved.add("speed_runner")
        cities_done = set()
        for lv in self.completed_levels:
            cities_done.add(get_city_for_level(lv))
        self.achievements["all_cities"] = len(cities_done)
        if len(cities_done) >= 10:
            self.achieved.add("all_cities")
        stars = 1
        if score >= INSTALL_EXCELLENT * 2:
            stars = 3
        elif score >= INSTALL_EXCELLENT:
            stars = 2
        return stars

    def record_excellent(self):
        self.excellent_streak += 1
        self.achievements["rf_wizard"] = max(self.achievements["rf_wizard"], self.excellent_streak)
        if self.excellent_streak >= ACHIEVEMENTS["rf_wizard"]["count"]:
            self.achieved.add("rf_wizard")

    def record_not_excellent(self):
        self.excellent_streak = 0

    def record_jammer_kill(self):
        self.total_jammers += 1
        self.achievements["jammer_hunter"] = self.total_jammers
        if self.total_jammers >= ACHIEVEMENTS["jammer_hunter"]["count"]:
            self.achieved.add("jammer_hunter")

    def record_cable_swing(self):
        self.total_cables += 1
        self.achievements["cable_master"] = self.total_cables
        if self.total_cables >= ACHIEVEMENTS["cable_master"]["count"]:
            self.achieved.add("cable_master")

    def get_hi_score(self, level_num):
        return self.hi_scores.get(level_num, 0)

    def get_max_level(self):
        if not self.completed_levels:
            return 1
        return max(self.completed_levels.keys()) + 1

    def to_dict(self):
        return {
            "unlocked_characters": self.unlocked_characters,
            "completed_levels": {str(k): v for k, v in self.completed_levels.items()},
            "hi_scores": {str(k): v for k, v in self.hi_scores.items()},
            "achievements": self.achievements,
            "achieved": list(self.achieved),
            "total_jammers": self.total_jammers,
            "total_cables": self.total_cables,
            "excellent_streak": self.excellent_streak,
        }

    def from_dict(self, data):
        # Campo ausente = valor inicial; campo con tipo o rango imposible = excepción
        def levels(key):
            out = {int(k): int(v) for k, v in data.get(key, {}).items()}
            if any(not 1 <= k <= 30 for k in out):
                raise ValueError(key)
            return out
        self.unlocked_characters = [c for c in CHARACTER_CLASSES
                                    if c == "Rico" or c in data.get("unlocked_characters", [])]
        self.completed_levels = levels("completed_levels")
        self.hi_scores = levels("hi_scores")
        self.achievements = {k: int(data.get("achievements", {}).get(k, 0)) for k in ACHIEVEMENTS}
        self.achieved = set(data.get("achieved", [])) & set(ACHIEVEMENTS)
        self.total_jammers = int(data.get("total_jammers", 0))
        self.total_cables = int(data.get("total_cables", 0))
        self.excellent_streak = int(data.get("excellent_streak", 0))


# ============================================================
# SECTION 19: SCREENS
# ============================================================
class BootScreen:
    """Green monospace boot text on black background."""

    BOOT_LINES = {
        "EN": [
            "========================================",
            "  BAND//WIDTH  v2.7.0",
            "  A WISP Telecom Platformer Runner",
            "========================================",
            "  (c) 2026 BAND//WIDTH",
            "  Para WISPA, WISPMX & ABRINT",
            "  Inspired by every WISP tech who",
            "  climbs towers to connect the world.",
            "========================================",
            "",
            "INITIALIZING SPECTRUM ANALYZER...",
            "LOADING FREQUENCY TABLES...",
            "CALIBRATING RF MODULE...",
            "CHECKING ANTENNA ARRAY... OK",
            "LOADING CITY DATABASE... 10 CITIES FOUND",
            "CONNECTING TO WISP NETWORK... LINKED",
            "BAND//WIDTH ENGINE READY",
            "PRESS ENTER TO START",
        ],
        "ES": [
            "========================================",
            "  BAND//WIDTH  v2.7.0",
            "  Un juego de plataformas y telecom WISP",
            "========================================",
            "  (c) 2026 BAND//WIDTH",
            "  Para WISPA, WISPMX & ABRINT",
            "  Inspirado en cada técnico WISP que",
            "  sube torres para conectar al mundo.",
            "========================================",
            "",
            "INICIANDO ANALIZADOR DE ESPECTRO...",
            "CARGANDO TABLAS DE FRECUENCIA...",
            "CALIBRANDO MÓDULO RF...",
            "REVISANDO ARREGLO DE ANTENAS... OK",
            "CARGANDO CIUDADES... 10 ENCONTRADAS",
            "CONECTANDO A LA RED WISP... ENLAZADO",
            "MOTOR BAND//WIDTH LISTO",
            "PRESIONA ENTER PARA INICIAR",
        ],
        "PT": [
            "========================================",
            "  BAND//WIDTH  v2.7.0",
            "  Um jogo de plataforma e telecom WISP",
            "========================================",
            "  (c) 2026 BAND//WIDTH",
            "  Para WISPA, WISPMX & ABRINT",
            "  Inspirado em cada técnico WISP que",
            "  sobe torres para conectar o mundo.",
            "========================================",
            "",
            "INICIANDO ANALISADOR DE ESPECTRO...",
            "CARREGANDO TABELAS DE FREQUÊNCIA...",
            "CALIBRANDO MÓDULO RF...",
            "VERIFICANDO CONJUNTO DE ANTENAS... OK",
            "CARREGANDO CIDADES... 10 ENCONTRADAS",
            "CONECTANDO À REDE WISP... CONECTADO",
            "MOTOR BAND//WIDTH PRONTO",
            "PRESSIONE ENTER PARA INICIAR",
        ],
    }

    def __init__(self):
        self.current_line = 0
        self.char_index = 0
        self.line_timer = 0.0
        self.char_speed = 0.02
        self.line_delay = 0.4
        self.line_pause = 0.0
        self.done = False
        self.cursor_blink = 0.0
        self.font = None
        self.lines_shown = []

    def update(self, dt):
        if self.done:
            return
        if self.font is None:
            self.font = get_font(28)
        if self.line_pause > 0:
            self.line_pause -= dt
            return
        if self.current_line >= len(self.BOOT_LINES[current_language]):
            self.line_timer += dt
            if self.line_timer > 1.5:
                self.done = True
            return
        self.line_timer += dt
        self.cursor_blink += dt
        current_text = self.BOOT_LINES[current_language][self.current_line]
        if self.line_timer >= self.char_speed:
            self.line_timer = 0.0
            self.char_index += 1
            if self.char_index >= len(current_text):
                if self.current_line < len(self.lines_shown):
                    self.lines_shown[self.current_line] = current_text
                else:
                    self.lines_shown.append(current_text)
                self.current_line += 1
                self.char_index = 0
                self.line_pause = self.line_delay

    def draw(self, surface):
        surface.fill(BLACK)
        if self.font is None:
            self.font = get_font(28)
        y = 80
        green = (0, 220, 80)
        for i, line_text in enumerate(self.lines_shown):
            txt_surf = self.font.render(f"> {line_text}", True, green)
            put(surface, txt_surf, (60, y + i * 32))
        if self.current_line < len(self.BOOT_LINES[current_language]):
            partial = self.BOOT_LINES[current_language][self.current_line][:self.char_index]
            txt_surf = self.font.render(f"> {partial}", True, green)
            line_y = y + len(self.lines_shown) * 32
            put(surface, txt_surf, (60, line_y))
            if int(self.cursor_blink * 3) % 2 == 0:
                cx = 60 + txt_surf.get_width() + 2
                pygame.draw.rect(surface, green, (cx, line_y, 10, 22))
        skip = get_font(28).render(t("boot_skip"), True, WHITE)
        put(surface, skip, (WIDTH - skip.get_width() - 30, HEIGHT - 45))


class LanguageSelectScreen:
    """Language selection: English, Espanol, Portugues."""

    LANGS = [
        ("EN", "English"),
        ("ES", "Español"),
        ("PT", "Português"),
    ]

    def __init__(self):
        self.selected = 0
        self.font_large = None
        self.font_medium = None

    def handle_input(self, key):
        if key == pygame.K_UP:
            self.selected = (self.selected - 1) % 3
        elif key == pygame.K_DOWN:
            self.selected = (self.selected + 1) % 3
        elif key == pygame.K_RETURN:
            return self.LANGS[self.selected][0]
        return None

    def handle_mouse(self, mx, my, clicked):
        for i in range(3):
            rx = WIDTH // 2 - 150
            ry = 250 + i * 100
            if rx <= mx <= rx + 300 and ry <= my <= ry + 70:
                self.selected = i
                if clicked:
                    return self.LANGS[i][0]
        return None

    def draw(self, surface):
        backdrop(surface, 60)
        headline(surface, t("language_select"), 58, CREAM, WIDTH // 2, 130, 0.5)
        for i, (code, name) in enumerate(self.LANGS):
            rx, ry = WIDTH // 2 - 150, 250 + i * 100
            if i == self.selected:
                pygame.draw.rect(surface, INK, (rx - 10, ry - 2, 320, 74))
                pygame.draw.rect(surface, AMBER, (rx - 8, ry, 316, 70))
                pygame.draw.rect(surface, (255, 232, 170), (rx - 8, ry, 316, 3))
            else:
                plate(surface, (rx, ry, 300, 70))
            pygame.draw.rect(surface, INK, (rx + 16, ry + 14, 64, 43))
            pygame.draw.rect(surface, AMBER, (rx + 16, ry + 14, 64, 43), 2)
            write(surface, code, 36, AMBER, rx + 48, ry + 24, 0.5)
            write(surface, name, 38, INK if i == self.selected else HUD.TEXT, rx + 98, ry + 23)


class MainMenuScreen:
    """Main menu with animated background and easter egg input."""

    CODES = ("WISPA", "MICHELADA", "CAMBALACHE")

    def __init__(self):
        self.selected = 0
        self.options = ["start", "select_char", "options", "quit"]
        self.easter_buffer = ""
        self.easter_found = set()
        self.flash_timer = 0.0
        self.flash_msg = ""
        self.has_save = False
        self.confirm_new = False

    def set_has_save(self, val):
        self.has_save = val
        if val and "continue_game" not in self.options:
            self.options = ["continue_game", "start", "select_char", "options", "quit"]

    def code_wants(self, letter):
        """La letra sigue un código a medio escribir (dos letras o más puestas): es del código, no un atajo."""
        typed = self.easter_buffer + letter
        return any(typed.endswith(code[:n]) for code in self.CODES for n in range(3, len(code) + 1))

    def handle_input(self, key):
        confirmed, self.confirm_new = self.confirm_new, False  # cualquier otra tecla cancela
        if key == pygame.K_UP:
            self.selected = (self.selected - 1) % len(self.options)
        elif key == pygame.K_DOWN:
            self.selected = (self.selected + 1) % len(self.options)
        elif key == pygame.K_RETURN:
            if self.options[self.selected] == "start" and self.has_save and not confirmed:
                self.confirm_new = True
                return None
            return self.options[self.selected]
        else:
            char = pygame.key.name(key).upper()
            if len(char) == 1 and char.isalpha():
                self.easter_buffer += char
                if len(self.easter_buffer) > 10:
                    self.easter_buffer = self.easter_buffer[-10:]
                for code in self.CODES:
                    if code in self.easter_buffer:
                        self.easter_found ^= {code}  # escribirlo otra vez lo apaga
                        self.flash_msg = f"{code}: " + (
                            t("code_" + code.lower()) if code in self.easter_found else t("opt_off"))
                        self.flash_timer = 3.0
                        self.easter_buffer = ""
        return None

    def update(self, dt):
        if self.flash_timer > 0:
            self.flash_timer -= dt


    def draw(self, surface, crew=("Rico",)):
        self.draw_scene(surface, crew)
        menu_list(surface, [t(k) for k in self.options], self.selected, 78, 236, 380, 58, 38)
        plate(surface, (78, HEIGHT - 60, 150, 38))
        write(surface, t("menu_help"), 28, HUD.TEXT, 153, HEIGHT - 48, 0.5, 130)
        if self.confirm_new or self.flash_timer > 0:
            msg = fit_text(t("confirm_new") if self.confirm_new else self.flash_msg, 38, INK, WIDTH - 80)
            box = msg.get_rect(center=(WIDTH // 2, HEIGHT - 88)).inflate(40, 26)
            pygame.draw.rect(surface, INK, box.inflate(6, 6))
            pygame.draw.rect(surface, AMBER, box)
            surface.blit(msg, (box.x + 20, box.y + 13))

    @staticmethod
    def draw_scene(surface, crew, right=1160):
        """La cuadrilla desbloqueada posa en la viga, bajo el cable de fibra: el arte del sitio, hecho pantalla."""
        backdrop(surface)
        fiber(surface, (470, 330), (1330, 96), 13)
        surface.blit(beam(1100, 84, 15), (430, 470))
        front = [c for c in ("MorXel", "Don Aurelio", "Ing. Vero", "Rico") if c in crew]
        tick = pygame.time.get_ticks() / 1000.0
        for i, name in enumerate(front):
            x = right - (len(front) - 1 - i) * 156
            bob = 0 if Motion.reduced else round(math.sin(tick * 1.8 + i * 1.3) * 1.6)
            stand(surface, hero(CHARACTER_CLASSES[name], 2.4), 2.4, x, int(752 - (x - 430) * math.tan(math.radians(15))) - 2 + bob)
        headline(surface, "BAND//WIDTH", 118, CREAM, 60, 48)
        sub = fit_text(t("subtitle"), 30, HUD.TEXT, 480)
        plate(surface, (68, 150, sub.get_width() + 32, 40))
        surface.blit(sub, (84, 162))


class CharacterSelectScreen:
    """Character selection with panels, stats, and locked silhouettes."""

    CHARACTER_INFO = [
        {"class": Rico, "name": "Rico", "desc": "desc_rico",
         "stats": {"speed": 7, "jump": 7, "grip": 7, "install": 6},
         "unlock": "unlock_rico"},
        {"class": Vero, "name": "Ing. Vero", "desc": "desc_vero",
         "stats": {"speed": 6, "jump": 6, "grip": 5, "install": 10},
         "unlock": "unlock_vero"},
        {"class": DonAurelio, "name": "Don Aurelio", "desc": "desc_aurelio",
         "stats": {"speed": 4, "jump": 5, "grip": 10, "install": 8},
         "unlock": "unlock_aurelio"},
        {"class": MorXel, "name": "MorXel", "desc": "desc_morxel",
         "stats": {"speed": 9, "jump": 8, "grip": 4, "install": 5},
         "unlock": "unlock_morxel"},
    ]

    def __init__(self, progression):
        self.selected = 0
        self.progression = progression

    def handle_input(self, key):
        if key == pygame.K_LEFT:
            self.selected = (self.selected - 1) % 4
        elif key == pygame.K_RIGHT:
            self.selected = (self.selected + 1) % 4
        elif key == pygame.K_RETURN:
            info = self.CHARACTER_INFO[self.selected]
            if self.progression.is_unlocked(info["name"]):
                return info["class"]
        return None

    def draw(self, surface):
        backdrop(surface, 50)
        headline(surface, t("select_char"), 58, CREAM, WIDTH // 2, 18, 0.5)
        stats = (("speed", t("speed")), ("jump", t("jump_stat")), ("grip", t("grip")), ("install", t("install_skill")))
        panel_w, gap = 270, 32
        x0 = WIDTH // 2 - (panel_w * 4 + gap * 3) // 2
        for i, info in enumerate(self.CHARACTER_INFO):
            chosen, unlocked = i == self.selected, self.progression.is_unlocked(info["name"])
            px, py, cx = x0 + i * (panel_w + gap), 330 - 18 * chosen, x0 + i * (panel_w + gap) + panel_w // 2
            if chosen:                                                      # luz de trabajo sobre el elegido
                glow = _cached(("spot",), lambda: _glow(170, (92, 64, 22), 1.5))
                surface.blit(glow, (cx - 170, py - 260), special_flags=pygame.BLEND_RGB_ADD)
            stand(surface, hero(info["class"], 2.4, locked=not unlocked), 2.4, cx, py + 2)
            surface.blit(beam(panel_w, 34), (px, py))
            plate(surface, (px, py + 34, panel_w, 306), AMBER if chosen else (112, 116, 146))
            if chosen:
                pygame.draw.rect(surface, INK, (px - 3, py - 3, panel_w + 6, 346), 3)
                pygame.draw.rect(surface, AMBER, (px, py, panel_w, 340), 4)
            write(surface, info["name"], 42, CREAM if unlocked else MUTED, cx, py + 52, 0.5, panel_w - 30)
            if not unlocked:
                padlock(surface, cx, py + 128)
                write(surface, t("locked"), 30, (255, 130, 120), cx, py + 176, 0.5, panel_w - 30)
                write(surface, t(info["unlock"]), 24, HUD.TEXT, cx, py + 212, 0.5, panel_w - 30)
                continue
            write(surface, t(info["desc"]), 24, AMBER, cx, py + 92, 0.5, panel_w - 30)
            for si, (key, name) in enumerate(stats):
                y = py + 136 + si * 46
                write(surface, name, 24, MUTED, px + 18, y, max_w=150)
                write(surface, str(info["stats"][key]), 28, HUD.TEXT, px + panel_w - 18, y - 2, 1)
                for k in range(10):
                    pygame.draw.rect(surface, AMBER if k < info["stats"][key] else (66, 70, 98), (px + 18 + k * 23.7, y + 21, 20, 9))
        draw_hint(surface, t("char_hint"), HEIGHT - 26)



class CityMapScreen:
    """Mapa de la red: ciudades en su lugar geográfico, unidas por fibra."""

    # (longitud, latitud); algunas separadas unos grados para que no se encimen. El final está mar adentro.
    CITY_POSITIONS = [
        (-100.6, 25.9), (-97.0, 18.3), (-103.6, 20.9),
        (-41.8, -21.8), (-47.4, -24.4), (-96.8, 32.8),
        (-74.1, 4.7), (-58.6, -34.0), (-80.6, 26.0),
        (-106.0, -14.0),
    ]
    LABELS = [(16, -9, 0), (-16, 8, 1), (-16, -4, 1), (-6, -36, 0.5), (-18, 2, 1), (16, -9, 0), (-18, -9, 1), (18, -14, 0), (18, -9, 0), (0, 22, 0.5)]
    COAST = [(-129, 56), (-124.5, 47), (-124, 41), (-122.6, 37.5), (-120.7, 34.6), (-117.3, 32.6), (-116, 30.3), (-114.4, 28), (-112.3, 26), (-109.9, 23), (-110.8, 25),
             (-112.8, 28.4), (-114.7, 31.4), (-112.6, 29.8), (-110, 27), (-107.6, 24.8), (-105.6, 22), (-105.4, 20.2), (-103.6, 18.4), (-100, 16.9), (-96.5, 15.8), (-94.6, 16.2),
             (-92.2, 14.6), (-88, 13.2), (-86, 11.2), (-84, 9), (-82, 8.2), (-80, 7.4), (-78.6, 8.6), (-77.5, 7.2), (-77.2, 4.2), (-79, 1.6), (-80.3, -1.5), (-81.2, -4.8),
             (-79.5, -7.5), (-77.2, -12), (-75.5, -15), (-71.5, -17.8), (-70.3, -20), (-70.6, -25), (-71.6, -30), (-72.3, -35), (-73.6, -42), (-65, -42), (-62, -39.4), (-58, -38.2),
             (-57, -36.3), (-58.3, -34.4), (-56, -34.8), (-53.5, -34), (-50.2, -30), (-48.6, -27), (-48, -25.3), (-45, -23.7), (-42, -22.9), (-40.5, -20.5), (-39, -17), (-38.7, -13),
             (-36.5, -10.5), (-34.9, -7.5), (-35.5, -5.2), (-39, -3), (-44, -2.5), (-48.5, -0.8), (-50, 1.5), (-52, 4.8), (-57, 6), (-61, 9), (-64, 10.4), (-68, 11), (-71, 11.9),
             (-71.6, 9.6), (-72.5, 11.5), (-75, 10.8), (-77, 8.3), (-79.5, 9.5), (-82, 9), (-83.6, 10.8), (-83.5, 14.8), (-86, 15.8), (-88.6, 15.9), (-88, 18), (-87, 21), (-90, 21.2),
             (-90.6, 19.4), (-92.5, 18.5), (-94.8, 18.4), (-96.2, 19.6), (-97.6, 22.3), (-97.3, 26), (-97, 28), (-94.5, 29.4), (-91, 29.3), (-89.3, 29.2), (-88.5, 30.3), (-85.3, 29.8),
             (-83.8, 29.9), (-82.7, 27.8), (-81.6, 25.5), (-80.4, 25.4), (-80.1, 27), (-81.4, 30.5), (-79, 33), (-76, 35.2), (-75.8, 38), (-70, 42), (-66, 45), (-60, 56)]
    ISLANDS = [[(-84.8, 21.9), (-82.5, 23.1), (-79.5, 22.8), (-75.5, 20.9), (-74.2, 20.2), (-77.5, 19.9), (-78, 20.7), (-82, 22.4)],
               [(-74.4, 18.4), (-72.8, 19.9), (-69.9, 19.7), (-68.4, 18.6), (-71.5, 17.7)], [(-78.3, 18.4), (-76.4, 18.2), (-77.2, 17.8)], [(-67.2, 18.5), (-65.7, 18.4), (-66.5, 17.9)]]

    def __init__(self, progression):
        self.progression = progression
        self.selected = 0
        self.pulse = 0.0

    def handle_input(self, key):
        max_level = self.progression.get_max_level()
        if key == pygame.K_LEFT:
            self.selected = max(0, self.selected - 1)
        elif key == pygame.K_RIGHT:
            max_city = get_city_for_level(min(30, max_level))
            self.selected = min(max_city, self.selected + 1)
        elif key == pygame.K_RETURN:
            city = CITY_DATA[self.selected]
            first_level = city["levels"][0]
            if first_level <= max_level:
                return self.selected
        return None

    def update(self, dt):
        self.pulse += dt * 3

    @staticmethod
    def _xy(lon, lat):
        return int(44 + (lon + 124) * 8.5), int(100 + (38 - lat) * 7.7)

    def _bake_map(self):
        """Mar al anochecer con retícula y continente de tierra cálida, con tinta y filo claro."""
        w = 880
        g = np.linspace(0, 1, HEIGHT, dtype=np.float32)[None, :, None]
        sea = np.array((40, 58, 112), np.float32) * (1 - g) + np.array((92, 52, 112), np.float32) * g
        n = _fbm((w, HEIGHT), (10, 26), np.random.default_rng(4), 4)[..., None]
        s = pygame.surfarray.make_surface((sea * (0.84 + 0.32 * n)).clip(0, 255).astype(np.uint8)).convert()
        for d in range(-120, -20, 10):
            pygame.draw.line(s, (84, 92, 148), (self._xy(d, 0)[0], 0), (self._xy(d, 0)[0], HEIGHT))
        for d in range(-40, 50, 10):
            pygame.draw.line(s, (84, 92, 148), (0, self._xy(0, d)[1]), (w, self._xy(0, d)[1]))
        rng, mask = random.Random(8), pygame.Surface((w * 2, HEIGHT * 2), pygame.SRCALPHA)
        for shape in [self.COAST] + self.ISLANDS:
            pts = []
            for a, b in zip(shape, shape[1:] + shape[:1]):                  # costa quebrada entre puntos conocidos
                n = max(1, int(math.dist(a, b) / 0.9))
                pts += [(a[0] + (b[0] - a[0]) * k / n + rng.uniform(-0.22, 0.22) * (k > 0),
                         a[1] + (b[1] - a[1]) * k / n + rng.uniform(-0.22, 0.22) * (k > 0)) for k in range(n)]
            pygame.draw.polygon(mask, WHITE, [(v[0] * 2, v[1] * 2) for v in (self._xy(*p) for p in pts)])
        m = pygame.surfarray.array_alpha(pygame.transform.smoothscale(mask, (w, HEIGHT))) / np.float32(255)
        land = _tex("stucco", (188, 134, 100), CITY_LOOK[0], w, HEIGHT).astype(np.float32) * (0.80 + 0.40 * _fbm((w, HEIGHT), (9, 7), np.random.default_rng(6), 5))[..., None]
        px = pygame.surfarray.pixels3d(s)
        ink = _grow(m > 0.5, 3)[..., None]
        ink[:, -8:] = ink[:, -9:-8]                                           # np.roll da la vuelta: el norte asomaba al sur
        shadow = np.roll(ink, (7, 9), (0, 1))
        out = px * np.where(shadow, np.float32(0.62), np.float32(1))
        out = np.where(ink, np.float32(INK), out)
        rim = ((m > 0.5) & ~np.roll(m > 0.5, (2, 2), (0, 1)))[..., None]
        out = out * (1 - m[..., None]) + np.where(rim, np.float32((255, 226, 176)), land) * m[..., None]
        px[:] = out.clip(0, 255)
        del px
        return s

    @staticmethod
    def _postcard(idx):
        """Vista de la ciudad para el panel: su cielo, sus cerros y su hito, con los mismos datos del juego."""
        w, h, art = 356, 156, CityArt(idx)
        s = pygame.transform.smoothscale(ParallaxBackground._draft(art.look), (w, h * 2)).subsurface((0, 60, w, h)).copy()
        sun = _glow(90, tuple(int(c * 150) for c in art.look["light"]), 1.6)
        sx, sy = w // 2 + int(art.look["sun"][0] * 130), 104 - int(art.look["sun"][1] * 3.4)
        s.blit(sun, (sx - 90, sy - 90), special_flags=pygame.BLEND_RGB_ADD)
        pygame.draw.circle(s, (255, 240, 214), (sx, sy), 15)
        name = CITY_DATA[idx]["landmark"]
        for pts, _, depth, rock, green in RIDGES[name]:
            c = [int(a * 0.5 + b * 0.5 + (z - (a + b) / 2) * art.fog_at(depth) * 0.8) for a, b, z in zip(rock, green, art.haze)]
            pygame.draw.polygon(s, c, [(x * w, 16 + y * 150) for x, y in pts] + [(w, h), (0, h)])
        s.blit(pygame.transform.smoothscale(_paint_landmark(art, LANDMARKS[name]), (257, 156)), (50, 6))
        rng = random.Random(idx * 7 + 1)
        c, x = [int(a * 0.34 + b * 0.66) for a, b in zip(art.haze, INK)], 0
        while x < w:                                                        # azoteas en primer plano
            bw, bh = rng.randint(24, 52), rng.randint(14, 40)
            pygame.draw.rect(s, c, (x, h - bh, bw, bh))
            for wx in range(x + 5, x + bw - 5, 9):
                if rng.random() < 0.5:
                    pygame.draw.rect(s, (255, 214, 136), (wx, h - bh + 7, 4, 5))
            x += bw + rng.choice((-3, 0, 6))
        pygame.draw.rect(s, INK, (0, 0, w, h), 3)
        return s.convert()

    def _node(self, surface, i, pos, state):
        r = 13 if state else 8
        pygame.draw.circle(surface, INK, pos, r + 3)
        pygame.draw.circle(surface, ((98, 102, 130), AMBER, SIGNAL_GOOD)[state], pos, r)
        if state == 2:                                                      # hecho: palomita, no solo color
            pygame.draw.lines(surface, INK, False, [(pos[0] - 6, pos[1]), (pos[0] - 1, pos[1] + 5), (pos[0] + 7, pos[1] - 5)], 4)
        elif state == 1:
            pygame.draw.circle(surface, INK, pos, 5)

    def draw(self, surface):
        done = self.progression.completed_levels
        max_level = self.progression.get_max_level()
        surface.fill(INK)
        surface.blit(_cached(("map",), self._bake_map), (0, 0))
        spots = [self._xy(*p) for p in self.CITY_POSITIONS]
        levels = [range(CITY_DATA[i]["levels"][0], CITY_DATA[i]["levels"][1] + 1) for i in range(10)]
        now = 0.45 if Motion.reduced else self.pulse / 9 % 1
        for i, (a, b) in enumerate(zip(spots, spots[1:])):                  # fibra tendida o ruta por abrir
            bend = 0.18 if i % 2 else -0.18
            mid = ((a[0] + b[0]) / 2 - (b[1] - a[1]) * bend, (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend)
            at = lambda k: (a[0] * (1 - k) ** 2 + mid[0] * 2 * k * (1 - k) + b[0] * k * k,
                            a[1] * (1 - k) ** 2 + mid[1] * 2 * k * (1 - k) + b[1] * k * k)
            pts = [at(k / 24) for k in range(25)]
            if levels[i + 1][0] <= max_level:
                pygame.draw.lines(surface, INK, False, pts, 7)
                pygame.draw.lines(surface, (255, 150, 20), False, pts, 4)
                pygame.draw.aalines(surface, (255, 226, 130), False, pts)
                pygame.draw.circle(surface, WHITE, at(now), 4)
            else:
                n = max(4, int(math.dist(a, b) / 11))
                for k in range(1, n):
                    pygame.draw.circle(surface, INK, at(k / n), 4)
                    pygame.draw.circle(surface, (206, 210, 234), at(k / n), 2)
        for i, pos in enumerate(spots):
            state = 2 if all(lv in done for lv in levels[i]) else 1 if levels[i][0] <= max_level else 0
            self._node(surface, i, pos, state)
            dx, dy, align = self.LABELS[i]
            if i == self.selected:                                          # deja libre el anillo
                dx, dy = dx + (1 - 2 * align) * 18, dy + (14 if dy > 10 else -14 if dy < -10 else 0)
            txt = get_font(31 if i == self.selected else 28).render(t(CITY_DATA[i]["name_key"]), True,
                                                                    INK if i == self.selected else HUD.TEXT if state else MUTED)
            box = txt.get_rect(topleft=(pos[0] + int(dx - txt.get_width() * align), pos[1] + dy)).inflate(10, 6)
            pygame.draw.rect(surface, INK, box.inflate(4, 4) if i == self.selected else box)
            if i == self.selected:
                pygame.draw.rect(surface, AMBER, box)
                r = 21 + (0 if Motion.reduced else int(abs(math.sin(self.pulse)) * 6))
                pygame.draw.circle(surface, INK, pos, r + 2, 7)
                pygame.draw.circle(surface, WHITE, pos, r, 3)
            surface.blit(txt, (box.x + 5, box.y + 3))
        self._draw_panel(surface, levels[self.selected], max_level)
        draw_hint(surface, t("map_hint"), HEIGHT - 30, 440)                   # centrado en el mapa, sin tocar el panel

    @staticmethod
    def _small_lock():
        s = pygame.Surface((40, 48), pygame.SRCALPHA)
        padlock(s, 20, 25)
        return pygame.transform.smoothscale(s, (24, 29)).convert_alpha()

    def _draw_panel(self, surface, levels, max_level):
        city, x, w = CITY_DATA[self.selected], 890, 380
        plate(surface, (x, 24, w - 20, 610), AMBER)
        surface.blit(_cached(("postcard", self.selected), lambda: self._postcard(self.selected)), (x + 2, 28))
        write(surface, t(city["name_key"]), 46, CREAM, x + 20, 204, max_w=320)
        write(surface, f"{t('levels_range')} {levels[0]}-{levels[-1]}", 28, MUTED, x + 20, 248)
        for i, lv in enumerate(levels):
            r, ok, open_ = pygame.Rect(x + 20 + i * 110, 286, 100, 84), lv in self.progression.completed_levels, lv <= max_level
            pygame.draw.rect(surface, SIGNAL_GOOD if ok else AMBER if open_ else (74, 78, 106), r, 3)
            write(surface, str(lv), 46, HUD.TEXT if ok or open_ else MUTED, r.centerx, r.y + 12, 0.5)
            if ok:
                write(surface, str(self.progression.get_hi_score(lv)), 24, SIGNAL_GOOD, r.centerx, r.y + 56, 0.5, 90)
            elif not open_:
                surface.blit(_cached(("padlock_s",), self._small_lock), (r.centerx - 12, r.y + 48))
        write(surface, t("rival"), 26, MUTED, x + 20, 396)
        van = _cached(("map_van", city["competitor"]), lambda: ink_sprite(
            lambda s: Competitor._van(s, 1, city["competitor"]), 100, 110, out=1.7).subsurface((0, 86, 170, 101)).copy())
        surface.blit(van, (x + 14, 432))
        write(surface, city["competitor"], 34, HUD.TEXT, x + 196, 470, max_w=150)
        write(surface, t("hazard"), 26, MUTED, x + 20, 562)
        write(surface, t("hz_" + city["special"]), 34, (255, 150, 130), x + 20, 588, max_w=320)


class LevelCompleteScreen:
    """Score breakdown with animated counters and star rating."""

    def __init__(self):
        self.display_timer = 0.0
        self.install_score = 0
        self.time_bonus = 0
        self.damage_bonus = 0
        self.total_score = 0
        self.stars = 1
        self.shown_install = 0
        self.shown_time = 0
        self.shown_damage = 0
        self.shown_total = 0
        self.counter_speed = 800.0

    def setup(self, install_score, time_bonus, damage_bonus, stars):
        self.install_score = install_score
        self.time_bonus = time_bonus
        self.damage_bonus = damage_bonus
        self.total_score = install_score + time_bonus + damage_bonus
        self.stars = stars
        self.shown_install = 0
        self.shown_time = 0
        self.shown_damage = 0
        self.shown_total = 0
        self.display_timer = 0.0

    def update(self, dt):
        self.display_timer += dt
        rate = self.counter_speed * dt
        if self.display_timer > 0.5:
            self.shown_install = min(self.install_score, self.shown_install + rate)
        if self.display_timer > 1.2:
            self.shown_time = min(self.time_bonus, self.shown_time + rate)
        if self.display_timer > 1.9:
            self.shown_damage = min(self.damage_bonus, self.shown_damage + rate)
        if self.display_timer > 2.6:
            self.shown_total = min(self.total_score, self.shown_total + rate * 1.5)

    def handle_input(self, key):
        if key == pygame.K_RETURN and self.display_timer > 3.0:
            return True
        return False

    def draw(self, surface, cls=None, place=""):
        k = self.display_timer
        self.draw_scene(surface, cls or Rico, k)
        px, py, pw = 560, 176, 640
        headline(surface, t("level_complete"), 84, SIGNAL_GOOD, px + pw // 2, 42, 0.5, 660)
        if place:
            sub = fit_text(place, 32, HUD.TEXT, pw)
            box = sub.get_rect(midtop=(px + pw // 2, 130)).inflate(28, 14)
            plate(surface, tuple(box))
            surface.blit(sub, (box.x + 14, box.y + 9))
        plate(surface, (px, py, pw, 420), AMBER, 238)
        rows = ((t("installs"), self.shown_install, self.install_score), (t("time_bonus"), self.shown_time, self.time_bonus),
                (t("no_damage_bonus"), self.shown_damage, self.damage_bonus))
        for i, (label, shown, target) in enumerate(rows):
            y = py + 32 + i * 56
            write(surface, label, 36, HUD.TEXT, px + 34, y, max_w=390)
            write(surface, f"+{int(shown)}", 40, SIGNAL_GOOD if shown >= target > 0 else HUD.TEXT, px + pw - 34, y - 2, 1)
        pygame.draw.rect(surface, AMBER, (px + 30, py + 202, pw - 60, 3))
        write(surface, "TOTAL", 56, CREAM, px + 34, py + 226)
        write(surface, str(int(self.shown_total)), 68, AMBER, px + pw - 34, py + 220, 1)
        for i in range(3):
            pop = 0 if Motion.reduced else max(0, 1 - (k - 3.0 - i * 0.18) / 0.25) * (k > 3.0 + i * 0.18)
            star(surface, px + pw // 2 - 100 + i * 100, py + 346, 38 + int(14 * pop), i < self.stars and k > 3.0 + i * 0.18)
        if k > 3.5:
            draw_hint(surface, t("next_level"), HEIGHT - 62)

    @staticmethod
    def draw_scene(surface, cls, k):
        """A la izquierda, la antena que quedó en línea y quien la instaló."""
        backdrop(surface)
        mast = mast_art(True, 3)
        surface.blit(mast, (300 - 96, 560 - 243))
        for i in range(3):
            v = 0.3 * i + 0.1 if Motion.reduced else (k * 0.45 + i / 3) % 1
            r = 50 + v * 150
            pts = [(300 + math.cos(a) * r, 396 - math.sin(a) * r) for a in np.linspace(math.pi * 0.22, math.pi * 0.78, 40)]
            for c, wd in ((INK, 10), (tuple(int(a * (1 - v * 0.7) + b * v * 0.7) for a, b in zip(SIGNAL_GOOD, INK)), 6)):
                for p, q in zip(pts, pts[1:]):
                    PEN._thick(surface, c, p, q, wd)
        jump = 0 if Motion.reduced else int(abs(math.sin(k * 4)) * 14)
        stand(surface, hero(cls, 2.6, AnimState.JUMP if jump > 5 else AnimState.IDLE), 2.6, 160, 562 - jump)
        surface.blit(beam(560, 64), (-40, 560))


class GameOverScreen:
    """Game over with static/noise effect."""

    def __init__(self):
        self.timer = 0.0
        self.selected = 0
        self.title = "connection_lost"
        self.options = ("retry", "main_menu")

    def reset(self):
        self.timer = 0.0
        self.selected = 0

    def handle_input(self, key):
        if key == pygame.K_UP or key == pygame.K_DOWN:
            self.selected = 1 - self.selected
        elif key == pygame.K_RETURN:
            return "retry" if self.selected == 0 else "quit"
        return None

    def update(self, dt):
        self.timer += dt

    def draw(self, surface, cls=None):
        backdrop(surface, 176)
        still = Motion.reduced
        if not still:                                                       # estática: franjas de señal perdida, sin parpadeo de pantalla
            for i in range(26):
                h = int((self.timer * 6 + i * 7.3) % 29)
                x, y = (i * 211 + h * 97) % WIDTH, (i * 83 + h * 31) % HEIGHT
                pygame.draw.rect(surface, (74, 70, 106), (x, y, 40 + (i * 37 + h * 11) % 150, 2))
        # la antena caída, con su cable suelto
        surface.blit(beam(620, 64), (700, 560))
        fallen = _cached(("fallen",), lambda: pygame.transform.rotozoom(mast_art(False, 3), -78, 1).convert_alpha())
        surface.blit(fallen, (900, 566 - fallen.get_bounding_rect().bottom))
        pts = [(1290 - 100 * math.sin(k / 20 * 1.9), 220 + 300 * k / 20) for k in range(21)]
        for c, w in ((INK, 15), ((255, 150, 20), 10), ((255, 226, 130), 3)):
            for p, q in zip(pts, pts[1:]):
                PEN._thick(surface, c, p, q, w)
        if still or math.sin(self.timer * 5) > 0:                           # luz roja en la punta suelta
            surface.blit(_cached(("red_glow",), lambda: _glow(60, (230, 40, 50), 1.4)), (pts[-1][0] - 60, pts[-1][1] - 60), special_flags=pygame.BLEND_RGB_ADD)
        down = hero(cls or Rico, 2.6)                                       # noqueado, boca arriba sobre la viga
        lying = _cached(("lying", cls, CityArt.current().idx), lambda: pygame.transform.rotozoom(down, 84, 1).convert_alpha())
        surface.blit(lying, (712, 568 - lying.get_bounding_rect().bottom))
        for i in range(3):
            a = i * 2.1 + (0 if still else self.timer * 2.4)
            star(surface, 760 + math.cos(a) * 44, 446 + math.sin(a) * 12, 9, True)
        shake = int(math.sin(self.timer * 15) * 3) if self.timer < 1.0 and not still else 0
        headline(surface, t(self.title), 108, (255, 104, 104), 70 + shake, 110, max_w=1100)
        if self.timer > 1.0 and self.options:
            menu_list(surface, [t(k) for k in self.options], self.selected, 88, 300, 400, 62, 40)


class CreditsScreen:
    """Scrolling credits with character sprites."""

    CREDITS_LINES = {
        "EN": [
            "",
            "BAND//WIDTH",
            "A WISP Telecom Platformer",
            "",
            "--- DESIGN & PROGRAMMING ---",
            "Procedurally Generated with Love",
            "",
            "--- CHARACTERS ---",
            "Rico - The Cable Tech",
            "Ing. Vero - The RF Engineer",
            "Don Aurelio - The Old School Tech",
            "MorXel - The Digital Entity",
            "",
            "--- INSPIRED BY ---",
            "Every WISP technician who climbs towers",
            "in rain, heat, and wind to keep",
            "communities connected.",
            "",
            "--- SPECIAL THANKS ---",
            "WISPA - Wireless Internet Service",
            "        Providers Association",
            "WISPMX - WISPs de México",
            "ABRINT - Associação Brasileira de",
            "         Provedores de Internet",
            "",
            "--- MUSIC & SOUND ---",
            "All audio procedurally generated",
            "using numpy waveforms",
            "",
            "--- ART ---",
            "All graphics rendered with",
            "pygame.draw primitives",
            "Font: Outfit (SIL OFL 1.1)",
            "pygame © 2000-2001 Pete Shinners et al. · LGPL 2.1 · see THIRD-PARTY-NOTICES",
            "",
            "",
            "For everyone who connects",
            "the world, one pole at a time.",
            "",
            "© 2026 BAND//WIDTH",
            "Para WISPA, WISPMX & ABRINT",
            "",
            "",
        ],
        "ES": [
            "",
            "BAND//WIDTH",
            "Un juego de plataformas WISP",
            "",
            "--- DISEÑO Y PROGRAMACIÓN ---",
            "Generado por código, con cariño",
            "",
            "--- PERSONAJES ---",
            "Rico - El técnico de cable",
            "Ing. Vero - La ingeniera de RF",
            "Don Aurelio - El técnico de la vieja escuela",
            "MorXel - La entidad digital",
            "",
            "--- INSPIRADO EN ---",
            "Cada técnico WISP que sube torres",
            "con lluvia, calor y viento para mantener",
            "conectadas a las comunidades.",
            "",
            "--- AGRADECIMIENTOS ---",
            "WISPA - Wireless Internet Service",
            "        Providers Association",
            "WISPMX - WISPs de México",
            "ABRINT - Associação Brasileira de",
            "         Provedores de Internet",
            "",
            "--- MÚSICA Y SONIDO ---",
            "Todo el audio se genera por código",
            "con formas de onda de numpy",
            "",
            "--- ARTE ---",
            "Todos los gráficos se dibujan con",
            "primitivas de pygame.draw",
            "Fuente: Outfit (SIL OFL 1.1)",
            "pygame © 2000-2001 Pete Shinners y otros · LGPL 2.1 · ver THIRD-PARTY-NOTICES",
            "",
            "",
            "Para todos los que conectan",
            "al mundo, un poste a la vez.",
            "",
            "© 2026 BAND//WIDTH",
            "Para WISPA, WISPMX & ABRINT",
            "",
            "",
        ],
        "PT": [
            "",
            "BAND//WIDTH",
            "Um jogo de plataforma WISP",
            "",
            "--- DESIGN E PROGRAMAÇÃO ---",
            "Gerado por código, com carinho",
            "",
            "--- PERSONAGENS ---",
            "Rico - O técnico de cabos",
            "Ing. Vero - A engenheira de RF",
            "Don Aurelio - O técnico da velha guarda",
            "MorXel - A entidade digital",
            "",
            "--- INSPIRADO EM ---",
            "Cada técnico WISP que sobe torres",
            "com chuva, calor e vento para manter",
            "as comunidades conectadas.",
            "",
            "--- AGRADECIMENTOS ---",
            "WISPA - Wireless Internet Service",
            "        Providers Association",
            "WISPMX - WISPs de México",
            "ABRINT - Associação Brasileira de",
            "         Provedores de Internet",
            "",
            "--- MÚSICA E SOM ---",
            "Todo o áudio é gerado por código",
            "com formas de onda do numpy",
            "",
            "--- ARTE ---",
            "Todos os gráficos são desenhados com",
            "primitivas do pygame.draw",
            "Fonte: Outfit (SIL OFL 1.1)",
            "pygame © 2000-2001 Pete Shinners e outros · LGPL 2.1 · ver THIRD-PARTY-NOTICES",
            "",
            "",
            "Para todos os que conectam",
            "o mundo, um poste de cada vez.",
            "",
            "© 2026 BAND//WIDTH",
            "Para WISPA, WISPMX & ABRINT",
            "",
            "",
        ],
    }

    def __init__(self):
        self.scroll_y = 0.0
        self.scroll_speed = 40.0
        self.font_large = None
        self.font_medium = None
        self.done = False
        self.char_dance_phase = 0.0

    def reset(self):
        self.scroll_y = 0.0
        self.done = False
        self.char_dance_phase = 0.0

    def update(self, dt):
        self.scroll_y += self.scroll_speed * dt
        self.char_dance_phase += dt * 3
        total_h = len(self.CREDITS_LINES[current_language]) * 40 + 200
        if self.scroll_y > total_h:
            self.done = True

    def handle_input(self, key):
        if key == pygame.K_ESCAPE or key == pygame.K_RETURN:
            self.done = True
            return True
        return False

    def draw(self, surface):
        backdrop(surface, 176)
        if self.font_large is None:
            self.font_large = get_font(40)
            self.font_medium = get_font(30)
        for i, line in enumerate(self.CREDITS_LINES[current_language]):
            ly = HEIGHT + i * 40 - int(self.scroll_y)
            if ly < -40 or ly > HEIGHT - 170:  # abajo bailan los personajes
                continue
            if line.startswith("---"):
                color = AMBER
                font = self.font_medium
            elif line == "BAND//WIDTH":
                color = CREAM
                font = self.font_large
            elif line.startswith("©") or line.startswith(("Para", "For ")):
                color = AMBER
                font = self.font_medium
            else:
                color = WHITE
                font = self.font_medium
            txt = font.render(line, True, color)
            put(surface, txt, (WIDTH // 2 - txt.get_width() // 2, ly))
        surface.blit(beam(640, 40), (WIDTH // 2 - 320, HEIGHT - 44))
        for i, cls in enumerate((Rico, Vero, DonAurelio, MorXel)):          # la cuadrilla corre sobre la viga
            bounce = 0 if Motion.reduced else abs(math.sin(self.char_dance_phase + i * 0.8)) * 10
            frame = 0 if Motion.reduced else int(self.char_dance_phase * 5 + i * 2) % 8
            stand(surface, hero(cls, 1.3, AnimState.RUN, frame), 1.3, WIDTH // 2 - 210 + i * 140, HEIGHT - 42 - int(bounce))


# ============================================================
# HELP SCREEN (H key overlay)
# ============================================================

class HelpScreen:
    """Full-screen help overlay showing controls and instructions."""

    def __init__(self):
        self.font_title = None
        self.font_heading = None
        self.font_body = None
        self.previous_state = None

    def handle_input(self, key):
        if key == pygame.K_h or key == pygame.K_ESCAPE:
            return True  # close help
        return False

    def draw(self, surface):
        if self.font_title is None:
            self.font_title = get_font(52)
            self.font_heading = get_font(36)
            self.font_body = get_font(28)

        # Panel background: pantalla completa, sin restos del HUD
        panel_x, panel_y, panel_w, panel_h = 0, 0, WIDTH, HEIGHT
        plate(surface, (0, 0, WIDTH, HEIGHT), AMBER, 255)

        # Title
        title_surf = self.font_title.render(t("help_title"), True, CREAM)
        put(surface, title_surf, (WIDTH // 2 - title_surf.get_width() // 2, panel_y + 15))

        # Decorative line under title
        line_y = panel_y + 60
        pygame.draw.line(surface, (112, 116, 146), (panel_x + 30, line_y), (panel_x + panel_w - 30, line_y), 2)

        # Controls section
        y = top = line_y + 15
        controls_label = self.font_heading.render(t("controls"), True, AMBER)
        put(surface, controls_label, (panel_x + 40, y))
        y += 40

        control_keys = [
            "help_move", "help_jump", "help_sprint", "help_interact",
            "help_special", "help_pause", "help_fullscreen", "help_skip", "help_info"
        ]
        for ck in control_keys:
            txt = t(ck)
            parts = txt.split(" - ", 1)
            if len(parts) == 2:
                key_surf = self.font_body.render(parts[0], True, AMBER)
                desc_surf = self.font_body.render(f" - {parts[1]}", True, WHITE)
                put(surface, key_surf, (panel_x + 60, y))
                put(surface, desc_surf, (panel_x + 60 + key_surf.get_width(), y))
            else:
                txt_surf = self.font_body.render(txt, True, WHITE)
                put(surface, txt_surf, (panel_x + 60, y))
            y += 28

        # How to Play section
        y += 15
        howto_label = self.font_heading.render(t("help_howto_title"), True, AMBER)
        put(surface, howto_label, (panel_x + 40, y))
        y += 40

        howto_keys = ["help_howto_1", "help_howto_2", "help_howto_3", "help_howto_4", "help_howto_5"]
        for i, hk in enumerate(howto_keys):
            txt = t(hk)
            write(surface, f"{i + 1}. {txt}", 28, (216, 218, 234), panel_x + 60, y, max_w=600)
            y += 30

        # Scoring section: a la derecha de los controles
        y = top
        col_x = panel_x + 720
        score_label = self.font_heading.render(t("scoring"), True, AMBER)
        put(surface, score_label, (col_x, y))
        y += 40

        scoring_info = [
            (t("sc_excellent"), f"+{INSTALL_EXCELLENT}"),
            (t("sc_good"), f"+{INSTALL_GOOD}"),
            (t("no_damage_bonus"), f"+{NO_DAMAGE}"),
            (t("sc_competitor"), f"+{BEAT_COMPETITOR}"),
            (t("sc_jammer"), f"+{JAMMER_DESTROYED}"),
        ]
        for label, pts in scoring_info:
            lbl_surf = self.font_body.render(label, True, HUD.TEXT)
            pts_surf = self.font_body.render(pts, True, SIGNAL_GOOD)
            put(surface, lbl_surf, (col_x, y))
            put(surface, pts_surf, (panel_x + panel_w - 50 - pts_surf.get_width(), y))
            y += 28

        # Lo que se encuentra en el nivel, con su propio dibujo
        y += 16
        write(surface, t("hp_title"), 36, AMBER, col_x, y)
        for i, name in enumerate(("cable", "pole", "antenna", "jammer", "truck", "exit")):
            oy = y + 36 + i * 58
            icon = _cached(("help_icon", name, t("exit")), lambda: self._icon(name))
            surface.blit(icon, icon.get_rect(center=(col_x + 40, oy + 28)))
            write(surface, t("hp_" + name), 28, HUD.TEXT, col_x + 92, oy + 19, max_w=430)

        # Close hint at bottom
        write(surface, t("help_press_close"), 28, MUTED, panel_x + 40, HEIGHT - 42)

    @staticmethod
    def _icon(name, w=78, h=54):
        """El sprite del juego, recortado a lo dibujado y ajustado a w x h."""
        s, luck = pygame.Surface((WIDTH, 400), pygame.SRCALPHA), random.getstate()
        if name == "cable":
            FiberCable(40, 190, 116, 210).draw(s, _STILL)
        elif name == "pole":
            TelecomPole(60, 300, 100).draw(s, _STILL)
        elif name == "antenna":
            s.blit(mast_art(False, 1), (28, 220))
        elif name == "jammer":
            RFJammer(60, 300).draw_box(s, 60, 300)
        elif name == "truck":
            s.blit(ink_sprite(lambda b: Competitor._van(b, 1, "Tolmox"), 100, 110).subsurface((0, 48, 100, 62)), (20, 200))
        else:
            s.blit(exit_door(True), (20, 200))
        random.setstate(luck)                                               # crear estos objetos no gasta el azar de la partida
        box = s.get_bounding_rect()
        k = min(w / box.w, h / box.h)
        return pygame.transform.smoothscale(s.subsurface(box), (int(box.w * k), int(box.h * k))).convert_alpha()


# ============================================================
# OPTIONS SCREEN
# ============================================================

class OptionsScreen:
    """Options menu with volume, language, fullscreen, screen shake settings."""

    def __init__(self, audio_engine):
        self.audio = audio_engine
        self.selected = 0
        self.items = ["music_vol", "sfx_vol", "language", "fullscreen", "screenshake", "effects", "credits", "back"]
        self.fullscreen_on = False
        self.screenshake_on = True
        self.lang_options = ["EN", "ES", "PT"]
        self.lang_index = 1  # default ES

    def handle_input(self, key):
        if key == pygame.K_UP:
            self.selected = (self.selected - 1) % len(self.items)
        elif key == pygame.K_DOWN:
            self.selected = (self.selected + 1) % len(self.items)
        elif key == pygame.K_LEFT:
            self._adjust(-1)
        elif key == pygame.K_RIGHT:
            self._adjust(1)
        elif key == pygame.K_RETURN:
            item = self.items[self.selected]
            if item == "back":
                return "back"
            elif item == "credits":
                return "credits"
            elif item == "fullscreen":
                self.fullscreen_on = not self.fullscreen_on
                return "toggle_fullscreen"
            elif item == "screenshake":
                self.screenshake_on = not self.screenshake_on
                return "toggle_screenshake"
            elif item in ("language", "effects"):
                self._adjust(1)
        elif key == pygame.K_ESCAPE:
            return "back"
        return None

    def _adjust(self, direction):
        item = self.items[self.selected]
        if item == "music_vol":
            new_vol = self.audio.music_volume + direction * 0.1
            self.audio.set_music_volume(new_vol)
        elif item == "sfx_vol":
            new_vol = self.audio.sfx_volume + direction * 0.1
            self.audio.set_sfx_volume(new_vol)
        elif item == "effects":
            Motion.reduced = not Motion.reduced
        elif item == "language":
            self.lang_index = (self.lang_index + direction) % len(self.lang_options)
            global current_language
            current_language = self.lang_options[self.lang_index]

    def draw(self, surface):
        backdrop(surface, 60)
        headline(surface, t("options_title"), 64, CREAM, WIDTH // 2, 40, 0.5)
        x, y0, w, step = WIDTH // 2 - 370, 128, 740, 62
        plate(surface, (x, y0, w, step * len(self.items) + 16))
        on_off = lambda v: t("opt_on") if v else t("opt_off")
        values = {"language": {"EN": "English", "ES": "Español", "PT": "Português"}[self.lang_options[self.lang_index]],
                  "fullscreen": on_off(self.fullscreen_on), "screenshake": on_off(self.screenshake_on),
                  "effects": t("opt_reduced") if Motion.reduced else t("opt_full")}
        for i, item in enumerate(self.items):
            y, sel = y0 + 10 + i * step, i == self.selected
            if sel:
                pygame.draw.rect(surface, INK, (x - 10, y, w + 20, step - 4))
                pygame.draw.rect(surface, AMBER, (x - 8, y + 2, w + 16, step - 8))
                pygame.draw.rect(surface, (255, 232, 170), (x - 8, y + 2, w + 16, 3))
            color = INK if sel else HUD.TEXT
            write(surface, t("opt_" + item), 36, color, x + 32, y + 18, max_w=380)
            if item in ("music_vol", "sfx_vol"):
                self._draw_slider(surface, self.audio.music_volume if item == "music_vol" else self.audio.sfx_volume, x + 440, y + 23, color, sel)
            elif item in values:
                write(surface, values[item], 34, INK if sel else AMBER, x + 440, y + 19, max_w=270)
        draw_hint(surface, t("options_hint"), HEIGHT - 36)

    @staticmethod
    def _draw_slider(surface, value, x, y, color, sel):
        for k in range(10):
            pygame.draw.rect(surface, color if k < round(value * 10) else (206, 148, 48) if sel else (74, 78, 106), (x + k * 18, y, 14, 16))
        write(surface, f"{round(value * 100)}%", 32, color, x + 265, y - 2, 1)


# ============================================================
# SECTION 20: SAVE SYSTEM
# ============================================================
SAVE_FILE = os.path.join(os.path.expanduser("~"), "bandwidth_save.json")
# Códigos que cambiaron de nombre: un guardado viejo conserva su efecto
OLD_CODES = {"MIMOSA": "MICHELADA", "CAMBIUM": "CAMBALACHE"}


def write_json(path, data):
    """Escribe completo o no escribe: un corte a medias deja el archivo anterior intacto."""
    try:
        tmp = path + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return True
    except Exception:
        return False


class SaveManager:
    """Saves and loads game progress to JSON file."""

    def __init__(self):
        self.data = {
            "selected_language": "ES",
            "easter_eggs_found": [],
            "reduced_effects": False,
        }
        self.damaged = False
        self.locked = False  # archivo dañado que no se pudo apartar: no escribir encima

    def save(self, progression, language, easter_eggs=None):
        self.data["progression"] = progression.to_dict()
        if easter_eggs is not None:
            self.data["easter_eggs_found"] = list(easter_eggs)
        return self.save_settings(language)

    def save_settings(self, language):
        """Write the file with the current settings and the last known progress."""
        self.data["selected_language"] = language
        self.data["reduced_effects"] = Motion.reduced
        if self.locked:
            return False
        return write_json(SAVE_FILE, self.data)

    def load(self):
        if not os.path.exists(SAVE_FILE):
            return None
        try:
            with open(SAVE_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if data.get("selected_language", "ES") not in STRINGS:
                data["selected_language"] = "ES"
            data["easter_eggs_found"] = list({OLD_CODES.get(c, c) for c in data.get("easter_eggs_found", [])})
            ProgressionManager().from_dict(data.get("progression", {}))  # lanza si está dañado
        except Exception:
            # Apartarlo intacto: el siguiente guardado no debe pisarlo
            self.damaged = True
            try:
                os.replace(SAVE_FILE, SAVE_FILE + time.strftime(".bak-%Y%m%d-%H%M%S"))
            except OSError:
                self.locked = True
            return None
        self.data = data
        return self.data

    def get_language(self):
        return self.data.get("selected_language", "ES")

    def get_reduced_effects(self):
        return self.data.get("reduced_effects") is True  # ausente o alterado = efectos completos

    def get_easter_eggs(self):
        return set(self.data.get("easter_eggs_found", []))

    def load_progression(self, progression):
        data = self.data.get("progression", None)
        if data:
            progression.from_dict(data)
            return True
        return False


# ============================================================
# SECTION 21: BOSS FIGHT (Level 30)
# ============================================================
class BossFight:
    """Final boss: El Senor del Espectro - 4-phase corporate exec fight."""

    # El doble salto desde la azotea (y=652) llega a y=394; el pisotón exige y < boss_y - 50
    BASE_Y = 500

    def __init__(self):
        self.active = False
        self.phase = 1
        self.max_phase = 4
        self.health = 100.0
        self.max_health = 100.0
        self.phase_health = [25.0, 25.0, 25.0, 25.0]
        self.boss_x = WIDTH - 200.0
        self.boss_y = float(self.BASE_Y)
        self.boss_vx = 0.0
        self.boss_vy = 0.0
        self.attack_timer = 0.0
        self.attack_cooldown = 2.0
        self.projectiles = []
        self.trucks = []
        self.glitch_timer = 0.0
        self.glitch_active = False
        self.controls_swapped = False
        self.antennas_to_install = []
        self.antenna_countdown = 0.0
        self.phase_transition = False
        self.transition_timer = 0.0
        self.defeated = False
        self.briefcase_glow = 0.0
        self.flash_effect = 0
        self.move_phase = 0.0
        self.hint_time = 0.0

    def start(self):
        self.active = True
        self.phase = 1
        self.hint_time = 3.0
        self.health = self.max_health
        self.defeated = False
        self.projectiles = []
        self.trucks = []
        self.glitch_active = False
        self.controls_swapped = False
        self.phase_transition = False
        self.boss_x = float(WIDTH - 200)
        self.boss_y = float(self.BASE_Y)
        self.attack_timer = 2.0
        self.antennas_to_install = []

    def _spawn_fine_projectile(self):
        px = self.boss_x - 20
        py = self.boss_y - 60
        pvx = random.uniform(-5, -2)
        pvy = random.uniform(-3, 1)
        self.projectiles.append({"x": px, "y": py, "vx": pvx, "vy": pvy, "type": "fine", "life": 4.0})

    def _spawn_truck(self):
        ty = random.choice([350, 450, 550])
        self.trucks.append({"x": float(WIDTH + 50), "y": ty, "speed": random.uniform(4, 8), "life": 8.0})

    def _start_glitch(self):
        self.glitch_active = True
        self.glitch_timer = 3.0
        self.controls_swapped = True

    def _start_antenna_phase(self):
        self.antennas_to_install = []
        for ai in range(5):
            ax = 200 + ai * 180
            ay = 400
            self.antennas_to_install.append({"x": ax, "y": ay, "installed": False, "pulse": random.uniform(0, 6.28)})
        self.antenna_countdown = 20.0

    def update(self, dt, player):
        if not self.active or self.defeated:
            return
        self.hint_time -= dt
        self.briefcase_glow += dt * 3
        self.move_phase += dt * 2
        self.boss_y = self.BASE_Y + math.sin(self.move_phase) * 40
        self.boss_x = WIDTH - 200 + math.sin(self.move_phase * 0.7) * 60
        if self.phase_transition:
            self.transition_timer -= dt
            if self.transition_timer <= 0:
                self.phase_transition = False
                self.phase += 1
                if self.phase > self.max_phase:
                    self.defeated = True
                    return
                self.attack_timer = 2.0
                self.hint_time = 3.0
                if self.phase == 4:
                    self._start_antenna_phase()
            return
        current_phase_health = sum(self.phase_health[self.phase - 1:])
        if self.health <= self.max_health - sum(self.phase_health[:self.phase]):
            self.phase_transition = True
            self.transition_timer = 1.5
            self.flash_effect = 15
            self.projectiles.clear()
            self.trucks.clear()
            self.glitch_active = False
            self.controls_swapped = False
            return
        self.attack_timer -= dt
        if self.phase == 1:
            if self.attack_timer <= 0:
                for _ in range(3):
                    self._spawn_fine_projectile()
                self.attack_timer = self.attack_cooldown * 0.8
        elif self.phase == 2:
            if self.attack_timer <= 0:
                self._spawn_truck()
                self._spawn_fine_projectile()
                self.attack_timer = self.attack_cooldown
        elif self.phase == 3:
            if self.attack_timer <= 0:
                self._start_glitch()
                self._spawn_fine_projectile()
                self._spawn_fine_projectile()
                self.attack_timer = self.attack_cooldown * 1.5
            if self.glitch_active:
                self.glitch_timer -= dt
                if self.glitch_timer <= 0:
                    self.glitch_active = False
                    self.controls_swapped = False
        elif self.phase == 4:
            self.antenna_countdown -= dt
            if self.antenna_countdown <= 0:
                player.take_damage(100)
            if self.attack_timer <= 0:
                self._spawn_fine_projectile()
                self.attack_timer = self.attack_cooldown * 0.6
            all_installed = all(a["installed"] for a in self.antennas_to_install)
            if all_installed:
                self.health = 0
                self.defeated = True
                return
        to_remove = []
        for i, proj in enumerate(self.projectiles):
            proj["x"] += proj["vx"]
            proj["y"] += proj["vy"]
            proj["vy"] += 0.1
            proj["life"] -= dt
            if proj["life"] <= 0 or proj["x"] < -50 or proj["y"] > HEIGHT + 50:
                to_remove.append(i)
            else:
                pr = pygame.Rect(int(proj["x"]) - 10, int(proj["y"]) - 10, 20, 20)
                pl_rect = player.get_rect()
                if pr.colliderect(pl_rect):
                    player.take_damage(15)
                    to_remove.append(i)
        for i in reversed(to_remove):
            if i < len(self.projectiles):
                self.projectiles.pop(i)
        truck_remove = []
        for i, truck in enumerate(self.trucks):
            truck["x"] -= truck["speed"]
            truck["life"] -= dt
            if truck["x"] < -100 or truck["life"] <= 0:
                truck_remove.append(i)
            else:
                tr = pygame.Rect(int(truck["x"]) - 40, int(truck["y"]) - 25, 80, 50)
                if tr.colliderect(player.get_rect()):
                    player.take_damage(25)
                    truck_remove.append(i)
        for i in reversed(truck_remove):
            if i < len(self.trucks):
                self.trucks.pop(i)
        if self.flash_effect > 0:
            self.flash_effect -= 1
        boss_rect = pygame.Rect(int(self.boss_x) - 25, int(self.boss_y) - 70, 50, 70)
        pl_rect = player.get_rect()
        if boss_rect.colliderect(pl_rect) and player.vy > 0 and player.y < self.boss_y - 50:
            self.health -= 10
            player.vy = JUMP_FORCE
            self.flash_effect = 8

    def _body(self, s, bsx, bsy, bc_glow):
        suit_color = (40, 40, 60)
        shirt_color = (220, 220, 230)
        skin_color = (210, 180, 140)
        PEN.rect(s, suit_color, (bsx - 18, bsy - 55, 36, 40), border_radius=3)
        PEN.rect(s, shirt_color, (bsx - 6, bsy - 52, 12, 35))
        PEN.polygon(s, (150, 30, 30),
                            [(bsx, bsy - 52), (bsx - 4, bsy - 42), (bsx + 4, bsy - 42)])
        PEN.circle(s, skin_color, (bsx, bsy - 65), 12)
        PEN.circle(s, (30, 30, 30), (bsx, bsy - 65), 12, 2)
        PEN.circle(s, (30, 30, 30), (bsx - 4, bsy - 67), 2)
        PEN.circle(s, (30, 30, 30), (bsx + 4, bsy - 67), 2)
        PEN.line(s, (30, 30, 30), (bsx - 3, bsy - 60), (bsx + 3, bsy - 60), 2)
        PEN.rect(s, (20, 20, 30), (bsx - 14, bsy - 73, 28, 8), border_radius=2)
        PEN.line(s, skin_color, (bsx - 18, bsy - 50), (bsx - 30, bsy - 35), 4)
        PEN.line(s, skin_color, (bsx + 18, bsy - 50), (bsx + 30, bsy - 35), 4)
        PEN.line(s, suit_color, (bsx - 5, bsy - 15), (bsx - 8, bsy), 6)
        PEN.line(s, suit_color, (bsx + 5, bsy - 15), (bsx + 8, bsy), 6)
        bc_color = (int(180 + 75 * bc_glow), int(50 * bc_glow), int(200 + 55 * bc_glow))
        PEN.rect(s, bc_color, (bsx + 25, bsy - 40, 18, 14), border_radius=2)
        PEN.rect(s, (255, 255, 200), (bsx + 25, bsy - 40, 18, 14), 2, border_radius=2)

    def try_install_antenna(self, player_x, player_y):
        for ant in self.antennas_to_install:
            if not ant["installed"]:
                dx = player_x - ant["x"]
                dy = player_y - ant["y"]
                if abs(dx) < 40 and abs(dy) < 40:
                    ant["installed"] = True
                    return True
        return False

    def draw(self, surface, camera):
        if not self.active:
            return
        if self.glitch_active and not Motion.reduced and _VR.random() < 0.3:
            offset_x = _VR.randint(-10, 10)
            offset_y = _VR.randint(-5, 5)
            strip_h = _VR.randint(20, 80)
            strip_y = _VR.randint(0, HEIGHT - strip_h)
            strip = surface.subsurface((0, strip_y, WIDTH, strip_h)).copy()
            surface.blit(strip, (offset_x, strip_y + offset_y))
        if self.flash_effect > 0:
            flash_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            pygame.draw.rect(flash_surf, (255, 255, 255, min(40 if Motion.reduced else 255, self.flash_effect * 15)), (0, 0, WIDTH, HEIGHT))
            surface.blit(flash_surf, (0, 0))
        bsx, bsy = camera.world_to_screen(self.boss_x, self.boss_y)
        lv = 3 if Motion.reduced else int(abs(math.sin(self.briefcase_glow)) * 5)
        aura = _cached(("aura", self.phase), lambda: _glow(120, ((70, 20, 90), (90, 30, 40), (30, 60, 100), (100, 70, 20))[min(3, self.phase - 1)], 1.6))
        surface.blit(aura, (bsx - 120, bsy - 160), special_flags=pygame.BLEND_RGB_ADD)
        surface.blit(_cached(("boss", lv), lambda: ink_sprite(lambda s: self._body(s, 56, 92, lv / 5), 112, 100, (1.0, 0.55, 0.8))), (bsx - 56, bsy - 92))
        for proj in self.projectiles:
            px, py = camera.world_to_screen(proj["x"], proj["y"])
            pygame.draw.rect(surface, INK, (px - 10, py - 12, 20, 24))
            pygame.draw.rect(surface, (255, 255, 220), (px - 8, py - 10, 16, 20))
            pygame.draw.line(surface, (150, 140, 120), (px - 5, py - 4), (px + 5, py - 4), 1)
            pygame.draw.line(surface, (150, 140, 120), (px - 5, py), (px + 5, py), 1)
            pygame.draw.line(surface, (150, 140, 120), (px - 5, py + 4), (px + 3, py + 4), 1)
        for truck in self.trucks:
            tx, ty = camera.world_to_screen(truck["x"], truck["y"])
            Competitor.draw_van(surface, tx - 40, ty + 25, -1, [(0, ty - 80), (WIDTH, ty - 80)], "$$$")
        if self.antennas_to_install:                                        # las antenas cuelgan de un cable entre dos torres
            art, first, last = CityArt.current(), self.antennas_to_install[0], self.antennas_to_install[-1]
            (x0, y), (x1, _) = camera.world_to_screen(first["x"] - 110, first["y"] - 78), camera.world_to_screen(last["x"] + 110, last["y"])
            for x in (x0, x1):
                surface.blit(_cached(("pylon", art.idx), lambda: Competitor._pylon(art)), (x - 22, y - 8))
            pygame.draw.line(surface, INK, (x0, y), (x1, y), 7)
            pygame.draw.line(surface, (186, 190, 210), (x0, y), (x1, y), 3)
        for ant in self.antennas_to_install:
            ax, ay = camera.world_to_screen(ant["x"], ant["y"])
            ant["pulse"] += 0.05
            pygame.draw.rect(surface, INK, (ax - 9, ay - 84, 18, 14), border_radius=3)
            pygame.draw.rect(surface, (186, 190, 210), (ax - 7, ay - 82, 14, 10), border_radius=2)
            InstallPoint.draw_mast(surface, ax, ay, ant["installed"], ant["pulse"])
        if self.phase_transition:
            trans_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            alpha = int((40 if Motion.reduced else 150) * (1.0 - self.transition_timer / 1.5))
            pygame.draw.rect(trans_surf, (255, 255, 255, max(0, min(255, alpha))), (0, 0, WIDTH, HEIGHT))
            surface.blit(trans_surf, (0, 0))
            draw_hint(surface, f"{t('phase').upper()} {self.phase + 1}", HEIGHT // 2)

    def draw_hud(self, surface, player, camera):
        """Va después del HUD: barra al centro de la franja, avisos debajo e icono sobre el jugador."""
        cx, w = WIDTH // 2, 420
        write(surface, t("boss_name"), 28, HUD.TEXT, cx, 8, 0.5, w)
        frac = max(0, self.health / self.max_health)
        pygame.draw.rect(surface, (40, 40, 58), (cx - w // 2, 34, w, 18))
        pygame.draw.rect(surface, SIGNAL_BAD if frac > 0.5 else ORANGE if frac > 0.25 else SIGNAL_GOOD, (cx - w // 2, 34, int(w * frac), 18))
        pygame.draw.rect(surface, WHITE, (cx - w // 2, 34, w, 18), 2)
        line = f"{t('phase')} {self.phase}/{self.max_phase}"
        if self.phase == 4 and self.antennas_to_install:
            line += f"    {t('antennas')} {sum(a['installed'] for a in self.antennas_to_install)}/{len(self.antennas_to_install)}"
            write(surface, f"{max(0, self.antenna_countdown):.1f} s", 32, (255, 120, 120) if self.antenna_countdown < 5 else YELLOW, cx + w // 2, 60, 1)
            write(surface, line, 26, HUD.TEXT, cx - w // 2, 63)
        else:
            write(surface, line, 26, HUD.TEXT, cx, 63, 0.5)
        if self.controls_swapped:
            txt = get_font(28).render(t("swapped"), True, INK)
            box = pygame.Rect(0, HUD.STRIP_H, txt.get_width() + 66, 31)     # pegada a la franja: no tapa el carril alto
            box.centerx = cx
            pygame.draw.rect(surface, INK, (box.x - 3, box.y, box.w + 6, box.h + 3))
            pygame.draw.rect(surface, AMBER, box)
            swap_icon(surface, box.x + 26, box.centery, 0.9)
            surface.blit(txt, (box.x + 50, box.y + 7))
            if player.alive:
                px, py = camera.world_to_screen(player.x, player.y - 108)
                pygame.draw.circle(surface, INK, (px, py), 23)
                pygame.draw.circle(surface, AMBER, (px, py), 20)
                swap_icon(surface, px, py)
        if self.hint_time > 0 and not self.phase_transition and not self.controls_swapped:                # abajo: arriba están las antenas y los camiones
            draw_hint(surface, t(f"boss_hint_{self.phase}"), HEIGHT - 40)


# ============================================================
# SECTION 22: GAME CLASS & MAIN LOOP
# ============================================================
class Game:
    """Main game class tying all systems together."""
    save_class = SaveManager
    pause_items = ("resume", "main_menu")

    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("BAND//WIDTH - A WISP Telecom Platformer")
        self.clock = pygame.time.Clock()
        self.running = True
        self.fullscreen = False
        self.state = GameState.BOOT
        self.audio = AudioEngine()
        self.camera = Camera(WIDTH, HEIGHT)
        self.particles = ParticleSystem()
        self.weather = WeatherSystem()
        self.hud = HUD()
        self.cutscene = CutsceneManager()
        self.progression = ProgressionManager()
        self.save_manager = self.save_class()
        self.level_generator = LevelGenerator()
        self.install_minigame = InstallationMinigame()
        self.boss_fight = BossFight()
        self.boot_screen = BootScreen()
        self.lang_screen = LanguageSelectScreen()
        self.menu_screen = MainMenuScreen()
        self.char_select = CharacterSelectScreen(self.progression)
        self.city_map = CityMapScreen(self.progression)
        self.level_complete_screen = LevelCompleteScreen()
        self.game_over_screen = GameOverScreen()
        self.credits_screen = CreditsScreen()
        self.help_screen = HelpScreen()
        self.options_screen = OptionsScreen(self.audio)
        self.parallax = ParallaxBackground(0)
        self.player = None
        self.selected_char_class = Rico
        self.current_level = None
        self.current_level_num = 1
        self.current_city_idx = 0
        self.time_remaining = 180.0
        self.level_damage_taken = False
        self.level_install_score = 0
        self.signal_level = 0.8
        self.pause_selected = 0
        self.paused_from = GameState.PLAYING
        self.death_timer = 0.0
        self.exit_zone_rect = None
        self.save_failed = False
        self.saved_progression = None  # partida guardada, mientras una nueva no se guarde
        saved = self.save_manager.load()
        if saved:
            global current_language
            current_language = self.save_manager.get_language()
            Motion.reduced = self.save_manager.get_reduced_effects()
            if self.save_manager.load_progression(self.progression):
                self.menu_screen.set_has_save(True)
            self.menu_screen.easter_found = self.save_manager.get_easter_eggs()
        elif self.save_manager.damaged:
            self.menu_screen.flash_msg = t("save_damaged")
            self.menu_screen.flash_timer = 8.0
        self.lang_screen.selected = [lang[0] for lang in self.lang_screen.LANGS].index(current_language)
        self._current_music_track = None
        self.baking = self._scenery(get_city_for_level(min(30, self.progression.get_max_level())))   # fondo del menú
        self.bake_progress = 0.0
        self.loading_shown = False

    def _set_progression(self, progression):
        self.progression = progression
        self.char_select = CharacterSelectScreen(progression)
        self.city_map = CityMapScreen(progression)

    def _save(self):
        self.save_failed = not self.save_manager.save(
            self.progression, current_language, self.menu_screen.easter_found)
        # Aunque falle el disco, la partida en memoria es la vigente: Continuar sigue con ella
        self.saved_progression = None
        self.menu_screen.set_has_save(True)

    def _save_settings(self):
        if (current_language, Motion.reduced) != (self.save_manager.get_language(), self.save_manager.get_reduced_effects()):
            self.save_failed = not self.save_manager.save_settings(current_language)

    def _ensure_music(self, track):
        """Start music track if not already playing."""
        if self._current_music_track != track:
            self.audio.play_music(track)
            self._current_music_track = track

    @staticmethod
    def _scenery(city_idx, platforms=()):
        """Generador: hornea la ciudad y las plataformas en pasos cortos y entrega el avance 0..1."""
        for k in ParallaxBackground(city_idx).bake():
            yield k * (0.8 if platforms else 1.0)
        t0 = time.perf_counter()
        for i, plat in enumerate(platforms):
            plat.ready(CityArt.active)
            if time.perf_counter() - t0 > 0.03:
                yield 0.8 + 0.2 * i / len(platforms)
                t0 = time.perf_counter()

    def _bake_step(self):
        """Un paso del escenario pendiente; False cuando no queda nada."""
        step = next(self.baking, None)
        self.bake_progress = 1.0 if step is None else step
        return step is not None

    def _finish_baking(self):
        while self._bake_step():
            pass

    def _start_level(self, level_num):
        self.current_level_num = level_num
        self.current_city_idx = get_city_for_level(level_num)
        city = CITY_DATA[self.current_city_idx]
        self.current_level = self.level_generator.generate(self.current_city_idx, level_num)
        self.parallax = ParallaxBackground(self.current_city_idx)
        self.baking = self._scenery(self.current_city_idx, self.current_level.platforms)
        self.bake_progress = 0.8 if CityArt.get(self.current_city_idx).near else 0.0
        self.camera.set_bounds(0, 0, self.current_level.width, self.current_level.height)
        self.player = Player(self.selected_char_class,
                             self.current_level.spawn_x, self.current_level.spawn_y)
        self.player.set_checkpoint(self.current_level.spawn_x, self.current_level.spawn_y)
        codes = self.menu_screen.easter_found
        if "WISPA" in codes:
            self.player.speed_mult = 1.25
        if "CAMBALACHE" in codes:
            ip = self.current_level.install_points[0]
            self.current_level.npcs.append(AurelioHelper(ip.x - 25, ip.y))
        self.time_remaining = float(self.current_level.time_limit)
        self.level_damage_taken = False
        self.level_install_score = 0
        self.signal_level = 0.8
        self.death_timer = 0.0
        weather_cfg = city["weather"]
        self.weather.set_rain(weather_cfg.get("rain", 0.0))
        self.weather.set_wind(weather_cfg.get("wind", 0.0))
        self.exit_zone_rect = pygame.Rect(self.current_level.exit_x - 30,
                                           self.current_level.exit_y - 80, 60, 80)
        self.install_minigame.active = False
        FX.__init__()
        if level_num == 30:
            self.state = GameState.BOSS_FIGHT
            self.boss_fight.start()
        else:
            self.state = GameState.PLAYING

    def _complete_level(self):
        time_bonus = int(max(0, self.time_remaining) * TIME_BONUS_PER_SEC // 10)
        damage_bonus = NO_DAMAGE if not self.level_damage_taken else 0
        install_score = self.level_install_score
        total = install_score + time_bonus + damage_bonus
        under_time = self.time_remaining > self.current_level.time_limit * 0.5
        stars = self.progression.complete_level(
            self.current_level_num, total,
            no_damage=not self.level_damage_taken,
            under_time=under_time
        )
        self.level_complete_screen.setup(install_score, time_bonus, damage_bonus, stars)
        self._save()
        self.state = GameState.LEVEL_COMPLETE

    def _use_special(self):
        char = self.player.character
        level = self.current_level
        if not self.player.alive or char.special_cooldown > 0:
            return
        if isinstance(char, Rico) and not self.player.whip_to_pole(level.poles):
            return  # sin poste al alcance no gasta el cooldown
        char.activate_special()
        boss = self.boss_fight if self.state == GameState.BOSS_FIGHT else None
        if isinstance(char, Vero):
            for jammer in level.jammers:
                if math.hypot(jammer.x - self.player.x, jammer.y - self.player.y) <= char.scan_max_radius:
                    jammer.freeze()
        elif isinstance(char, DonAurelio):
            char.place_ghost(self.player.x, self.player.y)
        elif isinstance(char, MorXel):
            for jammer in level.jammers:
                jammer.freeze(char.special_duration_max)
            for comp in level.competitors:
                comp.x = (comp.patrol_left + comp.patrol_right) / 2
            if boss:
                boss.projectiles.clear()
                boss.trucks.clear()
                boss.glitch_active = boss.controls_swapped = False

    def _solid_platforms(self):
        ghost = getattr(self.player.character, 'ghost_platform', None)
        return self.current_level.platforms + ([ghost] if ghost else [])

    def _near_install_point(self):
        for ip in self.current_level.install_points:
            if not ip.completed and abs(self.player.x - ip.x) < 50 and abs(self.player.y - ip.y) < 60:
                return ip
        return None

    def _jammer_penalty(self, x, y):
        # La antena fantasma de Don Aurelio releva la señal: los jammers no la tocan
        if getattr(self.player.character, 'ghost_platform', None):
            return 0.0
        return sum(j.get_signal_penalty(x, y) for j in self.current_level.jammers)

    def _compute_signal_level(self):
        if not self.player or not self.current_level:
            return 0.8
        base = 0.8 - self._jammer_penalty(self.player.x, self.player.y) / 100.0
        if self.weather.raining:
            base -= self.weather.rain_intensity * 0.1
        return max(0.05, min(1.0, base))

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                return
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_F11 or (event.key == pygame.K_f):
                    self.fullscreen = not self.fullscreen
                    if self.fullscreen:
                        self.screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN)
                    else:
                        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
                    continue
                self._handle_key_down(event.key)
            if event.type == pygame.MOUSEBUTTONDOWN:
                self._handle_mouse_click(event.pos)

    def _handle_key_down(self, key):
        global current_language
        if self.state == GameState.BOOT:
            if key == pygame.K_RETURN or key == pygame.K_SPACE:
                self.boot_screen.done = True

        elif self.state == GameState.LANG_SELECT:
            result = self.lang_screen.handle_input(key)
            if result:
                current_language = result
                self._save_settings()
                self.state = GameState.MAIN_MENU

        elif self.state == GameState.MAIN_MENU:
            if key == pygame.K_h and not self.menu_screen.code_wants("H"):
                self.help_screen.previous_state = GameState.MAIN_MENU
                self.state = GameState.HELP
                return
            result = self.menu_screen.handle_input(key)
            if result == "start":
                if self.saved_progression is None:
                    self.saved_progression = self.progression
                self._set_progression(ProgressionManager())
                self.state = GameState.CHAR_SELECT
            elif result == "continue_game":
                if self.saved_progression is not None:
                    # Partida nueva que nunca llegó a guardarse: recuperar la anterior
                    self._set_progression(self.saved_progression)
                    self.saved_progression = None
                self.state = GameState.CITY_MAP
            elif result == "select_char":
                self.state = GameState.CHAR_SELECT
            elif result == "options":
                self.options_screen.fullscreen_on = self.fullscreen
                lang_map = {"EN": 0, "ES": 1, "PT": 2}
                self.options_screen.lang_index = lang_map.get(current_language, 1)
                self.state = GameState.OPTIONS
            elif result == "quit":
                self.running = False

        elif self.state == GameState.OPTIONS:
            result = self.options_screen.handle_input(key)
            self._save_settings()
            if result == "back":
                self.state = GameState.MAIN_MENU
            elif result == "credits":
                self.credits_screen.reset()
                self.state = GameState.CREDITS
            elif result == "toggle_fullscreen":
                self.fullscreen = self.options_screen.fullscreen_on
                if self.fullscreen:
                    self.screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN)
                else:
                    self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
            elif result == "toggle_screenshake":
                self.camera.shake_enabled = self.options_screen.screenshake_on

        elif self.state == GameState.HELP:
            if self.help_screen.handle_input(key):
                self.state = self.help_screen.previous_state or GameState.MAIN_MENU

        elif self.state == GameState.CHAR_SELECT:
            result = self.char_select.handle_input(key)
            if result:
                self.selected_char_class = result
                self.state = GameState.CITY_MAP
            elif key == pygame.K_ESCAPE:
                self.state = GameState.MAIN_MENU

        elif self.state == GameState.CITY_MAP:
            result = self.city_map.handle_input(key)
            if result is not None:
                city = CITY_DATA[result]
                first_level = city["levels"][0]
                target_level = first_level
                for lv in range(first_level, city["levels"][1] + 1):
                    if lv not in self.progression.completed_levels:
                        target_level = lv
                        break
                else:
                    target_level = first_level
                self.cutscene.start(result)
                self.baking = self._scenery(result)                         # se hornea detrás de la escena
                self.current_city_idx = result
                self.current_level_num = target_level
                self.state = GameState.CUTSCENE
            elif key == pygame.K_ESCAPE:
                self.state = GameState.MAIN_MENU

        elif self.state == GameState.CUTSCENE:
            done = self.cutscene.skip()
            if done:
                self._start_level(self.current_level_num)

        elif self.state == GameState.PLAYING:
            if key == pygame.K_ESCAPE:
                self.paused_from = self.state
                self.state = GameState.PAUSED
                self.pause_selected = 0
            elif key == pygame.K_q:
                self._use_special()
            elif key == pygame.K_h:
                self.help_screen.previous_state = GameState.PLAYING
                self.state = GameState.HELP
            elif key == pygame.K_e and self.current_level:
                ip = self._near_install_point()
                if ip:
                    self.install_minigame.start(
                        self.player.character.install_skill,
                        self._jammer_penalty(ip.x, ip.y),
                        perfect="MICHELADA" in self.menu_screen.easter_found)
                    self.state = GameState.INSTALLING
                else:
                    self.player.handle_key_down(key, self.current_level.platforms,
                                                 self.current_level.cables,
                                                 self.current_level.poles)
            else:
                if self.current_level:
                    self.player.handle_key_down(key, self.current_level.platforms,
                                                 self.current_level.cables,
                                                 self.current_level.poles)

        elif self.state == GameState.INSTALLING:
            if key == pygame.K_SPACE:
                result = self.install_minigame.lock_signal()
                if result:
                    score = self.install_minigame.get_score()
                    self.player.score += score
                    self.level_install_score += score
                    ip = self._near_install_point()
                    if ip:
                        ip.completed = True
                        ip.result = result
                    if result == "EXCELLENT":
                        self.progression.record_excellent()
                        # Combo: cada EXCELLENT consecutivo en ventana corta sube el contador
                        self.player.combo_count += 1
                        self.player.combo_timer = 3.0  # segundos
                        # Pequeño shake + ráfaga de partículas para celebración visible
                        if hasattr(self, 'camera') and hasattr(self.camera, 'shake'):
                            self.camera.shake(4)
                        for _ in range(14):
                            self.particles.emit_signal(self.player.x, self.player.y - 30, SIGNAL_GOOD)
                    else:
                        self.progression.record_not_excellent()
                        self.player.combo_count = 0
                    self.particles.emit_signal(self.player.x, self.player.y - 30,
                                               SIGNAL_GOOD if result == "EXCELLENT" else YELLOW)

        elif self.state == GameState.PAUSED:
            if key == pygame.K_ESCAPE:
                self.state = self.paused_from
            elif key == pygame.K_UP or key == pygame.K_DOWN:
                self.pause_selected = 1 - self.pause_selected
            elif key == pygame.K_RETURN:
                if self.pause_selected == 0:
                    self.state = self.paused_from
                else:
                    self.state = GameState.MAIN_MENU

        elif self.state == GameState.LEVEL_COMPLETE:
            if self.level_complete_screen.handle_input(key):
                next_level = self.current_level_num + 1
                if next_level > 30:
                    self.credits_screen.reset()
                    self.state = GameState.CREDITS
                else:
                    next_city = get_city_for_level(next_level)
                    if next_city != self.current_city_idx:
                        self.cutscene.start(next_city)
                        self.baking = self._scenery(next_city)
                        self.current_city_idx = next_city
                        self.current_level_num = next_level
                        self.state = GameState.CUTSCENE
                    else:
                        self._start_level(next_level)

        elif self.state == GameState.GAME_OVER:
            result = self.game_over_screen.handle_input(key)
            if result == "retry":
                self._start_level(self.current_level_num)
            elif result == "quit":
                self.state = GameState.MAIN_MENU

        elif self.state == GameState.CREDITS:
            if self.credits_screen.handle_input(key):
                self.state = GameState.MAIN_MENU

        elif self.state == GameState.BOSS_FIGHT:
            if key == pygame.K_ESCAPE:
                self.paused_from = self.state
                self.state = GameState.PAUSED
                self.pause_selected = 0
            elif key == pygame.K_h:
                self.help_screen.previous_state = GameState.BOSS_FIGHT
                self.state = GameState.HELP
            elif key == pygame.K_q:
                self._use_special()
            elif key == pygame.K_e:
                if self.boss_fight.try_install_antenna(self.player.x, self.player.y):
                    self.particles.emit_signal(self.player.x, self.player.y - 30, SIGNAL_GOOD)
                else:
                    self.player.handle_key_down(key, self.current_level.platforms,
                                                 self.current_level.cables,
                                                 self.current_level.poles)
            elif self.current_level:
                self.player.handle_key_down(key, self.current_level.platforms,
                                             self.current_level.cables,
                                             self.current_level.poles)

    def _handle_mouse_click(self, pos):
        if self.state == GameState.LANG_SELECT:
            result = self.lang_screen.handle_mouse(pos[0], pos[1], True)
            if result:
                global current_language
                current_language = result
                self._save_settings()
                self.state = GameState.MAIN_MENU

    def _keys_down(self):
        return pygame.key.get_pressed()

    def update(self):
        dt = 1.0 / FPS  # paso fijo: run() decide cuántos pasos tocan por frame

        # Music management based on state
        if self.state in (GameState.MAIN_MENU, GameState.CHAR_SELECT, GameState.CITY_MAP,
                          GameState.LANG_SELECT, GameState.BOOT, GameState.OPTIONS,
                          GameState.HELP, GameState.CUTSCENE):
            self._ensure_music("menu")
        elif self.state == GameState.BOSS_FIGHT or (
                self.state == GameState.PAUSED and self.paused_from == GameState.BOSS_FIGHT):
            self._ensure_music("boss")
        elif self.state in (GameState.PLAYING, GameState.INSTALLING, GameState.PAUSED):
            self._ensure_music("gameplay")
        elif self.state in (GameState.CREDITS, GameState.GAME_OVER, GameState.LEVEL_COMPLETE):
            self._ensure_music("menu")

        if self.state == GameState.BOOT:
            self.boot_screen.update(dt)
            if self.boot_screen.done:
                self.state = GameState.LANG_SELECT

        elif self.state == GameState.LANG_SELECT:
            pass

        elif self.state == GameState.MAIN_MENU:
            self.menu_screen.update(dt)

        elif self.state == GameState.OPTIONS:
            pass

        elif self.state == GameState.HELP:
            pass

        elif self.state == GameState.CHAR_SELECT:
            pass

        elif self.state == GameState.CITY_MAP:
            self.city_map.update(dt)

        elif self.state == GameState.CUTSCENE:
            self.cutscene.update(dt)
            if not self.cutscene.active:
                self._start_level(self.current_level_num)

        elif self.state == GameState.PLAYING:
            if not self.player or not self.current_level:
                return
            keys = self._keys_down()
            self.player.handle_input(keys)
            self.player.update(self._solid_platforms(),
                               self.current_level.cables,
                               self.current_level.poles, dt)
            if getattr(self.player, 'footstep_triggered', False):
                self.audio.play_sound("footstep")
            self.camera.set_target(self.player.x, self.player.y)
            self.camera.update()
            self.weather.update(dt, self.camera)
            self.weather.apply_to_player(self.player)
            self.particles.update(dt)
            FX.update(self.player, self.current_level)
            self.signal_level = self._compute_signal_level()
            self.hud.update(dt, self.player.score)
            char = self.player.character
            rebooting = isinstance(char, MorXel) and char.special_active  # camiones apagados
            for comp in list(self.current_level.competitors):
                if rebooting:
                    continue
                comp.update(dt)
                comp_rect = comp.get_rect()
                pl_rect = self.player.get_rect()
                if comp_rect.colliderect(pl_rect):
                    if self.player.vy > 0 and self.player.y < comp.y - comp.height + 10:
                        self.player.vy = JUMP_FORCE * 0.7
                        self.player.score += BEAT_COMPETITOR
                        self.particles.emit_spark(comp.x + comp.width // 2, comp.y - comp.height)
                        self.current_level.competitors.remove(comp)
                    else:
                        self.player.take_damage(20)
                        self.level_damage_taken = True
                        if hasattr(self, 'camera') and hasattr(self.camera, 'shake'):
                            self.camera.shake(8)
            for jammer in self.current_level.jammers:
                jammer.update(dt)
                if jammer.alive:
                    stomp_rect = jammer.get_stomp_rect()
                    if self.player.get_feet_rect().colliderect(stomp_rect) and self.player.vy > 0:
                        jammer.hit()
                        self.player.vy = JUMP_FORCE * 0.6
                        self.particles.emit_spark(jammer.x, jammer.y - jammer.height)
                        if not jammer.alive:
                            self.player.score += JAMMER_DESTROYED
                            self.progression.record_jammer_kill()
                            if hasattr(self, 'camera') and hasattr(self.camera, 'shake'):
                                self.camera.shake(6)
                            for _ in range(12):
                                self.particles.emit_spark(jammer.x, jammer.y - jammer.height)
            for npc in self.current_level.npcs:
                npc.update(dt)
                if npc.check_proximity(self.player.x, self.player.y) and isinstance(npc, AurelioHelper):
                    self.player.health = 100
            for ip in self.current_level.install_points:
                ip.update(dt)
            self.time_remaining = max(0.0, self.time_remaining - dt)
            if self.time_remaining <= 0:
                self.player.die()
            if not self.player.alive:
                self.death_timer += dt
                if self.death_timer > 2.0:
                    if self.player.lives > 0:
                        self.player.respawn()
                        self.death_timer = 0.0
                        if self.time_remaining <= 0:
                            self.time_remaining = float(self.current_level.time_limit)
                    else:
                        self.game_over_screen.reset()
                        self.state = GameState.GAME_OVER
            if self.player.y > self.current_level.height + 100:
                self.player.take_damage(100)
                self.level_damage_taken = True
            all_installed = all(ip.completed for ip in self.current_level.install_points)
            if all_installed and self.exit_zone_rect:
                if self.player.get_rect().colliderect(self.exit_zone_rect):
                    self._complete_level()
            if self.player.on_ground and abs(self.player.vx) < 0.1:
                if self.player.anim_state != AnimState.IDLE:
                    self.player.anim_state = AnimState.IDLE
                    self.player.character.anim_state = AnimState.IDLE

        elif self.state == GameState.INSTALLING:
            self.install_minigame.update(1.0 / FPS)
            if not self.install_minigame.active:
                self.state = GameState.PLAYING

        elif self.state == GameState.PAUSED:
            pass

        elif self.state == GameState.LEVEL_COMPLETE:
            self.level_complete_screen.update(dt)

        elif self.state == GameState.GAME_OVER:
            self.game_over_screen.update(dt)

        elif self.state == GameState.CREDITS:
            self.credits_screen.update(dt)
            if self.credits_screen.done:
                self.state = GameState.MAIN_MENU

        elif self.state == GameState.BOSS_FIGHT:
            if not self.player or not self.current_level:
                return
            keys = self._keys_down()
            if self.boss_fight.controls_swapped:
                swapped_keys = {
                    pygame.K_LEFT: pygame.K_RIGHT,
                    pygame.K_RIGHT: pygame.K_LEFT,
                    pygame.K_a: pygame.K_d,
                    pygame.K_d: pygame.K_a,
                }
                class SwappedKeys:
                    def __init__(self, original, swap_map):
                        self._original = original
                        self._swap = swap_map
                    def __getitem__(self, key):
                        return self._original[self._swap.get(key, key)]
                self.player.handle_input(SwappedKeys(keys, swapped_keys))
            else:
                self.player.handle_input(keys)
            self.player.update(self._solid_platforms(),
                               self.current_level.cables,
                               self.current_level.poles, dt)
            if getattr(self.player, 'footstep_triggered', False):
                self.audio.play_sound("footstep")
            self.camera.set_target(self.player.x, self.player.y - 120)  # el jefe y las antenas van arriba
            self.camera.update()
            self.boss_fight.update(dt, self.player)
            if self.player.y > self.current_level.height + 100:
                self.player.take_damage(100)
            self.particles.update(dt)
            FX.update(self.player, self.current_level)
            self.hud.update(dt, self.player.score)
            if self.boss_fight.defeated:
                self.progression.complete_level(30, self.player.score + 5000)
                self._save()
                self.credits_screen.reset()
                self.state = GameState.CREDITS
            if not self.player.alive:
                self.death_timer += dt
                if self.death_timer > 2.0:
                    if self.player.lives > 0:
                        self.player.respawn()
                        self.death_timer = 0.0
                        self.boss_fight.start()
                    else:
                        self.game_over_screen.reset()
                        self.state = GameState.GAME_OVER

    def render(self):
        surface = self.screen

        if self.state == GameState.BOOT:
            self.boot_screen.draw(surface)

        elif self.state == GameState.LANG_SELECT:
            self.lang_screen.draw(surface)

        elif self.state == GameState.MAIN_MENU:
            self.menu_screen.draw(surface, self.progression.unlocked_characters)

        elif self.state == GameState.CHAR_SELECT:
            self.char_select.draw(surface)

        elif self.state == GameState.CITY_MAP:
            self.city_map.draw(surface)

        elif self.state == GameState.CUTSCENE:
            self.cutscene.draw(surface)

        elif self.state == GameState.PLAYING:
            self._render_gameplay(surface)

        elif self.state == GameState.INSTALLING:
            self._render_gameplay(surface)
            self.install_minigame.draw(surface)

        elif self.state == GameState.PAUSED:
            if self.paused_from == GameState.BOSS_FIGHT:
                self._render_boss_gameplay(surface)
            else:
                self._render_gameplay(surface)
            self._render_pause_overlay(surface)

        elif self.state == GameState.LEVEL_COMPLETE:
            city = t(CITY_DATA[self.current_city_idx]["name_key"])
            self.level_complete_screen.draw(surface, self.selected_char_class, f"{city} - {self.current_level_num}")

        elif self.state == GameState.GAME_OVER:
            self.game_over_screen.draw(surface, self.selected_char_class)

        elif self.state == GameState.CREDITS:
            self.credits_screen.draw(surface)

        elif self.state == GameState.BOSS_FIGHT:
            self._render_boss_gameplay(surface)

        elif self.state == GameState.OPTIONS:
            self.options_screen.draw(surface)

        elif self.state == GameState.HELP:
            # Draw the underlying screen first, then overlay help
            prev = self.help_screen.previous_state
            if prev == GameState.PLAYING:
                self._render_gameplay(surface)
            elif prev == GameState.BOSS_FIGHT:
                self._render_boss_gameplay(surface)
            elif prev == GameState.MAIN_MENU:
                self.menu_screen.draw(surface, self.progression.unlocked_characters)
            else:
                surface.fill(BLACK)
            self.help_screen.draw(surface)

        if self.save_failed and self.state in (GameState.LEVEL_COMPLETE, GameState.CREDITS,
                                               GameState.MAIN_MENU):
            warn = fit_text(t("save_failed"), 32, WHITE, WIDTH - 40)
            pygame.draw.rect(surface, (170, 30, 40), (0, 0, WIDTH, 48))
            surface.blit(warn, (WIDTH // 2 - warn.get_width() // 2, 24 - warn.get_height() // 2))

        self._draw_over(surface)
        pygame.display.flip()

    def _draw_over(self, surface):
        """Lo que el modo stand dibuja encima; en el juego normal, nada."""

    def _render_loading(self, surface):
        """La ciudad se arma capa por capa mientras sube la señal."""
        self.parallax.draw(surface, self.camera, wait=False)
        city = t(CITY_DATA[self.current_city_idx]["name_key"])
        draw_hint(surface, f"{city} - {self.current_level_num}", HEIGHT // 2 - 20)
        draw_hint(surface, t("loading"), HEIGHT // 2 + 20)
        for i in range(5):
            h = 10 + i * 9
            r = pygame.Rect(WIDTH // 2 - 60 + i * 26, HEIGHT // 2 - 60 - h, 16, h)
            pygame.draw.rect(surface, INK, r.inflate(4, 4))
            pygame.draw.rect(surface, SIGNAL_GOOD if self.bake_progress > i / 5 else (74, 76, 100), r)
        pygame.display.flip()

    def _render_gameplay(self, surface):
        if not self.current_level:
            surface.fill(SKY_DAY)
            return
        self._finish_baking()                                               # run() ya lo hizo, salvo sin ventana
        self.parallax.draw(surface, self.camera)
        FX.ambient(surface, self.camera, self.parallax.art)
        for comp in self.current_level.competitors:
            comp.draw_pylons(surface, self.camera)
        for plat in self.current_level.platforms:
            plat.draw(surface, self.camera)
        for cable in self.current_level.cables:
            cable.draw(surface, self.camera)
        for pole in self.current_level.poles:
            pole.draw(surface, self.camera)
        self._draw_exit(surface)
        for ip in self.current_level.install_points:
            ip.draw(surface, self.camera)
        for comp in self.current_level.competitors:
            comp.draw(surface, self.camera)
        for jammer in self.current_level.jammers:
            jammer.draw(surface, self.camera)
        for npc in self.current_level.npcs:
            npc.draw(surface, self.camera)
        FX.draw(surface, self.camera)
        if self.player:
            self.player.draw(surface, self.camera)
        self.weather.draw(surface, self.camera)
        self.weather.draw_wind_particles(surface, self.camera)
        self.particles.draw(surface, self.camera)
        city_name = t(CITY_DATA.get(self.current_city_idx, CITY_DATA[0])["name_key"])
        self.hud.draw(surface, self.player, self.time_remaining,
                      city_name, self.current_level_num, self.signal_level,
                      install_points=getattr(self.current_level, 'install_points', None),
                      camera=self.camera, exit_rect=self.exit_zone_rect)
        if self.state == GameState.PLAYING and self._near_install_point():
            draw_hint(surface, t("install_prompt"), HEIGHT - 50)

    def _draw_exit(self, surface):
        """Caseta de azotea: cerrada mientras falten antenas; luego abierta, con letrero y flecha."""
        x, y = self.camera.world_to_screen(*self.exit_zone_rect.midbottom)
        x -= 8                                                              # solo el dibujo: el letrero cabe completo
        if not -80 < x < WIDTH + 80:
            return
        is_open = all(ip.completed for ip in self.current_level.install_points)
        surface.blit(exit_door(is_open), (x - 50, y - 124))
        if is_open:
            bob = 0 if Motion.reduced else int(math.sin(pygame.time.get_ticks() / 220.0) * 5)
            for c, g in ((INK, 4), (CREAM, 0)):
                pygame.draw.polygon(surface, c, [(x - 9 - g, y - 168 + bob - g), (x + 9 + g, y - 168 + bob - g), (x + 9 + g, y - 150 + bob - g), (x + 20 + g * 1.8, y - 150 + bob - g),
                                                 (x, y - 128 + bob + g * 1.4), (x - 20 - g * 1.8, y - 150 + bob - g), (x - 9 - g, y - 150 + bob - g)])

    def _render_boss_gameplay(self, surface):
        if not self.current_level:
            surface.fill((30, 20, 50))
            return
        self._finish_baking()
        self.parallax.draw(surface, self.camera)
        FX.ambient(surface, self.camera, self.parallax.art)
        for plat in self.current_level.platforms:
            plat.draw(surface, self.camera)
        for cable in self.current_level.cables:
            cable.draw(surface, self.camera)
        for pole in self.current_level.poles:
            pole.draw(surface, self.camera)
        FX.draw(surface, self.camera)
        if self.player:
            self.player.draw(surface, self.camera)
        self.boss_fight.draw(surface, self.camera)
        self.particles.draw(surface, self.camera)
        if self.player:
            city_name = t(CITY_DATA.get(self.current_city_idx, CITY_DATA[0])["name_key"])
            self.hud.draw(surface, self.player, None,  # el jefe no tiene límite de tiempo
                          city_name, self.current_level_num, self.signal_level)
            self.boss_fight.draw_hud(surface, self.player, self.camera)

    def _render_pause_overlay(self, surface):
        veil = _cached(("ink_veil",), lambda: _flat(INK))
        veil.set_alpha(165)
        surface.blit(veil, (0, 0))
        plate(surface, (WIDTH // 2 - 250, 200, 500, 176 + 62 * len(self.pause_items)), AMBER, 255)
        headline(surface, t("paused"), 84, CREAM, WIDTH // 2, 224, 0.5)
        menu_list(surface, [t(k) for k in self.pause_items], self.pause_selected, WIDTH // 2 - 200, 330, 400, 62, 40, panel=False)

    def run(self):
        pending = 0.0
        while self.running:
            self.handle_events()
            if self.state in (GameState.PLAYING, GameState.BOSS_FIGHT) and self.bake_progress < 1.0:
                if self.bake_progress < 0.8 or self.loading_shown:
                    self.loading_shown = True                                # si solo faltan plataformas son milésimas: sin parpadeo
                    self._render_loading(self.screen)
                self._bake_step()
                self.clock.tick(FPS)
                pending = 0.0                                               # el nivel espera; la pantalla no
                continue
            self.loading_shown = False
            # Máximo 5 pasos por frame: si el equipo se atora, el juego se frena en vez de saltar
            pending = min(pending + self.clock.get_time() / 1000.0, 5.0 / FPS)
            while pending >= 1.0 / FPS:
                self.update()
                pending -= 1.0 / FPS
            self.render()
            self._bake_step()                                               # menús y escenas: el fondo se arma mientras tanto
            self.clock.tick(FPS)
        pygame.quit()
        sys.exit()


# ============================================================
# SECTION 23: BOOTH MODE (--booth)
# Stand sin operador: tabla de hoy, cualquier tecla, un turno con un solo reloj, iniciales y de vuelta.
# ============================================================
BOOTH_FILE = os.path.join(os.path.expanduser("~"), "bandwidth_booth.json")


class BoothSave(SaveManager):
    """El stand ni lee ni escribe la partida del dueño."""

    def load(self):
        return None

    def save_settings(self, language):
        return True


class BoothBoard:
    """Los 5 mejores de cada día: {"2027-03-10": [["ANA", 3450], ...]}. Los días anteriores se conservan."""
    SIZE = 5

    def __init__(self):
        self.days = {}
        self.saved = True
        try:
            with open(BOOTH_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if not all(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])-\d\d", day) for day in data):
                raise ValueError("day")
            self.days = {day: [[str(name)[:3], int(score)] for name, score in rows][:self.SIZE]
                         for day, rows in data.items()}
        except FileNotFoundError:
            pass
        except Exception:                                                   # dañada: se aparta intacta y se empieza otra
            try:
                os.replace(BOOTH_FILE, BOOTH_FILE + time.strftime(".bak-%Y%m%d-%H%M%S"))
            except OSError:
                self.saved = False

    @staticmethod
    def today():
        return time.strftime("%Y-%m-%d")

    def rows(self, day=None):
        return self.days.get(day or self.today(), [])

    def rank(self, score):
        """Lugar que le toca hoy, o None si no entra. En empate gana quien llegó primero."""
        place = 1 + sum(s >= score for _, s in self.rows())
        return place if score > 0 and place <= self.SIZE else None

    def add(self, score):
        """Entra ya como AAA: si nadie firma, así se queda."""
        entry, rows = ["AAA", score], self.days.setdefault(self.today(), [])
        rows.insert(self.rank(score) - 1, entry)
        del rows[self.SIZE:]
        self.save()
        return entry

    def clear_today(self):
        self.days.pop(self.today(), None)
        self.save()

    def save(self):
        self.saved = write_json(BOOTH_FILE, self.days)


class HeldKeys(set):
    """Teclas abajo, del teclado o del control, con la forma de pygame.key.get_pressed()."""
    __getitem__ = set.__contains__


class BoothHelp(HelpScreen):
    """Lo mínimo para empezar, legible de pie: cuatro teclas y a dónde hay que llegar."""
    KEYS = ("help_move", "help_jump", "help_sprint", "help_interact")
    GOALS = ("hp_cable", "hp_antenna", "hp_exit")
    PAD = ("", "A", "LB", "B")                # las mismas acciones en un control tipo Xbox
    pad = False                               # lo último que se usó fue un control

    @staticmethod
    def _wrapped(surface, text, size, color, x, y, w):
        """Texto centrado en x, en los renglones que hagan falta."""
        line = ""
        for word in text.split(" ") + [None]:
            test = f"{line} {word}".strip() if word else None
            if test is None or (line and get_font(size).render(test, True, color).get_width() > w):
                write(surface, line, size, color, x, y, 0.5)
                line, y = word, y + size
            else:
                line = test

    @staticmethod
    def _cap(surface, x, y, w, text=None):
        """Tecla grande centrada en x; sin texto lleva las flechas."""
        r = pygame.Rect(x - w // 2, y, w, 82)
        pygame.draw.rect(surface, MUTED, r.move(0, 7), border_radius=12)
        pygame.draw.rect(surface, CREAM, r, border_radius=12)
        if text:
            write(surface, text, 50, INK, x, y + 41 - 15, 0.5)
        else:
            for d in (-1, 1):
                pygame.draw.polygon(surface, INK, [(x + d * 44, y + 41), (x + d * 14, y + 24), (x + d * 14, y + 58)])

    def draw(self, surface):
        plate(surface, (0, 0, WIDTH, HEIGHT), AMBER, 255)
        write(surface, t("controls"), 52, CREAM, WIDTH // 2, 24, 0.5)
        for i, key in enumerate(self.KEYS):
            x = 170 + i * 313
            cap, what = t(key).split(" - ", 1)
            if self.pad:
                self._cap(surface, x, 84, 130, self.PAD[i])
            elif i == 0:
                self._cap(surface, x - 74, 84, 140, cap.split(" / ")[0])
                self._cap(surface, x + 80, 84, 130)
            else:
                self._cap(surface, x, 84, max(100, get_font(50).render(cap, True, INK).get_width() + 50), cap)
            self._wrapped(surface, what, 42, HUD.TEXT, x, 196, 300)
        pygame.draw.line(surface, (112, 116, 146), (40, 292), (WIDTH - 40, 292), 2)
        for i, key in enumerate(self.GOALS):
            x = 223 + i * 417
            icon = _cached(("booth_icon", key, t("exit")), lambda: self._icon(key[3:], 170, 120))
            surface.blit(icon, icon.get_rect(center=(x, 376)))
            name, what = t(key).split(": ", 1)
            if self.pad:
                what = re.sub(r"\bE\b", self.PAD[3], what)
            write(surface, name, 46, AMBER, x, 452, 0.5)
            self._wrapped(surface, what[0].upper() + what[1:], 42, HUD.TEXT, x, 498, 390)


class BoothGame(Game):
    """El juego para una feria. Todo lo propio del stand vive aquí; sin --booth nada de esto corre."""
    save_class = BoothSave
    pause_items = ("resume",)
    TURN, IDLE, HOLD = 150.0, 30.0, 2.0       # segundos: turno completo, sin tocar nada, Ctrl+Shift+B
    CTRL = {pygame.K_LCTRL, pygame.K_RCTRL}
    SHIFT = {pygame.K_LSHIFT, pygame.K_RSHIFT}
    MODIFIERS = CTRL | SHIFT | {pygame.K_LALT, pygame.K_RALT, pygame.K_LMETA, pygame.K_RMETA, pygame.K_CAPSLOCK}
    LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    PAD_PLAY = {0: pygame.K_SPACE, 1: pygame.K_e, 2: pygame.K_e, 3: pygame.K_q}   # los demás botones corren
    PAD_ARROWS = {11: pygame.K_UP, 12: pygame.K_DOWN, 13: pygame.K_LEFT, 14: pygame.K_RIGHT}

    def __init__(self, lang="ES"):
        os.environ.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")      # un aviso del sistema no esconde el juego
        os.environ.setdefault("SDL_NO_SIGNAL_HANDLERS", "1")                # se ignora QUIT; kill debe seguir cerrando
        super().__init__()
        self.lang = lang
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN)
        pygame.mouse.set_visible(False)
        self.board = BoothBoard()
        self.held = HeldKeys()
        self.fresh = set()                                                  # apretadas en este turno: soltarlas también es actividad
        self.pads, self.pad_keys = {}, {}
        self.hold = self.notice = 0.0
        self.final = self.rank = self.cursor = 0
        self.entry = None
        self.staff_day, self.staff_sure = "", False
        self.help_screen = BoothHelp()
        self.opened = self.signed_time = 0.0                                # opened: segundos con la ayuda o las iniciales a la vista
        self.signed = None                                                  # renglón recién firmado, para que se encuentre
        self.hud.score_format, self.hud.time_size, self.hud.city_y = ",", 46, 46
        self.game_over_screen.options = ()
        self._attract()

    # ---- recorrido del visitante
    def _attract(self):
        """Volver al inicio: tabla de hoy, en silencio y en el idioma del lanzador."""
        global current_language
        current_language = self.lang
        self.state = GameState.ATTRACT
        self.turn_left = self.staff = None                                  # staff: opción elegida, o None si está cerrado
        self.idle = 0.0
        self.audio.stop_music()
        self._current_music_track = None
        self.baking = self._scenery(0)
        self._bake_step()

    def _start_turn(self):
        self._start_level(1)
        self.hud.displayed_score = 0
        self.fresh.clear()
        self.notice = self.opened = 0.0
        self.help_screen.previous_state = GameState.PLAYING
        self.state = GameState.HELP                                         # el reloj arranca al cerrarla

    def _complete_level(self):
        """Encadena el siguiente nivel sin menús; el puntaje se acumula."""
        score = self.player.score + int(self.turn_left * TIME_BONUS_PER_SEC // 10)
        if not self.level_damage_taken:
            score += NO_DAMAGE
        self._start_level(self.current_level_num % 29 + 1)                  # el jefe no tiene reloj: fuera del turno
        self.player.score = score
        self.time_remaining = self.turn_left
        self.notice = 2.0

    def _end_turn(self, title):
        self.final = self.player.score
        self.rank = self.board.rank(self.final)
        self.turn_left = None
        self.game_over_screen.reset()
        self.game_over_screen.title = title
        self.state = GameState.GAME_OVER

    def _after_turn(self):
        self.rank = self.board.rank(self.final)
        if self.rank is None:
            self._attract()
            return
        self.entry, self.cursor, self.opened = self.board.add(self.final), 0, 0.0
        self.state = GameState.INITIALS

    def update(self):
        dt = 1.0 / FPS
        self.idle += dt
        # Una tecla sostenida cuenta como alguien jugando, pero una atorada no detiene el stand más de un turno
        if self.idle >= (self.TURN if self.held else self.IDLE):
            self._attract()
        before = self.hold
        self.hold = before + dt if self.held & self.CTRL and self.held & self.SHIFT and pygame.K_b in self.held else 0.0
        if before < self.HOLD <= self.hold:
            self.staff, self.staff_sure, self.staff_day = 0, False, self.board.today()
        self.opened += dt
        self.signed_time -= dt
        if self.staff is not None:
            return
        self.notice -= dt
        if self.turn_left is not None:
            self.turn_left -= dt
            if self.turn_left <= 0:
                self._end_turn("times_up")
                return
            self.time_remaining = self.turn_left + dt                       # el nivel descuenta este mismo paso
        super().update()
        if self.state == GameState.GAME_OVER:
            if self.turn_left is not None:
                self._end_turn("connection_lost")
            elif self.game_over_screen.timer > 6.0:
                self._after_turn()

    # ---- entrada
    def _keys_down(self):
        return self.held

    def handle_events(self):
        """Sin salida para el visitante: ni F, ni F11, ni Cmd+Q o Alt+F4 (QUIT). Cierra el personal desde su panel."""
        for event in pygame.event.get():
            if event.type == pygame.KEYDOWN:
                self.help_screen.pad = False
                self._press(event.key)
            elif event.type == pygame.KEYUP:
                self._release(event.key)
            elif event.type == pygame.JOYDEVICEADDED:
                pad = pygame.joystick.Joystick(event.device_index)
                self.pads[pad.get_instance_id()] = pad                      # sin esta referencia deja de mandar eventos
            elif event.type == pygame.JOYDEVICEREMOVED:
                self.pads.pop(event.instance_id, None)
                for src in [s for s in self.pad_keys if s[0] == event.instance_id]:
                    self._pad(src, None)
            elif event.type in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP):
                down = event.type == pygame.JOYBUTTONDOWN
                self._pad((event.instance_id, event.button), self._pad_button(event.button) if down else None)
            elif event.type == pygame.JOYHATMOTION:
                self._pad_stick(event.instance_id, "hat", 0, event.value[0])
                self._pad_stick(event.instance_id, "hat", 1, -event.value[1])
            elif event.type == pygame.JOYAXISMOTION and event.axis < 2:
                self._pad_stick(event.instance_id, "stick", event.axis, event.value)

    def _press(self, key):
        self.idle = 0.0
        self.held.add(key)
        self.fresh.add(key)
        if self.staff is not None:
            self._staff_key(key)
        else:
            self._handle_key_down(key)

    def _release(self, key):
        self.held.discard(key)
        if key in self.fresh:                                               # si no, pasar de 150 a 30 s lo sacaba al soltar
            self.fresh.discard(key)
            self.idle = 0.0

    def _pad(self, src, key):
        """Cada botón o eje aprieta una tecla y suelta la que tenía."""
        old = self.pad_keys.pop(src, None)
        if key:
            self.pad_keys[src] = key
        if old != key:
            self._release(old)
            if key:
                self.help_screen.pad = True
                self._press(key)

    def _pad_button(self, button):
        if button in self.PAD_ARROWS:
            return self.PAD_ARROWS[button]
        if self.state in (GameState.PLAYING, GameState.INSTALLING) and self.staff is None:
            return self.PAD_PLAY.get(button, pygame.K_LSHIFT)
        return pygame.K_RETURN

    def _pad_stick(self, pad, name, axis, value):
        less, more = ((pygame.K_LEFT, pygame.K_RIGHT), (pygame.K_UP, pygame.K_DOWN))[axis]
        self._pad((pad, name, axis), less if value < -0.6 else more if value > 0.6 else None)

    def _handle_key_down(self, key):
        global current_language
        if key in self.MODIFIERS or (key == pygame.K_b and self.held & self.CTRL):
            return                                                          # el atajo del personal no cuenta como "cualquier tecla"
        if self.state == GameState.ATTRACT:
            if key in (pygame.K_LEFT, pygame.K_RIGHT):
                langs = list(STRINGS)
                current_language = langs[(langs.index(current_language) + (1 if key == pygame.K_RIGHT else -1)) % len(langs)]
            else:
                self._start_turn()
        elif self.state == GameState.HELP:
            if self.turn_left is None:
                if self.opened < 1.0:                                    # dos toques seguidos no se la saltan
                    return
                self.turn_left = self.TURN
            self.state = self.help_screen.previous_state
        elif self.state == GameState.PAUSED:
            self.state = self.paused_from
        elif self.state == GameState.GAME_OVER:
            if self.game_over_screen.timer > 1.5:                           # quien venía saltando no se brinca su puntaje
                self._after_turn()
        elif self.state == GameState.INITIALS:
            if self.opened >= 1.0:                                          # quien sigue apretando botones no firma AAA sin querer
                self._initials_key(key)
        else:
            super()._handle_key_down(key)

    def _initials_key(self, key):
        i, name, typed = self.cursor, self.entry[0], pygame.key.name(key).upper()
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.signed, self.signed_time = self.entry, 8.0
            self._attract()
            return
        if key in (pygame.K_LEFT, pygame.K_BACKSPACE):
            self.cursor = max(0, i - 1)
        elif key == pygame.K_RIGHT:
            self.cursor = min(2, i + 1)
        elif key in (pygame.K_UP, pygame.K_DOWN) or (len(typed) == 1 and typed in self.LETTERS):
            if len(typed) > 1:
                typed = self.LETTERS[(self.LETTERS.index(name[i]) + (1 if key == pygame.K_UP else -1)) % len(self.LETTERS)]
            else:
                self.cursor = min(2, i + 1)
            self.entry[0] = name[:i] + typed + name[i + 1:]
            self.board.save()

    @staticmethod
    def _day_name(day):
        _, month, number = day.split("-")
        return t("date").format(day=int(number), month=t("months").split()[int(month) - 1])

    def _staff_days(self):
        return sorted({*self.board.days, self.board.today()})

    def _staff_key(self, key):
        sure, self.staff_sure = self.staff_sure, False                      # cualquier otra tecla cancela el borrado
        if key == pygame.K_ESCAPE:
            self.staff = None
        elif key in (pygame.K_UP, pygame.K_DOWN):
            self.staff = (self.staff + (1 if key == pygame.K_DOWN else -1)) % 3
        elif key in (pygame.K_LEFT, pygame.K_RIGHT):
            days = self._staff_days()
            i = days.index(self.staff_day) + (1 if key == pygame.K_RIGHT else -1)
            self.staff_day = days[max(0, min(len(days) - 1, i))]
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self.staff == 0:
                self.staff = None
            elif self.staff == 2:
                self.running = False
            else:
                self.staff_day = self.board.today()                         # se ve lo que se va a borrar
                if sure:
                    self.board.clear_today()
                else:
                    self.staff_sure = bool(self.board.rows())               # vacía no hay nada que confirmar

    # ---- dibujo (docs: booth-mode-comp.html)
    @staticmethod
    def _line(surface, text, size, color, x, y, h, align=0.0, max_w=WIDTH):
        """Texto centrado en un renglón de alto h."""
        write(surface, text, size, color, x, y + h // 2 - round(size * 0.3), align, max_w)

    @staticmethod
    def _panel(surface, rect):
        """Placa con filo completo: sobre el velo, la placa sola no se distingue."""
        plate(surface, rect, alpha=255)
        pygame.draw.rect(surface, (112, 116, 146), rect, 2)

    @staticmethod
    def _veil(surface):
        MainMenuScreen.draw_scene(surface, CHARACTER_CLASSES, 1205)
        veil = _cached(("ink_veil",), lambda: _flat(INK))
        veil.set_alpha(235)
        surface.blit(veil, (0, 0))

    @staticmethod
    def _arrow(surface, x, y, dx, dy, r=9):
        """Triángulo ámbar que apunta hacia (dx, dy)."""
        pygame.draw.polygon(surface, AMBER, [(x + dx * r, y + dy * r), (x - dx * r + dy * r, y - dy * r + dx * r),
                                             (x - dx * r - dy * r, y - dy * r - dx * r)])

    def _draw_rows(self, surface, rows, x, y, w):
        if not rows:
            for i, part in enumerate(re.split(r"(?<=\.) ", t("board_empty"))):
                self._line(surface, part, 38, HUD.TEXT, x + 22, y + 40 + i * 40, 40, max_w=w - 44)
        for i, (name, score) in enumerate(rows):
            color = CREAM if i == 0 else HUD.TEXT
            new = self.signed_time > 0 and rows[i] is self.signed
            if new:
                color = INK
                pygame.draw.rect(surface, AMBER, (x + 8, y + i * 40 + 1, w - 16, 38))
            self._line(surface, str(i + 1), 38, INK if new else MUTED, x + 22, y + i * 40, 40)
            self._line(surface, name, 38, color, x + 66, y + i * 40, 40)
            self._line(surface, f"{score:,}", 38, color, x + w - 22, y + i * 40, 40, 1)

    def _draw_over(self, surface):
        if self.staff is not None:
            self._draw_staff(surface)
        elif self.state == GameState.ATTRACT:
            MainMenuScreen.draw_scene(surface, CHARACTER_CLASSES, 1205)
            self._draw_attract(surface)
        elif self.state == GameState.INITIALS:
            self._draw_initials(surface)
        elif self.state == GameState.GAME_OVER:
            self._draw_end(surface)
        elif self.state == GameState.HELP:
            if self.turn_left is not None:                                  # el reloj sigue corriendo: que se vea
                self._line(surface, self._clock(), 46, AMBER, WIDTH - 40, 24, 30, 1)
            if self.turn_left is not None or self.opened >= 1.0:
                self._call(surface, WIDTH // 2, 614, 0.5)
        elif self.state in (GameState.PAUSED, GameState.INSTALLING):
            self.hud._draw_time(surface, self.time_remaining)               # encima del velo
        elif self.notice > 0:
            headline(surface, t("level_complete"), 84, SIGNAL_GOOD, WIDTH // 2, 130, 0.5)

    def _clock(self):
        return f"{t('time_label')}: {int(self.turn_left) // 60:02d}:{int(self.turn_left) % 60:02d}"

    def _call(self, surface, x, y, align=0.0):
        """El llamado a tocar cualquier tecla (o botón, si lo último que se usó fue un control), latiendo despacio."""
        txt = get_font(54).render(t("any_button" if self.help_screen.pad else "any_key"), True, INK)
        r = pygame.Rect(x - int((txt.get_width() + 40) * align), y, txt.get_width() + 40, 78)
        k = 0 if Motion.reduced else 0.5 - 0.5 * math.cos(pygame.time.get_ticks() / 320.0)
        pygame.draw.rect(surface, INK, r.inflate(8, 8))
        pygame.draw.rect(surface, [int(a + (b - a) * k * 0.6) for a, b in zip(AMBER, (255, 240, 200))], r)
        pygame.draw.rect(surface, (255, 232, 170), (r.x, r.y, r.w, 3))
        self._line(surface, t("any_button" if self.help_screen.pad else "any_key"), 54, INK, r.centerx, r.y, r.h, 0.5)

    def _draw_end(self, surface):
        """Fin del turno: si entró a la tabla se celebra; si no, queda la escena de conexión perdida."""
        timer, x, y = self.game_over_screen.timer, 288, 250
        if self.rank:
            LevelCompleteScreen.draw_scene(surface, self.selected_char_class, timer)
            x, y = 880, 320
            headline(surface, f"#{self.rank} {t('today_rank')}", 170, AMBER, x, 130, 0.5, 660)
            title = t(self.game_over_screen.title)
            w = get_font(40).render(title, True, HUD.TEXT).get_width() + 36
            plate(surface, (x - w // 2, 66, w, 48))
            self._line(surface, title, 40, HUD.TEXT, x, 67, 48, 0.5)
        plate(surface, (x - 200, y, 400, 170), AMBER, 255)
        self._line(surface, t("score"), 38, HUD.TEXT, x, y + 12, 50, 0.5)
        self._line(surface, f"{self.final:,}", 96, AMBER, x, y + 66, 90, 0.5, 360)
        if timer > 1.5:
            self._call(surface, x if self.rank else 88, y + 196, 0.5 if self.rank else 0)

    def _draw_attract(self, surface):
        x, y, w = 66, 234, 406
        plate(surface, (x, y, w, 266))
        self._line(surface, t("today_board"), 42, CREAM, x + 22, y + 6, 50, max_w=w - 44)
        self._draw_rows(surface, self.board.rows(), x, y + 56, w)
        self._call(surface, x, 538)
        plate(surface, (76, 656, 250, 44))
        for i, lang in enumerate(STRINGS):
            cx = 151 + i * 50
            if lang == current_language:
                pygame.draw.rect(surface, AMBER, (cx - 25, 661, 50, 34))
            self._line(surface, lang, 30, INK if lang == current_language else HUD.TEXT, cx, 656, 44, 0.5)
        self._arrow(surface, 102, 678, -1, 0)
        self._arrow(surface, 300, 678, 1, 0)

    def _draw_initials(self, surface):
        self._veil(surface)
        x, y, w, mid = 330, 145, 620, WIDTH // 2
        self._panel(surface, (x, y, w, 430))
        self._line(surface, f"#{self.rank} {t('today_rank')}", 74, CREAM, mid, y + 16, 84, 0.5)
        self._line(surface, f"{self.final:,}", 44, HUD.TEXT, mid, y + 100, 40, 0.5)
        self._line(surface, t("initials"), 36, HUD.TEXT, mid, y + 140, 56, 0.5, w - 60)
        for i, letter in enumerate(self.entry[0]):
            box, on = pygame.Rect(mid - 150 + i * 106, y + 221, 88, 100), i == self.cursor
            pygame.draw.rect(surface, AMBER if on else MUTED, box, 2)
            self._line(surface, letter, 88, CREAM if on else HUD.TEXT, box.centerx, box.y, 100, 0.5)
            if on:
                self._arrow(surface, box.centerx, box.y - 16, 0, -1)
                self._arrow(surface, box.centerx, box.bottom + 15, 0, 1)
        self._line(surface, t("initials_hint"), 30, HUD.TEXT, mid, y + 346, 60, 0.5, w - 60)

    def _draw_staff(self, surface):
        self._veil(surface)
        x, y, w = 107, 190, 620
        self._panel(surface, (x, y, w, 340 if self.board.saved else 390))
        self._line(surface, t("staff_title"), 50, CREAM, x + w // 2, y + 16, 80, 0.5, w - 60)
        menu_list(surface, [t("staff_back"), t("staff_sure" if self.staff_sure else "staff_clear"), t("staff_close")],
                  self.staff, x + 12, y + 92, w - 24, 62, 38, panel=False)
        if not self.board.saved:
            self._line(surface, t("board_unsaved"), 33, (255, 154, 140), x + w // 2, y + 312, 62, 0.5, w - 60)
        x, w, days = 747, 406, self._staff_days()                           # al lado, la tabla de cada día
        self._panel(surface, (x, y, w, 290))
        self._line(surface, t("today_board") if self.staff_day == self.board.today() else self._day_name(self.staff_day),
                   42, CREAM, x + w // 2, y + 12, 50, 0.5, w - 100)
        if self.staff_day != days[0]:
            self._arrow(surface, x + 30, y + 37, -1, 0)
        if self.staff_day != days[-1]:
            self._arrow(surface, x + w - 30, y + 37, 1, 0)
        self._draw_rows(surface, self.board.rows(self.staff_day), x, y + 72, w)
        arrows = (((0, -1), (0, 1)), "ENTER", ((-1, 0), (1, 0)), "ESC")     # pie: qué hace cada tecla
        x = 107
        for k, what in zip(arrows, t("staff_keys").split("|")):
            if isinstance(k, str):
                x = write(surface, k, 34, AMBER, x, 612).right + 12
            else:
                for d in k:
                    self._arrow(surface, x + 9, 623, *d)
                    x += 26
                x += 4
            x = write(surface, what, 34, HUD.TEXT, x, 612).right + 52


def main():
    if "--booth" not in sys.argv[1:]:
        return Game()
    lang = next((a[7:].upper() for a in sys.argv[1:] if a.startswith("--lang=")), "ES")
    return BoothGame(lang if lang in STRINGS else "ES")


if __name__ == '__main__':
    try:
        game = main()
        game.run()
    except Exception:
        if "--booth" not in sys.argv[1:]:
            raise
        traceback.print_exc()
        sys.exit(1)                 # sin el diálogo de error de la app: el lanzador lo reabre
