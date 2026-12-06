import os
import unittest
from collections import Counter, deque
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from level_up import BUILDING_INSTRUCTIONS, CHALLENGES, COLORS, INSTRUCTIONS, LAVA_JUMPS, LAVA_JUMP_MS, LAVA_FALL_MS, OUTDOOR_COUNTS, TUNNEL_LEFT, TUNNEL_LENGTH, UNDERWATER_LIMIT, LevelUpWorld
from main import Enemy, Game, HOW_TO_PLAY_PAGES, MathProblem, make_math_problem, move_without_walking_through_walls


class LevelUpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = Game()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.timer = patch("pygame.time.get_ticks", return_value=1000)
        self.now = self.timer.start()
        self.addCleanup(self.timer.stop)
        self.world = LevelUpWorld(Enemy, make_math_problem, move_without_walking_through_walls)
        self.world.handle_click(self.world.buttons()["start"].center)

    def enter(self, color, dismiss_math=True):
        self.world.kills = Counter(OUTDOOR_COUNTS)
        building = self.world.buildings[0]
        building.color = color
        building.enemies, building.elapsed = None, 0
        self.begin(building)
        if dismiss_math and self.world.state == "underwater":
            self.world._finish_regular_math(self.now.return_value)
        return building

    def begin(self, building):
        self.assertTrue(self.world.enter_building(building))
        self.assertEqual(self.world.state, 'building_intro')
        self.world.handle_click(self.world.buttons()['begin_challenge'].center)

    def finish_fall(self):
        self.assertEqual(self.world.state, 'lava')
        self.assertIsNotNone(self.world.lava_falling_at)
        self.now.return_value = self.world.lava_falling_at + LAVA_FALL_MS
        self.world.update()

    def test_fresh_world_has_exact_counts_resources_and_clear_spawns(self):
        self.assertEqual(OUTDOOR_COUNTS, {"red": 8, "green": 3, "blue": 3, "yellow": 2})
        self.assertEqual(len(self.world.outdoor_enemies), 16)
        self.assertEqual(Counter(e.kind for e in self.world.outdoor_enemies), OUTDOOR_COUNTS)
        self.assertEqual((self.world.lives, self.world.basic, self.world.mega, self.world.ice), (7, 10, 6, 0))
        self.assertEqual(len(self.world.buildings), 4)
        self.assertEqual(len(set(self.world.door_colors)), 4)
        self.assertTrue(set(self.world.door_colors) <= set(COLORS))
        for enemy in self.world.outdoor_enemies:
            self.assertFalse(any(enemy.rect.colliderect(wall) for wall in self.world.walls))
            self.assertFalse(enemy.rect.colliderect(self.world.player))
            self.assertFalse(any(enemy.rect.colliderect(other.rect) for other in self.world.outdoor_enemies if other is not enemy))

    def test_each_door_changes_color_on_the_next_visit(self):
        previous = self.world.door_colors
        next_world = LevelUpWorld(Enemy, make_math_problem, move_without_walking_through_walls, previous)
        self.assertTrue(all(a != b for a, b in zip(previous, next_world.door_colors)))
        self.assertEqual(len(set(next_world.door_colors)), 4)

    def test_initial_spawn_has_clearance_across_random_worlds(self):
        import random
        from level_up import SPAWN_CLEARANCE
        previous_random = random.getstate()
        self.addCleanup(random.setstate, previous_random)
        for seed in range(20):
            random.seed(seed)
            world = LevelUpWorld(Enemy, make_math_problem, move_without_walking_through_walls)
            clear_area = world.player.inflate(SPAWN_CLEARANCE * 2, SPAWN_CLEARANCE * 2)
            self.assertFalse(any(clear_area.colliderect(e.rect) for e in world.outdoor_enemies))
            self.assertFalse(any(world.player.colliderect(w) for w in world.walls))

    def test_hit_respawn_avoids_enemy_camping_at_old_respawn_position(self):
        self.world.invincible_until = 0
        attacker, camper = self.world.outdoor_enemies[:2]
        attacker.kind = 'red'
        self.world.player.topleft = (100, 300)
        attacker.rect.topleft = self.world.player.topleft
        camper.rect.topleft = (700, 340)
        self.world._touch(self.world.outdoor_enemies, 1000)
        self.assertEqual(self.world.lives, 6)
        self.assertNotEqual(self.world.player.topleft, (700, 340))
        self.assertFalse(any(self.world.player.colliderect(e.rect) for e in self.world.outdoor_enemies))
        self.assertFalse(any(self.world.player.colliderect(w) for w in self.world.walls))

    def test_return_from_building_avoids_enemies_at_entrance(self):
        self.enter('yellow')
        for enemy in self.world.outdoor_enemies[:3]:
            enemy.rect.topleft = self.world.return_position
        self.world.leave_room()
        self.assertEqual((self.world.state, self.world.lives), ('outside', 7))
        self.assertFalse(any(self.world.player.colliderect(e.rect) for e in self.world.outdoor_enemies))
        self.assertNotEqual(self.world.player.topleft, self.world.return_position)

    def test_arrival_protection_expires_and_enemies_can_enter_starting_area(self):
        from level_up import SPAWN_PROTECTION_MS
        enemy = self.world.outdoor_enemies[0]
        enemy.kind = 'red'
        enemy.rect.center = self.world.player.center
        self.now.return_value = 1000 + SPAWN_PROTECTION_MS - 1
        self.world._touch(self.world.outdoor_enemies, self.now.return_value)
        self.assertEqual(self.world.lives, 7)
        self.now.return_value += 1
        self.world._touch(self.world.outdoor_enemies, self.now.return_value)
        self.assertEqual(self.world.lives, 6)

    def test_underwater_hit_respawn_avoids_enemy_at_default_position(self):
        building = self.enter('blue')
        self.world.invincible_until = 0
        attacker, camper = building.enemies[:2]
        attacker.kind = 'green'
        self.world.player.topleft = (100, 300)
        attacker.rect.topleft = self.world.player.topleft
        camper.rect.topleft = (350, 600)
        self.world._touch(building.enemies, 1000)
        self.assertEqual(self.world.lives, 6)
        self.assertNotEqual(self.world.player.topleft, (350, 600))
        self.assertFalse(any(self.world.player.colliderect(e.rect) for e in building.enemies))

    def test_all_key_requirements_count_only_outdoor_defeats(self):
        for color in COLORS:
            self.assertFalse(self.world.key_unlocked(color))
        self.world.kills.update(red=4, yellow=1)
        self.assertFalse(self.world.key_unlocked('red'))
        self.world.kills['yellow'] = 2
        self.assertTrue(self.world.key_unlocked('red'))
        self.world.kills['red'] = 3
        self.assertFalse(self.world.key_unlocked('red'))
        self.world.kills = Counter(red=8)
        self.assertTrue(self.world.key_unlocked('yellow'))
        self.assertFalse(self.world.key_unlocked('blue'))
        self.world.kills.update(green=3, blue=3)
        for color in ('pink', 'purple'):
            self.assertFalse(self.world.key_unlocked(color))
        self.world.kills['yellow'] = 1
        for color in ('pink', 'purple'):
            self.assertTrue(self.world.key_unlocked(color))
        self.assertFalse(self.world.key_unlocked('blue'))
        self.world.kills['green'] = 2
        for color in ('pink', 'purple'):
            self.assertFalse(self.world.key_unlocked(color))
        self.world.kills = Counter(OUTDOOR_COUNTS)
        self.assertTrue(all(self.world.key_unlocked(color) for color in COLORS))

    def test_more_outdoor_walls_leave_all_doors_and_enemy_positions_reachable(self):
        self.assertEqual(len(self.world.fences), 10)
        queue = deque([self.world.player.topleft])
        reachable = {self.world.player.topleft}
        while queue:
            x, y = queue.popleft()
            for dx, dy in ((10, 0), (-10, 0), (0, 10), (0, -10)):
                point = (x + dx, y + dy)
                if point in reachable:
                    continue
                rect = pygame.Rect(*point, 30, 30)
                if rect.left < 20 or rect.top < 20 or rect.right > 1440 or rect.bottom > 680:
                    continue
                if any(rect.colliderect(wall) for wall in self.world.walls):
                    continue
                reachable.add(point)
                queue.append(point)
        for building in self.world.buildings:
            self.assertTrue(any(y >= building.rect.bottom and
                                pygame.Vector2(x + 15, y + 15).distance_to(building.door.midbottom) <= 75
                                for x, y in reachable), building.color)
        for enemy in self.world.outdoor_enemies:
            self.assertTrue(any(pygame.Rect(x, y, 30, 30).colliderect(enemy.rect)
                                for x, y in reachable), enemy.kind)

    def test_locked_door_and_active_math_prevent_entry(self):
        building = self.world.buildings[0]
        self.assertFalse(self.world.enter_building(building))
        self.world.kills = Counter(OUTDOOR_COUNTS)
        self.world.begin_math()
        self.assertFalse(self.world.enter_building(building))
        self.assertEqual(self.world.state, 'outside')

    def test_first_green_hit_does_not_earn_a_key_kill(self):
        green = next(e for e in self.world.outdoor_enemies if e.kind == 'green')
        self.world._hit(green, False, self.world.outdoor_enemies)
        self.assertFalse(green.active)
        self.assertEqual(self.world.kills['green'], 0)
        self.now.return_value = 6001
        self.world.update()
        self.assertTrue(green.active)
        self.world._hit(green, False, self.world.outdoor_enemies)
        self.assertEqual(self.world.kills['green'], 1)

    def test_tunnel_has_three_unkillable_zombies_without_life_penalty(self):
        self.enter('yellow')
        self.assertEqual(TUNNEL_LENGTH, 660)
        self.assertEqual(len(self.world.zombies), 3)
        self.world.shoot()
        self.world.shoot(mega=True)
        self.assertEqual((self.world.basic, self.world.mega, self.world.bullets), (10, 6, []))
        zombie = self.world.zombies[0]
        self.world._hit(zombie, True, self.world.zombies)
        self.assertEqual(len(self.world.zombies), 3)
        self.world.player.center = zombie.rect.center
        self.world.update()
        self.assertEqual((self.world.state, self.world.lives, self.world.ice), ('outside', 7, 0))

    def test_longer_tunnel_spreads_zombies_and_never_starts_math(self):
        self.enter('yellow', dismiss_math=False)
        self.assertIsNone(self.world.math_problem)
        zombies = self.world.zombies
        self.assertEqual(len(zombies), 3)
        self.assertGreaterEqual(zombies[0].rect.left - self.world.player.right, 30)
        self.assertTrue(all(b.rect.left - a.rect.left >= 80 for a, b in zip(zombies, zombies[1:])))
        self.assertLess(zombies[-1].rect.right, TUNNEL_LEFT + TUNNEL_LENGTH - 30)
        rounds = self.world.math_rounds
        self.world.next_room_math_at = 0
        self.now.return_value = 120_000
        self.world.update()
        self.world.begin_math()
        self.assertEqual(self.world.state, 'tunnel')
        self.assertIsNone(self.world.math_problem)
        self.assertEqual(self.world.math_rounds, rounds)

    def test_tunnel_success_rewards_ice_only_once(self):
        building = self.enter('yellow')
        self.world.player.topleft = (TUNNEL_LEFT + TUNNEL_LENGTH - 35, 335)
        self.world.update()
        self.assertEqual((self.world.state, self.world.ice, self.world.lives), ('outside', 1, 8))
        self.assertTrue(building.completed)
        self.assertFalse(self.world.enter_building(building))
        self.assertEqual(self.world.ice, 1)

    def test_tunnel_collision_and_leaving_are_free_even_on_last_life(self):
        building = self.enter('yellow')
        self.world.lives = 1
        for _ in range(3):
            self.world.player.center = self.world.zombies[0].rect.center
            self.world.update()
            self.assertEqual((self.world.state, self.world.lives), ('outside', 1))
            self.begin(building)
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertEqual((self.world.state, self.world.lives), ('outside', 1))
        self.assertFalse(building.completed)

    def test_underwater_has_two_tries_and_reading_rules_does_not_spend_them(self):
        self.world.kills = Counter(OUTDOOR_COUNTS)
        building = self.world.buildings[0]
        building.color = 'blue'
        self.assertEqual(self.world.underwater_tries_left(), 2)
        self.world.enter_building(building)
        self.world.cancel_building_intro()
        self.assertEqual(self.world.underwater_tries_left(), 2)
        for tries_left in (1, 0):
            self.begin(building)
            self.assertEqual(self.world.underwater_tries_left(), tries_left)
            self.world.leave_room()
        self.assertEqual((self.world.state, self.world.lives), ('lost', 7))
        self.assertIn('No underwater tries', self.world.end_reason)
        self.assertFalse(self.world.enter_building(building))

    def test_underwater_two_timeouts_end_level_up_and_success_on_last_try_is_allowed(self):
        building = self.enter('blue')
        self.now.return_value += UNDERWATER_LIMIT
        self.world.update()
        self.assertEqual((self.world.state, self.world.lives), ('outside', 6))
        self.begin(building)
        self.world._finish_regular_math(self.now.return_value)
        self.now.return_value += UNDERWATER_LIMIT
        self.world.update()
        self.assertEqual((self.world.state, self.world.lives), ('lost', 5))
        self.assertFalse(building.completed)
        self.assertEqual(self.world.underwater_tries_left(), 0)

        self.set_world_for_math_test()
        building = self.enter('blue')
        self.world.leave_room()
        self.begin(building)
        self.world._finish_regular_math(self.now.return_value)
        building.enemies.clear()
        self.world.update()
        self.assertTrue(building.completed)
        self.assertEqual(self.world.state, 'outside')
        self.assertEqual(self.world.underwater_tries_left(), 0)

    def test_frozen_shooting_uses_new_targets_no_contact_and_resets_on_retry(self):
        building = self.enter('pink')
        self.assertEqual(Counter(e.kind for e in building.enemies), {'red': 4, 'blue': 4})
        self.assertTrue(all(e not in self.world.outdoor_enemies for e in building.enemies))
        original = self.world.player.copy()
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
        building.enemies[0].rect.center = self.world.player.center
        self.world.update()
        self.assertEqual(self.world.player, original)
        self.assertEqual(self.world.lives, 7)
        blue = next(e for e in building.enemies if e.kind == 'blue')
        self.world._hit(blue, False, building.enemies)
        self.assertIn(blue, building.enemies)
        self.world._hit(blue, True, building.enemies)
        kills = self.world.kills.copy()
        self.world.leave_room()
        self.begin(building)
        self.assertEqual(len(building.enemies), 8)
        self.assertEqual(self.world.range_ammo, {'basic': 6, 'mega': 6})
        self.assertEqual(self.world.kills, kills)

    def test_range_ammo_is_separate_and_unused_ammo_cannot_be_kept(self):
        self.world.basic, self.world.mega = 27, 19
        building = self.enter('pink')
        self.assertEqual(self.world.range_ammo, {'basic': 6, 'mega': 6})
        self.world.shoot()
        self.world.shoot(mega=True)
        self.assertEqual(self.world.range_ammo, {'basic': 5, 'mega': 5})
        self.assertEqual((self.world.basic, self.world.mega), (27, 19))
        for enemy in building.enemies[:]:
            self.world._hit(enemy, True, building.enemies)
        self.world.update()
        self.assertTrue(building.completed)
        self.assertEqual(self.world.state, 'outside')
        self.assertEqual(self.world.range_ammo, {'basic': 0, 'mega': 0})
        self.assertEqual((self.world.basic, self.world.mega), (27, 19))

    def test_running_out_loses_attempt_only_after_in_flight_shots_finish(self):
        building = self.enter('purple')
        self.world.range_ammo = {'basic': 0, 'mega': 1}
        self.world.facing.update(0, 1)
        self.world.shoot(mega=True)
        self.world.update()
        self.assertEqual(self.world.state, 'range')
        self.assertTrue(self.world.bullets)
        self.world.bullets.clear()
        self.world.update()
        self.assertEqual(self.world.state, 'outside')
        self.assertFalse(building.completed)
        self.assertIsNone(building.enemies)
        self.assertEqual(self.world.range_tries_left(), 2)
        self.assertEqual(self.world.lives, 7)

    def test_last_bullet_can_win_without_counting_as_an_ammo_failure(self):
        building = self.enter('pink')
        target = next(e for e in building.enemies if e.kind == 'blue')
        building.enemies = [target]
        target.rect.topleft = (350, 520)
        self.world.facing.update(0, -1)
        self.world.range_ammo = {'basic': 0, 'mega': 1}
        self.world.shoot(mega=True)
        for _ in range(15):
            self.world.update()
            if self.world.state != 'range':
                break
        self.assertTrue(building.completed)
        self.assertEqual(self.world.state, 'outside')
        self.assertEqual(self.world.range_tries_left(), 2)

    def test_three_tries_are_shared_and_exhaustion_ends_level_up(self):
        building = self.enter('pink')
        self.assertEqual(self.world.range_tries_left(), 2)
        self.world.leave_room()
        self.assertEqual(self.world.state, 'outside')
        # Another eligible color uses the same pool of attempts.
        building.color = 'purple'
        for tries_left in (1, 0):
            self.begin(building)
            self.assertEqual(self.world.range_tries_left(), tries_left)
            self.world.range_ammo = {'basic': 0, 'mega': 0}
            self.world.update()
        self.assertEqual(self.world.state, 'lost')
        self.assertIn('No shooting tries', self.world.end_reason)
        self.assertFalse(building.completed)

    def test_reading_range_instructions_does_not_spend_a_try(self):
        self.world.kills = Counter(OUTDOOR_COUNTS)
        building = self.world.buildings[0]
        building.color = 'pink'
        self.world.enter_building(building)
        self.assertEqual(self.world.range_tries_left(), 3)
        self.world.cancel_building_intro()
        self.assertEqual(self.world.range_tries_left(), 3)

    def test_shooting_building_completes_only_after_all_eight_targets(self):
        building = self.enter('purple')
        for enemy in building.enemies[:]:
            self.world._hit(enemy, True, building.enemies)
        self.world.update()
        self.assertTrue(building.completed)
        self.assertEqual(self.world.state, 'outside')

    def test_underwater_has_six_green_two_yellow_and_retry_resets_room(self):
        building = self.enter('blue')
        self.assertEqual(Counter(e.kind for e in building.enemies), {'green': 6, 'yellow': 2})
        self.now.return_value = 11_000
        self.world.update()
        self.assertEqual(building.elapsed, 10_000)
        self.world.leave_room()
        self.now.return_value = 61_000
        self.begin(building)
        self.world.update()
        self.assertEqual(building.elapsed, 0)

    def test_underwater_timeout_costs_one_life_and_resets_attempt(self):
        building = self.enter('blue')
        self.now.return_value = 1000 + UNDERWATER_LIMIT
        self.world.update()
        self.assertEqual((self.world.lives, self.world.state, building.elapsed), (6, 'outside', 0))
        self.assertIsNone(building.enemies)
        self.assertFalse(building.completed)
        self.begin(building)
        self.assertEqual(len(building.enemies), 8)

    def test_leaving_underwater_at_deadline_cannot_evade_timeout(self):
        building = self.enter('blue')
        self.now.return_value = 1000 + UNDERWATER_LIMIT
        self.world.leave_room()
        self.assertEqual(self.world.lives, 6)
        self.assertEqual(building.elapsed, 0)

    def test_lava_requires_correct_answer_then_j_and_keeps_outdoor_ammo(self):
        self.world.problem_factory = lambda *a, **kw: MathProblem('4 + 3 = ?', 7, 1)
        building = self.enter('red')
        self.assertEqual(self.world.state, 'lava')
        self.assertEqual(self.world.lava_deadline, 11_000)
        self.assertEqual(len(self.world.lava_blocks), LAVA_JUMPS + 1)
        original = self.world.player.copy()
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_j))
        self.assertIsNone(self.world.lava_jumping_at)
        self.world.shoot()
        self.world.shoot(mega=True)
        self.assertEqual((self.world.basic, self.world.mega, self.world.bullets), (10, 6, []))
        self.world.math_answer = '7'
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        self.assertTrue(self.world.lava_ready)
        self.world.update()
        self.assertEqual(self.world.player, original)
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_j))
        self.now.return_value = 1000 + LAVA_JUMP_MS // 2
        self.world.update()
        self.assertGreater(self.world.player.x, original.x)
        self.assertLess(self.world.player.y, original.y)
        self.now.return_value = 1000 + LAVA_JUMP_MS
        self.world.update()
        self.assertEqual(self.world.lava_step, 1)
        self.assertFalse(building.completed)
        self.assertEqual(self.world.player.midbottom, self.world.lava_blocks[1].midtop)
        self.assertEqual((self.world.basic, self.world.mega), (10, 6))

    def test_lava_question_reward_controls_time_and_every_jump_is_required(self):
        self.world.problem_factory = lambda *a, **kw: MathProblem('12 + 3 = ?', 15, 2 if kw['two_bullet'] else 1)
        building = self.enter('red')
        for step in range(LAVA_JUMPS):
            self.assertEqual(self.world.lava_limit, 10 if step % 2 == 0 else 20)
            self.assertEqual(self.world.lava_step, step)
            self.assertFalse(building.completed)
            self.world.math_answer = str(self.world.math_problem.answer)
            self.world.answer_math()
            self.world.jump_lava()
            self.now.return_value += LAVA_JUMP_MS
            self.world.update()
        self.assertTrue(building.completed)
        self.assertEqual((self.world.state, self.world.lives), ('outside', 7))
        self.assertIsNone(self.world.math_problem)
        self.assertEqual(self.world.range_tries_left(), 3)
        self.assertEqual(self.world.bombs, 1)
        self.assertFalse(self.world.enter_building(building))
        self.assertEqual(self.world.bombs, 1)

    def test_lava_wrong_answer_costs_one_life_and_retry_resets_progress(self):
        building = self.enter('red')
        self.world.lava_step = 2
        self.world.math_answer = str(self.world.math_problem.answer + 1)
        self.world.answer_math()
        self.finish_fall()
        self.assertEqual((self.world.state, self.world.lives), ('outside', 6))
        self.assertFalse(building.completed)
        self.assertEqual(self.world.bombs, 0)
        self.assertIsNone(self.world.math_problem)
        self.begin(building)
        self.assertEqual(self.world.lava_step, 0)
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertEqual((self.world.state, self.world.lives), ('outside', 5))

    def test_wrong_answer_visibly_falls_before_life_loss_and_cannot_be_skipped(self):
        self.enter('red')
        original = self.world.player.copy()
        self.world.math_answer = str(self.world.math_problem.answer + 1)
        self.world.answer_math()
        self.assertEqual((self.world.state, self.world.lives), ('lava', 7))
        self.assertIsNone(self.world.math_problem)
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_j))
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.world.handle_click(self.world.buttons()['leave'].center)
        self.assertEqual(self.world.state, 'lava')
        self.now.return_value += LAVA_FALL_MS // 2
        self.world.update()
        self.assertGreater(self.world.player.left, original.left)
        self.assertGreater(self.world.player.top, 490)  # Sinks into the lava.
        self.assertEqual(self.world.lives, 7)
        self.world.draw(self.game.screen, self.game.font, self.game.small_font, self.game.big_font)
        self.finish_fall()
        self.assertEqual((self.world.state, self.world.lives, self.world.bombs), ('outside', 6, 0))
        self.world.update()
        self.assertEqual(self.world.lives, 6)  # Only one life is charged for the fall.

    def test_level_up_bomb_is_single_use_passes_walls_and_counts_up_to_three_kills(self):
        self.assertEqual(self.world.bombs, 0)
        self.world.bombs = 1
        enemies = [Enemy(200 + i * 30, 300, 1, kind)
                   for i, kind in enumerate(('red', 'blue', 'green', 'yellow'))]
        self.world.outdoor_enemies = enemies
        self.world.player.center = (175, 315)
        self.world.facing.update(1, 0)
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z))
        self.assertEqual(self.world.bombs, 0)
        self.assertTrue(self.world.bullets[0]['bomb'])
        wall = pygame.Rect(155, 250, 50, 150)
        for _ in range(3):
            self.world._update_bullets(enemies, [wall], 1460, 700)
        self.assertEqual([e.kind for e in enemies], ['yellow'])
        self.assertEqual(self.world.kills, Counter(red=1, green=1, blue=1))
        self.assertEqual((self.world.basic, self.world.mega), (10, 6))
        self.world.launch_bomb()
        self.assertEqual(self.world.bullets, [])

    def test_reward_bomb_cannot_be_used_during_math_or_inside_any_building(self):
        self.world.bombs = 1
        self.world.begin_math()
        self.world.launch_bomb()
        self.assertEqual((self.world.bombs, self.world.bullets), (1, []))
        self.world.math_problem = None
        for color in COLORS:
            self.enter(color)
            self.world.launch_bomb()
            self.assertEqual((self.world.bombs, self.world.bullets), (1, []))
            self.world.leave_room()

    def test_lava_timeout_even_after_correct_answer_and_j_at_deadline_fails(self):
        building = self.enter('red')
        self.world.math_answer = str(self.world.math_problem.answer)
        self.world.answer_math()
        self.now.return_value = self.world.lava_deadline
        self.world.jump_lava()
        self.finish_fall()
        self.assertEqual((self.world.state, self.world.lives), ('outside', 6))
        self.assertFalse(building.completed)
        self.begin(building)
        self.now.return_value = self.world.lava_deadline
        self.world.update()
        self.finish_fall()
        self.assertEqual((self.world.state, self.world.lives), ('outside', 5))
        self.assertIsNone(self.world.math_problem)

    def test_lava_deadline_submission_cannot_evade_timeout_or_endless_lives(self):
        building = self.enter('red')
        self.world.math_answer = str(self.world.math_problem.answer)
        self.world.lives = 1
        self.now.return_value = self.world.lava_deadline
        self.world.answer_math()
        self.finish_fall()
        self.assertEqual((self.world.state, self.world.lives), ('lost', 0))
        self.assertFalse(building.completed)

    def test_reading_lava_instructions_is_free_and_deadline_starts_on_begin(self):
        self.world.kills = Counter(red=4, yellow=2)
        building = self.world.buildings[0]
        building.color = 'red'
        self.world.enter_building(building)
        self.now.return_value += 100_000
        self.world.update()
        self.assertEqual((self.world.state, self.world.lives), ('building_intro', 7))
        self.assertIsNone(self.world.math_problem)
        self.world.start_building_challenge()
        self.assertEqual(self.world.lava_deadline, self.now.return_value + self.world.lava_limit * 1000)

    def test_outdoor_math_earns_ammo_and_frozen_shooting_stays_math_free(self):
        self.world.begin_math()
        self.world.math_answer = str(self.world.math_problem.answer)
        self.world.answer_math()
        self.assertEqual((self.world.basic, self.world.mega), (12, 6))
        self.world.math_answer = str(self.world.math_problem.answer)
        self.world.answer_math()
        self.assertEqual((self.world.basic, self.world.mega), (14, 7))
        self.assertIsNone(self.world.math_problem)
        self.enter('purple')
        self.world.next_math_at = 0
        self.world.update()
        self.assertIsNone(self.world.math_problem)

    def test_underwater_math_pauses_action_and_earns_ammo(self):
        self.now.return_value = 1000
        self.set_world_for_math_test()
        building = self.enter('blue', dismiss_math=False)
        self.assertIsNotNone(self.world.math_problem)
        self.assertTrue(self.world.math_pair)
        enemies = building.enemies
        before = [e.rect.copy() for e in enemies]
        player = self.world.player.copy()
        self.now.return_value = 4000
        self.world.update()
        self.assertEqual([e.rect for e in enemies], before)
        self.assertEqual(self.world.player, player)
        self.world.math_answer = '7'
        self.world.answer_math()
        self.now.return_value = 6000
        self.world.update()
        self.world.math_answer = '7'
        self.world.answer_math()
        self.assertIsNone(self.world.math_problem)
        self.assertEqual((self.world.basic, self.world.mega, self.world.lives), (14, 7, 7))
        self.assertEqual(self.world.next_room_math_at, 36_000)
        self.assertEqual(building.elapsed, 0)
        self.now.return_value = 7000
        self.world.update()
        self.assertEqual(building.elapsed, 1000)

    def set_world_for_math_test(self):
        self.world = LevelUpWorld(Enemy, make_math_problem, move_without_walking_through_walls)
        self.world.handle_click(self.world.buttons()['start'].center)
        self.world.problem_factory = lambda *args, **kwargs: MathProblem('4 + 3 = ?', 7, 2)

    def test_room_math_repeats_after_thirty_active_seconds(self):
        self.enter('blue')
        self.now.return_value = self.world.next_room_math_at - 1
        self.world.update()
        self.assertIsNone(self.world.math_problem)
        self.now.return_value += 1
        self.world.update()
        self.assertIsNotNone(self.world.math_problem)
        self.assertEqual(self.world.state, 'underwater')

    def test_leaving_during_underwater_math_clears_it_without_charging_room_time(self):
        deadline = self.world.next_math_at
        building = self.enter('blue', dismiss_math=False)
        self.now.return_value = 21_000
        self.world.leave_room()
        self.assertIsNone(self.world.math_problem)
        self.assertEqual((self.world.state, self.world.lives, building.elapsed), ('outside', 7, 0))
        self.assertEqual(self.world.next_math_at, deadline + 20_000)
        self.assertEqual((self.world.basic, self.world.mega), (10, 6))

    def test_underwater_math_timeout_pauses_room_clock_and_costs_no_life(self):
        building = self.enter('blue', dismiss_math=False)
        self.now.return_value = 21_000
        self.world.update()
        self.assertIsNone(self.world.math_problem)
        self.assertEqual((self.world.state, self.world.lives, building.elapsed), ('underwater', 7, 0))
        self.assertEqual(self.world.next_room_math_at, 51_000)
        self.assertEqual(len(building.enemies), 8)

    def test_no_extra_math_can_start_in_lava_pink_or_purple(self):
        for color in ('yellow', 'pink', 'purple', 'red'):
            self.enter(color)
            original = self.world.math_problem
            rounds = self.world.math_rounds
            self.world.begin_math()
            self.assertIs(self.world.math_problem, original)
            self.assertEqual(self.world.math_rounds, rounds)
            if color in ('pink', 'purple'):
                self.assertIsNone(original)
                self.world.next_room_math_at = 0
                self.world.update()
                self.assertIsNone(self.world.math_problem)
            self.world.leave_room()

    def test_only_pink_shooting_challenge_awards_one_life_and_only_once(self):
        pink = self.enter('pink')
        pink.enemies.clear()
        self.world.update()
        self.assertEqual(self.world.lives, 8)
        self.assertTrue(pink.completed)
        self.assertFalse(self.world.enter_building(pink))
        self.assertEqual(self.world.lives, 8)
        purple = self.world.buildings[1]
        purple.color = 'purple'
        self.begin(purple)
        purple.enemies.clear()
        self.world.update()
        self.assertEqual(self.world.lives, 8)
        self.assertTrue(purple.completed)

    def test_ice_freezes_without_losing_a_life_and_zombies_still_do_not_die(self):
        enemy = self.world.outdoor_enemies[0]
        self.world.player.center = enemy.rect.center
        self.world.ice, self.world.ice_armed = 1, True
        self.world.invincible_until = 0
        self.world._touch(self.world.outdoor_enemies, 1000)
        self.assertEqual((self.world.lives, self.world.ice, enemy.frozen_until), (7, 0, 5000))

    def test_outdoor_bullets_are_not_culled_at_the_old_screen_edge(self):
        self.world.player.topleft = (1100, 340)
        self.world.facing.update(1, 0)
        self.world.shoot()
        self.world._update_bullets([], [], 1460, 700)
        self.assertEqual(len(self.world.bullets), 1)

    def test_win_requires_every_selected_building_and_all_outdoor_enemies(self):
        self.world.outdoor_enemies.clear()
        self.world._check_win()
        self.assertNotEqual(self.world.state, 'won')
        for building in self.world.buildings:
            building.completed = True
        self.world._check_win()
        self.assertEqual(self.world.state, 'won')

    def test_level_up_instructions_are_separate_and_all_scenes_render(self):
        self.assertFalse(any('LEVEL UP' in line.upper() for _, lines in HOW_TO_PLAY_PAGES for line in lines))
        for index, (heading, lines) in enumerate(INSTRUCTIONS):
            self.world.state, self.world.help_page = 'intro', index
            self.world.draw(self.game.screen, self.game.font, self.game.small_font, self.game.big_font)
            self.assertLessEqual(self.game.big_font.size('LEVEL UP: ' + heading)[0], 960)
            for line in lines:
                self.assertLessEqual(self.game.small_font.size(line)[0], 940)
        for _, lines in BUILDING_INSTRUCTIONS.values():
            for line in lines:
                self.assertLessEqual(self.game.small_font.size(line)[0], 940)
        self.world.state = 'outside'
        self.world.draw(self.game.screen, self.game.font, self.game.small_font, self.game.big_font)
        for color in COLORS:
            self.enter(color)
            self.world.draw(self.game.screen, self.game.font, self.game.small_font, self.game.big_font)
            self.world.leave_room()

    def test_building_instructions_are_not_in_the_general_guides(self):
        general = '\n'.join(line for _, lines in INSTRUCTIONS for line in lines)
        normal = '\n'.join(line for _, lines in HOW_TO_PLAY_PAGES for line in lines)
        for _, lines in BUILDING_INSTRUCTIONS.values():
            for line in lines:
                self.assertNotIn(line, general)
                self.assertNotIn(line, normal)

    def test_each_door_requires_its_own_instruction_screen_before_play(self):
        for color in COLORS:
            with self.subTest(color=color):
                world = LevelUpWorld(Enemy, make_math_problem, move_without_walking_through_walls)
                world.handle_click(world.buttons()['start'].center)
                world.kills = Counter(OUTDOOR_COUNTS)
                building = world.buildings[0]
                building.color = color
                self.assertTrue(world.enter_building(building))
                self.assertEqual(world.state, 'building_intro')
                self.assertIsNone(building.enemies)
                world.draw(self.game.screen, self.game.font, self.game.small_font, self.game.big_font)
                world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
                self.assertEqual(world.state, 'building_intro')
                world.handle_click(world.buttons()['begin_challenge'].center)
                expected = CHALLENGES[color]
                self.assertEqual(world.state, expected)
                world.leave_room()
                self.assertTrue(world.enter_building(building))
                self.assertEqual(world.state, 'building_intro')

    def test_reading_building_instructions_costs_no_lives_or_underwater_time(self):
        self.world.kills = Counter(OUTDOOR_COUNTS)
        building = self.world.buildings[0]
        building.color = 'blue'
        deadline = self.world.next_math_at
        self.world.enter_building(building)
        self.now.return_value = 181_000
        self.world.update()
        self.assertEqual((self.world.lives, building.elapsed, self.world.state), (7, 0, 'building_intro'))
        self.world.handle_click(self.world.buttons()['begin_challenge'].center)
        self.assertEqual((building.elapsed, self.world.state), (0, 'underwater'))
        self.assertEqual(self.world.next_math_at, deadline + 180_000)
        self.world.leave_room()
        building.color = 'red'
        self.world.enter_building(building)
        self.world.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertEqual((self.world.state, self.world.lives), ('outside', 7))

    def test_try_button_requires_level_six_completion_and_does_not_change_normal_run(self):
        game = self.game
        game.reset_game()
        game.game_state = 'lost'
        self.assertNotIn('try_level_up', game.menu_buttons())
        game.level = 6
        game.run_clock.splits = [{'level': 5, 'level_ms': 1000, 'total_ms': 5000}]
        self.assertNotIn('try_level_up', game.menu_buttons())
        game.run_clock.splits.append({'level': 6, 'level_ms': 1000, 'total_ms': 6000})
        original = (game.lives, game.bullets_left, game.mega_bullets, game.level, list(game.run_clock.splits))
        pending = len(game.scores.pending)
        self.assertIn('try_level_up', game.menu_buttons())
        game.handle_click(game.menu_buttons()['try_level_up'].center)
        self.assertEqual(game.game_state, 'level_up')
        self.assertEqual(game.level_up.state, 'outside')
        game.draw()
        game.level_up.closed = True
        game.update()
        self.assertEqual(game.game_state, 'lost')
        self.assertEqual((game.lives, game.bullets_left, game.mega_bullets, game.level, game.run_clock.splits), original)
        self.assertEqual(len(game.scores.pending), pending)

    def test_test_mode_unlock_shortcut_starts_at_level_seven(self):
        game = self.game
        game.reset_game()
        game.game_state, game.test_mode, game.level = 'lost', True, 6
        self.assertFalse(game.level_up_available())
        game.level = 7
        self.assertTrue(game.level_up_available())

    def test_level_six_completion_immediately_offers_level_up_and_preserves_continue(self):
        game = self.game
        for level in (5, 6, 7):
            with self.subTest(level=level):
                game.reset_game()
                game.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
                game.level = level
                game.start_level(first_problem_delay=15_000)
                game.enemies.clear()
                game.mega_pair_offered = True
                game.update()
                self.assertEqual(game.game_state, 'level_summary')
                if level < 6:
                    self.assertNotIn('try_level_up', game.menu_buttons())
                    continue
                self.assertIn('try_level_up', game.menu_buttons())
                buttons = game.menu_buttons()
                self.assertEqual(buttons['try_level_up'].centery, buttons['online_continue'].centery)
                self.assertGreater(buttons['try_level_up'].left, buttons['online_continue'].right)
                game.draw()
                lives, ammo = game.lives, game.bullets_left
                splits = list(game.run_clock.splits)
                game.handle_click(game.menu_buttons()['try_level_up'].center)
                self.assertEqual(game.game_state, 'level_up')
                self.assertEqual(game.level_up.state, 'outside')
                game.level_up.closed = True
                game.update()
                self.assertEqual(game.game_state, 'level_summary')
                self.assertEqual((game.level, game.lives, game.bullets_left), (level, lives, ammo))
                self.assertEqual(game.run_clock.splits, splits)
                game.handle_click(game.menu_buttons()['online_continue'].center)
                self.assertEqual((game.level, game.game_state), (level + 1, 'playing'))


if __name__ == '__main__':
    unittest.main()
