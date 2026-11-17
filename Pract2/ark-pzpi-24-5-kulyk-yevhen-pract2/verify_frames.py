"""Перевірка того, що рефакторинг не змінив поведінку гри.

Скрипт без вікна відмальовує ключові кадри всіх сцен і друкує
SHA-1 кожного кадру та сцени, на які ведуть переходи меню.
Запуск для обох версій і порівняння результатів:

    python verify_frames.py before > before.txt
    python verify_frames.py after > after.txt
    fc before.txt after.txt      (Linux/macOS: diff before.txt after.txt)
"""
import hashlib
import os
import random
import sys

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

root = os.path.abspath(sys.argv[1])
sys.path.insert(0, root)
os.chdir(root)
random.seed(2026)

import pygame

pygame.init()
pygame.mixer.init()
screen = pygame.display.set_mode((480, 750))

import game.level as level
import game.settings as settings
from game.scenes.game_scene import GameScene
from game.scenes.lobby import LobbyScene
from game.scenes.settings_scene import SettingsScene
from game.scenes.shop import ShopScene


def shot(name, scene):
    screen.fill((0, 0, 0))
    scene.draw(screen)
    digest = hashlib.sha1(pygame.image.tobytes(screen, "RGB")).hexdigest()
    print(name, digest[:16])


def press(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key))


for crystals in (0, 7, 123):
    settings.TOTAL_CRYSTALS = crystals
    shot(f"lobby_crystals_{crystals}", LobbyScene())
    shot(f"shop_crystals_{crystals}", ShopScene())

lobby = LobbyScene()
for _ in range(4):
    shot(f"lobby_selected_{lobby.selected_index}", lobby)
    press(lobby, pygame.K_DOWN)

for index in range(3):
    lobby = LobbyScene()
    lobby.selected_index = index
    press(lobby, pygame.K_RETURN)
    print("lobby_enter", index, "->", lobby.next_scene)

menu = SettingsScene()
shot("settings_start", menu)
press(menu, pygame.K_RIGHT)
press(menu, pygame.K_DOWN)
press(menu, pygame.K_LEFT)
shot("settings_adjusted", menu)
print("volumes", round(settings.MUSIC_VOLUME, 4), round(settings.SFX_VOLUME, 4))
press(menu, pygame.K_DOWN)
press(menu, pygame.K_RETURN)
print("settings_back ->", menu.next_scene)

settings.TOTAL_CRYSTALS = 5
random.seed(7)
scene = GameScene()
shot("game_waiting", scene)
press(scene, pygame.K_RETURN)
shot("game_started", scene)
level.LEVEL_MAP = [row.replace("C", "0") for row in level.LEVEL_MAP]
shot("game_exit_open", scene)
press(scene, pygame.K_p)
shot("game_paused", scene)
