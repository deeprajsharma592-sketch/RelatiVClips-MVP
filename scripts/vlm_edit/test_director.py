import unittest
from unittest.mock import patch

from director import EFFECTS, allowed, contact, pace, validate
from PIL import Image
from render import draw_route, scene


class TestDirector(unittest.TestCase):
    def test_pacing(self):
        shots = {
            str(i): {"look": v}
            for i, v in enumerate(["type", "route", "image", "route"])
        }
        self.assertEqual(
            [x["look"] for x in pace(shots).values()], ["type", "route", "hold", "hold"]
        )

    def test_matching(self):
        self.assertEqual(
            allowed(
                "The Customer’s hands",
                ["hold", "box", "bulb"],
                {"box": ["customer"], "bulb": ["idea"]},
            ),
            ["hold", "box"],
        )

    def test_validation(self):
        for plan in [
            {},
            {"0": {"look": "unlisted", "focus": 0.5, "reason": ""}},
            {"0": {"look": "push", "focus": 0.9, "reason": ""}},
        ]:
            with self.assertRaises(ValueError):
                validate(plan, EFFECTS, 1)

    def test_sheet_keeps_last_row(self):
        self.assertEqual(
            contact([Image.new("RGB", (20, 20))] * 5, list("ABCDE"), (40, 40)).size,
            (160, 144),
        )

    def test_focus_drives_source_crop(self):
        src = Image.new("RGB", (300, 180), "red")
        src.paste("blue", (150, 0, 300, 180))
        with patch("render.caption"):
            for focus, color in [(0.25, (255, 0, 0)), (0.75, (0, 0, 255))]:
                im = scene(
                    src, {}, {"look": "hold", "focus": focus}, {}, None, None, 0, 0
                )
                self.assertEqual(im.getpixel((540, 400)), color)

    def test_route_reveal(self):
        with patch("render.label"):
            im = Image.new("RGB", (1080, 1920))
            draw_route(im, list("abc"), 0)
            before = im.getpixel((339, 925))
            draw_route(im, list("abc"), 1)
            self.assertNotEqual(before, im.getpixel((339, 925)))


if __name__ == "__main__":
    unittest.main()
