"""Argo Video Studio 共享核心模块。

batch_video.py（渲染管线 CLI）与 server.py（本地后端）此前各自维护一份
工具函数，已出现行为漂移。本模块统一实现，两边共同引用。
"""

from __future__ import annotations

import base64
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent

# 火山引擎生图约束：总像素低于该值时接口会拒绝，需要等比放大
VOLCENGINE_MIN_PIXELS = 3_686_400
VOLCENGINE_DEFAULT_SIZE = "1440x2560"
VOLCENGINE_ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/images/generations"
VOLCENGINE_MODEL = "doubao-seedream-5-0-260128"

# 中文字体回退链（按优先级）：先用调用方指定字体，缺失时依次回退
FONT_FALLBACKS = [
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path("C:/Windows/Fonts/simsun.ttc"),
    Path("C:/Windows/Fonts/STSONG.TTF"),
]


def resolve_path(value: str | None, base: Path = ROOT) -> Path | None:
    """把配置里的路径解析为绝对路径；相对路径按项目根目录解析。"""
    if not value:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base / path
    return path


def safe_name(value: str, fallback: str = "single") -> str:
    """清洗成可安全用作文件名的字符串。"""
    value = re.sub(r"[\\/:*?\"<>|\s]+", "_", (value or "").strip())
    value = re.sub(r"_+", "_", value).strip("_")
    return value[:80] or fallback


def parse_image_size(value: Any) -> tuple[int, int] | None:
    """解析 '宽x高' 形式的尺寸文本，非法输入返回 None。"""
    match = re.fullmatch(r"\s*(\d+)\s*[xX]\s*(\d+)\s*", str(value or ""))
    if not match:
        return None
    width, height = int(match.group(1)), int(match.group(2))
    if width <= 0 or height <= 0:
        return None
    return width, height


def round_up_to_multiple(value: int, multiple: int = 8) -> int:
    """向上取整到 multiple 的倍数（生图接口要求边长为 8 的倍数）。"""
    return ((value + multiple - 1) // multiple) * multiple


def normalize_volcengine_size(value: Any) -> str:
    """把任意尺寸规范成满足火山引擎最小像素要求的尺寸字符串。"""
    size = str(value or VOLCENGINE_DEFAULT_SIZE)
    parsed = parse_image_size(size)
    if not parsed:
        return size

    width, height = parsed
    if width * height >= VOLCENGINE_MIN_PIXELS:
        return f"{width}x{height}"

    scale = math.sqrt(VOLCENGINE_MIN_PIXELS / (width * height))
    width = round_up_to_multiple(math.ceil(width * scale))
    height = round_up_to_multiple(math.ceil(height * scale))
    return f"{width}x{height}"


def cover_resize(image: Image.Image, width: int, height: int) -> Image.Image:
    """等比缩放并居中裁剪，铺满目标画幅（object-fit: cover 语义）。"""
    image = image.convert("RGB")
    scale = max(width / image.width, height / image.height)
    new_size = (max(1, math.ceil(image.width * scale)), max(1, math.ceil(image.height * scale)))
    resized = image.resize(new_size, Image.Resampling.LANCZOS)
    left = (resized.width - width) // 2
    top = (resized.height - height) // 2
    return resized.crop((left, top, left + width, top + height))


@lru_cache(maxsize=128)
def _truetype(path: str, size: int) -> ImageFont.FreeTypeFont:
    # 字体对象缓存：fit_text 在自适应字号时会以不同 size 反复加载同一字体
    return ImageFont.truetype(path, size=size)


def load_font(path_value: str | None, size: int, strict: bool = True) -> ImageFont.FreeTypeFont:
    """按回退链加载中文字体。

    strict=True（视频渲染）：全部缺失时抛异常，避免输出豆腐块视频；
    strict=False（封面合成等）：退化到 PIL 默认字体，保证流程不中断。
    """
    requested = resolve_path(path_value)
    candidates = [requested, *FONT_FALLBACKS]
    for candidate in candidates:
        if candidate and candidate.exists():
            return _truetype(str(candidate), size)
    if strict:
        raise FileNotFoundError("找不到中文字体，请在 config 里设置 template.font_regular / template.font_bold")
    return ImageFont.load_default(size=size)


def normalize_text(value: str) -> str:
    """统一换行符、去掉首尾空白与空行；支持字面量 \\n。"""
    value = value.replace("\\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in value.split("\n")]
    return "\n".join(line for line in lines if line)


def text_bbox(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, stroke_width: int = 0) -> tuple[int, int, int, int]:
    return draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)


def split_cjk_line(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    """按渲染宽度断行：含中文按字符断，纯西文按词断。"""
    if not text:
        return []
    lines: list[str] = []
    current = ""
    tokens = list(text) if re.search(r"[一-鿿]", text) else re.split(r"(\s+)", text)
    for token in tokens:
        candidate = current + token
        if text_bbox(draw, candidate, font)[2] <= max_width or not current:
            current = candidate
        else:
            lines.append(current.strip())
            current = token.strip()
    if current.strip():
        lines.append(current.strip())
    return lines


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    """规范化文本后逐段断行，返回最终渲染行列表。"""
    result: list[str] = []
    for raw in normalize_text(text).split("\n"):
        result.extend(split_cjk_line(draw, raw, font, max_width))
    return result


def image_response_bytes(data: dict[str, Any], provider_label: str = "生图服务", timeout: float = 60) -> tuple[bytes, str]:
    """解析生图 API 返回，统一得到 (图片字节, MIME)。

    兼容 b64_json / image / base64 内联编码，以及 url / image_url 下载两种形态。
    """
    first = data.get("data", [{}])[0] if isinstance(data.get("data"), list) and data.get("data") else {}
    if not isinstance(first, dict):
        raise RuntimeError(f"{provider_label} 生图返回格式异常：{data}")

    encoded = first.get("b64_json") or first.get("image") or first.get("base64")
    if encoded:
        raw = str(encoded).split(",", 1)[-1]
        return base64.b64decode(raw), "image/png"

    image_url = first.get("url") or first.get("image_url")
    if isinstance(image_url, dict):
        image_url = image_url.get("url")
    if image_url:
        response = requests.get(str(image_url), timeout=timeout)
        response.raise_for_status()
        mime = response.headers.get("Content-Type", "image/png").split(";", 1)[0]
        return response.content, mime

    raise RuntimeError(f"{provider_label} 生图返回里没有 b64_json/url：{data}")
