import json
import os
import unittest
from unittest.mock import patch

from director import NEMOTRON, nemotron
from PIL import Image


class TestFreeVision(unittest.TestCase):
    @patch.dict(os.environ, {"OPENROUTER_API_KEY": ""})
    @patch("director.urllib.request.urlopen")
    def test_missing_key(self, send):
        with self.assertRaises(RuntimeError):
            nemotron("", [], {})
        send.assert_not_called()

    @patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-only"})
    @patch("director.urllib.request.urlopen")
    def test_request_is_free_and_image_order_is_preserved(self, send):
        reply = {"model": NEMOTRON, "choices": [{"message": {"content": "{}"}}]}
        send.return_value.__enter__.return_value.read.return_value = json.dumps(reply)
        self.assertEqual(nemotron("plan", [Image.new("RGB", (12, 12))], {}), {})
        body = json.loads(send.call_args.args[0].data)
        self.assertEqual(body["model"], "nvidia/nemotron-3.5-super-vl:free")
        self.assertFalse(body["provider"]["allow_fallbacks"])
        self.assertEqual(
            [c["type"] for c in body["messages"][0]["content"]], ["image_url", "text"]
        )
        self.assertNotIn("test-only", str(body))
