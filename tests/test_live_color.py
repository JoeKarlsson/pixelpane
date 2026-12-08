"""The web pages' one color, taken from what the board shows."""
import json
import re
import unittest
from pathlib import Path

from PIL import Image

from tests import support  # noqa: F401  (sets up a scratch board before pixelpane loads)

from pixelpane import app, livecolor  # noqa: E402


class LiveColorTest(unittest.TestCase):
    def test_takes_the_vivid_color_on_screen(self):
        frame = Image.new("RGB", (32, 32))
        frame.paste((0, 200, 60), (4, 4, 28, 28))
        r, g, b = bytes.fromhex(livecolor.live_color(frame)[1:])
        self.assertGreater(g, r)
        self.assertGreater(g, b)

    def test_black_text_on_it_is_always_readable(self):
        frame = Image.new("RGB", (32, 32), (0, 0, 255))   # pure blue: black on it is about 2.4:1
        rgb = bytes.fromhex(livecolor.live_color(frame)[1:])
        self.assertGreaterEqual((livecolor._luminance(rgb) + 0.05) / 0.05, 4.5)
        self.assertGreater(rgb[2], rgb[0])   # still reads as blue

    def test_falls_back_when_dark_grey_or_off(self):
        self.assertEqual(livecolor.live_color(Image.new("RGB", (32, 32))), livecolor.LIVE_DEFAULT)
        self.assertEqual(livecolor.live_color(Image.new("RGB", (32, 32), (128, 128, 128))), livecolor.LIVE_DEFAULT)
        self.assertEqual(livecolor.live_color(Image.new("RGB", (32, 32), (255, 0, 0)), on=False), livecolor.LIVE_DEFAULT)
        self.assertEqual(livecolor.live_color(Image.new("RGB", (32, 32)), default="#ffc04d"), "#ffc04d")   # the Appearance setting

    def test_a_dark_appearance_color_is_lightened_too(self):
        rgb = bytes.fromhex(livecolor.live_color(None, default="#1d2b53")[1:])   # 1.5:1 as picked
        self.assertGreaterEqual((livecolor._luminance(rgb) + 0.05) / 0.05, 4.5)
        self.assertGreater(rgb[2], rgb[0])   # still reads as navy-ish blue

    def test_holds_one_color_per_scene(self):
        red, blue = Image.new("RGB", (32, 32), (255, 0, 0)), Image.new("RGB", (32, 32), (0, 80, 255))
        first = livecolor.live_color(red, scene=("gifs", 1))
        self.assertEqual(livecolor.live_color(blue, scene=("gifs", 1)), first)    # same scene: no re-tint
        self.assertNotEqual(livecolor.live_color(blue, scene=("clock", 2)), first)  # next scene: new color

    def test_dark_start_of_a_scene_does_not_lock_the_default(self):
        livecolor.live_color(Image.new("RGB", (32, 32)), scene=("gifs", 3))       # a black transition frame
        green = livecolor.live_color(Image.new("RGB", (32, 32), (0, 220, 60)), scene=("gifs", 3))
        self.assertNotEqual(green, livecolor.LIVE_DEFAULT)

    def test_health_carries_it(self):
        ctx = support.ctx_with()
        self.assertRegex(app.health(ctx.state)["live_color"], r"^#[0-9a-f]{6}$")


class DefaultAccentTest(unittest.TestCase):
    """The pages' fallback color is written in five places. They drifted once: default_config.json
    kept the old terminal look's peach after the lit-pixels redesign moved the rest to amber."""

    def test_every_default_accent_agrees(self):
        root = Path(livecolor.__file__).parent
        css = (root / "static" / "app.css").read_text()
        found = {
            "livecolor.LIVE_DEFAULT": livecolor.LIVE_DEFAULT,
            "default_config.json ui.accent": json.loads((root / "default_config.json").read_text())["ui"]["accent"],
            "settings.js DEFAULT_ACCENT": re.search(r"const DEFAULT_ACCENT = '(#[0-9a-f]{6})'",
                                                    (root / "static" / "settings.js").read_text()).group(1),
            "app.css --live": re.search(r"--live: (#[0-9a-f]{6});", css).group(1),
            "app.css @property --live": re.search(r"@property --live \{[^}]*initial-value: (#[0-9a-f]{6})", css).group(1),
        }
        self.assertEqual(len({v.lower() for v in found.values()}), 1, found)


if __name__ == "__main__":
    unittest.main()
