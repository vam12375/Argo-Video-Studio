from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import random
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

try:
    import numpy as np
    import requests
    from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont
except ImportError as exc:  # pragma: no cover - user-facing dependency guard
    missing = exc.name or "required package"
    raise SystemExit(
        f"Missing dependency: {missing}. Run this with the same Python used to start the app: "
        f'"{sys.executable}" -m pip install -r requirements.txt'
    ) from exc

# 共享核心：与 server.py 复用同一份工具实现，避免双份维护漂移
from argo_core import (
    VOLCENGINE_DEFAULT_SIZE,
    cover_resize,
    image_response_bytes,
    load_font,
    normalize_text,
    normalize_volcengine_size,
    resolve_path as abs_path,
    safe_name,
    text_bbox,
    wrap_text,
)

try:
    import imageio.v2 as imageio
except ImportError as exc:  # pragma: no cover - user-facing dependency guard
    raise SystemExit(
        "缺少依赖 imageio / imageio-ffmpeg，请先运行：python -m pip install -r requirements.txt"
    ) from exc


ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class CanvasConfig:
    width: int
    height: int
    fps: int
    duration_seconds: float


def deep_get(data: dict[str, Any], path: str, default: Any = None) -> Any:
    current: Any = data
    for key in path.split("."):
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError(f"CSV 没有数据：{path}")
    return rows


def parse_canvas(config: dict[str, Any]) -> CanvasConfig:
    return CanvasConfig(
        width=int(deep_get(config, "canvas.width", 1080)),
        height=int(deep_get(config, "canvas.height", 1920)),
        fps=int(deep_get(config, "canvas.fps", 24)),
        duration_seconds=float(deep_get(config, "canvas.duration_seconds", 6)),
    )


