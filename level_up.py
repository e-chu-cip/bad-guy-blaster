"""Experimental Level UP: a separate world with shuffled building challenges."""

from collections import Counter
from dataclasses import dataclass
from itertools import permutations
import math
import random

import pygame


VIEW_WIDTH, VIEW_HEIGHT = 730, 700
WORLD_WIDTH, WORLD_HEIGHT = VIEW_WIDTH * 2, VIEW_HEIGHT
TUNNEL_LENGTH = 660
TUNNEL_LEFT = 35
TUNNEL_ZOMBIES = 3
UNDERWATER_LIMIT = 180_000
UNDERWATER_TRIES = 2
SPAWN_CLEARANCE = 120
SPAWN_PROTECTION_MS = 3000
UNLOCK_LEVEL = 6
RANGE_TRIES = 3
LAVA_JUMPS = 5
LAVA_JUMP_MS = 500
LAVA_FALL_MS = 900
CHALLENGES = {"yellow": "tunnel", "blue": "underwater", "pink": "range",
              "purple": "range", "red": "lava"}
OUTDOOR_COUNTS = {"red": 8, "green": 3, "blue": 3, "yellow": 2}
COLORS = {"red": (220, 55, 55), "purple": (145, 65, 200),
          "blue": (40, 105, 230), "yellow": (245, 205, 35), "pink": (245, 110, 175)}
WHITE, BLACK = (255, 255, 255), (15, 20, 25)

INSTRUCTIONS = (
    ("Welcome to Level UP", (
        "A new adventure, separate from your normal game and leaderboard.",
        "Start with 7 lives, 10 normal bullets, and 6 Mega bullets.",
        "Explore a white outdoor world twice the width of the black world.",
        "Move with WASD or arrows. The view scrolls as you explore.",
        "SPACE fires normal bullets; M fires Mega bullets. Click to aim/fire.",
        "There is no store or Hide Out. Outdoor math earns more ammo.",
        "Four buildings get four different random door colors each visit.",
        f"Defeat all {sum(OUTDOOR_COUNTS.values())} outdoor robots AND complete all four buildings to win.",
    )),
    ("Earn the keys", (
        "Outdoors: 8 red, 3 green, 3 blue, and 2 yellow robots.",
        "Yellow door: defeat ALL 8 outdoor red robots.",
        "Pink and purple doors: defeat ALL 3 greens and at least 1 yellow.",
        f"Blue door: defeat ALL {sum(OUTDOOR_COUNTS.values())} outdoor robots.",
        "Red door: defeat at least 4 reds and BOTH yellow robots.",
        "Walk to the front of a building, then press E or ENTER to enter.",
        "Normal bullets defeat reds; greens need two hits and reappear.",
        "Blue robots need Mega bullets. One Mega defeats any robot.",
        "Yellow contact costs 3 lives. Other robot contact costs 1.",
        "Only outdoor kills earn keys. Building enemies do not count.",
    )),
    ("Outdoor math and finishing", (
        "Math pauses outdoor action. Type an answer and press ENTER.",
        "A correct answer earns normal bullets, even in a Mega pair.",
        "Solve both questions of a Mega pair within 20 seconds for 1 Mega.",
        "Math continues outdoors even after every outdoor robot is defeated.",
        "Outdoor math pauses while visiting a building.",
        "E / ENTER: approach an unlocked door and read its instructions.",
        "Each building explains its own challenge before you begin it.",
        "ESC outdoors pauses Level UP. Its outdoor guide is available there.",
        "Clear the outdoors and every building that appeared to win Level UP!",
    )),
)

BUILDING_INSTRUCTIONS = {
    "tunnel": ("Zombie tunnel", (
        f"Run through a yellow tunnel with {TUNNEL_ZOMBIES} moving zombies.",
        "The longer tunnel gives the zombies more room to spread out.",
        "Zombies cannot be killed. Do not let any zombie touch you.",
        "Reach the green exit on the right to earn 1 Ice and 1 extra life.",
        "A touch or leaving early returns you outside without losing a life.",
        "Retry freely. Cleared buildings cannot reward twice.",
        "Outside tunnels, press I to arm Ice, then touch a robot to freeze it.",
        "One Ice freezes one robot for 4 seconds without contact damage.",
        "There is no math or shooting in the zombie tunnel.",
    )),
    "range": ("Frozen shooting", (
        "You cannot move, but you can aim and shoot. Clearing Pink earns 1 life.",
        "Defeat all 4 red and 4 blue targets. They cannot hurt you.",
        "Each try gives 6 normal bullets and 6 Mega bullets for this room.",
        "Unused challenge ammo is discarded. Your outdoor ammo stays safe.",
        "Aim with the mouse or arrow keys. SPACE: normal; M: Mega.",
        "Blue targets need Mega bullets. There is no math in this room.",
        "Run out of both ammo types before clearing the targets: lose the try.",
        "Leaving early loses the try. Every retry starts with 8 fresh targets.",
        "You have 3 tries shared between Pink and Purple in this Level UP game.",
        "If no tries remain for an unfinished building, Level UP ends.",
    )),
    "underwater": ("Underwater challenge", (
        "Explore a blue underwater world the size of one black world.",
        "There are no interior walls: defeat 6 green and 2 yellow robots.",
        "You have 3 minutes of time inside the room to clear all 8.",
        "Math earns normal ammo and Mega pairs, here and every 30 seconds.",
        "Type answers and press ENTER. Math pauses robots and the room timer.",
        "You have 2 tries per Level UP game. Begin Challenge spends one try.",
        "Running out of time costs 1 life and resets this room for a retry.",
        "Leaving early spends the try; each retry resets enemies and time.",
        "If both tries end without clearing Blue, Level UP ends.",
        "Losing all your lives ends Level UP. It does not change your old game.",
    )),
    "lava": ("Lava Challenge", (
        "Stand on wooden blocks above the lava. Complete 5 jumps to cross.",
        "For each jump, type the math answer and press ENTER to check it.",
        "Once correct, press J to jump to the next wooden block.",
        "One-bullet questions: 10 seconds. Two-bullet questions: 20 seconds.",
        "Answer AND press J before that question's timer runs out.",
        "A wrong answer or timeout makes you fall into lava and lose 1 life.",
        "Leaving early also costs 1 life. Retrying starts from the first block.",
        "There is no movement or shooting. Your outdoor ammo stays unchanged.",
        "The timer starts after Begin Challenge; each landing starts a question.",
        "Finish to earn 1 Bomb: press Z outdoors to throw it at robots.",
    )),
}


