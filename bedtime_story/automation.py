from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import textwrap
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


DEFAULT_MODEL = "gpt-4.1-mini"
DEFAULT_CHANNEL = "wechat"
DEFAULT_TEMPLATE = "html"
DEFAULT_IMAGE_CHECK_ATTEMPTS = 12
DEFAULT_IMAGE_CHECK_DELAY_SECONDS = 10.0
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
TRANSIENT_IMAGE_URL_STATUS_CODES = {404, 429, 500, 502, 503, 504}
CJK_LINE_START_FORBIDDEN = "，。！？；：、）】》」』”’"


@dataclass(frozen=True)
class Config:
    openai_api_key: str
    pushplus_token: str
    pushplus_secret_key: str
    pushplus_endpoint: str
    pushplus_channel: str = DEFAULT_CHANNEL
    pushplus_template: str = DEFAULT_TEMPLATE
    openai_model: str = DEFAULT_MODEL


@dataclass(frozen=True)
class Story:
    title: str
    body: str
    goodnight_line: str


@dataclass(frozen=True)
class ImageCheckResult:
    status_code: int
    content_type: str
    content_length: int


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required.")
    return value


def load_config_from_env() -> Config:
    return Config(
        openai_api_key=require_env("OPENAI_API_KEY"),
        pushplus_token=require_env("PUSHPLUS_TOKEN"),
        pushplus_secret_key=require_env("PUSHPLUS_SECRET_KEY"),
        pushplus_endpoint=require_env("PUSHPLUS_ENDPOINT"),
        pushplus_channel=os.environ.get("PUSHPLUS_CHANNEL", DEFAULT_CHANNEL).strip()
        or DEFAULT_CHANNEL,
        pushplus_template=os.environ.get("PUSHPLUS_TEMPLATE", DEFAULT_TEMPLATE).strip()
        or DEFAULT_TEMPLATE,
        openai_model=os.environ.get("OPENAI_MODEL", DEFAULT_MODEL).strip()
        or DEFAULT_MODEL,
    )


def today_shanghai() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()


def build_story_prompt(date_text: str) -> str:
    return textwrap.dedent(
        f"""
        请为 {date_text} 写一个原创中文睡前故事，并只返回 JSON。

        风格要求：
        - 温柔治愈，适合睡前阅读。
        - 不恐怖、不惊吓、不制造焦虑。
        - 语言清澈、安静，有一点画面感。
        - 正文 260 到 360 个中文字符。
        - 结尾给一句短短的晚安祝福。

        JSON 格式必须是：
        {{
          "title": "故事标题，12 个中文字符以内",
          "body": "故事正文",
          "goodnight_line": "晚安祝福"
        }}
        """
    ).strip()


