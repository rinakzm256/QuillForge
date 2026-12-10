import pygame
import sys
import os

# Import core backend systems
from logic.game_controller import GameController

# Game States
STATE_WORLD = "WORLD"
STATE_COMPUTER = "COMPUTER"


class QuillForgeApp:
    def __init__(self):
        pygame.init()
        pygame.font.init()

        # Window Geometry Setup
        self.SCREEN_WIDTH = 1024
        self.SCREEN_HEIGHT = 768
        self.screen = pygame.display.set_mode((self.SCREEN_WIDTH, self.SCREEN_HEIGHT))
        pygame.display.set_caption("QuillForge - 2D Diegetic Workspace")
        self.clock = pygame.time.Clock()

        # Initialize Backend Game Controller
        self.controller = GameController()
        self.db = self.controller.db
        self.ai = self.controller.ai

        # Primary App State
        self.state = STATE_WORLD

        # Player Avatar (2D World Movement)
        self.player_pos = pygame.math.Vector2(self.SCREEN_WIDTH // 2, self.SCREEN_HEIGHT // 2 + 100)
        self.player_speed = 220
        self.player_size = 32

        # In-World Interactive Desk Hotspot
        self.computer_desk_rect = pygame.Rect(452, 220, 120, 80)

        # Diegetic Computer Monitor Canvas Geometry
        self.monitor_frame = pygame.Rect(60, 40, 904, 680)
        self.screen_canvas = pygame.Rect(80, 60, 864, 600)

        # Computer OS Active Tab State: "board" | "editor" | "library"
        self.active_tab = "board"

        # Editor & Contract Data Session States
        self.contracts = self.controller.generate_contracts()
        self.manuscript_text = ""
        self.status_message = "Welcome to QuillForge OS. Select a contract to begin."

        # Fonts
        self.font_sm = pygame.font.SysFont("Consolas", 14)
        self.font_md = pygame.font.SysFont("Arial", 15)
        self.font_lg = pygame.font.SysFont("Arial", 19, bold=True)

    def run(self):
        running = True
        while running:
            dt = self.clock.tick(60) / 1000.0  # Delta time

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                self.handle_events(event)

            self.update(dt)
            self.draw()
            pygame.display.flip()

        pygame.quit()
        sys.exit()

    def handle_events(self, event):
        # -------------------------------------------------------------
        # WORLD STATE INPUT
        # -------------------------------------------------------------
        if self.state == STATE_WORLD:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_e:
                player_rect = pygame.Rect(self.player_pos.x, self.player_pos.y, self.player_size, self.player_size)
                if player_rect.colliderect(self.computer_desk_rect):
                    self.state = STATE_COMPUTER

        # -------------------------------------------------------------
        # COMPUTER STATE INPUT (Diegetic Interaction)
        # -------------------------------------------------------------
        elif self.state == STATE_COMPUTER:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    # Step away from computer back to 2D world
                    self.state = STATE_WORLD

                # Active Typing in the Text Editor Tab
                elif self.active_tab == "editor":
                    if event.key == pygame.K_BACKSPACE:
                        self.manuscript_text = self.manuscript_text[:-1]
                    elif event.key == pygame.K_RETURN:
                        self.manuscript_text += "\n"
                    elif event.unicode and event.key != pygame.K_TAB:
                        self.manuscript_text += event.unicode

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                mx, my = event.pos
                self.handle_computer_clicks(mx, my)

    def handle_computer_clicks(self, mx, my):
        # 1. Navigation Tabs
        tab_y = self.screen_canvas.y + 60
        btn_board = pygame.Rect(self.screen_canvas.x + 20, tab_y, 120, 32)
        btn_editor = pygame.Rect(self.screen_canvas.x + 150, tab_y, 140, 32)
        btn_library = pygame.Rect(self.screen_canvas.x + 300, tab_y, 120, 32)

        if btn_board.collidepoint(mx, my):
            self.active_tab = "board"
            return
        elif btn_editor.collidepoint(mx, my):
            self.active_tab = "editor"
            return
        elif btn_library.collidepoint(mx, my):
            self.active_tab = "library"
            return

        content_y = tab_y + 45

        # 2. Job Board Tab Interactions
        if self.active_tab == "board":
            for i, c in enumerate(self.contracts):
                card_y = content_y + (i * 125)
                accept_btn = pygame.Rect(self.screen_canvas.x + 680, card_y + 65, 140, 36)
                if accept_btn.collidepoint(mx, my):
                    self.controller.active_contract = c
                    self.manuscript_text = ""
                    self.status_message = f"Contract Accepted: {c['publisher']['name']}"
                    self.active_tab = "editor"
                    break

        # 3. Text Editor Tab Interactions
        elif self.active_tab == "editor":
            submit_btn = pygame.Rect(self.screen_canvas.x + 660, content_y + 10, 180, 36)
            if submit_btn.collidepoint(mx, my):
                if self.controller.active_contract:
                    success, msg = self.controller.process_submission(self.manuscript_text)
                    self.status_message = msg
                    if success:
                        self.manuscript_text = ""
                        self.contracts = self.controller.generate_contracts()
                else:
                    self.status_message = "No active contract selected to submit!"

        # 4. Library Tab Interactions
        elif self.active_tab == "library":
            upgrade_btn = pygame.Rect(self.screen_canvas.x + 20, content_y + 140, 240, 42)
            if upgrade_btn.collidepoint(mx, my):
                balance = self.db.get_wallet_balance()
                if balance >= 500:
                    self.db.upgrade_library(500)
                    self.status_message = "Library project successfully upgraded!"
                else:
                    self.status_message = "Insufficient funds! Need 500 Coins."

    def update(self, dt):
        if self.state == STATE_WORLD:
            keys = pygame.key.get_pressed()
            move = pygame.math.Vector2(0, 0)
            if keys[pygame.K_w] or keys[pygame.K_UP]: move.y -= 1
            if keys[pygame.K_s] or keys[pygame.K_DOWN]: move.y += 1
            if keys[pygame.K_a] or keys[pygame.K_LEFT]: move.x -= 1
            if keys[pygame.K_d] or keys[pygame.K_RIGHT]: move.x += 1

            if move.length() > 0:
                move = move.normalize()
                new_pos = self.player_pos + move * self.player_speed * dt
                
                # Room Boundaries
                if 0 <= new_pos.x <= self.SCREEN_WIDTH - self.player_size:
                    self.player_pos.x = new_pos.x
                if 0 <= new_pos.y <= self.SCREEN_HEIGHT - self.player_size:
                    self.player_pos.y = new_pos.y

    def draw(self):
        self.screen.fill((30, 34, 42))  # Room Background Floor

        if self.state == STATE_WORLD:
            self.draw_world()
        elif self.state == STATE_COMPUTER:
            self.draw_world()              # Render background world
            self.draw_diegetic_computer()  # Render computer frame and interactive canvas

    def draw_world(self):
        # Desk Furniture Object
        pygame.draw.rect(self.screen, (55, 65, 80), self.computer_desk_rect, border_radius=6)
        desk_lbl = self.font_sm.render("PC Desk [E]", True, (220, 220, 220))
        self.screen.blit(desk_lbl, (self.computer_desk_rect.x + 15, self.computer_desk_rect.y + 30))

        # Player Avatar Body
        pygame.draw.rect(self.screen, (230, 80, 80), (self.player_pos.x, self.player_pos.y, self.player_size, self.player_size), border_radius=4)

        # Hotspot Interaction Hint
        player_rect = pygame.Rect(self.player_pos.x, self.player_pos.y, self.player_size, self.player_size)
        if player_rect.colliderect(self.computer_desk_rect):
            hint = self.font_md.render("Press 'E' to open Computer Terminal", True, (100, 255, 180))
            self.screen.blit(hint, (self.SCREEN_WIDTH // 2 - 130, self.SCREEN_HEIGHT - 50))
        else:
            hint = self.font_sm.render("Use WASD/Arrow keys to move", True, (140, 145, 155))
            self.screen.blit(hint, (20, self.SCREEN_HEIGHT - 35))

    def draw_diegetic_computer(self):
        # Outer Physical Monitor Frame
        pygame.draw.rect(self.screen, (20, 24, 30), self.monitor_frame, border_radius=14)
        pygame.draw.rect(self.screen, (50, 56, 68), self.monitor_frame, width=6, border_radius=14)

        # Computer Screen Surface Canvas
        pygame.draw.rect(self.screen, (16, 20, 28), self.screen_canvas)

        # Header Taskbar
        taskbar = pygame.Rect(self.screen_canvas.x, self.screen_canvas.y, self.screen_canvas.width, 50)
        pygame.draw.rect(self.screen, (28, 34, 46), taskbar)

        # System Header Bar Data
        balance, lib_level = self.db.get_player_data()
        os_title = self.font_lg.render("QuillForge OS v1.0", True, (0, 210, 255))
        wallet_txt = self.font_md.render(f"Coins: {balance}", True, (255, 215, 0))
        esc_txt = self.font_sm.render("[ESC] Step Away", True, (255, 100, 100))

        self.screen.blit(os_title, (taskbar.x + 20, taskbar.y + 12))
        self.screen.blit(wallet_txt, (taskbar.x + 380, taskbar.y + 15))
        self.screen.blit(esc_txt, (taskbar.x + taskbar.width - 150, taskbar.y + 17))

        # Render Interactive Tabs
        tab_y = self.screen_canvas.y + 60
        btn_board = pygame.Rect(self.screen_canvas.x + 20, tab_y, 120, 32)
        btn_editor = pygame.Rect(self.screen_canvas.x + 150, tab_y, 140, 32)
        btn_library = pygame.Rect(self.screen_canvas.x + 300, tab_y, 120, 32)

        pygame.draw.rect(self.screen, (0, 132, 255) if self.active_tab == "board" else (35, 42, 54), btn_board, border_radius=4)
        pygame.draw.rect(self.screen, (0, 132, 255) if self.active_tab == "editor" else (35, 42, 54), btn_editor, border_radius=4)
        pygame.draw.rect(self.screen, (0, 132, 255) if self.active_tab == "library" else (35, 42, 54), btn_library, border_radius=4)

        self.screen.blit(self.font_sm.render("Job Board", True, (255, 255, 255)), (btn_board.x + 25, btn_board.y + 7))
        self.screen.blit(self.font_sm.render("Manuscript Editor", True, (255, 255, 255)), (btn_editor.x + 10, btn_editor.y + 7))
        self.screen.blit(self.font_sm.render("Library", True, (255, 255, 255)), (btn_library.x + 32, btn_library.y + 7))

        # Status Bar / Notification Toast Banner
        status_bar = pygame.Rect(self.screen_canvas.x + 20, self.screen_canvas.y + self.screen_canvas.height - 35, 824, 25)
        pygame.draw.rect(self.screen, (24, 30, 40), status_bar, border_radius=4)
        self.screen.blit(self.font_sm.render(f"System: {self.status_message[:100]}", True, (180, 200, 220)), (status_bar.x + 10, status_bar.y + 4))

        # Active View Canvas Rendering
        content_y = tab_y + 45
        if self.active_tab == "board":
            self.draw_job_board_tab(content_y)
        elif self.active_tab == "editor":
            self.draw_editor_tab(content_y)
        elif self.active_tab == "library":
            self.draw_library_tab(content_y)

    def draw_job_board_tab(self, start_y):
        for i, c in enumerate(self.contracts[:3]):  # Show up to 3 contracts
            pub = c["publisher"]
            p_data = c["prompt"]
            card_y = start_y + (i * 125)

            card = pygame.Rect(self.screen_canvas.x + 20, card_y, 824, 115)
            pygame.draw.rect(self.screen, (26, 33, 44), card, border_radius=6)
            pygame.draw.rect(self.screen, (40, 50, 65), card, width=1, border_radius=6)

            t1 = self.font_md.render(f"[{pub['tier']}] {pub['name']} | Genre: {p_data['genre']} | Pay: {c['base_pay']} Coins", True, (255, 255, 255))
            t2 = self.font_sm.render(f"Brief: {p_data['topic']}", True, (180, 200, 220))
            
            self.screen.blit(t1, (card.x + 15, card.y + 12))
            self.screen.blit(t2, (card.x + 15, card.y + 38))

            # Accept Button
            accept_btn = pygame.Rect(card.x + 660, card.y + 65, 140, 36)
            pygame.draw.rect(self.screen, (0, 180, 120), accept_btn, border_radius=4)
            self.screen.blit(self.font_md.render("Accept", True, (255, 255, 255)), (accept_btn.x + 45, accept_btn.y + 8))

    def draw_editor_tab(self, start_y):
        active_c = self.controller.active_contract

        # Contract Info Header
        info_str = f"Active Brief: {active_c['publisher']['name']} - Topic: {active_c['prompt']['topic']}" if active_c else "No active contract selected!"
        self.screen.blit(self.font_md.render(info_str, True, (0, 210, 255)), (self.screen_canvas.x + 20, start_y + 10))

        # Submit Manuscript Button
        submit_btn = pygame.Rect(self.screen_canvas.x + 660, start_y + 5, 180, 36)
        pygame.draw.rect(self.screen, (0, 180, 120) if active_c else (60, 70, 80), submit_btn, border_radius=4)
        self.screen.blit(self.font_md.render("Submit Manuscript", True, (255, 255, 255)), (submit_btn.x + 25, submit_btn.y + 8))

        # Text Editor Box
        text_box = pygame.Rect(self.screen_canvas.x + 20, start_y + 50, 824, 380)
        pygame.draw.rect(self.screen, (22, 27, 36), text_box, border_radius=6)
        pygame.draw.rect(self.screen, (45, 55, 72), text_box, width=2, border_radius=6)

        # Render Text & Word Count
        lines = self.manuscript_text.split("\n")
        for i, line in enumerate(lines[-15:]):
            txt = self.font_sm.render(line, True, (240, 240, 240))
            self.screen.blit(txt, (text_box.x + 15, text_box.y + 15 + (i * 22)))

        words = len(self.manuscript_text.split())
        word_count_lbl = self.font_sm.render(f"Word Count: {words}", True, (150, 160, 175))
        self.screen.blit(word_count_lbl, (text_box.x + text_box.width - 150, text_box.y + text_box.height - 25))

    def draw_library_tab(self, start_y):
        card = pygame.Rect(self.screen_canvas.x + 20, start_y, 824, 400)
        pygame.draw.rect(self.screen, (26, 33, 44), card, border_radius=6)

        _, lib_level = self.db.get_player_data()
        title = self.font_lg.render("Town Library Restoration", True, (255, 255, 255))
        lvl_str = self.font_md.render(f"Current Library Level: {lib_level}", True, (0, 210, 255))
        desc = self.font_sm.render("Invest in local community upgrades to expand your writing operations.", True, (180, 200, 220))

        self.screen.blit(title, (card.x + 20, card.y + 20))
        self.screen.blit(lvl_str, (card.x + 20, card.y + 55))
        self.screen.blit(desc, (card.x + 20, card.y + 85))

        # Upgrade Button
        upgrade_btn = pygame.Rect(card.x + 20, card.y + 140, 240, 42)
        pygame.draw.rect(self.screen, (0, 180, 120), upgrade_btn, border_radius=6)
        self.screen.blit(self.font_md.render("Upgrade Level (500 Coins)", True, (255, 255, 255)), (upgrade_btn.x + 20, upgrade_btn.y + 10))


if __name__ == "__main__":
    app = QuillForgeApp()
    app.run()