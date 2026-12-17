"""Synthetic regression tests. No game files or sound device required."""

import random
import time
import unittest
from unittest.mock import patch

import numpy as np

import player
from build_library import branches


class TestWanderer(unittest.TestCase):
    def test_round_options(self):
        catalog = {c: {"1": [], "2": []} for c in ("a", "b")}
        rng = random.Random(7)
        current = player.Round("a", 1, rng)
        with patch.object(player, "LIB", {"catalog": catalog}):
            for flags, expected in (
                ((False, False), ("a", 1)),
                ((True, False), ("b", 1)),
                ((False, True), ("a", 2)),
                ((True, True), ("b", 2)),
            ):
                nxt = current.successor(flags, rng)
                self.assertEqual((nxt.civ, nxt.age), expected)

    def test_round_handoff(self):
        # Each piece lasts four frames. Only the final outro carries a rest.
        def specs(civ, age, rng):
            for label in ["序曲", "A", "B", "C", "尾声", "尾声"]:
                yield label, 0
            yield "尾声", 8

        def piece(label, rest):
            x = np.zeros((4, 2), np.float32)
            return player.Piece(label, "1", x, x, 4, rest)

        def wait_for(ready):
            deadline = time.monotonic() + 3
            while not ready():
                self.assertLess(time.monotonic(), deadline, engine.message)
                time.sleep(0.005)

        def play(n, label, expected):
            engine.callback(np.empty((n, 2), np.float32), n, None, None)
            self.assertEqual(engine.view[1], label)
            self.assertEqual(engine.view[-2:], expected)

        catalog = {c: {"1": [], "2": []} for c in ("a", "b")}
        with (
            patch.object(player, "LIB", {"catalog": catalog}),
            patch.object(player, "validate"),
            patch.object(player, "sequence", specs),
            patch.object(player, "render", piece),
        ):
            engine = player.Engine()
            try:
                engine.shuffle = (True, True)
                engine.rests = True
                engine.paused = False
                engine.choose("a", 1)
                engine.callback(np.empty((4, 2), np.float32), 4, None, None)
                for old, new, flags in (
                    (("a", 1), ("b", 1), (True, False)),
                    (("b", 1), ("b", 2), (False, True)),
                    (("b", 2), ("a", 1), (True, True)),
                    (("a", 1), ("a", 1), (False, False)),
                ):
                    active = engine.job.current
                    for label in ["序曲", "A", "B", "C", "尾声", "尾声"]:
                        if label == "序曲" and engine.current is not None:
                            play(3, label, old)
                        else:
                            wait_for(lambda r=active: not r.pipe.empty())
                            play(4, label, old)
                    wait_for(lambda r=active: r.following is not None)
                    play(4, "尾声", old)
                    if engine.rests:
                        play(2, "留白", old)
                    engine.shuffle = flags
                    wait_for(lambda r=active, f=flags: r.following[0] == f)
                    if engine.rests:
                        play(6, "留白", old)
                    play(1, "序曲", new)
                    engine.rests = False
            finally:
                engine.close()

    def test_switch(self):
        self.assertEqual(
            branches(
                {
                    "ulGroup": ["1"],
                    "uTreeDepth": ["1"],
                    "key": ["0", "7", "8"],
                    "audioNodeId": ["23", "24"],
                },
                "1",
            ),
            {"7": "23", "8": "24"},
        )

    def test_playlist(self):
        rows = [
            {"slots": a, "intro": 0, "pool": [1, 2, 3], "end": [4]}
            for a in (["1", "4"], ["2"], ["3"])
        ]
        lib = {
            "catalog": {"test": {"1": rows}},
            "tuning": [[3, 3, 6, 6]],
            "tracks": {"1": "x_seg_a_exp.wav", "2": "x_seg_b_exp.wav"},
        }
        segments = {
            n: {"exit": player.SR, "start": 0, "exp": [(0, 1, 2, 1, 3)[n]]}
            for n in range(5)
        }
        with patch.object(player, "LIB", lib), patch.object(player, "SEG", segments):
            seq = player.sequence("test", 1, random.Random(1234))
            counts = [0, 0, 0]
            lengths = {3: 0, 4: 0, 5: 0}
            for _ in range(600):
                row, intro, label, rest = next(seq)
                counts[rows.index(row)] += 1
                self.assertEqual((intro, label, rest), (0, "序曲", 0))
                previous = None
                closing = []
                for _ in range(6):
                    current, sid, label, rest = next(seq)
                    self.assertEqual(current["slots"], row["slots"])
                    if label == "尾声":
                        self.assertEqual((sid, rest), (4, 6 * player.SR))
                        break
                    self.assertEqual(rest, 0)
                    self.assertIn(sid, row["pool"])
                    self.assertNotEqual(segments[sid]["exp"], previous)
                    previous = segments[sid]["exp"]
                    closing.append(current.get("closing", False))
                else:
                    self.fail("没有在五个主乐段内进入尾声")
                self.assertIn(len(closing), lengths)
                lengths[len(closing)] += 1
                self.assertEqual(closing, [False] * (len(closing) - 1) + [True])
            self.assertTrue(all(150 < n < 250 for n in counts), counts)
            self.assertTrue(all(150 < n < 250 for n in lengths.values()), lengths)

    def test_clip_offset(self):
        x = np.arange(20, dtype="float32").reshape(10, 2)
        meta = {"start": 1, "end": 6, "exp": [7, [[-2, 2, 8]]]}
        with patch.object(player, "decode", return_value=x):
            np.testing.assert_array_equal(player.layer(meta, "exp"), x[3:8])

    def test_rare_level(self):
        meta = {"start": 0, "exit": 4800}
        with (
            patch.object(player, "SEG", {7: meta}),
            patch.object(
                player, "layer", side_effect=lambda *_: np.ones((4800, 2), np.float32)
            ),
        ):
            piece = player.render({"slots": ["1"], "fade": []}, 7, "序曲", 0)
            np.testing.assert_allclose(piece.rare[500], 0.18, rtol=0.001)


if __name__ == "__main__":
    unittest.main()