@dataclass
class Building:
    color: str
    rect: pygame.Rect
    completed: bool = False
    enemies: list | None = None
    elapsed: int = 0

    @property
    def door(self):
        return pygame.Rect(self.rect.centerx - 14, self.rect.bottom - 32, 28, 32)


class LevelUpWorld:
    def __init__(self, enemy_factory, problem_factory, move, previous_colors=()):
        self.enemy_factory, self.problem_factory, self.move = enemy_factory, problem_factory, move
        self.state = "intro"
        self.help_page = 0
        self.help_return = None
        self.closed = False
        self.lives, self.basic, self.mega, self.ice = 7, 10, 6, 0
        self.bombs = 0
        self.ice_armed = False
        self.range_ammo = {"basic": 0, "mega": 0}
        self.range_attempts = Counter()
        self.underwater_attempts = 0
        self.end_reason = ""
        self.player = pygame.Rect(700, 340, 30, 30)
        self.facing = pygame.Vector2(1, 0)
        self.move_remainder = pygame.Vector2()
        self.camera = pygame.Vector2()
        self.bullets = []
        self.kills = Counter()
        self.message = ""
        self.message_until = 0
        self.invincible_until = 0
        self.math_problem = None
        self.math_answer = ""
        self.math_rounds = 0
        self.math_pair = False
        self.math_second = False
        self.next_math_at = 0
        self.last_tick = pygame.time.get_ticks()
        self.current_building = None
        self.pending_building = None
        self.return_position = self.player.topleft
        self.room_entered_at = 0
        self.paused_at = 0
        chosen = random.sample(list(COLORS), 4)
        if len(previous_colors) == 4:
            chosen = random.choice([order for order in permutations(COLORS, 4)
                                    if all(color != previous_colors[i] for i, color in enumerate(order))])
        positions = [(160, 100), (1180, 100), (160, 490), (1180, 490)]
        self.buildings = [Building(color, pygame.Rect(x, y, 100, 85))
                          for color, (x, y) in zip(chosen, positions)]
        self.boundary = [pygame.Rect(0, 0, WORLD_WIDTH, 20),
                         pygame.Rect(0, WORLD_HEIGHT - 20, WORLD_WIDTH, 20),
                         pygame.Rect(0, 0, 20, WORLD_HEIGHT),
                         pygame.Rect(WORLD_WIDTH - 20, 0, 20, WORLD_HEIGHT)]
        self.fences = [pygame.Rect(350, 180, 180, 18), pygame.Rect(850, 450, 200, 18),
                       pygame.Rect(500, 520, 18, 120), pygame.Rect(1000, 160, 18, 160),
                       pygame.Rect(340, 330, 150, 18), pygame.Rect(600, 160, 18, 130),
                       pygame.Rect(760, 540, 160, 18), pygame.Rect(1120, 330, 18, 120),
                       pygame.Rect(700, 80, 170, 18), pygame.Rect(650, 410, 130, 18)]
        self.trees = [pygame.Rect(380, 390, 40, 50), pygame.Rect(800, 150, 40, 50),
                      pygame.Rect(1060, 560, 40, 50)]
        self.walls = self.boundary + self.fences + self.trees + [b.rect for b in self.buildings]
        self.outdoor_enemies = []
        for kind, count in OUTDOOR_COUNTS.items():
            for _ in range(count):
                enemy = self.enemy_factory(0, 0, 2.1, kind)
                enemy.world = "level_up"
                self._place(enemy, self.outdoor_enemies, self.walls, WORLD_WIDTH, WORLD_HEIGHT)
                self.outdoor_enemies.append(enemy)
        self._place_player_safely(self.outdoor_enemies, self.walls, WORLD_WIDTH, WORLD_HEIGHT,
                                  self.player.topleft)

    @property
    def door_colors(self):
        return tuple(b.color for b in self.buildings)

    def _place(self, enemy, others, walls, width, height):
        candidates = [pygame.Rect(x, y, 30, 30)
                      for y in range(55, height - 45, 55) for x in range(55, width - 45, 55)]
        candidates = [r for r in candidates if not any(r.inflate(12, 12).colliderect(w) for w in walls)
                      and not r.colliderect(self.player.inflate(SPAWN_CLEARANCE * 2, SPAWN_CLEARANCE * 2))
                      and not any(r.inflate(12, 12).colliderect(e.rect) for e in others if e is not enemy and e.active)]
        if not candidates:
            raise RuntimeError("No clear Level UP enemy spawn position.")
        enemy.rect = random.choice(candidates)
        enemy.active = True
        enemy.change_timer = 0

    def _place_player_safely(self, enemies, walls, width, height, preferred):
        """Choose clear ground at arrival; it remains ordinary ground afterward."""
        active = [e for e in enemies if e.active]
        bounds = pygame.Rect(20, 20, width - 40, height - 40)

        def open_ground(rect):
            return (bounds.contains(rect) and not any(rect.inflate(8, 8).colliderect(w) for w in walls)
                    and not any(rect.colliderect(e.rect) for e in active))

        def roomy(rect):
            return not any(rect.inflate(SPAWN_CLEARANCE * 2, SPAWN_CLEARANCE * 2).colliderect(e.rect)
                           for e in active)

        preferred_rect = pygame.Rect(*preferred, self.player.width, self.player.height)
        if open_ground(preferred_rect) and roomy(preferred_rect):
            destination = preferred_rect
        else:
            candidates = [pygame.Rect(x, y, self.player.width, self.player.height)
                          for y in range(30, height - 50, 30) for x in range(30, width - 50, 30)]
            candidates = [r for r in candidates if open_ground(r)]
            if not candidates:
                raise RuntimeError("No clear Level UP player spawn position.")
            spacious = [r for r in candidates if roomy(r)]
            destination = max(spacious or candidates,
                              key=lambda r: min((pygame.Vector2(r.center).distance_squared_to(e.rect.center)
                                                 for e in active), default=0))
        self.player.topleft = destination.topleft
        self.move_remainder.update(0, 0)
        self.camera.x = max(0, min(width - VIEW_WIDTH, self.player.centerx - VIEW_WIDTH // 2))
        self.invincible_until = pygame.time.get_ticks() + SPAWN_PROTECTION_MS

    def key_unlocked(self, color):
        if color == "red":
            return self.kills["red"] >= 4 and self.kills["yellow"] >= 2
        if color == "yellow":
            return self.kills["red"] >= OUTDOOR_COUNTS["red"]
        if color in ("purple", "pink"):
            return self.kills["green"] >= OUTDOOR_COUNTS["green"] and self.kills["yellow"] >= 1
        return all(self.kills[kind] == count for kind, count in OUTDOOR_COUNTS.items())

    def range_tries_left(self):
        return max(0, RANGE_TRIES - sum(self.range_attempts.values()))

    def underwater_tries_left(self):
        return max(0, UNDERWATER_TRIES - self.underwater_attempts)

    def _say(self, text):
        self.message = text
        self.message_until = pygame.time.get_ticks() + 3500

    def buttons(self):
        if self.state == "building_intro":
            return {"cancel_challenge": pygame.Rect(160, 625, 300, 50),
                    "begin_challenge": pygame.Rect(540, 625, 300, 50)}
        if self.state == "intro":
            buttons = {"back": pygame.Rect(30, 625, 180, 50)}
            if self.help_page:
                buttons["previous"] = pygame.Rect(235, 625, 180, 50)
            if self.help_page < len(INSTRUCTIONS) - 1:
                buttons["next"] = pygame.Rect(440, 625, 180, 50)
            buttons["start"] = pygame.Rect(655, 625, 300, 50)
            return buttons
        if self.state == "pause":
            return {"resume": pygame.Rect(350, 270, 300, 55),
                    "instructions": pygame.Rect(350, 355, 300, 55),
                    "quit": pygame.Rect(350, 440, 300, 55)}
        if self.state in ("won", "lost"):
            return {"quit": pygame.Rect(350, 570, 300, 55)}
        return {"leave": pygame.Rect(750, 625, 235, 50)} if self.state != "outside" else {}

    def handle_click(self, position):
        for action, rect in self.buttons().items():
            if not rect.collidepoint(position):
                continue
            if action == "begin_challenge":
                self.start_building_challenge()
            elif action == "cancel_challenge":
                self.cancel_building_intro()
            elif action == "next":
                self.help_page += 1
            elif action == "previous":
                self.help_page -= 1
            elif action in ("quit", "back"):
                if self.help_return:
                    self.state, self.help_return = "pause", None
                else:
                    self.closed = True
            elif action in ("resume", "start"):
                if self.help_return:
                    self.state, self.help_return = "pause", None
                elif self.paused_at:
                    self._resume()
                else:
                    self.state = "outside"
                    self.invincible_until = pygame.time.get_ticks() + SPAWN_PROTECTION_MS
                    self.next_math_at = pygame.time.get_ticks() + 15_000
                    self.last_tick = pygame.time.get_ticks()
            elif action == "instructions":
                self.state, self.help_return, self.help_page = "intro", "pause", 0
            elif action == "leave":
                self.leave_room(failed=self.state in ("tunnel", "lava"))
            return
        if self.state in ("outside", "range", "underwater") and not self.math_problem and position[0] < VIEW_WIDTH:
            target = pygame.Vector2(position) + self.camera
            self._aim(target - pygame.Vector2(self.player.center))
            self.shoot()

    def _aim(self, direction):
        if pygame.Vector2(direction).length_squared():
            self.facing = pygame.Vector2(direction).normalize()

    def aim_at(self, position):
        if self.state in ("outside", "range", "underwater") and not self.math_problem and position[0] < VIEW_WIDTH:
            self._aim(pygame.Vector2(position) + self.camera - pygame.Vector2(self.player.center))

    def handle_key(self, event):
        if self.state == "lava" and self.lava_falling_at is not None:
            return  # Finish the fall before returning outside or accepting input.
        if self.state == "building_intro":
            if event.key == pygame.K_ESCAPE:
                self.cancel_building_intro()
            return  # Starting requires an explicit click after reading this building's rules.
        if self.state in ("intro", "pause", "won", "lost"):
            if event.key == pygame.K_ESCAPE:
                if self.state == "intro" and self.help_return:
                    self.state, self.help_return = "pause", None
                elif self.state == "pause":
                    self._resume()
                else:
                    self.closed = True
            return
        if event.key == pygame.K_ESCAPE:
            if self.state == "outside":
                self.state = "pause"
                self.paused_at = pygame.time.get_ticks()
            else:
                self.leave_room(failed=self.state in ("tunnel", "lava"))
            return
        if self.state == "lava" and event.key == pygame.K_j:
            self.jump_lava()
            return
        if self.math_problem:
            if self.state == "lava" and self.lava_ready:
                return  # Keep the checked answer visible until J or the deadline.
            if event.key == pygame.K_RETURN:
                self.answer_math()
            elif event.key == pygame.K_BACKSPACE:
                self.math_answer = self.math_answer[:-1]
            else:
                char = getattr(event, "unicode", "")
                if char and char in "0123456789" and len(self.math_answer) < 3:
                    self.math_answer += char
            return
        if event.key in (pygame.K_e, pygame.K_RETURN) and self.state == "outside":
            nearest = min(self.buildings, key=lambda b: pygame.Vector2(b.door.midbottom).distance_to(self.player.center))
            if pygame.Vector2(nearest.door.midbottom).distance_to(self.player.center) <= 75:
                self.enter_building(nearest)
            else:
                self._say("Walk to a door, then press E.")
        elif event.key == pygame.K_SPACE:
            self.shoot()
        elif event.key == pygame.K_m:
            self.shoot(mega=True)
        elif event.key == pygame.K_z:
            self.launch_bomb()
        elif event.key == pygame.K_i and self.state in ("outside", "range", "underwater"):
            self.ice_armed = not self.ice_armed if self.ice else False
        elif self.state == "range":
            directions = {pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0),
                          pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1)}
            if event.key in directions:
                self._aim(directions[event.key])

    def _shift_outdoor_timers(self, delta):
        self.next_math_at += delta
        if self.math_problem:
            self.math_started += delta
            self.pair_started += delta
        for enemy in self.outdoor_enemies:
            enemy.frozen_until += delta
            if not enemy.active:
                enemy.reappear_at += delta

    def _resume(self):
        now = pygame.time.get_ticks()
        self._shift_outdoor_timers(now - self.paused_at)
        self.paused_at = 0
        self.last_tick = now
        self.state = "outside"

    def enter_building(self, building):
        if self.state != "outside" or self.math_problem:
            return False
        if building.completed:
            self._say("This building is already complete.")
            return False
        if CHALLENGES[building.color] == "range" and self.range_tries_left() == 0:
            self._say("No shooting-challenge tries left in this Level UP game.")
            return False
        if CHALLENGES[building.color] == "underwater" and self.underwater_tries_left() == 0:
            self._say("No underwater tries left in this Level UP game.")
            return False
        if not self.key_unlocked(building.color):
            self._say("Locked. Check the door's key rule in the side panel.")
            return False
        self.pending_building = building
        self.building_intro_started = pygame.time.get_ticks()
        self.state = "building_intro"
        return True

    def cancel_building_intro(self):
        if self.state != "building_intro":
            return
        now = pygame.time.get_ticks()
        self._shift_outdoor_timers(now - self.building_intro_started)
        self.pending_building = None
        self.state = "outside"
        self.last_tick = now

    def start_building_challenge(self):
        if self.state != "building_intro" or self.pending_building is None:
            return False
        building = self.pending_building
        if CHALLENGES[building.color] == "range" and self.range_tries_left() == 0:
            self.cancel_building_intro()
            return False
        if CHALLENGES[building.color] == "underwater" and self.underwater_tries_left() == 0:
            self.cancel_building_intro()
            return False
        self.cancel_building_intro()
        self.current_building = building
        self.return_position = self.player.topleft
        self.room_entered_at = pygame.time.get_ticks()
        self.last_tick = self.room_entered_at
        self.bullets.clear()
        self.move_remainder.update(0, 0)
        self.camera.update(0, 0)
        kind = CHALLENGES[building.color]
        if kind == "tunnel":
            self.state = "tunnel"
            self.player.topleft = (TUNNEL_LEFT + 10, 335)
            self.zombies = []
            for i in range(TUNNEL_ZOMBIES):
                enemy = self.enemy_factory(TUNNEL_LEFT + 80 + i * ((TUNNEL_LENGTH - 160) // (TUNNEL_ZOMBIES - 1)),
                                           235 + (i % 4) * 48, 1, "zombie")
                enemy.dy = 1.1 if i % 2 else -1.1
                enemy.leftover_y = 0.0
                self.zombies.append(enemy)
        elif kind == "range":
            self.state = "range"
            self.player.topleft = (350, 565)
            self.facing.update(0, -1)
            self.range_attempts[building.color] += 1
            self.range_ammo = {"basic": 6, "mega": 6}
            building.enemies = [self.enemy_factory(65 + i * 78, 215, 1.3, "red" if i < 4 else "blue")
                                for i in range(8)]
        elif kind == "lava":
            self.state = "lava"
            self.lava_step = 0
            self.lava_jumping_at = None
            self.lava_falling_at = None
            self.lava_blocks = [pygame.Rect(40 + i * 120, 460, 50, 28)
                                for i in range(LAVA_JUMPS + 1)]
            self.player.midbottom = self.lava_blocks[0].midtop
            self._new_lava_problem()
        else:
            self.state = "underwater"
            self.player.topleft = (350, 600)
            self.underwater_attempts += 1
            building.enemies, building.elapsed = None, 0
            if building.enemies is None:
                building.enemies = []
                for kind in ["green"] * 6 + ["yellow"] * 2:
                    enemy = self.enemy_factory(0, 0, 2.1, kind)
                    self._place(enemy, building.enemies, [], VIEW_WIDTH, VIEW_HEIGHT)
                    building.enemies.append(enemy)
        self.invincible_until = pygame.time.get_ticks() + 1500
        if self.state == "underwater":
            self.begin_math()
        return True

    def leave_room(self, failed=False, completed=False):
        if self.state not in ("tunnel", "range", "underwater", "lava"):
            return
        now = pygame.time.get_ticks()
        building = self.current_building
        shooting_challenge = self.state == "range"
        underwater_challenge = self.state == "underwater"
        zombie_challenge = self.state == "tunnel"
        room_math = self.state == "underwater" and self.math_problem is not None
        if self.state == "lava":
            if self.lava_falling_at is not None and now - self.lava_falling_at < LAVA_FALL_MS:
                return
            if not completed:
                failed = True
            self.math_problem = None
            self.math_answer = ""
            self.lava_jumping_at = None
            self.lava_falling_at = None
        if shooting_challenge:
            failed = not completed
            self.range_ammo = {"basic": 0, "mega": 0}
            building.enemies = None
        if self.state == "underwater":
            if not room_math:
                building.elapsed += max(0, now - self.last_tick)
            self.last_tick = now
            if building.elapsed >= UNDERWATER_LIMIT:
                building.enemies, building.elapsed = None, 0
                failed, completed = True, False
        if room_math:
            self._finish_regular_math(now)
        if underwater_challenge and not completed:
            building.enemies, building.elapsed = None, 0
        if completed and not building.completed:
            building.completed = True
            if self.state == "tunnel":
                self.ice += 1
                self.lives += 1
                self._say("Tunnel cleared! +1 Ice and +1 life. I arms Ice.")
            elif self.state == "lava":
                self.bombs += 1
                self._say("Lava cleared! +1 Bomb. Press Z outdoors to throw it.")
            elif shooting_challenge and building.color == "pink":
                self.lives += 1
                self._say("Pink building cleared! +1 life!")
            else:
                self._say(f"{building.color.title()} building cleared!")
        if failed and shooting_challenge:
            self._say(f"Shooting try lost. {self.range_tries_left()} tries remain for Pink/Purple.")
        elif zombie_challenge and not completed:
            self._say("Tunnel try ended. No life lost. You can retry.")
        elif failed:
            self.lives = max(0, self.lives - 1)
            self._say(f"Underwater failed: -1 life. {self.underwater_tries_left()} tries left."
                      if underwater_challenge else "Challenge failed: lost 1 life. You can retry.")
        elif underwater_challenge and not completed:
            self._say(f"Underwater try ended. {self.underwater_tries_left()} tries left.")
        self._shift_outdoor_timers(now - self.room_entered_at)
        self._place_player_safely(self.outdoor_enemies, self.walls, WORLD_WIDTH, WORLD_HEIGHT,
                                  self.return_position)
        self.move_remainder.update(0, 0)
        self.state = "outside" if self.lives else "lost"
        if shooting_challenge and self.range_tries_left() == 0 and any(
                CHALLENGES[b.color] == "range" and not b.completed for b in self.buildings):
            self.state = "lost"
            self.end_reason = "No shooting tries left for an unfinished Pink/Purple building."
        if underwater_challenge and not completed and self.underwater_tries_left() == 0:
            self.state = "lost"
            self.end_reason = "No underwater tries left for the Blue building."
        self.current_building = None
        self.bullets.clear()
        self.invincible_until = now + SPAWN_PROTECTION_MS
        self.last_tick = now
        self._check_win()

    def _check_win(self):
        if self.lives and not self.outdoor_enemies and all(b.completed for b in self.buildings):
            self.state = "won"

    def begin_math(self):
        if self.state not in ("outside", "underwater") or self.math_problem:
            return
        now = pygame.time.get_ticks()
        self.math_pair = self.math_rounds == 0 or random.random() < 1 / 3 or self.mega == 0
        self.math_rounds += 1
        self.math_second = False
        self.pair_started = now
        self.math_started = now
        self.math_problem = self.problem_factory(15, two_bullet=self.math_pair)
        self.math_answer = ""
        if self.state != "outside":
            self.room_math_started = now

    def _finish_regular_math(self, now):
        if self.state == "underwater":
            pause = max(0, now - self.room_math_started)
            if self.state == "underwater":
                for enemy in self.current_building.enemies or []:
                    enemy.frozen_until += pause
                    if not enemy.active:
                        enemy.reappear_at += pause
            self.invincible_until += pause
            self.last_tick = now
            self.next_room_math_at = now + 30_000
        else:
            self.next_math_at = now + 30_000
        self.math_problem = None
        self.math_answer = ""

    def _new_lava_problem(self):
        self.math_problem = self.problem_factory(15, two_bullet=self.lava_step % 2 == 1)
        self.math_answer = ""
        self.lava_ready = False
        self.lava_limit = 10 if self.math_problem.reward == 1 else 20
        self.lava_deadline = pygame.time.get_ticks() + self.lava_limit * 1000

    def jump_lava(self):
        if self.state != "lava" or self.lava_jumping_at is not None or self.lava_falling_at is not None:
            return
        if pygame.time.get_ticks() >= self.lava_deadline:
            self._fall_into_lava("Time's up! Falling into lava: -1 life.")
        elif self.lava_ready:
            self.math_problem = None
            self.math_answer = ""
            self.lava_jumping_at = pygame.time.get_ticks()
        else:
            self._say("Solve the question and press ENTER before jumping with J.")

    def _fall_into_lava(self, message):
        if self.state != "lava" or self.lava_falling_at is not None:
            return
        self.lava_falling_at = pygame.time.get_ticks()
        self.lava_fall_origin = pygame.Vector2(self.player.center)
        self.lava_fall_message = message
        self.lava_jumping_at = None
        self.lava_ready = False
        self.math_problem = None
        self.math_answer = ""
        self._say(message)

    def _update_lava(self, now):
        if self.lava_falling_at is not None:
            progress = min(1, (now - self.lava_falling_at) / LAVA_FALL_MS)
            self.player.center = (round(self.lava_fall_origin.x + 70 * progress),
                                  round(self.lava_fall_origin.y + 300 * progress * progress))
            if progress == 1:
                message = self.lava_fall_message
                self.leave_room(failed=True)
                self._say(message)
            return
        if self.lava_jumping_at is None:
            if now >= self.lava_deadline:
                self._fall_into_lava("Time's up! Falling into lava: -1 life.")
            return
        progress = min(1, (now - self.lava_jumping_at) / LAVA_JUMP_MS)
        start = pygame.Vector2(self.lava_blocks[self.lava_step].midtop)
        end = pygame.Vector2(self.lava_blocks[self.lava_step + 1].midtop)
        position = start.lerp(end, progress)
        position.y -= 100 * math.sin(progress * math.pi)
        self.player.midbottom = (round(position.x), round(position.y))
        if progress == 1:
            self.lava_step += 1
            self.lava_jumping_at = None
            if self.lava_step == LAVA_JUMPS:
                self.leave_room(completed=True)
            else:
                self._new_lava_problem()

    def answer_math(self):
        if not self.math_problem or not self.math_answer:
            return
        if self.state == "lava":
            if pygame.time.get_ticks() >= self.lava_deadline or int(self.math_answer) != self.math_problem.answer:
                answer = self.math_problem.answer
                self._fall_into_lava(f"Answer: {answer}. Falling into lava: -1 life.")
            else:
                self.lava_ready = True
            return
        now = pygame.time.get_ticks()
        expired = now - self.math_started >= self.math_problem.time_limit * 1000
        expired = expired or (self.math_pair and now - self.pair_started >= 20_000)
        if expired or int(self.math_answer) != self.math_problem.answer:
            self._say(f"Answer: {self.math_problem.answer}. Try the next problem.")
        else:
            self.basic += self.math_problem.reward
            if self.math_pair and not self.math_second:
                self.math_second = True
                self.math_problem = self.problem_factory(15, two_bullet=True)
                self.math_started = now
                self.math_answer = ""
                return
            if self.math_pair:
                self.mega += 1
                self._say("Correct pair! +1 Mega bullet!")
            else:
                self._say("Correct! Normal bullets earned.")
        self._finish_regular_math(now)

    def shoot(self, mega=False):
        if self.state not in ("outside", "range", "underwater") or self.math_problem:
            return
        ammo_type = "mega" if mega else "basic"
        ammunition = self.range_ammo[ammo_type] if self.state == "range" else self.mega if mega else self.basic
        if ammunition <= 0:
            self._say("No ammo of that type left in this try." if self.state == "range" else
                      "Earn more ammo from outdoor math. ESC leaves a building.")
            return
        size = 15 if mega else 10
        rect = pygame.Rect(0, 0, size, size)
        rect.center = self.player.center
        self.bullets.append({"rect": rect, "position": pygame.Vector2(rect.topleft),
                             "velocity": self.facing * 9, "mega": mega})
        if self.state == "range":
            self.range_ammo[ammo_type] -= 1
        elif mega:
            self.mega -= 1
        else:
            self.basic -= 1

    def launch_bomb(self):
        # This reward belongs to Level UP and is used only against outdoor robots.
        if self.state != "outside" or self.math_problem:
            return
        if not self.bombs:
            self._say("No bombs left.")
            return
        rect = pygame.Rect(0, 0, 32, 32)
        rect.center = self.player.center
        self.bullets.append({"rect": rect, "position": pygame.Vector2(rect.topleft),
                             "velocity": self.facing * 9, "mega": True, "bomb": True})
        self.bombs -= 1

    def _explode_bomb(self, target, enemies):
        origin = pygame.Vector2(target.rect.center)
        nearby = sorted((e for e in enemies if e is not target and e.active and e.kind != "zombie"
                         and origin.distance_to(e.rect.center) <= 100),
                        key=lambda e: origin.distance_squared_to(e.rect.center))
        for enemy in [target] + nearby[:2]:
            self._hit(enemy, True, enemies)

    def _hit(self, enemy, mega, enemies):
        if enemy.kind == "zombie":
            return
        result = enemy.take_bullet_hit(mega)
        if result == "blocked":
            self._say("Blue shields need Mega bullets (M).")
        elif result == "respawn":
            enemy.active = False
            enemy.reappear_at = pygame.time.get_ticks() + 5000
        elif result == "defeated":
            enemies.remove(enemy)
            if self.state == "outside":
                self.kills[enemy.kind] += 1

    def _update_bullets(self, enemies, walls, width, height):
        bounds = pygame.Rect(0, 0, width, height)
        for bullet in self.bullets[:]:
            bullet["position"] += bullet["velocity"]
            bullet["rect"].topleft = bullet["position"]
            wall = not bullet.get("bomb") and any(bullet["rect"].colliderect(w) for w in walls)
            target = next((e for e in enemies if e.active and bullet["rect"].colliderect(e.rect)), None)
            if target and not wall:
                if bullet.get("bomb"):
                    self._explode_bomb(target, enemies)
                else:
                    self._hit(target, bullet["mega"], enemies)
            if wall or target or not bounds.colliderect(bullet["rect"]):
                self.bullets.remove(bullet)

    def _move_player(self, walls, width, height):
        keys = pygame.key.get_pressed()
        direction = pygame.Vector2(("d" in getattr(self, "touch", "") or keys[pygame.K_d] or keys[pygame.K_RIGHT]) - ("a" in getattr(self, "touch", "") or keys[pygame.K_a] or keys[pygame.K_LEFT]),
                                   ("s" in getattr(self, "touch", "") or keys[pygame.K_s] or keys[pygame.K_DOWN]) - ("w" in getattr(self, "touch", "") or keys[pygame.K_w] or keys[pygame.K_UP]))
        if direction.length_squared():
            direction.scale_to_length(4)
            self._aim(direction)
            self.move_remainder += direction
            dx, dy = int(self.move_remainder.x), int(self.move_remainder.y)
            self.move_remainder -= pygame.Vector2(dx, dy)
            self.move(self.player, dx, dy, walls)
            self.player.clamp_ip(pygame.Rect(20, 20, width - 40, height - 40))

    def _touch(self, enemies, now):
        if now < self.invincible_until:
            return
        enemy = next((e for e in enemies if e.active and now >= e.frozen_until
                      and self.player.colliderect(e.rect)), None)
        if not enemy:
            return
        if self.ice_armed and self.ice:
            self.ice -= 1
            self.ice_armed = self.ice > 0
            enemy.frozen_until = now + 4000
            return
        self.lives = max(0, self.lives - (3 if enemy.kind == "yellow" else 1))
        self.invincible_until = now + SPAWN_PROTECTION_MS
        if not self.lives:
            self.state = "lost"
        elif self.state == "outside":
            self._place_player_safely(enemies, self.walls, WORLD_WIDTH, WORLD_HEIGHT, (700, 340))
        else:
            self._place_player_safely(enemies, [], VIEW_WIDTH, VIEW_HEIGHT, (350, 600))

    def update(self):
        now = pygame.time.get_ticks()
        elapsed = max(0, now - self.last_tick)
        self.last_tick = now
        if self.state in ("intro", "building_intro", "pause", "won", "lost"):
            return
        if self.state == "lava":
            self._update_lava(now)
            return
        if self.math_problem:
            if (now - self.math_started >= self.math_problem.time_limit * 1000
                    or self.math_pair and now - self.pair_started >= 20_000):
                self._say(f"Time's up! Answer: {self.math_problem.answer}")
                self._finish_regular_math(now)
            return
        if self.state == "outside":
            self.camera.x = max(0, min(WORLD_WIDTH - VIEW_WIDTH, self.player.centerx - VIEW_WIDTH // 2))
            self._move_player(self.walls, WORLD_WIDTH, WORLD_HEIGHT)
            self._update_bullets(self.outdoor_enemies, self.walls, WORLD_WIDTH, WORLD_HEIGHT)
            for enemy in self.outdoor_enemies:
                if not enemy.active and now >= enemy.reappear_at:
                    self._place(enemy, self.outdoor_enemies, self.walls, WORLD_WIDTH, WORLD_HEIGHT)
                enemy.update(self.player, self.walls)
            self._touch(self.outdoor_enemies, now)
            self._check_win()
            if self.state == "outside" and now >= self.next_math_at:
                self.begin_math()
        elif self.state == "tunnel":
            tunnel = pygame.Rect(TUNNEL_LEFT, 210, TUNNEL_LENGTH, 280)
            self._move_player([], VIEW_WIDTH, VIEW_HEIGHT)
            self.player.clamp_ip(tunnel.inflate(-10, -10))
            for zombie in self.zombies:
                zombie.leftover_y += zombie.dy
                step = int(zombie.leftover_y)
                zombie.leftover_y -= step
                zombie.rect.y += step
                if zombie.rect.top < tunnel.top + 10 or zombie.rect.bottom > tunnel.bottom - 10:
                    zombie.rect.clamp_ip(tunnel.inflate(-20, -20))
                    zombie.dy *= -1
            if any(self.player.colliderect(z.rect) for z in self.zombies):
                self.leave_room(failed=True)
            elif self.player.right >= tunnel.right - 8:
                self.leave_room(completed=True)
        else:
            building = self.current_building
            enemies = building.enemies
            if self.state == "underwater":
                building.elapsed += elapsed
                if building.elapsed >= UNDERWATER_LIMIT:
                    building.enemies, building.elapsed = None, 0
                    self.leave_room(failed=True)
                    return
                self._move_player([], VIEW_WIDTH, VIEW_HEIGHT)
                for enemy in enemies:
                    if not enemy.active and now >= enemy.reappear_at:
                        self._place(enemy, enemies, [], VIEW_WIDTH, VIEW_HEIGHT)
                    enemy.update(self.player, [])
                    enemy.rect.clamp_ip(pygame.Rect(20, 20, VIEW_WIDTH - 40, VIEW_HEIGHT - 40))
                self._touch(enemies, now)
            else:
                for enemy in enemies:
                    if now >= enemy.frozen_until:
                        enemy.leftover_x += 1.3
                        step = int(enemy.leftover_x)
                        enemy.leftover_x -= step
                        enemy.rect.x = 30 + (enemy.rect.x - 30 + step) % (VIEW_WIDTH - 60)
            if self.state == "lost":
                return
            self._update_bullets(enemies, [], VIEW_WIDTH, VIEW_HEIGHT)
            if not enemies:
                self.leave_room(completed=True)
            elif self.state == "range" and not self.bullets and not any(self.range_ammo.values()):
                self.leave_room(failed=True)
        if self.state == "underwater" and now >= self.next_room_math_at:
            self.begin_math()

    def draw(self, screen, font, small_font, big_font):
        def centered(text, y, face=font, color=BLACK, x=500):
            surface = face.render(text, True, color)
            screen.blit(surface, surface.get_rect(center=(x, y)))

        if self.state in ("intro", "building_intro", "pause", "won", "lost"):
            screen.fill(WHITE)
            if self.state == "building_intro":
                color = self.pending_building.color
                kind = CHALLENGES[color]
                heading, lines = BUILDING_INSTRUCTIONS[kind]
                centered(f"{color.title()} building: {heading}", 80, big_font)
                for row, text in enumerate(lines):
                    centered(text, 180 + row * 40, small_font)
                prompt = (f"{self.range_tries_left()} tries remain for Pink/Purple. Click Begin Challenge when ready."
                          if kind == "range" else
                          f"{self.underwater_tries_left()} underwater tries remain. Click Begin Challenge when ready."
                          if kind == "underwater" else "Read the instructions, then click Begin Challenge when ready.")
                centered(prompt, 580, small_font)
            elif self.state == "intro":
                heading, lines = INSTRUCTIONS[self.help_page]
                centered("LEVEL UP: " + heading, 80, big_font)
                for row, text in enumerate(lines):
                    centered(text, 180 + row * 40, small_font)
                centered(f"{self.help_page + 1} / {len(INSTRUCTIONS)}", 580, small_font)
            elif self.state == "pause":
                centered("LEVEL UP PAUSED", 130, big_font)
            else:
                centered("LEVEL UP COMPLETE!" if self.state == "won" else "LEVEL UP GAME OVER", 160, big_font)
                centered(f"Outdoor robots defeated: {sum(self.kills.values())} / {sum(OUTDOOR_COUNTS.values())}", 300)
                centered(f"Buildings completed: {sum(b.completed for b in self.buildings)} / 4", 360)
                centered("Your normal game and leaderboard result are unchanged.", 440, small_font)
                if self.end_reason:
                    centered(self.end_reason, 490, small_font)
            self._draw_buttons(screen, font)
            return
        outdoors = self.state == "outside"
        if outdoors:
            self.camera.x = max(0, min(WORLD_WIDTH - VIEW_WIDTH, self.player.centerx - VIEW_WIDTH // 2))
        canvas = pygame.Surface((WORLD_WIDTH if outdoors else VIEW_WIDTH, VIEW_HEIGHT))
        canvas.fill(WHITE)
        if outdoors:
            brown = (135, 85, 40)
            for fence in self.boundary + self.fences:
                pygame.draw.rect(canvas, brown, fence)
            for tree in self.trees:
                pygame.draw.rect(canvas, brown, (tree.centerx - 5, tree.top + 20, 10, 30))
                pygame.draw.circle(canvas, (40, 125, 55), (tree.centerx, tree.top + 20), 25)
            for building in self.buildings:
                rect = building.rect
                pygame.draw.rect(canvas, (165, 110, 65), rect)
                pygame.draw.polygon(canvas, (95, 55, 25), [(rect.left - 8, rect.top), (rect.centerx, rect.top - 25), (rect.right + 8, rect.top)])
                pygame.draw.rect(canvas, COLORS[building.color], building.door)
                pygame.draw.circle(canvas, BLACK, (building.door.right - 5, building.door.centery), 2)
                label = small_font.render(building.color.title() + (": DONE" if building.completed else ""), True, BLACK)
                canvas.blit(label, label.get_rect(center=(rect.centerx, rect.top + 20)))
            enemies = self.outdoor_enemies
        elif self.state == "tunnel":
            tunnel = pygame.Rect(TUNNEL_LEFT, 210, TUNNEL_LENGTH, 280)
            pygame.draw.rect(canvas, (255, 225, 65), tunnel)
            pygame.draw.rect(canvas, (135, 85, 40), tunnel, 6)
            pygame.draw.rect(canvas, (90, 220, 100), (tunnel.right - 12, tunnel.top + 6, 8, tunnel.height - 12))
            title = font.render(f"DODGE ALL {TUNNEL_ZOMBIES} ZOMBIES - REACH THE RIGHT EXIT", True, BLACK)
            canvas.blit(title, title.get_rect(center=(VIEW_WIDTH // 2, 130)))
            enemies = self.zombies
        elif self.state == "range":
            pygame.draw.rect(canvas, (220, 235, 245), (20, 180, VIEW_WIDTH - 40, 100))
            pygame.draw.line(canvas, BLACK, (20, 290), (VIEW_WIDTH - 20, 290), 3)
            title = font.render("FROZEN PLAYER - AIM AND SHOOT", True, BLACK)
            canvas.blit(title, title.get_rect(center=(VIEW_WIDTH // 2, 110)))
            enemies = self.current_building.enemies
        elif self.state == "lava":
            canvas.fill((255, 220, 170))
            pygame.draw.rect(canvas, (210, 45, 15), (0, 490, VIEW_WIDTH, 210))
            for i in range(24):
                x = (i * 91 + pygame.time.get_ticks() // 25) % VIEW_WIDTH
                pygame.draw.circle(canvas, (255, 150, 20), (x, 520 + i % 5 * 32), 12)
            for i, block in enumerate(self.lava_blocks):
                pygame.draw.rect(canvas, (140, 85, 35), block)
                pygame.draw.rect(canvas, (70, 40, 15), block, 2)
                pygame.draw.line(canvas, (190, 135, 65), (block.left + 5, block.centery),
                                 (block.right - 5, block.centery), 2)
                number = small_font.render(str(i + 1), True, WHITE)
                canvas.blit(number, number.get_rect(center=block.center))
            title = font.render("LAVA CHALLENGE - CROSS THE WOODEN BLOCKS", True, BLACK)
            canvas.blit(title, title.get_rect(center=(VIEW_WIDTH // 2, 65)))
            enemies = []
        else:
            canvas.fill((60, 165, 215))
            for i in range(18):
                x = 30 + (i * 97) % (VIEW_WIDTH - 60)
                y = (i * 83 - pygame.time.get_ticks() // 30) % VIEW_HEIGHT
                pygame.draw.circle(canvas, (185, 230, 250), (x, y), 7 + i % 6, 2)
            enemies = self.current_building.enemies
        for enemy in enemies:
            enemy.draw(canvas)
        for bullet in self.bullets:
            bullet_color = ((145, 65, 200) if bullet.get("bomb") else
                            (180, 180, 195) if bullet["mega"] else (240, 195, 25))
            pygame.draw.ellipse(canvas, bullet_color, bullet["rect"])
        color = (65, 185, 100) if pygame.time.get_ticks() >= self.invincible_until else (175, 210, 255)
        falling = self.state == "lava" and self.lava_falling_at is not None
        if falling:
            color = (215, 70, 35)
        pygame.draw.circle(canvas, color, self.player.center, 15)
        if self.state == "range":
            pygame.draw.circle(canvas, (65, 180, 250), self.player.center, 22, 3)
        end = pygame.Vector2(self.player.center) + self.facing * 25
        if not falling:
            pygame.draw.line(canvas, BLACK, self.player.center, end, 5)
        screen.fill(WHITE)
        screen.blit(canvas, (0, 0), pygame.Rect(int(self.camera.x), 0, VIEW_WIDTH, VIEW_HEIGHT))
        pygame.draw.rect(screen, (230, 238, 245), (VIEW_WIDTH, 0, 270, VIEW_HEIGHT))
        shown_basic = self.range_ammo["basic"] if self.state == "range" else self.basic
        shown_mega = self.range_ammo["mega"] if self.state == "range" else self.mega
        panel_lines = ["LEVEL UP", f"Lives: {self.lives}", f"Normal: {shown_basic}   Mega: {shown_mega}",
                       f"Ice: {self.ice} ({'armed' if self.ice_armed else 'off'})", f"Bombs: {self.bombs} (Z outdoors)"]
        if outdoors:
            panel_lines += ["Outdoor kills:"] + [f"{kind.title()}: {self.kills[kind]} / {count}" for kind, count in OUTDOOR_COUNTS.items()]
            panel_lines += ["", "Doors (E / ENTER):"]
            for building in self.buildings:
                status = "DONE" if building.completed else "KEY READY" if self.key_unlocked(building.color) else "LOCKED"
                panel_lines.append(f"{building.color.title()}: {status}")
            panel_lines += ["", "Yellow: all red", "Pink/Purple: all green", "and at least 1 yellow",
                            "Blue: all outdoors", "Red: 4 red + 2 yellow"]
        elif self.state == "underwater":
            seconds = max(0, math.ceil((UNDERWATER_LIMIT - self.current_building.elapsed) / 1000))
            panel_lines += ["UNDERWATER", f"Time: {seconds // 60}:{seconds % 60:02d}",
                            f"Robots left: {len(enemies)}", f"Tries after this: {self.underwater_tries_left()}",
                            "Math earns more ammo.", "Math pauses room timer.", "ESC: forfeit this try"]
        elif self.state == "range":
            panel_lines += ["FROZEN SHOOTING", "Challenge ammo only", f"Targets left: {len(enemies)}",
                            f"Tries after this: {self.range_tries_left()}", "Shared Pink/Purple tries",
                            "Aim: mouse or arrows", "SPACE / click: normal", "M: Mega for blue",
                            "Out of ammo: lose try", "ESC: forfeit this try"]
        elif self.state == "lava":
            seconds = max(0, math.ceil((self.lava_deadline - pygame.time.get_ticks()) / 1000))
            panel_lines += ["LAVA CHALLENGE", f"Jumps: {self.lava_step} / {LAVA_JUMPS}",
                            "Falling into lava!" if falling else
                            "Jumping..." if self.lava_jumping_at is not None else f"Time: {seconds}s",
                            "Type answer, ENTER", "Correct? Press J!", "1-bullet question: 10s",
                            "2-bullet question: 20s", "Wrong / timeout: -1 life", "ESC: leave (-1 life)"]
        else:
            panel_lines += ["ZOMBIE TUNNEL", "Zombies cannot die.", "Reach the green exit.", "Success: +1 Ice, +1 life",
                            "Touch / leave: no life lost", "Unlimited retries", "No shooting or math."]
        for row, text in enumerate(panel_lines):
            screen.blit(small_font.render(text, True, BLACK), (745, 15 + row * 25))
        if outdoors:
            map_rect = pygame.Rect(750, 570, 235, 112)
            pygame.draw.rect(screen, WHITE, map_rect)
            pygame.draw.rect(screen, BLACK, map_rect, 2)
            for building in self.buildings:
                point = (map_rect.x + int(building.rect.centerx / WORLD_WIDTH * map_rect.width),
                         map_rect.y + int(building.rect.centery / WORLD_HEIGHT * map_rect.height))
                pygame.draw.circle(screen, COLORS[building.color], point, 5)
            point = (map_rect.x + int(self.player.centerx / WORLD_WIDTH * map_rect.width),
                     map_rect.y + int(self.player.centery / WORLD_HEIGHT * map_rect.height))
            pygame.draw.circle(screen, (20, 150, 70), point, 4)
        self._draw_buttons(screen, font)
        if self.message and pygame.time.get_ticks() < self.message_until:
            pygame.draw.rect(screen, WHITE, (15, 645, VIEW_WIDTH - 30, 45))
            label = small_font.render(self.message, True, BLACK)
            screen.blit(label, label.get_rect(center=(VIEW_WIDTH // 2, 667)))
        if self.math_problem:
            lava = self.state == "lava"
            offset = -90 if lava else 0
            box = (50, 100, 630, 290) if lava else (50, 170, 630, 340)
            pygame.draw.rect(screen, WHITE, box, border_radius=10)
            pygame.draw.rect(screen, BLACK, box, 3, border_radius=10)
            math_title = {"lava": "LAVA MATH", "underwater": "UNDERWATER MATH"}.get(self.state, "OUTDOOR MATH")
            centered(math_title + (" - MEGA PAIR" if self.math_pair and not lava else ""),
                     220 + offset, font, x=365)
            centered(self.math_problem.question, 295 + offset, big_font, x=365)
            pygame.draw.rect(screen, BLACK, (250, 345 + offset, 230, 55), 2)
            centered(self.math_answer or "_", 373 + offset, big_font, x=365)
            now = pygame.time.get_ticks()
            remaining = (self.lava_deadline - now if lava else
                         self.math_problem.time_limit * 1000 - now + self.math_started)
            if self.math_pair and not lava:
                remaining = min(remaining, 20_000 - now + self.pair_started)
            prompt = "Correct! Press J to jump" if lava and self.lava_ready else "Type answer and ENTER"
            centered(f"Time: {max(0, math.ceil(remaining / 1000))}s - {prompt}", 455 + offset, small_font, x=365)

    def _draw_buttons(self, screen, font):
        labels = {"back": "Back", "previous": "Previous", "next": "Next",
                  "cancel_challenge": "Back Outside", "begin_challenge": "Begin Challenge",
                  "start": "Back to Pause" if self.help_return else "Start Level UP",
                  "resume": "Resume", "instructions": "Instructions", "quit": "Back to Results",
                  "leave": "Forfeit Try (ESC)" if self.state == "range" else "Leave (ESC)"}
        for action, rect in self.buttons().items():
            pygame.draw.rect(screen, (240, 240, 240), rect, border_radius=6)
            pygame.draw.rect(screen, BLACK, rect, 2, border_radius=6)
            label = font.render(labels[action], True, BLACK)
            screen.blit(label, label.get_rect(center=rect.center))