def color(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    r, g, b = ImageColor.getrgb(value)
    return r, g, b, alpha


def prompt_hash(prompt: str, provider: str) -> str:
    digest = hashlib.sha256(f"{provider}\n{prompt}".encode("utf-8")).hexdigest()
    return digest[:24]


def crop_zoom_at(image: Image.Image, width: int, height: int, zoom: float, offset_x: float = 0.0, offset_y: float = 0.0) -> Image.Image:
    zoom = max(1.0, zoom)
    zoomed_w = max(1, min(image.width, int(width / zoom)))
    zoomed_h = max(1, min(image.height, int(height / zoom)))
    max_left = max(0, image.width - zoomed_w)
    max_top = max(0, image.height - zoomed_h)
    left = int(max_left * (0.5 + max(-1.0, min(1.0, offset_x)) * 0.5))
    top = int(max_top * (0.5 + max(-1.0, min(1.0, offset_y)) * 0.5))
    crop = image.crop((left, top, left + zoomed_w, top + zoomed_h))
    # 运动帧使用双线性重采样：比 LANCZOS 快约 3 倍，动态画面下肉眼无差异
    return crop.resize((width, height), Image.Resampling.BILINEAR)


def motion_crop(image: Image.Image, config: dict[str, Any], canvas: CanvasConfig, progress: float) -> Image.Image:
    motion = config.get("motion", {})
    effect = str(motion.get("background_effect", "zoom-in")).lower()
    zoom_amount = float(motion.get("background_zoom", 0.065))
    if effect in {"none", "still"} or zoom_amount <= 0:
        return crop_zoom_at(image, canvas.width, canvas.height, 1.0)
    if effect == "zoom-out":
        return crop_zoom_at(image, canvas.width, canvas.height, 1.0 + zoom_amount * (1.0 - progress))
    if effect == "pan-up":
        return crop_zoom_at(image, canvas.width, canvas.height, 1.0 + zoom_amount, 0.0, 0.36 - progress * 0.72)
    if effect == "pan-down":
        return crop_zoom_at(image, canvas.width, canvas.height, 1.0 + zoom_amount, 0.0, -0.36 + progress * 0.72)
    if effect == "drift-right":
        return crop_zoom_at(image, canvas.width, canvas.height, 1.0 + zoom_amount, -0.32 + progress * 0.64, 0.0)
    if effect == "drift-left":
        return crop_zoom_at(image, canvas.width, canvas.height, 1.0 + zoom_amount, 0.32 - progress * 0.64, 0.0)
    return crop_zoom_at(image, canvas.width, canvas.height, 1.0 + zoom_amount * progress)


def create_prompt_background(prompt: str, width: int, height: int) -> Image.Image:
    seed = int(hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed)
    palettes = [
        ("#2B3569", "#A7B4E8", "#182131"),
        ("#111111", "#6F7276", "#030303"),
        ("#1C2833", "#8197A8", "#071014"),
        ("#3A3152", "#B8A6D8", "#141220"),
        ("#19353A", "#B4C7B2", "#0B1514"),
    ]
    top, mid, bottom = [ImageColor.getrgb(c) for c in palettes[seed % len(palettes)]]
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    for y in range(height):
        t = y / max(1, height - 1)
        if t < 0.58:
            k = t / 0.58
            rgb = tuple(int(top[i] * (1 - k) + mid[i] * k) for i in range(3))
        else:
            k = (t - 0.58) / 0.42
            rgb = tuple(int(mid[i] * (1 - k) + bottom[i] * k) for i in range(3))
        arr[y, :, :] = rgb
    image = Image.fromarray(arr, "RGB")
    draw = ImageDraw.Draw(image, "RGBA")

    horizon = int(height * rng.uniform(0.62, 0.78))
    for layer in range(5):
        points: list[tuple[int, int]] = []
        step = max(24, width // 24)
        base = horizon + int(layer * height * 0.035)
        amp = int(height * rng.uniform(0.018, 0.055))
        for x in range(-step, width + step * 2, step):
            wave = math.sin(x * rng.uniform(0.004, 0.009) + rng.random() * 4)
            points.append((x, base + int(wave * amp) + rng.randint(-12, 12)))
        points.extend([(width + step, height), (-step, height)])
        shade = max(10, 58 - layer * 9)
        draw.polygon(points, fill=(shade, shade + 4, shade + 10, 155 + layer * 16))

    for _ in range(16):
        cx = rng.randint(-width // 5, width + width // 5)
        cy = rng.randint(height // 4, int(height * 0.82))
        rx = rng.randint(width // 5, width // 2)
        ry = rng.randint(height // 24, height // 9)
        draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=(235, 235, 255, rng.randint(14, 35)))

    image = image.filter(ImageFilter.GaussianBlur(radius=0.7))
    return image


def openai_generate_image(prompt: str, config: dict[str, Any], out_path: Path) -> Path:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("image_api.provider=openai 需要设置 OPENAI_API_KEY")

    image_cfg = config.get("image_api", {})
    payload = {
        "model": image_cfg.get("openai_model", "gpt-image-2"),
        "prompt": prompt,
        "size": image_cfg.get("openai_size", "1024x1536"),
        "quality": image_cfg.get("openai_quality", "medium"),
        "output_format": "png",
    }
    response = requests.post(
        "https://api.openai.com/v1/images/generations",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=float(image_cfg.get("timeout_seconds", 180)),
    )
    if response.status_code >= 400:
        raise RuntimeError(f"OpenAI 生图失败：{response.status_code} {response.text[:800]}")

    # 统一走共享解析逻辑，兼容 b64 内联与 url 下载两种返回
    content, _ = image_response_bytes(response.json(), "OpenAI")
    out_path.write_bytes(content)
    return out_path


def volcengine_generate_image(prompt: str, config: dict[str, Any], out_path: Path) -> Path:
    api_key = os.environ.get("ARK_API_KEY") or os.environ.get("VOLCENGINE_API_KEY")
    if not api_key:
        raise RuntimeError("image_api.provider=volcengine 需要设置 ARK_API_KEY，或在页面填写火山 API Key")

    image_cfg = config.get("image_api", {})
    endpoint = image_cfg.get("volcengine_endpoint", "https://ark.cn-beijing.volces.com/api/v3/images/generations")
    payload = {
        "model": image_cfg.get("volcengine_model", "doubao-seedream-5-0-260128"),
        "prompt": prompt,
        "size": normalize_volcengine_size(image_cfg.get("volcengine_size", VOLCENGINE_DEFAULT_SIZE)),
        "response_format": image_cfg.get("volcengine_response_format", "b64_json"),
        "watermark": bool(image_cfg.get("volcengine_watermark", False)),
    }
    response = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=float(image_cfg.get("timeout_seconds", 180)),
    )
    if response.status_code >= 400:
        raise RuntimeError(f"火山引擎生图失败：{response.status_code} {response.text[:800]}")

    content, _ = image_response_bytes(response.json(), "火山引擎")
    out_path.write_bytes(content)
    return out_path


def background_paths_from_row(row: dict[str, str]) -> list[Path]:
    paths: list[str] = []
    raw = (row.get("background_paths") or row.get("backgrounds") or "").strip()
    if raw:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = [item for item in raw.split("|||") if item.strip()]
        if isinstance(parsed, list):
            paths.extend(str(item) for item in parsed)
    if row.get("background_path"):
        paths.append(row.get("background_path", ""))

    resolved: list[Path] = []
    seen: set[str] = set()
    for item in paths:
        path = abs_path(str(item).strip())
        if not path or not path.exists():
            continue
        key = str(path.resolve())
        if key in seen:
            continue
        seen.add(key)
        resolved.append(path)
    return resolved


def resolve_background(row: dict[str, str], config: dict[str, Any], canvas: CanvasConfig, cache_dir: Path) -> Image.Image:
    bg_path = abs_path(row.get("background_path", "").strip())
    if bg_path and bg_path.exists():
        return cover_resize(Image.open(bg_path), canvas.width, canvas.height)

    prompt = (row.get("bg_prompt") or row.get("prompt") or "").strip()
    suffix = str(deep_get(config, "image_api.style_suffix", "")).strip()
    full_prompt = f"{prompt}, {suffix}".strip(", ")
    provider = str(deep_get(config, "image_api.provider", "none")).lower()
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{prompt_hash(full_prompt or 'placeholder', provider)}.png"

    if not cache_path.exists():
        if provider == "openai":
            openai_generate_image(full_prompt, config, cache_path)
        elif provider in {"volcengine", "ark", "doubao"}:
            volcengine_generate_image(full_prompt, config, cache_path)
        elif provider in {"none", "placeholder", ""}:
            create_prompt_background(full_prompt or "quiet cinematic quote background", canvas.width, canvas.height).save(cache_path)
        else:
            raise ValueError(f"暂不支持 image_api.provider={provider}，当前支持 none/openai/volcengine")

    return cover_resize(Image.open(cache_path), canvas.width, canvas.height)


def resolve_backgrounds(row: dict[str, str], config: dict[str, Any], canvas: CanvasConfig, cache_dir: Path) -> list[Image.Image]:
    images = [cover_resize(Image.open(path), canvas.width, canvas.height) for path in background_paths_from_row(row)]
    return images or [resolve_background(row, config, canvas, cache_dir)]


def background_for_frame(backgrounds: list[Image.Image], config: dict[str, Any], canvas: CanvasConfig, frame_index: int, total_frames: int) -> Image.Image:
    if len(backgrounds) <= 1:
        return backgrounds[0]
    seconds = float(deep_get(config, "motion.background_cycle_seconds", 4.0) or 4.0)
    frames_per_background = max(1, int(round(seconds * canvas.fps)))
    return backgrounds[(frame_index // frames_per_background) % len(backgrounds)]


def split_timeline_texts(value: str, separator: str = "|||") -> list[str]:
    value = value.strip()
    if not value:
        return []
    parts = value.split(separator)
    return [normalize_text(part) for part in parts if normalize_text(part)]


def timeline_texts_from_row(row: dict[str, str]) -> list[str]:
    raw = (row.get("timeline_texts") or row.get("texts") or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return split_timeline_texts(raw)
    if isinstance(parsed, list):
        return [normalize_text(str(item)) for item in parsed if normalize_text(str(item))]
    return []


def timeline_durations_from_row(row: dict[str, str], count: int) -> list[float]:
    raw = (row.get("timeline_durations") or row.get("text_durations") or "").strip()
    if not raw or count <= 0:
        return []
    try:
        parsed: Any = json.loads(raw)
    except json.JSONDecodeError:
        parsed = re.split(r"[,|;，；\s]+", raw)
    if not isinstance(parsed, list):
        return []
    durations: list[float] = []
    for item in parsed:
        try:
            seconds = float(item)
        except (TypeError, ValueError):
            return []
        if seconds <= 0:
            return []
        durations.append(seconds)
    return durations if len(durations) == count else []


def fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_path: str | None,
    box_w: int,
    box_h: int,
    max_size: int,
    min_size: int,
    line_spacing_ratio: float,
) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    for size in range(max_size, min_size - 1, -2):
        font = load_font(font_path, size)
        lines = wrap_text(draw, text, font, box_w)
        spacing = max(6, int(size * line_spacing_ratio))
        line_heights = [text_bbox(draw, line, font)[3] for line in lines]
        total_h = sum(line_heights) + spacing * max(0, len(lines) - 1)
        widest = max((text_bbox(draw, line, font)[2] for line in lines), default=0)
        if total_h <= box_h and widest <= box_w:
            return font, lines, spacing
    font = load_font(font_path, min_size)
    return font, wrap_text(draw, text, font, box_w), max(5, int(min_size * line_spacing_ratio))


def make_vignette(width: int, height: int, strength: int) -> Image.Image:
    y, x = np.ogrid[-1:1:height * 1j, -1:1:width * 1j]
    radius = np.sqrt((x * 0.86) ** 2 + (y * 1.08) ** 2)
    mask = np.clip((radius - 0.3) / 0.9, 0, 1)
    alpha = (mask**1.7 * strength).astype(np.uint8)
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[..., 3] = alpha
    return Image.fromarray(rgba, "RGBA")


def draw_aligned_text(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    font: ImageFont.ImageFont,
    box: dict[str, int],
    fill: tuple[int, int, int, int],
    shadow: tuple[int, int, int, int],
    spacing: int,
    alpha: float,
    align: str = "center",
) -> None:
    line_heights = [text_bbox(draw, line, font)[3] for line in lines]
    total_h = sum(line_heights) + spacing * max(0, len(lines) - 1)
    y = int(box["y"] + (box["height"] - total_h) / 2)
    text_alpha = max(0, min(255, int(fill[3] * alpha)))
    align = normalize_text_align(align)
    for i, line in enumerate(lines):
        bbox = text_bbox(draw, line, font)
        w = bbox[2] - bbox[0]
        if align == "left":
            x = int(box["x"])
        elif align == "right":
            x = int(box["x"] + box["width"] - w)
        else:
            x = int(box["x"] + (box["width"] - w) / 2)
        draw.text(
            (x, y),
            line,
            font=font,
            fill=(fill[0], fill[1], fill[2], text_alpha),
        )
        y += line_heights[i] + spacing


def draw_static_template(config: dict[str, Any], canvas: CanvasConfig, row: dict[str, str] | None = None) -> Image.Image:
    row = row or {}
    template = config.get("template", {})
    layer = Image.new("RGBA", (canvas.width, canvas.height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    regular = template.get("font_regular")
    bold = template.get("font_bold") or regular
    secondary = color(template.get("secondary_text_color", "#D8D6D0"), 190)
    shadow = color(template.get("shadow_color", "#101010"), 130)

    def text_value(row_key: str, template_key: str) -> str:
        if row_key in row:
            return str(row.get(row_key, "")).strip()
        return str(template.get(template_key, "")).strip()

    top_title = text_value("top_title", "top_title")
    top_subtitle = text_value("top_subtitle", "top_subtitle")
    top_y = int(template.get("top_y", canvas.height * 0.075))
    if top_title:
        font = load_font(regular, max(24, canvas.width // 28))
        draw_text_center(draw, top_title, font, canvas.width // 2, top_y, secondary, shadow)
    if top_subtitle:
        font = load_font(regular, max(18, canvas.width // 38))
        draw_text_center(draw, top_subtitle, font, canvas.width // 2, top_y + canvas.height // 36, secondary, shadow)

    watermark = text_value("watermark", "watermark")
    watermark_y = int(template.get("watermark_y", canvas.height * 0.82))
    if watermark:
        font = load_font(regular, max(15, canvas.width // 50))
        draw_text_center(draw, watermark, font, canvas.width // 2, watermark_y, color("#F2EEE8", 160), shadow)

    brand_y = int(template.get("brand_y", canvas.height * 0.897))
    logo_path = abs_path(template.get("logo_path", ""))
    if logo_path and logo_path.exists():
        logo = Image.open(logo_path).convert("RGBA")
        max_w = int(canvas.width * 0.16)
        scale = min(max_w / logo.width, max_w / logo.height, 1.0)
        logo = logo.resize((max(1, int(logo.width * scale)), max(1, int(logo.height * scale))), Image.Resampling.LANCZOS)
        layer.alpha_composite(logo, ((canvas.width - logo.width) // 2, brand_y - logo.height - 14))

    brand_name = text_value("brand_name", "brand_name")
    brand_subtitle = text_value("brand_subtitle", "brand_subtitle")
    if brand_name:
        font = load_font(bold, max(22, canvas.width // 30))
        draw_text_center(draw, brand_name, font, canvas.width // 2, brand_y, color("#FAF5EF", 235), shadow)
    if brand_subtitle:
        font = load_font(regular, max(12, canvas.width // 60))
        draw_text_center(draw, brand_subtitle, font, canvas.width // 2, brand_y + canvas.height // 40, color("#F3EDE4", 185), shadow)

    return layer


def draw_text_center(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    x: int,
    y: int,
    fill: tuple[int, int, int, int],
    shadow: tuple[int, int, int, int],
) -> None:
    draw.text((x, y), text, font=font, fill=fill, anchor="mm")


def clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def clamp_float(value: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return max(minimum, min(maximum, number))


def normalize_text_align(value: Any) -> str:
    align = str(value or "center").strip().lower()
    return align if align in {"left", "center", "right"} else "center"


def positioned_main_box(
    box: dict[str, int],
    canvas: CanvasConfig,
    x_percent: Any,
    y_percent: Any,
) -> dict[str, int]:
    default_x = ((box["x"] + box["width"] / 2) / canvas.width) * 100
    default_y = ((box["y"] + box["height"] / 2) / canvas.height) * 100
    center_x = canvas.width * (clamp_float(x_percent, default_x, 0.0, 100.0) / 100)
    center_y = canvas.height * (clamp_float(y_percent, default_y, 0.0, 100.0) / 100)
    return {
        **box,
        "x": int(round(center_x - box["width"] / 2)),
        "y": int(round(center_y - box["height"] / 2)),
    }


def build_text_layer(row: dict[str, str], config: dict[str, Any], canvas: CanvasConfig) -> Image.Image:
    template = config.get("template", {})
    layer = Image.new("RGBA", (canvas.width, canvas.height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    box_cfg = template.get("main_box", {})
    box = {
        "x": int(box_cfg.get("x", canvas.width * 0.1)),
        "y": int(box_cfg.get("y", canvas.height * 0.36)),
        "width": int(box_cfg.get("width", canvas.width * 0.8)),
        "height": int(box_cfg.get("height", canvas.height * 0.24)),
    }
    box = positioned_main_box(
        box,
        canvas,
        row.get("main_text_x") or template.get("main_text_x"),
        row.get("main_text_y") or template.get("main_text_y"),
    )
    text = normalize_text(row.get("center_text") or row.get("text") or "")
    if not text:
        raise ValueError(f"这一行缺少 center_text/text：{row}")

    font_path = row.get("main_font") or template.get("main_font") or template.get("font_bold") or template.get("font_regular")
    default_max_size = int(template.get("main_text_max_size", max(36, canvas.width // 13)))
    max_size = clamp_int(row.get("main_text_size") or template.get("main_text_size"), default_max_size, 18, 120)
    min_size = int(template.get("main_text_min_size", max(22, canvas.width // 26)))
    min_size = min(min_size, max_size)
    font, lines, spacing = fit_text(draw, text, font_path, box["width"], box["height"], max_size, min_size, 0.38)
    main_text_color = row.get("main_text_color") or template.get("main_text_color", "#F5F4EF")
    main_text_align = normalize_text_align(row.get("main_text_align") or template.get("main_text_align"))
    draw_aligned_text(
        draw,
        lines,
        font,
        box,
        color(main_text_color, 255),
        color(template.get("shadow_color", "#101010"), 210),
        spacing,
        1.0,
        main_text_align,
    )
    return layer


def draw_particles(
    frame: Image.Image,
    seed: int,
    frame_index: int,
    total_frames: int,
    config: dict[str, Any],
    canvas: CanvasConfig,
) -> None:
    motion = config.get("motion", {})
    if not motion.get("particles", True):
        return
    style = str(motion.get("particle_style", "ember")).lower()
    if style in {"none", "off"}:
        return
    presets = {
        "ember": {"count": 36, "color": "#FF9C42", "direction": -1, "radius": (1.0, 3.4), "alpha": 170},
        "dust": {"count": 28, "color": "#F1E4C8", "direction": -0.35, "radius": (0.8, 2.2), "alpha": 92},
        "snow": {"count": 46, "color": "#F6FBFF", "direction": 1, "radius": (1.0, 3.0), "alpha": 138},
        "firefly": {"count": 24, "color": "#D9F59B", "direction": -0.2, "radius": (1.4, 4.2), "alpha": 150},
    }
    preset = presets.get(style, presets["ember"])
    count = int(motion.get("particle_count", preset["count"]))
    base_color = ImageColor.getrgb(motion.get("particle_color", preset["color"]))
    draw = ImageDraw.Draw(frame, "RGBA")
    progress = frame_index / max(1, total_frames - 1)
    rng = random.Random(seed)
    for _ in range(count):
        start_x = rng.uniform(0, canvas.width)
        start_y = rng.uniform(canvas.height * 0.2, canvas.height * 0.88)
        speed = rng.uniform(18, 90) * abs(float(preset["direction"]))
        drift = rng.uniform(-34, 34)
        local = (progress + rng.random()) % 1.0
        x = start_x + drift * local
        y = start_y + (speed * local if float(preset["direction"]) > 0 else -speed * local)
        radius = rng.uniform(*preset["radius"])
        alpha = int(float(preset["alpha"]) * math.sin(local * math.pi))
        if alpha <= 0:
            continue
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius),
            fill=(base_color[0], base_color[1], base_color[2], alpha),
        )


def fade_alpha(frame_index: int, total_frames: int, fps: int, fade_seconds: float, transition: str = "fade") -> float:
    transition = transition.lower()
    if transition in {"cut", "instant", "none"}:
        return 1.0
    fade_frames = max(1, int(fps * fade_seconds))
    if transition == "fade-out":
        if total_frames - frame_index - 1 < fade_frames:
            return max(0.0, (total_frames - frame_index - 1) / fade_frames)
        return 1.0
    if frame_index < fade_frames:
        return frame_index / fade_frames
    if total_frames - frame_index - 1 < fade_frames:
        return max(0.0, (total_frames - frame_index - 1) / fade_frames)
    return 1.0


def make_clip_frames(
    row: dict[str, str],
    config: dict[str, Any],
    canvas: CanvasConfig,
    cache_dir: Path,
) -> Iterable[np.ndarray]:
    backgrounds = resolve_backgrounds(row, config, canvas, cache_dir)
    static_layer = draw_static_template(config, canvas, row)
    text_layer = build_text_layer(row, config, canvas)
    duration = float(row.get("duration_seconds") or row.get("duration") or canvas.duration_seconds)
    total_frames = max(1, int(round(duration * canvas.fps)))
    fade_seconds = float(deep_get(config, "motion.text_fade_seconds", 0.55))
    overlay_alpha = int(deep_get(config, "template.overlay_opacity", 86))
    # 预合成"整体压暗 + 暗角"静态层：逐帧内容不变，提前合一次省掉每帧两次合成与新建图层
    dim_layer = Image.new("RGBA", (canvas.width, canvas.height), (0, 0, 0, overlay_alpha))
    dim_layer.alpha_composite(make_vignette(canvas.width, canvas.height, int(deep_get(config, "template.vignette_strength", 125))))
    seed = int(hashlib.sha256(json.dumps(row, ensure_ascii=False).encode("utf-8")).hexdigest()[:12], 16)
    transition = str(row.get("text_transition") or deep_get(config, "motion.text_transition", "fade"))

    for idx in range(total_frames):
        if idx % canvas.fps == 0 or idx == total_frames - 1:
            # 进度行供 server.py 解析并回传前端（约每秒视频输出一条）
            print(f"[progress] {idx + 1}/{total_frames}", flush=True)
        progress = idx / max(1, total_frames - 1)
        background = background_for_frame(backgrounds, config, canvas, idx, total_frames)
        frame = motion_crop(background, config, canvas, progress).convert("RGBA")
        frame.alpha_composite(dim_layer)
        draw_particles(frame, seed, idx, total_frames, config, canvas)
        frame.alpha_composite(static_layer)

        alpha = fade_alpha(idx, total_frames, canvas.fps, fade_seconds, transition)
        if alpha < 0.995:
            faded = text_layer.copy()
            a = faded.getchannel("A").point(lambda p: int(p * alpha))
            faded.putalpha(a)
            frame.alpha_composite(faded)
        else:
            frame.alpha_composite(text_layer)
        yield np.asarray(frame.convert("RGB"))


def timeline_alpha(frame_index: int, start: int, end: int, fade_frames: int, is_first: bool, transition: str = "fade") -> float:
    transition = transition.lower()
    if fade_frames <= 0 or transition in {"cut", "instant", "none"}:
        return 1.0 if start <= frame_index < end else 0.0
    if transition == "fade-out":
        if start <= frame_index < end:
            if end - frame_index <= fade_frames:
                return max(0.0, (end - frame_index) / fade_frames)
            return 1.0
        return 0.0
    if not is_first and start - fade_frames <= frame_index < start:
        return (frame_index - (start - fade_frames)) / fade_frames
    if start <= frame_index < end:
        alpha = 1.0
        if is_first and frame_index - start < fade_frames:
            alpha = min(alpha, (frame_index - start) / fade_frames)
        if end - frame_index <= fade_frames:
            alpha = min(alpha, (end - frame_index) / fade_frames)
        return max(0.0, min(1.0, alpha))
    return 0.0


def make_timeline_clip_frames(
    row: dict[str, str],
    config: dict[str, Any],
    canvas: CanvasConfig,
    cache_dir: Path,
) -> Iterable[np.ndarray]:
    texts = timeline_texts_from_row(row)
    if not texts:
        yield from make_clip_frames(row, config, canvas, cache_dir)
        return

    backgrounds = resolve_backgrounds(row, config, canvas, cache_dir)
    static_layer = draw_static_template(config, canvas, row)
    text_layers: list[Image.Image] = []
    for text in texts:
        text_row = dict(row)
        text_row["center_text"] = text
        text_layers.append(build_text_layer(text_row, config, canvas))

    text_durations = timeline_durations_from_row(row, len(texts))
    segment_seconds = float(row.get("segment_duration_seconds") or 0)
    if text_durations:
        duration = sum(text_durations)
    elif segment_seconds > 0:
        duration = segment_seconds * len(texts)
    else:
        duration = float(row.get("duration_seconds") or row.get("duration") or canvas.duration_seconds)
    total_frames = max(1, int(round(duration * canvas.fps)))
    if text_durations:
        boundaries = [0]
        elapsed = 0.0
        for seconds in text_durations:
            elapsed += seconds
            boundaries.append(round(elapsed * canvas.fps))
        boundaries[-1] = total_frames
    else:
        boundaries = [round(i * total_frames / len(texts)) for i in range(len(texts) + 1)]

    fade_seconds = float(deep_get(config, "motion.text_fade_seconds", 0.55))
    transition = str(row.get("text_transition") or deep_get(config, "motion.text_transition", "fade"))
    fade_frames = min(max(1, int(canvas.fps * fade_seconds)), max(1, total_frames // max(2, len(texts) * 2)))
    if transition.lower() in {"cut", "instant", "none"}:
        fade_frames = 0
    overlay_alpha = int(deep_get(config, "template.overlay_opacity", 86))
    # 预合成"整体压暗 + 暗角"静态层，与单段模式同样的逐帧优化
    dim_layer = Image.new("RGBA", (canvas.width, canvas.height), (0, 0, 0, overlay_alpha))
    dim_layer.alpha_composite(make_vignette(canvas.width, canvas.height, int(deep_get(config, "template.vignette_strength", 125))))
    seed = int(hashlib.sha256(json.dumps(row, ensure_ascii=False).encode("utf-8")).hexdigest()[:12], 16)

    for idx in range(total_frames):
        if idx % canvas.fps == 0 or idx == total_frames - 1:
            # 进度行供 server.py 解析并回传前端（约每秒视频输出一条）
            print(f"[progress] {idx + 1}/{total_frames}", flush=True)
        progress = idx / max(1, total_frames - 1)
        background = background_for_frame(backgrounds, config, canvas, idx, total_frames)
        frame = motion_crop(background, config, canvas, progress).convert("RGBA")
        frame.alpha_composite(dim_layer)
        draw_particles(frame, seed, idx, total_frames, config, canvas)
        frame.alpha_composite(static_layer)

        for text_index, text_layer in enumerate(text_layers):
            alpha = timeline_alpha(idx, boundaries[text_index], boundaries[text_index + 1], fade_frames, text_index == 0, transition)
            if alpha <= 0:
                continue
            if alpha < 0.995:
                faded = text_layer.copy()
                a = faded.getchannel("A").point(lambda p, value=alpha: int(p * value))
                faded.putalpha(a)
                frame.alpha_composite(faded)
            else:
                frame.alpha_composite(text_layer)
        yield np.asarray(frame.convert("RGB"))


def make_render_frames(
    row: dict[str, str],
    config: dict[str, Any],
    canvas: CanvasConfig,
    cache_dir: Path,
) -> Iterable[np.ndarray]:
    if timeline_texts_from_row(row):
        yield from make_timeline_clip_frames(row, config, canvas, cache_dir)
    else:
        yield from make_clip_frames(row, config, canvas, cache_dir)


def writer_for(path: Path, fps: int) -> Any:
    path.parent.mkdir(parents=True, exist_ok=True)
    return imageio.get_writer(
        str(path),
        fps=fps,
        codec="libx264",
        quality=8,
        macro_block_size=1,
        # faster 预设在同等画质下明显缩短编码耗时；faststart 便于网页端边下边播
        ffmpeg_params=["-movflags", "+faststart", "-preset", "faster"],
    )


def render_one(row: dict[str, str], config: dict[str, Any], canvas: CanvasConfig, out_dir: Path, cache_dir: Path, index: int) -> Path:
    row_id = safe_name(row.get("id", ""), f"{index:03d}")
    output_path = out_dir / f"{index:03d}_{row_id}.mp4"
    with writer_for(output_path, canvas.fps) as writer:
        for frame in make_render_frames(row, config, canvas, cache_dir):
            writer.append_data(frame)
    return output_path


def render_sequence(rows: list[dict[str, str]], config: dict[str, Any], canvas: CanvasConfig, out_dir: Path, cache_dir: Path) -> Path:
    output_path = out_dir / "sequence.mp4"
    with writer_for(output_path, canvas.fps) as writer:
        for row in rows:
            for frame in make_render_frames(row, config, canvas, cache_dir):
                writer.append_data(frame)
    return output_path


def read_text_file(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").strip()


def read_interactive_text() -> str:
    print("请输入中间主文案，支持多行。输入空行结束：")
    lines: list[str] = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line == "":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def merge_config(base: dict[str, Any], override: dict[str, Any]) -> None:
    """字典深度合并：预设里的键覆盖主配置对应键，其余保持不变。"""
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge_config(base[key], value)
        else:
            base[key] = value


def apply_template_preset(config: dict[str, Any], preset: str) -> None:
    """加载模板预设并合并进配置（为多模板系统铺路）。

    preset 既可以是 JSON 文件路径，也可以是 templates/ 目录下的预设名。
    """
    path = abs_path(preset)
    if not path or not path.exists():
        path = ROOT / "templates" / f"{preset}.json"
    if not path.exists():
        raise FileNotFoundError(f"找不到模板预设：{preset}")
    merge_config(config, load_json(path))


def rows_from_args(args: argparse.Namespace, canvas: CanvasConfig) -> list[dict[str, str]]:
    if args.csv:
        rows = load_rows(args.csv)
        if args.limit:
            rows = rows[: args.limit]
        return rows

    timeline_texts = split_timeline_texts(args.texts or "", args.separator)
    text = args.text or ""
    if args.text_file:
        text = read_text_file(args.text_file)
    if not timeline_texts and args.texts_file:
        timeline_texts = split_timeline_texts(read_text_file(args.texts_file), args.separator)
    if timeline_texts and not text:
        text = timeline_texts[0]
    if not text:
        text = read_interactive_text()
    if not text:
        raise ValueError("没有输入中间文案。请使用 --text 或 --text-file，或者交互输入。")

    row = {
        "id": args.id or "single",
        "bg_prompt": args.prompt or "",
        "center_text": text,
        "timeline_texts": json.dumps(timeline_texts, ensure_ascii=False) if timeline_texts else "",
        "timeline_durations": json.dumps(args.text_durations, ensure_ascii=False) if args.text_durations else "",
        "segment_duration_seconds": str(args.text_segment_seconds or ""),
        "duration_seconds": str(args.duration or canvas.duration_seconds),
        "background_path": str(args.background or ""),
        "background_paths": json.dumps([str(path) for path in args.backgrounds], ensure_ascii=False) if args.backgrounds else "",
    }
    if args.top_title is not None:
        row["top_title"] = args.top_title
    if args.top_subtitle is not None:
        row["top_subtitle"] = args.top_subtitle
    if args.brand_name is not None:
        row["brand_name"] = args.brand_name
    if args.brand_subtitle is not None:
        row["brand_subtitle"] = args.brand_subtitle
    if args.watermark_text is not None:
        row["watermark"] = args.watermark_text
    if args.main_font is not None:
        row["main_font"] = args.main_font
    if args.main_text_color is not None:
        row["main_text_color"] = args.main_text_color
    if args.main_text_size is not None:
        row["main_text_size"] = str(args.main_text_size)
    if args.main_text_align is not None:
        row["main_text_align"] = args.main_text_align
    if args.main_text_x is not None:
        row["main_text_x"] = str(args.main_text_x)
    if args.main_text_y is not None:
        row["main_text_y"] = str(args.main_text_y)
    if args.text_transition is not None:
        row["text_transition"] = args.text_transition
    return [row]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate quote videos from a fixed template")
    parser.add_argument("--csv", type=Path, help="Input CSV for batch rendering")
    parser.add_argument("--text", help="Single center text. Use \\n for line breaks")
    parser.add_argument("--text-file", type=Path, help="Read single center text from a text file")
    parser.add_argument("--texts", help="Timeline texts separated by |||. Use \\n inside each segment")
    parser.add_argument("--texts-file", type=Path, help="Read timeline texts from a file, separated by |||")
    parser.add_argument("--separator", default="|||", help="Separator for --texts / --texts-file")
    parser.add_argument("--text-segment-seconds", type=float, help="Optional seconds per timeline text segment")
    parser.add_argument("--text-durations", type=float, nargs="+", help="Seconds for each timeline text segment")
    parser.add_argument("--prompt", default="", help="Background image prompt")
    parser.add_argument("--provider", choices=["none", "openai", "volcengine", "ark", "doubao"], help="Override image_api.provider")
    parser.add_argument("--background", type=Path, help="Local background image path")
    parser.add_argument("--backgrounds", type=Path, nargs="+", default=[], help="Local background image paths to loop through")
    parser.add_argument("--duration", type=float, help="Total video duration in seconds")
    parser.add_argument("--id", default="single", help="Output filename id")
    parser.add_argument("--top-title", default=None, help="Fixed top title text")
    parser.add_argument("--top-subtitle", default=None, help="Fixed top subtitle text")
    parser.add_argument("--brand-name", default=None, help="Bottom brand name")
    parser.add_argument("--brand-subtitle", default=None, help="Bottom brand subtitle")
    parser.add_argument("--watermark-text", default=None, help="Watermark text above the bottom brand")
    parser.add_argument("--main-font", default=None, help="Main quote font path")
    parser.add_argument("--main-text-color", default=None, help="Main quote text color, e.g. #F5F4EF")
    parser.add_argument("--main-text-size", type=int, default=None, help="Main quote maximum font size on a 720px-wide canvas")
    parser.add_argument("--main-text-align", choices=["left", "center", "right"], default=None, help="Main quote text alignment")
    parser.add_argument("--main-text-x", type=float, default=None, help="Main quote box center X as canvas percent")
    parser.add_argument("--main-text-y", type=float, default=None, help="Main quote box center Y as canvas percent")
    parser.add_argument("--text-transition", choices=["fade", "fade-out", "cut"], default=None, help="Timeline text transition")
    parser.add_argument("--background-effect", choices=["none", "zoom-in", "zoom-out", "pan-up", "pan-down", "drift-left", "drift-right"], default=None, help="Background motion effect")
    parser.add_argument("--particle-style", choices=["none", "ember", "dust", "snow", "firefly"], default=None, help="Particle effect style")
    parser.add_argument("--config", default=ROOT / "config.sample.json", type=Path, help="Config JSON")
    parser.add_argument("--template-preset", help="模板预设：templates/<名称>.json 或直接给 JSON 路径")
    parser.add_argument("--out", default=ROOT / "output", type=Path, help="Output directory")
    parser.add_argument("--cache", default=ROOT / "cache" / "backgrounds", type=Path, help="Background cache directory")
    parser.add_argument("--mode", choices=["batch", "sequence"], default="batch", help="batch=one video per row; sequence=one long video")
    parser.add_argument("--limit", type=int, default=0, help="Render only the first N CSV rows")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_json(args.config)
    if args.template_preset:
        # 模板预设只覆盖 template/motion 等片段，画幅与生图配置仍来自主配置
        apply_template_preset(config, args.template_preset)
    if args.provider:
        provider = "volcengine" if args.provider in {"ark", "doubao"} else args.provider
        config.setdefault("image_api", {})["provider"] = provider
    motion = config.setdefault("motion", {})
    if args.background_effect:
        motion["background_effect"] = args.background_effect
    if args.particle_style:
        motion["particle_style"] = args.particle_style
        motion["particles"] = args.particle_style != "none"
    if args.text_transition:
        motion["text_transition"] = args.text_transition
    canvas = parse_canvas(config)
    rows = rows_from_args(args, canvas)

    args.out.mkdir(parents=True, exist_ok=True)
    print(f"读取 {len(rows)} 条文案，画幅 {canvas.width}x{canvas.height}，fps={canvas.fps}")
    if args.mode == "sequence":
        path = render_sequence(rows, config, canvas, args.out, args.cache)
        print(f"完成：{path}")
    else:
        for index, row in enumerate(rows, start=1):
            path = render_one(row, config, canvas, args.out, args.cache, index)
            print(f"完成：{path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"生成失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from None
