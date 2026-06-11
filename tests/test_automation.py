import json
import os
import io
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock
from contextlib import redirect_stderr

from bedtime_story.automation import (
    ImageCheckResult,
    Story,
    build_pushplus_payload,
    build_story_prompt,
    extract_response_text,
    generate_story,
    is_valid_image_response,
    load_config_from_env,
    render_story_image,
    wait_for_image_url,
    wrap_by_width,
    Config,
)


class AutomationTests(unittest.TestCase):
    def test_build_story_prompt_contains_date_and_style_rules(self):
        prompt = build_story_prompt("2026-06-09")

        self.assertIn("2026-06-09", prompt)
        self.assertIn("温柔治愈", prompt)
        self.assertIn("JSON", prompt)
        self.assertIn("不恐怖", prompt)

    def test_extract_response_text_handles_output_content_shape(self):
        response = {
            "output": [
                {
                    "content": [
                        {"type": "output_text", "text": "{\"title\":\"晚安灯塔\"}"}
                    ]
                }
            ]
        }

        self.assertEqual(extract_response_text(response), '{"title":"晚安灯塔"}')

    def test_build_pushplus_payload_embeds_image_and_fallback_without_secrets(self):
        story = Story(
            title="晚安灯塔",
            body="海边的小灯一直亮着。",
            goodnight_line="愿你今晚安心入梦。",
        )

        payload = build_pushplus_payload(
            token="token-secret",
            story=story,
            image_url="https://example.com/story.png",
            channel="wechat",
            template="html",
        )

        self.assertEqual(payload["token"], "token-secret")
        self.assertEqual(payload["channel"], "wechat")
        self.assertEqual(payload["template"], "html")
        self.assertIn("<img", payload["content"])
        self.assertIn("https://example.com/story.png", payload["content"])
        self.assertIn("打开图片", payload["content"])
        self.assertNotIn("secretKey", json.dumps(payload, ensure_ascii=False))

    def test_is_valid_image_response_requires_200_image_and_body(self):
        valid = ImageCheckResult(200, "image/png", 128)
        wrong_type = ImageCheckResult(200, "text/html", 128)
        empty = ImageCheckResult(200, "image/png", 0)
        missing = ImageCheckResult(404, "image/png", 128)

        self.assertTrue(is_valid_image_response(valid))
        self.assertFalse(is_valid_image_response(wrong_type))
        self.assertFalse(is_valid_image_response(empty))
        self.assertFalse(is_valid_image_response(missing))

    def test_wait_for_image_url_retries_transient_404_until_image_is_available(self):
        transient_404 = urllib.error.HTTPError(
            url="https://example.com/story.png",
            code=404,
            msg="Not Found",
            hdrs={},
            fp=None,
        )
        attempts = [
            transient_404,
            transient_404,
            ImageCheckResult(200, "image/png", 128),
        ]
        sleeps: list[float] = []

        def checker(_image_url):
            result = attempts.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        result = wait_for_image_url(
            "https://example.com/story.png",
            attempts=3,
            delay_seconds=5,
            checker=checker,
            sleep=sleeps.append,
        )

        self.assertEqual(result, ImageCheckResult(200, "image/png", 128))
        self.assertEqual(sleeps, [5, 5])
        self.assertEqual(attempts, [])

    def test_load_config_from_env_requires_core_secrets(self):
        old_env = os.environ.copy()
        os.environ.clear()
        os.environ.update(
            {
                "OPENAI_API_KEY": "openai-key",
                "PUSHPLUS_TOKEN": "push-token",
                "PUSHPLUS_SECRET_KEY": "push-secret",
                "PUSHPLUS_ENDPOINT": "https://www.pushplus.plus/send",
            }
        )

        try:
            config = load_config_from_env()
        finally:
            os.environ.clear()
            os.environ.update(old_env)

        self.assertEqual(config.openai_model, "gpt-4.1-mini")
        self.assertEqual(config.pushplus_channel, "wechat")
        self.assertEqual(config.pushplus_template, "html")

    def test_render_story_image_creates_nonempty_png(self):
        story = Story(
            title="晚安灯塔",
            body="海边的小灯一直亮着。它照着回家的路，也照着云慢慢睡去。",
            goodnight_line="愿你今晚安心入梦。",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            output = Path(tmpdir) / "story.png"
            render_story_image(story, "2026-06-09", output)

            self.assertTrue(output.exists())
            self.assertGreater(output.stat().st_size, 1024)
            with output.open("rb") as handle:
                self.assertEqual(handle.read(8), b"\x89PNG\r\n\x1a\n")

    def test_wrap_by_width_does_not_start_lines_with_cjk_punctuation(self):
        class NarrowFont:
            def getlength(self, value):
                return len(value)

        lines = wrap_by_width("有人掖好被角，世界慢慢变得柔软。", NarrowFont(), 6)

        self.assertNotIn("，", [line[0] for line in lines[1:]])
        self.assertNotIn("。", [line[0] for line in lines[1:]])

    def test_generate_story_falls_back_on_openai_429(self):
        config = Config(
            openai_api_key="test-key",
            pushplus_token="push-token",
            pushplus_secret_key="push-secret",
            pushplus_endpoint="https://example.com/send",
        )
        error = urllib.error.HTTPError(
            url="https://api.openai.com/v1/responses",
            code=429,
            msg="Too Many Requests",
            hdrs={},
            fp=None,
        )

        with (
            mock.patch("bedtime_story.automation.call_openai_responses", side_effect=error),
            redirect_stderr(io.StringIO()),
        ):
            story = generate_story(config, "2026-06-09")

        self.assertTrue(story.title)
        self.assertIn("晚安", story.goodnight_line)


if __name__ == "__main__":
    unittest.main()