def post_json(url: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        text = response.read().decode("utf-8")
    return json.loads(text) if text else {}


def call_openai_responses(api_key: str, model: str, date_text: str) -> dict[str, Any]:
    payload = {
        "model": model,
        "input": build_story_prompt(date_text),
    }
    return post_json(
        OPENAI_RESPONSES_URL,
        payload,
        headers={"Authorization": f"Bearer {api_key}"},
    )


def extract_response_text(response: dict[str, Any]) -> str:
    output_text = response.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()

    chunks: list[str] = []
    for item in response.get("output", []):
        for content in item.get("content", []):
            text = content.get("text")
            if isinstance(text, str):
                chunks.append(text)

    joined = "".join(chunks).strip()
    if not joined:
        raise RuntimeError("OpenAI response did not contain text output.")
    return joined


def parse_story(text: str) -> Story:
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise RuntimeError("Story response did not contain JSON.")

    data = json.loads(match.group(0))
    story = Story(
        title=str(data.get("title", "")).strip(),
        body=str(data.get("body", "")).strip(),
        goodnight_line=str(data.get("goodnight_line", "")).strip(),
    )
    if not story.title or not story.body or not story.goodnight_line:
        raise RuntimeError("Story JSON must include title, body, and goodnight_line.")
    return story


def fallback_story(date_text: str) -> Story:
    themes = [
        (
            "月光小站",
            "夜色轻轻落在小镇边的小车站。最后一班列车已经远去，站台上的灯还暖暖亮着，像在等一封慢慢抵达的信。风把树叶翻了个身，长椅也安静下来。值夜的钟听见远处有人合上窗，便把声音放得更轻。月光停在铁轨上，给每一颗赶路的心铺了一条柔软的银线。",
            "晚安，愿你把疲惫交给月光，安心睡去。",
        ),
        (
            "云朵被窝",
            "有一朵小云在傍晚迷了路，慢慢飘到屋顶上方。它看见窗里亮着一盏小灯，灯下有人把杯子放好，把书页合上。小云于是把自己铺得蓬蓬松松，替天空盖住一点凉意。星星从云边探出头，轻轻眨眼，像在说今天已经足够好了，剩下的事都可以交给梦。",
            "晚安，愿你被温柔包围，做一个轻盈的梦。",
        ),
        (
            "晚安灯塔",
            "海边的小灯一直亮着。夜风走过窗台，把白天的脚步轻轻放慢。小船回到港湾时，灯塔没有说话，只把一圈柔和的光送到水面。云也学着安静下来，月亮像一枚温热的纽扣，扣住了整片夜色。远处有人合上书，近处有人掖好被角，世界慢慢变得柔软。",
            "晚安，愿你被安稳和好梦轻轻照亮。",
        ),
    ]
    index = sum(ord(char) for char in date_text) % len(themes)
    title, body, goodnight_line = themes[index]
    return Story(title=title, body=body, goodnight_line=goodnight_line)


def generate_story(config: Config, date_text: str) -> Story:
    try:
        response = call_openai_responses(config.openai_api_key, config.openai_model, date_text)
        return parse_story(extract_response_text(response))
    except urllib.error.HTTPError as exc:
        if exc.code in {429, 500, 502, 503, 504}:
            print(
                f"OpenAI returned HTTP {exc.code}; using local bedtime story fallback.",
                file=sys.stderr,
            )
            return fallback_story(date_text)
        raise


def find_font() -> str | None:
    env_font = os.environ.get("STORY_FONT_PATH")
    candidates = [
        env_font,
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def wrap_by_width(text: str, font: Any, max_width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for char in text:
        trial = current + char
        if char == "\n":
            if current:
                lines.append(current)
            current = ""
        elif font.getlength(trial) <= max_width:
            current = trial
        elif char in CJK_LINE_START_FORBIDDEN and current:
            current = trial
        else:
            if current:
                lines.append(current)
            current = char
    if current:
        lines.append(current)
    return lines


def render_story_image(story: Story, date_text: str, output_path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    width, height = 1080, 1440
    image = Image.new("RGB", (width, height), "#f7efe5")
    draw = ImageDraw.Draw(image)

    for y in range(height):
        warmth = int(245 - y * 12 / height)
        blue = int(232 - y * 22 / height)
        draw.line([(0, y), (width, y)], fill=(247, warmth, blue))

    draw.ellipse((-160, -130, 420, 430), fill="#d8e7dc")
    draw.ellipse((720, 40, 1240, 560), fill="#ead7d0")
    draw.rounded_rectangle((80, 180, 1000, 1260), radius=42, fill="#fffaf2")

    font_path = find_font()
    if font_path:
        title_font = ImageFont.truetype(font_path, 74)
        body_font = ImageFont.truetype(font_path, 40)
        small_font = ImageFont.truetype(font_path, 30)
        line_font = ImageFont.truetype(font_path, 34)
    else:
        title_font = body_font = small_font = line_font = ImageFont.load_default()

    draw.text((130, 250), date_text, fill="#8d7969", font=small_font)
    draw.text((130, 310), story.title, fill="#3a312b", font=title_font)
    draw.line((130, 420, 950, 420), fill="#dfcabb", width=3)

    body_lines = wrap_by_width(story.body, body_font, 820)
    y = 490
    for line in body_lines[:14]:
        draw.text((130, y), line, fill="#4b4139", font=body_font)
        y += 62

    draw.rounded_rectangle((130, 1100, 950, 1190), radius=24, fill="#efe2d5")
    goodnight_lines = wrap_by_width(story.goodnight_line, line_font, 760)
    draw.text((170, 1124), goodnight_lines[0], fill="#5a4d43", font=line_font)

    draw.arc((650, 1250, 930, 1390), start=205, end=330, fill="#c9a66b", width=6)
    draw.ellipse((860, 1260, 890, 1290), fill="#c9a66b")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, format="PNG", optimize=True)


def build_site_index(public_dir: Path, image_filename: str, story: Story, date_text: str) -> None:
    index = public_dir / "index.html"
    safe_title = html.escape(story.title)
    safe_date = html.escape(date_text)
    safe_image = html.escape(image_filename)
    index.write_text(
        textwrap.dedent(
            f"""
            <!doctype html>
            <html lang="zh-CN">
            <head>
              <meta charset="utf-8">
              <meta name="viewport" content="width=device-width, initial-scale=1">
              <title>{safe_date} {safe_title}</title>
              <style>
                body {{ margin: 0; background: #f7efe5; display: grid; place-items: center; min-height: 100vh; }}
                img {{ width: min(100%, 720px); height: auto; display: block; }}
              </style>
            </head>
            <body>
              <img src="{safe_image}" alt="{safe_date} {safe_title}">
            </body>
            </html>
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )


def write_story_metadata(path: Path, story: Story, date_text: str, image_filename: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "date": date_text,
        "image_filename": image_filename,
        "story": asdict(story),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def read_story_metadata(path: Path) -> tuple[str, Story, str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    story_data = payload["story"]
    return (
        str(payload["date"]),
        Story(
            title=str(story_data["title"]),
            body=str(story_data["body"]),
            goodnight_line=str(story_data["goodnight_line"]),
        ),
        str(payload["image_filename"]),
    )


def check_image_url(image_url: str) -> ImageCheckResult:
    request = urllib.request.Request(image_url, method="GET")
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read()
        return ImageCheckResult(
            status_code=response.status,
            content_type=response.headers.get("Content-Type", ""),
            content_length=len(body),
        )


def is_valid_image_response(result: ImageCheckResult) -> bool:
    return (
        result.status_code == 200
        and result.content_type.lower().startswith("image/")
        and result.content_length > 0
    )


def wait_for_image_url(
    image_url: str,
    attempts: int = DEFAULT_IMAGE_CHECK_ATTEMPTS,
    delay_seconds: float = DEFAULT_IMAGE_CHECK_DELAY_SECONDS,
    checker: Callable[[str], ImageCheckResult] = check_image_url,
    sleep: Callable[[float], None] = time.sleep,
) -> ImageCheckResult:
    if attempts < 1:
        raise ValueError("attempts must be at least 1.")

    last_check: ImageCheckResult | None = None
    for attempt in range(1, attempts + 1):
        try:
            check = checker(image_url)
        except urllib.error.HTTPError as exc:
            if exc.code not in TRANSIENT_IMAGE_URL_STATUS_CODES or attempt == attempts:
                raise
            print(
                f"Image URL not ready yet (HTTP {exc.code}); retrying in "
                f"{delay_seconds:g}s ({attempt}/{attempts}).",
                file=sys.stderr,
            )
        else:
            if is_valid_image_response(check):
                return check
            last_check = check
            if attempt == attempts:
                return check
            print(
                "Image URL returned a non-image response; retrying in "
                f"{delay_seconds:g}s ({attempt}/{attempts}).",
                file=sys.stderr,
            )

        sleep(delay_seconds)

    if last_check is None:
        raise RuntimeError("Published image URL did not become reachable.")
    return last_check


def build_pushplus_payload(
    token: str,
    story: Story,
    image_url: str,
    channel: str = DEFAULT_CHANNEL,
    template: str = DEFAULT_TEMPLATE,
) -> dict[str, str]:
    safe_title = html.escape(story.title)
    safe_line = html.escape(story.goodnight_line)
    safe_url = html.escape(image_url, quote=True)
    content = textwrap.dedent(
        f"""
        <div style="font-family:Arial,'Microsoft YaHei',sans-serif;line-height:1.7;">
          <h2>{safe_title}</h2>
          <p>{safe_line}</p>
          <p><img src="{safe_url}" style="max-width:100%;height:auto;" /></p>
          <p><a href="{safe_url}">打开图片</a></p>
        </div>
        """
    ).strip()
    return {
        "token": token,
        "title": f"今晚的睡前故事：{story.title}",
        "content": content,
        "template": template,
        "channel": channel,
    }


def send_pushplus(config: Config, story: Story, image_url: str) -> dict[str, Any]:
    payload = build_pushplus_payload(
        token=config.pushplus_token,
        story=story,
        image_url=image_url,
        channel=config.pushplus_channel,
        template=config.pushplus_template,
    )
    response = post_json(config.pushplus_endpoint, payload)
    if response.get("code") != 200:
        message = response.get("msg") or "Unknown PushPlus error."
        raise RuntimeError(f"PushPlus returned code {response.get('code')}: {message}")
    return response


def generate_command(args: argparse.Namespace) -> int:
    config = load_config_from_env()
    date_text = args.date or today_shanghai()
    story = generate_story(config, date_text)
    image_filename = f"stories/{date_text}-bedtime-story.png"
    public_dir = Path(args.public_dir)
    image_path = public_dir / image_filename
    render_story_image(story, date_text, image_path)
    build_site_index(public_dir, image_filename, story, date_text)
    write_story_metadata(Path(args.metadata), story, date_text, image_filename)
    print(
        json.dumps(
            {
                "generated": True,
                "date": date_text,
                "image": str(image_path),
                "metadata": args.metadata,
            },
            ensure_ascii=False,
        )
    )
    return 0


def send_command(args: argparse.Namespace) -> int:
    config = load_config_from_env()
    date_text, story, image_filename = read_story_metadata(Path(args.metadata))
    base_url = args.base_url.rstrip("/") + "/"
    image_url = args.image_url or base_url + image_filename
    check = wait_for_image_url(image_url)
    if not is_valid_image_response(check):
        raise RuntimeError(
            "Published image URL is not reachable as an image: "
            f"status={check.status_code}, content_type={check.content_type}, "
            f"bytes={check.content_length}"
        )
    response = send_pushplus(config, story, image_url)
    print(
        json.dumps(
            {
                "sent": True,
                "date": date_text,
                "pushplus_code": response.get("code"),
                "image_status": check.status_code,
                "image_content_type": check.content_type,
                "image_bytes": check.content_length,
            },
            ensure_ascii=False,
        )
    )
    return 0


def sample_command(args: argparse.Namespace) -> int:
    story = Story(
        title="晚安灯塔",
        body="海边的小灯一直亮着。夜风走过窗台，把白天的脚步轻轻放慢。小船回到港湾时，灯塔没有说话，只把一圈柔和的光送到水面。云也学着安静下来，月亮像一枚温热的纽扣，扣住了整片夜色。远处有人合上书，近处有人掖好被角，世界慢慢变得柔软。",
        goodnight_line="愿你今晚被安稳和好梦轻轻照亮。",
    )
    render_story_image(story, args.date or today_shanghai(), Path(args.output))
    print(json.dumps({"sample": True, "image": args.output}, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate and send bedtime story images.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate")
    generate.add_argument("--date")
    generate.add_argument("--public-dir", default="public")
    generate.add_argument("--metadata", default="generated/story.json")
    generate.set_defaults(func=generate_command)

    send = subparsers.add_parser("send")
    send.add_argument("--metadata", default="generated/story.json")
    send.add_argument("--base-url", required=True)
    send.add_argument("--image-url")
    send.set_defaults(func=send_command)

    sample = subparsers.add_parser("sample")
    sample.add_argument("--date")
    sample.add_argument("--output", default="outputs/sample-bedtime-story.png")
    sample.set_defaults(func=sample_command)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except urllib.error.HTTPError as exc:
        print(f"HTTP error {exc.code} from {exc.url}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
