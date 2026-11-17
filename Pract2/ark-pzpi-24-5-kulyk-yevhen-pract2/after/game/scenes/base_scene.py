import pygame
import game.settings


class BaseScene:
    def __init__(self):
        self.next_scene = None

    def handle_event(self, event):
        pass

    def update(self, dt):
        pass

    def draw(self, screen):
        pass

    def draw_crystal_ui(self, screen, font, right=20, top=20, outline=2):
        """Плашка з кількістю кристалів у правому верхньому куті."""
        amount = game.settings.TOTAL_CRYSTALS
        text_surf = font.render(str(amount), True, (255, 255, 255))

        box_width = text_surf.get_width() + 50
        box_height = 36
        x = screen.get_width() - box_width - right
        y = top

        pygame.draw.rect(screen, (30, 30, 40), (x, y, box_width, box_height), border_radius=18)
        pygame.draw.rect(screen, (60, 60, 70), (x, y, box_width, box_height), width=2, border_radius=18)

        self.draw_crystal_icon(screen, x + 20, y + box_height // 2, 8, (0, 255, 255), outline)
        screen.blit(text_surf, (x + 40, y + (box_height - text_surf.get_height()) // 2))

    def draw_crystal_icon(self, screen, cx, cy, r, color, outline=2):
        """Ромб-кристал із білим контуром."""
        points = [
            (cx, cy - r - 2),
            (cx + r, cy),
            (cx, cy + r + 2),
            (cx - r, cy),
        ]
        pygame.draw.polygon(screen, color, points)
        pygame.draw.polygon(screen, (255, 255, 255), points, outline)
