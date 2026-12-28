import json
import unittest
from pathlib import Path

from check import check
from select_media import select


class MediaTests(unittest.TestCase):
    def setUp(self):
        folder = Path(__file__).resolve().parents[1] / "references"
        self.source, self.plan, self.job = [
            json.loads((folder / (name + ".json")).read_text())
            for name in ("input", "example", "media-example")]
        self.item = self.job["catalog"][0]

    def assign(self):
        self.source["assets"] = [self.item["id"]]
        for beat in self.plan["runs"][0]["beats"]:
            beat.update(kind="video", asset=self.item["id"])

    def test_procedural(self):
        check(self.source, self.plan)

    def test_approved(self):
        self.assign()
        check(self.source, self.plan, self.job)
        with self.assertRaises(ValueError):
            check(self.source, self.plan)

    def test_rejections(self):
        self.assign()
        for field, value in dict(owner="other", approved=False, origin="licensed",
                                seconds=2, type="image", evidence="wrong", tags=[],
                                provenance="", uses=[]).items():
            with self.subTest(field=field):
                job = dict(self.job, catalog=[dict(self.item, **{field:value})])
                self.assertTrue(select(job)[0]["review"])
                with self.assertRaises(ValueError):
                    check(self.source, self.plan, job)

    def test_mechanism(self):
        self.job["requests"][0]["purpose"] = "mechanism"
        check(self.source, self.plan, self.job)

    def test_timing(self):
        self.assign()
        self.job["requests"][0]["seconds"] = 2
        with self.assertRaises(ValueError):
            check(self.source, self.plan, self.job)

    def test_source_priority(self):
        self.job["catalog"].append(dict(self.item, origin="source", id="z"))
        self.assertEqual(select(self.job)[0]["asset"], "z")



    def footage(self):
        folder = Path(__file__).resolve().parents[1] / "references"
        self.source = json.loads((folder / "footage-input.json").read_text())
        self.plan = json.loads((folder / "footage-example.json").read_text())
        return self.plan["runs"]

    def test_crop_change(self):
        runs = self.footage()
        check(self.source, self.plan, self.job)
        runs[1]["layout"] = "insert"
        check(self.source, self.plan, self.job)
        runs[1]["beats"][0]["asset"] = "other"
        self.source["assets"].append("other")
        with self.assertRaisesRegex(ValueError, "outside trusted"):
            check(self.source, self.plan, self.job)

    def test_empty_footage(self):
        for layout in ("split", "bubble"):
            self.plan["runs"][0].update(layout=layout, title="Hook" if layout=="split" else "")
            with self.assertRaisesRegex(ValueError, "selected media"):
                check(self.source, self.plan)

    def test_host_context(self):
        for index in (0, -1):
            self.footage()[index].update(layout="insert", title="")
            with self.assertRaisesRegex(ValueError, "host context"):
                check(self.source, self.plan, self.job)
        self.footage()[1]["title"] = "Cover the demo"
        with self.assertRaisesRegex(ValueError, "clear space"):
            check(self.source, self.plan, self.job)

    def test_split_title(self):
        self.footage()[0]["title"] = ""
        with self.assertRaisesRegex(ValueError, "hook needs"):
            check(self.source, self.plan, self.job)


if __name__ == "__main__":
    unittest.main()
