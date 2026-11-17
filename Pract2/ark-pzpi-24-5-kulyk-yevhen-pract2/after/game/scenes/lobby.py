import pygame
import game.settings
from game.settings import WIDTH, HEIGHT
import os
from game.scenes.base_scene import BaseScene
from game.scenes.menu_item import MenuItem

class LobbyScene(BaseScene):
    def __init__(self):
        super().__init__()
        self.exit_game = False 
        self.title_font = pygame.font.SysFont("arial", 48, bold=True)
        self.text_font = pygame.font.SysFont("arial", 28)
        self.ui_font = pygame.font.SysFont("arial", 24)
        self.menu_items = [
            MenuItem("START GAME", "game"),
            MenuItem("SKINS SHOP", "shop"),
            MenuItem("SETTINGS", "settings"),
        ]
        self.selected_index = 0
        self.music_started = False
        self.click = None
        self.music_path = os.path.join(
            game.settings.SOUNDS_PATH, "lobby.mp3",
        )
        self.click_path = os.path.join(
            game.settings.SOUNDS_PATH, "klick.mp3"
        )
        try:
            if os.path.exists(self.click_path):
                self.click = pygame.mixer.Sound(self.click_path)
                self.click.set_volume(game.settings.SFX_VOLUME)
        except pygame.error:
            self.click = None
        self._start_music()

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.exit_game = True
                try:
                    if self.click:
                        self.click.play()
                except pygame.error:
                    pass
                return
            
            if event.key == pygame.K_UP:
                self.selected_index = (self.selected_index - 1) % len(self.menu_items)
                try:
                    if self.click:
                        self.click.play()
                except pygame.error:
                    pass
            elif event.key == pygame.K_DOWN:
                self.selected_index = (self.selected_index + 1) % len(self.menu_items)
                try:
                    if self.click:
                        self.click.play()
                except pygame.error:
                    pass
            elif event.key == pygame.K_RETURN:
                action = self.menu_items[self.selected_index].action
                if action == "game":
                    self._stop_music()
                try:
                    if self.click:
                        self.click.play()
                except pygame.error:
                    pass
                self.next_scene = action

    def update(self, dt):
        pass

    def draw(self, screen):
        screen.fill((20, 20, 30))

        title = self.title_font.render("TOMB OF THE MASK", True, (255, 215, 120))
        title_shadow = self.title_font.render("TOMB OF THE MASK", True, (100, 50, 0))
        screen.blit(title_shadow, title_shadow.get_rect(center=(WIDTH // 2 + 3, HEIGHT // 2 - 37)))
        screen.blit(title, title.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 40)))

        hint = self.text_font.render("ARROWS TO SELECT, ENTER TO START", True, (180, 180, 190))
        screen.blit(hint, hint.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 20)))

        base_y = HEIGHT // 2 + 70
        for i, item in enumerate(self.menu_items):
            is_selected = i == self.selected_index
            color = (255, 215, 120) if is_selected else (220, 220, 220)
            text = self.text_font.render(item.label, True, color)
            x = WIDTH // 2
            y = base_y + i * 40
            screen.blit(text, text.get_rect(center=(x, y)))
            if is_selected:
                marker = self.text_font.render(">", True, (255, 215, 120))
                screen.blit(marker, marker.get_rect(center=(x - 120, y)))

        exit_hint = self.ui_font.render("PRESS ESC TO EXIT", True, (200, 200, 200))
        screen.blit(exit_hint, exit_hint.get_rect(center=(WIDTH // 2, HEIGHT - 20)))
        
        self.draw_crystal_ui(screen, self.ui_font)

    def _start_music(self):
        if self.music_started:
            return
        try:
            if pygame.mixer.music.get_busy():
                return
        except pygame.error:
            pass
        if not os.path.exists(self.music_path):
            return
        try:
            pygame.mixer.music.load(self.music_path)
            pygame.mixer.music.set_volume(game.settings.MUSIC_VOLUME)
            pygame.mixer.music.play(-1)
            self.music_started = True
        except pygame.error:
            pass
    def _stop_music(self):
        try:
            if pygame.mixer.music.get_busy():
                pygame.mixer.music.stop()
        except pygame.error:
            pass
        self.music_started = False
