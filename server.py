from __future__ import annotations

import base64
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from io import BytesIO
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests
from PIL import Image, ImageColor, ImageDraw, ImageFilter

# 共享核心：与 batch_video.py 复用同一份工具实现，避免双份维护漂移
from argo_core import (
    FONT_FALLBACKS,
    VOLCENGINE_DEFAULT_SIZE,
    VOLCENGINE_ENDPOINT,
    VOLCENGINE_MODEL,
    cover_resize,
    image_response_bytes,
    load_font,
    normalize_volcengine_size,
    parse_image_size,
    resolve_path,
    safe_name,
    wrap_text,
)

try:
    import imageio_ffmpeg
except ImportError:  # pragma: no cover - dependency guard, surfaced in response if needed
    imageio_ffmpeg = None


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8787

# 生成任务登记表：jobId -> 状态/进度/结果；后台线程更新，GET /generate-status 查询
JOBS: dict[str, dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()
JOB_TIMEOUT_SECONDS = 900
JOB_KEEP = 30
PROGRESS_RE = re.compile(r"^\[progress\]\s*(\d+)\s*/\s*(\d+)\s*$")
MEDIA_ROOTS = [ROOT / ".runtime", ROOT / "output", ROOT / "cache"]
PROJECTS_DIR = ROOT / ".runtime" / "projects"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm"}


def as_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def as_duration(value: Any, default: float = 6.0) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    number = max(1.0, min(120.0, number))
    return str(number).rstrip("0").rstrip(".")


def image_response_to_data_url(data: dict[str, Any]) -> str:
    # 复用共享解析逻辑，统一转为 data URL 供前端预览
    content, mime = image_response_bytes(data, "火山引擎")
    return f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}"


def save_data_url(data_url: str, prefix: str, output_id: str) -> str:
    if not data_url or not data_url.startswith("data:image/") or ";base64," not in data_url:
        return ""

    header, raw = data_url.split(";base64,", 1)
    subtype = header.split("/", 1)[1].lower()
    extension = "jpg" if subtype in {"jpeg", "jpg"} else "png" if subtype == "png" else "webp" if subtype == "webp" else "img"
    runtime_dir = ROOT / ".runtime"
    runtime_dir.mkdir(exist_ok=True)
    path = runtime_dir / f"{prefix}_{safe_name(output_id)}.{extension}"
    path.write_bytes(base64.b64decode(raw))
    return str(path)


def media_kind(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    return ""


def local_url(path: Path) -> str:
    try:
        return f"/{path.resolve().relative_to(ROOT.resolve()).as_posix()}"
    except ValueError:
        return ""


def format_bytes(size: int) -> str:
    units = ["B", "KB", "MB", "GB"]
    value = float(max(0, size))
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


def resolve_media_path(value: Any) -> Path | None:
    raw = as_text(value).strip()
    if not raw:
        return None
    if raw.startswith("/") and not re.match(r"^/[A-Za-z]:", raw):
        candidate = ROOT / raw.lstrip("/")
    else:
        candidate = resolve_path(raw)
    if not candidate:
        return None
    try:
        path = candidate.resolve()
    except OSError:
        return None
    for root in MEDIA_ROOTS:
        try:
            path.relative_to(root.resolve())
            return path
        except (OSError, ValueError):
            continue
    return None


def media_item(path: Path) -> dict[str, Any] | None:
    kind = media_kind(path)
    if not kind:
        return None
    try:
        stat = path.stat()
    except OSError:
        return None
    if stat.st_size <= 0:
        return None

    width = 0
    height = 0
    if kind == "image":
        try:
            with Image.open(path) as image:
                width, height = image.size
        except Exception:
            return None

    return {
        "kind": kind,
        "name": path.name,
        "path": str(path),
        "url": local_url(path),
        "size": stat.st_size,
        "sizeLabel": format_bytes(stat.st_size),
        "modified": stat.st_mtime,
        "modifiedLabel": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)),
        "dimensions": f"{width}x{height}" if width and height else "",
    }


def media_library(kind_filter: str = "all") -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for root in MEDIA_ROOTS:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            item = media_item(path)
            if not item:
                continue
            if kind_filter in {"image", "video"} and item["kind"] != kind_filter:
                continue
            items.append(item)
    items.sort(key=lambda item: item["modified"], reverse=True)
    return items


def project_file(name: Any) -> Path:
    return PROJECTS_DIR / f"{safe_name(as_text(name), 'current')}.json"


def scrub_project_data(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: scrub_project_data(item) for key, item in value.items() if key != "arkApiKey"}
    if isinstance(value, list):
        return [scrub_project_data(item) for item in value]
    return value


def project_item(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        stat = path.stat()
    except (OSError, json.JSONDecodeError):
        return None
    project = data.get("project") if isinstance(data, dict) else {}
    if not isinstance(project, dict):
        project = {}
    return {
        "name": path.stem,
        "displayName": as_text(project.get("outputId") or data.get("name") or path.stem, path.stem),
        "path": str(path),
        "modified": stat.st_mtime,
        "modifiedLabel": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)),
    }


def project_library() -> list[dict[str, Any]]:
    if not PROJECTS_DIR.exists():
        return []
    items = [item for item in (project_item(path) for path in PROJECTS_DIR.glob("*.json")) if item]
    items.sort(key=lambda item: item["modified"], reverse=True)
    return items


def job_summary(job: dict[str, Any]) -> dict[str, Any]:
    created = float(job.get("created") or 0)
    return {
        "jobId": as_text(job.get("jobId")),
        "name": as_text(job.get("name") or job.get("jobId")),
        "status": as_text(job.get("status"), "running"),
        "progress": job.get("progress", 0),
        "stage": as_text(job.get("stage")),
        "error": as_text(job.get("error")),
        "result": job.get("result"),
        "created": created,
        "createdLabel": time.strftime("%Y-%m-%d %H:%M", time.localtime(created)) if created else "",
    }


def job_library() -> list[dict[str, Any]]:
    with JOBS_LOCK:
        items = [job_summary(job) for job in JOBS.values()]
    items.sort(key=lambda item: item["created"], reverse=True)
    return items


def preflight_item(key: str, label: str, status: str, message: str) -> dict[str, str]:
    return {"key": key, "label": label, "status": status, "message": message}


def check_writable_dir(path: Path) -> tuple[bool, str]:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".preflight_{uuid.uuid4().hex[:8]}.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except Exception as exc:
        return False, str(exc)
    return True, str(path)


def module_exists(module_name: str) -> bool:
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


def validate_image_data_url(data_url: str) -> tuple[bool, str]:
    if not data_url:
        return False, "为空"
    if not data_url.startswith("data:image/") or ";base64," not in data_url:
        return False, "不是有效的图片 Data URL"
    try:
        raw = data_url.split(";base64,", 1)[1]
        content = base64.b64decode(raw, validate=True)
        with Image.open(BytesIO(content)) as image:
            image.verify()
    except Exception as exc:
        return False, str(exc)
    return True, "图片数据可读取"


def background_path_values(payload: dict[str, Any]) -> list[str]:
    values: list[str] = []
    background = as_text(payload.get("backgroundPath")).strip()
    if background:
        values.append(background)

    explicit = payload.get("backgroundPaths") or payload.get("background_paths") or []
    if isinstance(explicit, list):
        values.extend(as_text(item).strip() for item in explicit if as_text(item).strip())

    items = payload.get("backgroundImages")
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            path = as_text(item.get("path")).strip()
            if path:
                values.append(path)
    return values


def background_data_url_values(payload: dict[str, Any]) -> list[str]:
    values: list[str] = []
    data_url = as_text(payload.get("backgroundDataUrl")).strip()
    if data_url:
        values.append(data_url)

    items = payload.get("backgroundImages")
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            if as_text(item.get("path")).strip():
                continue
            data_url = as_text(item.get("dataUrl")).strip()
            if data_url:
                values.append(data_url)
    return values


def background_preflight(payload: dict[str, Any]) -> tuple[dict[str, str], bool, list[str]]:
    errors: list[str] = []
    valid_sources = 0

    for raw_path in background_path_values(payload):
        path = resolve_path(raw_path)
        if not path or not path.exists() or not path.is_file():
            errors.append(f"背景文件不存在：{raw_path}")
            continue
        valid_sources += 1

    for index, data_url in enumerate(background_data_url_values(payload), start=1):
        valid, message = validate_image_data_url(data_url)
        if not valid:
            errors.append(f"第 {index} 张背景图片数据不可读：{message}")
            continue
        valid_sources += 1

    if errors:
        return preflight_item("background", "背景素材", "error", "；".join(errors[:3])), valid_sources > 0, errors
    if valid_sources:
        return preflight_item("background", "背景素材", "ok", f"已检测到 {valid_sources} 个本地或候选背景"), True, []
    prompt = as_text(payload.get("prompt")).strip()
    if prompt:
        return preflight_item("background", "背景素材", "warning", "未提供本地背景，将使用火山引擎按提示词生成"), False, []
    return preflight_item("background", "背景素材", "warning", "未提供本地背景，将使用火山引擎默认风格生成"), False, []


def font_preflight(key: str, label: str, path_value: Any, required: bool = True) -> dict[str, str]:
    requested = resolve_path(as_text(path_value).strip())
    try:
        load_font(as_text(path_value).strip(), 32, strict=required)
    except Exception as exc:
        return preflight_item(key, label, "error", str(exc))

    fallback = next((path for path in FONT_FALLBACKS if path.exists()), None)
    if requested and not requested.exists() and fallback:
        return preflight_item(key, label, "warning", f"指定字体不存在，已回退到 {fallback}")
    if requested and requested.exists():
        return preflight_item(key, label, "ok", f"字体可用：{requested}")
    if fallback:
        return preflight_item(key, label, "ok", f"使用系统回退字体：{fallback}")
    return preflight_item(key, label, "ok", "字体可用")


def build_preflight_report(payload: dict[str, Any]) -> dict[str, Any]:
    checks: list[dict[str, str]] = [
        preflight_item("backend", "后端服务", "ok", f"本地服务已连接：{HOST}:{PORT}"),
    ]

    config_path = ROOT / "config.sample.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        canvas = config.get("canvas", {})
        checks.append(preflight_item("config", "基础配置", "ok", f"配置可读取，画幅 {canvas.get('width', 720)}x{canvas.get('height', 1280)}"))
    except Exception as exc:
        checks.append(preflight_item("config", "基础配置", "error", f"config.sample.json 读取失败：{exc}"))

    renderer = ROOT / "batch_video.py"
    checks.append(
        preflight_item(
            "renderer",
            "渲染脚本",
            "ok" if renderer.exists() else "error",
            str(renderer) if renderer.exists() else "找不到 batch_video.py",
        )
    )

    required_modules = {
        "Pillow": "PIL",
        "imageio": "imageio",
        "imageio-ffmpeg": "imageio_ffmpeg",
        "numpy": "numpy",
        "requests": "requests",
    }
    missing = [label for label, module in required_modules.items() if not module_exists(module)]
    if missing:
        checks.append(preflight_item("dependencies", "Python 依赖", "error", f"缺少依赖：{', '.join(missing)}"))
    else:
        checks.append(preflight_item("dependencies", "Python 依赖", "ok", "渲染依赖已安装"))

    try:
        completed = subprocess.run(
            [ffmpeg_path(), "-version"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=8,
        )
        if completed.returncode == 0:
            first_line = (completed.stdout or "").splitlines()[0] if completed.stdout else ffmpeg_path()
            checks.append(preflight_item("ffmpeg", "ffmpeg", "ok", first_line))
        else:
            checks.append(preflight_item("ffmpeg", "ffmpeg", "error", subprocess_error(completed.stdout, completed.stderr, "ffmpeg 不可用")))
    except Exception as exc:
        checks.append(preflight_item("ffmpeg", "ffmpeg", "error", str(exc)))

    for key, label, path in (
        ("output_dir", "输出目录", ROOT / "output"),
        ("runtime_dir", "临时目录", ROOT / ".runtime"),
    ):
        ok, message = check_writable_dir(path)
        checks.append(preflight_item(key, label, "ok" if ok else "error", f"可写：{message}" if ok else message))

    background_check, has_background, _ = background_preflight(payload)
    checks.append(background_check)

    api_key = as_text(payload.get("arkApiKey")).strip() or os.environ.get("ARK_API_KEY") or os.environ.get("VOLCENGINE_API_KEY")
    if has_background:
        message = "本次生成使用本地背景，不强制需要 API Key"
        checks.append(preflight_item("api_key", "火山 API Key", "ok", message))
    elif api_key:
        checks.append(preflight_item("api_key", "火山 API Key", "ok", "已提供，用于按提示词生成背景；未做远程有效性验证"))
    else:
        checks.append(preflight_item("api_key", "火山 API Key", "error", "没有可用背景，且缺少 ARK_API_KEY 或页面 API Key"))

    checks.append(font_preflight("main_font", "正文字体", payload.get("mainFont"), required=True))
    if as_text(payload.get("coverText")).strip() and (as_text(payload.get("coverDataUrl")).strip() or as_text(payload.get("coverPath")).strip()):
        checks.append(font_preflight("cover_font", "封面字体", payload.get("coverFontPath") or payload.get("mainFont"), required=False))

    errors = [item for item in checks if item["status"] == "error"]
    warnings = [item for item in checks if item["status"] == "warning"]
    return {
        "ok": True,
        "passed": not errors,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def runtime_config(
    provider: str,
    motion_enabled: Any = None,
    particles_enabled: Any = None,
    background_effect: Any = None,
    particle_style: Any = None,
    text_transition: Any = None,
    tag: str = "runtime",
) -> Path:
    config_path = ROOT / "config.sample.json"
    provider = provider.strip().lower()
    provider_aliases = {
        "volcengine": "volcengine",
        "ark": "volcengine",
        "doubao": "volcengine",
    }
    normalized = provider_aliases.get(provider)
    overrides = (motion_enabled, particles_enabled, background_effect, particle_style, text_transition)
    # 修复：此前只检查前两个开关，特效/切换参数会在无 provider 覆盖时被静默丢弃
    if not normalized and all(item is None for item in overrides):
        return config_path

    data = json.loads(config_path.read_text(encoding="utf-8"))
    if normalized:
        data.setdefault("image_api", {})["provider"] = normalized
    motion = data.setdefault("motion", {})
    if motion_enabled is not None:
        motion["background_zoom"] = 0.065 if bool(motion_enabled) else 0
    if particles_enabled is not None:
        motion["particles"] = bool(particles_enabled)
    if background_effect is not None:
        motion["background_effect"] = as_text(background_effect, "zoom-in")
    if particle_style is not None:
        motion["particle_style"] = as_text(particle_style, "ember")
        motion["particles"] = as_text(particle_style) != "none" and bool(motion.get("particles", True))
    if text_transition is not None:
        motion["text_transition"] = as_text(text_transition, "fade")
    runtime_dir = ROOT / ".runtime"
    runtime_dir.mkdir(exist_ok=True)
    # 修复：文件名带任务标识，避免并发任务互相覆盖各自的运行时配置
    out = runtime_dir / f"config.{safe_name(tag, 'runtime')}.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def save_background_data_url(payload: dict[str, Any], output_id: str) -> str:
    # save_data_url 内部会校验 data URL 格式并落盘，这里只负责取字段
    return save_data_url(as_text(payload.get("backgroundDataUrl")).strip(), "background", output_id)



def save_background_data_urls(payload: dict[str, Any], output_id: str) -> list[str]:
    items = payload.get("backgroundImages")
    if not isinstance(items, list):
        return []
    paths: list[str] = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        path = as_text(item.get("path")).strip()
        if path:
            paths.append(path)
            continue
        data_url = as_text(item.get("dataUrl")).strip()
        if not data_url:
            continue
        saved = save_data_url(data_url, f"background_{index:02d}", output_id)
        if saved:
            paths.append(saved)
    return paths

def image_from_data_url(data_url: str) -> Image.Image | None:
    if not data_url.startswith("data:image/") or ";base64," not in data_url:
        return None
    raw = data_url.split(";base64,", 1)[1]
    return Image.open(BytesIO(base64.b64decode(raw))).convert("RGB")


def source_image_from_payload(payload: dict[str, Any], prefix: str) -> Image.Image | None:
    data_url = as_text(payload.get(f"{prefix}DataUrl")).strip()
    if data_url:
        image = image_from_data_url(data_url)
        if image:
            return image

    path_value = as_text(payload.get(f"{prefix}Path")).strip()
    if path_value:
        path = resolve_path(path_value)
        if path and path.exists():
            return Image.open(path).convert("RGB")
    return None


def clamp_number(value: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    return max(minimum, min(maximum, number))


def as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "on", "y"}


def cover_image_ripple_enabled(payload: dict[str, Any]) -> bool:
    if "coverImageRipple" in payload:
        return as_bool(payload.get("coverImageRipple"))
    return as_bool(payload.get("coverTextRipple"))


def cover_image_ripple_strength(payload: dict[str, Any]) -> float:
    if not cover_image_ripple_enabled(payload):
        return 0
    return clamp_number(payload.get("coverRippleStrength"), 55, 0, 100)


def cover_background_image(payload: dict[str, Any], size: tuple[int, int]) -> Image.Image | None:
    base = source_image_from_payload(payload, "cover")
    if base is None:
        return None
    return cover_resize(base, size[0], size[1]).convert("RGBA")


def cover_gradient_layer(size: tuple[int, int]) -> Image.Image:
    width, height = size
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for y in range(height):
        t = y / max(1, height - 1)
        if t < 0.45:
            alpha = int((0.42 + (0.08 - 0.42) * (t / 0.45)) * 255)
        else:
            alpha = int((0.08 + (0.46 - 0.08) * ((t - 0.45) / 0.55)) * 255)
        draw.line([(0, y), (width, y)], fill=(0, 0, 0, max(0, min(255, alpha))))
    return layer


def cover_text_layer(payload: dict[str, Any], size: tuple[int, int]) -> Image.Image:
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    text = as_text(payload.get("coverText")).strip()
    if text:
        fill_value = as_text(payload.get("coverTextColor"), "#F5F1E7")
        try:
            fill = (*ImageColor.getrgb(fill_value), 255)
        except ValueError:
            fill = (245, 241, 231, 255)
        base_font_size = clamp_number(payload.get("coverFontSize"), 64, 18, 96)
        font_size = max(24, int(base_font_size * size[0] / 720))
        # 封面合成允许退化到默认字体（strict=False），保证流程不中断
        font = load_font(as_text(payload.get("coverFontPath") or payload.get("mainFont")), font_size, strict=False)
        max_width = int(size[0] * 0.86)
        lines = (wrap_text(draw, text, font, max_width) or [text])[:5]
        line_heights = [draw.textbbox((0, 0), line, font=font)[3] for line in lines]
        spacing = max(8, int(font_size * 0.32))
        total_h = sum(line_heights) + spacing * max(0, len(lines) - 1)
        center_x = int(size[0] * clamp_number(payload.get("coverTextX"), 50, 0, 100) / 100)
        center_y = int(size[1] * clamp_number(payload.get("coverTextY"), 42, 0, 100) / 100)
        y = int(center_y - total_h / 2)
        for index, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            text_width = bbox[2] - bbox[0]
            x = int(center_x - text_width / 2)
            draw.text((x, y), line, font=font, fill=fill)
            y += line_heights[index] + spacing
    return layer


def compose_cover_image(payload: dict[str, Any], size: tuple[int, int]) -> Image.Image | None:
    cover = cover_background_image(payload, size)
    if cover is None:
        return None
    cover.alpha_composite(cover_gradient_layer(size))
    cover.alpha_composite(cover_text_layer(payload, size))
    return cover


def draw_cover_ripple_overlay(size: tuple[int, int], progress: float, strength: float) -> Image.Image:
    width, height = size
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    if strength <= 0:
        return layer
    draw = ImageDraw.Draw(layer)
    cx, cy = width // 2, height // 2
    max_radius = math.hypot(width, height) * 0.54
    stroke = max(2, int(width * (0.0025 + strength / 100 * 0.004)))
    for offset, alpha_scale in ((0.0, 1.0), (0.18, 0.55)):
        local = min(1.0, max(0.0, progress - offset) / max(0.01, 1 - offset))
        radius = max_radius * (0.12 + 0.88 * local)
        alpha = int((1 - local) * (42 + strength * 0.75) * alpha_scale)
        if alpha <= 0:
            continue
        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            outline=(245, 241, 231, max(0, min(150, alpha))),
            width=stroke,
        )
    return layer.filter(ImageFilter.GaussianBlur(max(1, int(width * 0.003))))


def cover_intro_frame(
    background: Image.Image,
    gradient: Image.Image | None,
    text: Image.Image,
    frame_index: int,
    frame_count: int,
    strength: float,
) -> Image.Image:
    size = background.size
    width, height = size
    progress = frame_index / max(1, frame_count - 1)
    eased = 1 - (1 - progress) ** 3
    blur_radius = 6 + strength * 0.12
    blurred = background.filter(ImageFilter.GaussianBlur(blur_radius))
    radius = math.hypot(width, height) * 0.54 * eased
    mask = Image.new("L", size, 0)
    if radius > 1:
        feather = max(8, int(width * (0.012 + strength / 100 * 0.026)))
        draw = ImageDraw.Draw(mask)
        cx, cy = width / 2, height / 2
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(feather))
    frame = Image.composite(background, blurred, mask).convert("RGBA")
    frame.alpha_composite(draw_cover_ripple_overlay(size, progress, strength))
    if gradient:
        frame.alpha_composite(gradient)
    frame.alpha_composite(text)
    return frame


def render_cover_intro_video(
    payload: dict[str, Any] | None,
    fallback_cover: Path,
    duration: Any,
    width: int,
    height: int,
    fps: int,
) -> tuple[Path | None, str]:
    if not payload:
        return None, ""
    strength = cover_image_ripple_strength(payload)
    if strength <= 0:
        return None, ""

    size = (width, height)
    background = cover_background_image(payload, size)
    if background is None:
        background = cover_resize(Image.open(fallback_cover).convert("RGB"), width, height).convert("RGBA")
        gradient = None
        text = Image.new("RGBA", size, (0, 0, 0, 0))
    else:
        gradient = cover_gradient_layer(size)
        text = cover_text_layer(payload, size)

    seconds = cover_duration_seconds(duration)
    frame_count = max(2, int(round(seconds * max(1, fps))))
    runtime_dir = ROOT / ".runtime"
    runtime_dir.mkdir(exist_ok=True)
    token = uuid.uuid4().hex[:10]
    frame_dir = runtime_dir / f"cover_intro_frames_{token}"
    frame_dir.mkdir(parents=True, exist_ok=True)
    intro_path = runtime_dir / f"cover_intro_{token}.mp4"

    try:
        for index in range(frame_count):
            frame = cover_intro_frame(background, gradient, text, index, frame_count, strength)
            frame.convert("RGB").save(frame_dir / f"frame_{index:05d}.jpg", "JPEG", quality=92)

        command = [
            ffmpeg_path(),
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(frame_dir / "frame_%05d.jpg"),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
            "-movflags",
            "+faststart",
            str(intro_path),
        ]
        completed = subprocess.run(
            command,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        if completed.returncode != 0 or not intro_path.exists():
            if intro_path.exists():
                intro_path.unlink()
            return None, subprocess_error(completed.stdout, completed.stderr, "封面波纹视频生成失败")
        return intro_path, ""
    finally:
        shutil.rmtree(frame_dir, ignore_errors=True)


def compose_cover(payload: dict[str, Any], output_id: str) -> tuple[str, str]:
    size = parse_image_size(payload.get("coverSize")) or (720, 1280)
    cover = compose_cover_image(payload, size)
    if cover is None:
        return "", ""

    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"cover_{safe_name(output_id)}.png"
    cover.convert("RGB").save(path, quality=95)
    rel = path.relative_to(ROOT).as_posix()
    return str(path), f"/{rel}"


def render_canvas_config() -> tuple[int, int, int]:
    config_path = ROOT / "config.sample.json"
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        canvas = data.get("canvas", {})
        return int(canvas.get("width", 720)), int(canvas.get("height", 1280)), int(canvas.get("fps", 24))
    except Exception:
        return 720, 1280, 24


def ffmpeg_path() -> str:
    if imageio_ffmpeg is not None:
        return imageio_ffmpeg.get_ffmpeg_exe()
    return "ffmpeg"


def jpeg_cover_path(cover_path: Path, width: int | None = None, height: int | None = None) -> Path:
    suffix = "_video" if width and height else "_attached"
    jpg_path = cover_path.with_name(f"{cover_path.stem}{suffix}.jpg")
    image = Image.open(cover_path).convert("RGB")
    if width and height:
        image = cover_resize(image, width, height)
    image.save(jpg_path, "JPEG", quality=95, optimize=True)
    return jpg_path


def cover_duration_seconds(value: Any) -> float:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = 2.0
    return max(0.5, min(10.0, seconds))


def prepend_cover_to_video(video_path: str, cover_path: str, duration: Any, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
    video = Path(video_path)
    cover = Path(cover_path)
    if not video.exists() or not cover.exists():
        return False, "视频或封面文件不存在"

    width, height, fps = render_canvas_config()
    cover_frame = jpeg_cover_path(cover, width, height)
    cover_intro, cover_intro_error = render_cover_intro_video(payload, cover, duration, width, height, fps)
    if cover_intro_error:
        return False, cover_intro_error
    temp_video = video.with_name(f"{video.stem}_with_cover{video.suffix}")
    if temp_video.exists():
        temp_video.unlink()

    seconds = cover_duration_seconds(duration)
    try:
        if cover_intro:
            command = [
                ffmpeg_path(),
                "-y",
                "-i",
                str(cover_intro),
                "-i",
                str(video),
                "-filter_complex",
                f"[0:v]fps={fps},format=yuv420p,setsar=1[v0];[1:v]fps={fps},format=yuv420p,setsar=1[v1];[v0][v1]concat=n=2:v=1:a=0[v]",
                "-map",
                "[v]",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(temp_video),
            ]
        else:
            command = [
                ffmpeg_path(),
                "-y",
                "-loop",
                "1",
                "-t",
                f"{seconds:.3f}",
                "-i",
                str(cover_frame),
                "-i",
                str(video),
                "-filter_complex",
                f"[0:v]fps={fps},format=yuv420p,setsar=1[v0];[1:v]fps={fps},format=yuv420p,setsar=1[v1];[v0][v1]concat=n=2:v=1:a=0[v]",
                "-map",
                "[v]",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(temp_video),
            ]
        completed = subprocess.run(
            command,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        if completed.returncode != 0 or not temp_video.exists():
            message = subprocess_error(completed.stdout, completed.stderr, "封面拼接视频失败")
            if temp_video.exists():
                temp_video.unlink()
            return False, message
    finally:
        if cover_intro and cover_intro.exists():
            cover_intro.unlink()

    temp_video.replace(video)
    return True, ""


def embed_cover_into_video(video_path: str, cover_path: str) -> tuple[bool, str]:
    video = Path(video_path)
    cover = Path(cover_path)
    if not video.exists() or not cover.exists():
        return False, "视频或封面文件不存在"

    attached_cover = jpeg_cover_path(cover)
    temp_video = video.with_name(f"{video.stem}_with_cover{video.suffix}")
    if temp_video.exists():
        temp_video.unlink()

    command = [
        ffmpeg_path(),
        "-y",
        "-i",
        str(video),
        "-i",
        str(attached_cover),
        "-map",
        "0",
        "-map",
        "1",
        "-c",
        "copy",
        "-disposition:v:1",
        "attached_pic",
        "-movflags",
        "+faststart",
        str(temp_video),
    ]
    completed = subprocess.run(
        command,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if completed.returncode != 0 or not temp_video.exists():
        message = subprocess_error(completed.stdout, completed.stderr, "封面写入视频失败")
        if temp_video.exists():
            temp_video.unlink()
        return False, message

    temp_video.replace(video)
    return True, ""


def subprocess_error(stdout: str, stderr: str, fallback: str = "Generation failed") -> str:
    text = (stderr or stdout or "").strip()
    if not text:
        return fallback

    prefixes = ("RuntimeError:", "ValueError:", "FileNotFoundError:", "requests.exceptions.", "PIL.")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in reversed(lines):
        if any(line.startswith(prefix) for prefix in prefixes):
            return line.split(":", 1)[1].strip() if ":" in line else line
    for line in reversed(lines):
        if not line.startswith(("Traceback", "File \"", "raise ", "return ", "path = ", "for ")):
            return line
    return lines[-1] if lines else fallback


def build_args(payload: dict[str, Any], tag: str = "runtime") -> tuple[list[str], Path]:
    mode = as_text(payload.get("mode"), "timeline")
    provider = "volcengine"
    output_id = safe_name(as_text(payload.get("id"), "single"))
    out_dir = ROOT / "output"
    texts = payload.get("texts") or []
    if not isinstance(texts, list):
        texts = [as_text(texts)]
    texts = [as_text(item).strip() for item in texts if as_text(item).strip()]
    text_durations = payload.get("textDurations") or payload.get("text_durations") or []
    if not isinstance(text_durations, list):
        text_durations = []
    normalized_durations: list[str] = []
    for item in text_durations:
        try:
            seconds = max(0.1, min(120.0, float(item)))
        except (TypeError, ValueError):
            normalized_durations = []
            break
        normalized_durations.append(str(seconds).rstrip("0").rstrip("."))

    background = as_text(payload.get("backgroundPath")).strip()
    background_paths = save_background_data_urls(payload, output_id)
    explicit_background_paths = payload.get("backgroundPaths") or payload.get("background_paths") or []
    if isinstance(explicit_background_paths, list):
        background_paths.extend(as_text(item).strip() for item in explicit_background_paths if as_text(item).strip())
    if background and not background_paths:
        background_paths.append(background)
    has_inline_background = bool(as_text(payload.get("backgroundDataUrl")).strip())

    args = [
        sys.executable,
        str(ROOT / "batch_video.py"),
        "--config",
        str(
            runtime_config(
                provider,
                payload.get("motionEnabled"),
                payload.get("particlesEnabled"),
                payload.get("backgroundEffect"),
                payload.get("particleStyle"),
                payload.get("textTransition"),
                tag=tag,
            )
        ),
        "--provider",
        "volcengine",
        "--out",
        str(out_dir),
        "--id",
        output_id,
        "--duration",
        as_duration(payload.get("duration")),
        "--top-title",
        as_text(payload.get("topTitle"), "我与我的无声对谈"),
        "--top-subtitle",
        as_text(payload.get("topSubtitle"), "Dao bookstore"),
        "--brand-name",
        as_text(payload.get("brandName"), "Argo"),
        "--brand-subtitle",
        as_text(payload.get("brandSubtitle"), "Island Bookstore"),
        "--watermark-text",
        as_text(payload.get("watermarkText"), "美和爱  DAOBOOKSTORE"),
    ]

    main_font = as_text(payload.get("mainFont")).strip()
    main_text_color = as_text(payload.get("mainTextColor")).strip()
    main_text_size = as_text(payload.get("mainTextSize")).strip()
    main_text_align = as_text(payload.get("mainTextAlign")).strip()
    main_text_x = as_text(payload.get("mainTextX")).strip()
    main_text_y = as_text(payload.get("mainTextY")).strip()
    text_transition = as_text(payload.get("textTransition")).strip()
    if main_font:
        args.extend(["--main-font", main_font])
    if main_text_color:
        args.extend(["--main-text-color", main_text_color])
    if main_text_size:
        args.extend(["--main-text-size", main_text_size])
    if main_text_align:
        args.extend(["--main-text-align", main_text_align])
    if main_text_x:
        args.extend(["--main-text-x", main_text_x])
    if main_text_y:
        args.extend(["--main-text-y", main_text_y])
    if text_transition:
        args.extend(["--text-transition", text_transition])

    if background_paths:
        args.append("--backgrounds")
        args.extend(background_paths)
    elif background or has_inline_background:
        if background:
            args.extend(["--background", background])
    else:
        args.extend(["--prompt", as_text(payload.get("prompt"))])

    if mode == "timeline" and len(texts) > 1:
        args.extend(["--texts", "|||".join(texts)])
        if len(normalized_durations) == len(texts):
            args.append("--text-durations")
            args.extend(normalized_durations)
    else:
        single = as_text(payload.get("singleText")).strip() or (texts[0] if texts else "")
        args.extend(["--text", single])

    data_url_background = "" if background_paths else save_background_data_url(payload, output_id)
    if data_url_background:
        args.extend(["--background", data_url_background])

    expected_output = out_dir / f"001_{output_id}.mp4"
    return args, expected_output


def update_job(job_id: str, **fields: Any) -> None:
    """线程安全地更新任务状态。"""
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            job.update(fields)


def prune_jobs() -> None:
    """只保留最近 JOB_KEEP 条任务记录（运行中的不清理），防止常驻进程内存膨胀。"""
    with JOBS_LOCK:
        if len(JOBS) <= JOB_KEEP:
            return
        finished = [key for key, job in JOBS.items() if job.get("status") != "running"]
        finished.sort(key=lambda key: JOBS[key].get("created", 0))
        for key in finished[: max(0, len(JOBS) - JOB_KEEP)]:
            JOBS.pop(key, None)


def run_generate_job(job_id: str, payload: dict[str, Any]) -> None:
    """后台执行视频生成：渲染子进程 → 封面合成 → 封面拼接，全程更新进度。"""
    try:
        args, expected_output = build_args(payload, tag=job_id)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        ark_api_key = as_text(payload.get("arkApiKey")).strip()
        if ark_api_key:
            env["ARK_API_KEY"] = ark_api_key

        update_job(job_id, stage="正在准备背景与排版", progress=2)
        proc = subprocess.Popen(
            args,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )

        stderr_lines: list[str] = []

        def drain_stderr() -> None:
            # 单独线程排空 stderr，避免管道写满导致子进程阻塞
            for line in proc.stderr or []:
                stderr_lines.append(line)

        stderr_thread = threading.Thread(target=drain_stderr, daemon=True)
        stderr_thread.start()

        timed_out = threading.Event()

        def kill_on_timeout() -> None:
            timed_out.set()
            proc.kill()

        watchdog = threading.Timer(JOB_TIMEOUT_SECONDS, kill_on_timeout)
        watchdog.daemon = True
        watchdog.start()

        stdout_lines: list[str] = []
        for line in proc.stdout or []:
            stdout_lines.append(line)
            match = PROGRESS_RE.match(line.strip())
            if match:
                done, total = int(match.group(1)), max(1, int(match.group(2)))
                # 渲染阶段映射到总进度 2%~88%，剩余留给封面合成与收尾
                update_job(job_id, progress=2 + int(done / total * 86), stage=f"正在渲染视频 {int(done / total * 100)}%")

        return_code = proc.wait()
        watchdog.cancel()
        stderr_thread.join(timeout=5)

        if timed_out.is_set():
            update_job(job_id, status="error", progress=100, stage="生成超时", error="生成超时，请缩短时长或减小画幅后重试")
            return

        stdout_text = "".join(stdout_lines)
        stderr_text = "".join(stderr_lines)
        if return_code != 0 or not expected_output.exists():
            update_job(job_id, status="error", progress=100, stage="生成失败", error=subprocess_error(stdout_text, stderr_text))
            return

        rel = expected_output.relative_to(ROOT).as_posix()
        update_job(job_id, progress=90, stage="正在合成封面")
        cover_output, cover_output_url = compose_cover(payload, output_id=safe_name(as_text(payload.get("id"), "single")))
        cover_merged = False
        if cover_output:
            update_job(job_id, progress=94, stage="正在拼接封面到视频")
            cover_merged, cover_merge_error = prepend_cover_to_video(str(expected_output), cover_output, payload.get("coverDuration"), payload)
            if cover_merge_error:
                update_job(job_id, status="error", progress=100, stage="封面拼接失败", error=cover_merge_error)
                return

        update_job(
            job_id,
            status="done",
            progress=100,
            stage="生成完成",
            result={
                "output": str(expected_output),
                "outputUrl": f"/{rel}",
                "coverOutput": cover_output,
                "coverOutputUrl": cover_output_url,
                "coverEmbedded": cover_merged,
            },
        )
    except Exception as exc:  # 后台线程兜底：任何异常都要落到任务状态，前端才能看到
        update_job(job_id, status="error", progress=100, stage="生成失败", error=str(exc))


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def json_response(self, status: int, data: dict[str, Any]) -> None:
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        route = urlparse(self.path).path
        if route == "/health":
            self.json_response(HTTPStatus.OK, {"ok": True, "status": "running", "host": HOST, "port": PORT})
            return

        if route == "/media-library":
            query = parse_qs(urlparse(self.path).query)
            kind = as_text((query.get("kind") or ["all"])[0], "all")
            self.json_response(HTTPStatus.OK, {"ok": True, "items": media_library(kind)})
            return

        if route == "/projects":
            self.json_response(HTTPStatus.OK, {"ok": True, "items": project_library()})
            return

        if route == "/project":
            self.handle_project_load()
            return

        if route == "/jobs":
            self.json_response(HTTPStatus.OK, {"ok": True, "items": job_library()})
            return

        if route == "/generate-status":
            self.handle_generate_status()
            return

        if route in {"/", ""}:
            self.path = "/index.html"
        super().do_GET()

    def handle_generate_status(self) -> None:
        """查询生成任务的进度与结果，前端每秒轮询一次。"""
        query = parse_qs(urlparse(self.path).query)
        job_id = (query.get("job") or [""])[0]
        with JOBS_LOCK:
            job = dict(JOBS.get(job_id) or {})
        if not job:
            self.json_response(HTTPStatus.NOT_FOUND, {"ok": False, "error": "任务不存在或已过期"})
            return
        self.json_response(HTTPStatus.OK, {"ok": True, **job})

    def do_POST(self) -> None:
        route = urlparse(self.path).path
        if route == "/preflight":
            self.handle_preflight()
            return

        if route == "/generate-background":
            self.handle_generate_background()
            return

        if route == "/media-library/delete":
            self.handle_delete_media()
            return

        if route == "/media-library/download":
            self.handle_download_media()
            return

        if route == "/project/save":
            self.handle_project_save()
            return

        if route == "/jobs/clear":
            self.handle_jobs_clear()
            return

        if route != "/generate":
            self.json_response(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown endpoint"})
            return

        try:
            payload = self.read_json_payload()
        except Exception as exc:
            self.json_response(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"请求体解析失败：{exc}"})
            return

        # 立即返回任务号，渲染在后台线程执行；前端轮询 /generate-status 获取进度
        job_id = uuid.uuid4().hex[:12]
        with JOBS_LOCK:
            JOBS[job_id] = {
                "jobId": job_id,
                "name": safe_name(as_text(payload.get("id"), job_id), job_id),
                "status": "running",
                "progress": 0,
                "stage": "任务已提交",
                "error": "",
                "result": None,
                "created": time.time(),
            }
        threading.Thread(target=run_generate_job, args=(job_id, payload), daemon=True).start()
        prune_jobs()
        self.json_response(HTTPStatus.OK, {"ok": True, "jobId": job_id})

    def read_json_payload(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length).decode("utf-8") or "{}")

    def handle_preflight(self) -> None:
        try:
            payload = self.read_json_payload()
            self.json_response(HTTPStatus.OK, build_preflight_report(payload))
        except Exception as exc:
            self.json_response(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "passed": False,
                    "checks": [preflight_item("preflight", "环境自检", "error", str(exc))],
                    "errors": [preflight_item("preflight", "环境自检", "error", str(exc))],
                    "warnings": [],
                },
            )

    def handle_project_load(self) -> None:
        query = parse_qs(urlparse(self.path).query)
        name = as_text((query.get("name") or ["current"])[0], "current")
        path = project_file(name)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.json_response(HTTPStatus.NOT_FOUND, {"ok": False, "error": "作品不存在"})
            return
        except (OSError, json.JSONDecodeError) as exc:
            self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
            return
        self.json_response(HTTPStatus.OK, {"ok": True, **data})

    def handle_project_save(self) -> None:
        try:
            payload = self.read_json_payload()
            project = payload.get("project") if isinstance(payload.get("project"), dict) else payload
            name = as_text(payload.get("name") or project.get("outputId"), "current")
            PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
            path = project_file(name)
            data = {
                "ok": True,
                "name": path.stem,
                "savedAt": time.time(),
                "savedAtLabel": time.strftime("%Y-%m-%d %H:%M", time.localtime()),
                "project": scrub_project_data(project),
            }
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            self.json_response(HTTPStatus.OK, {"ok": True, "item": project_item(path), "path": str(path)})
        except Exception as exc:
            self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})

    def handle_jobs_clear(self) -> None:
        with JOBS_LOCK:
            for key in [key for key, job in JOBS.items() if job.get("status") != "running"]:
                JOBS.pop(key, None)
        self.json_response(HTTPStatus.OK, {"ok": True, "items": job_library()})

    def handle_delete_media(self) -> None:
        try:
            payload = self.read_json_payload()
            paths = payload.get("paths") if isinstance(payload.get("paths"), list) else []
            deleted: list[str] = []
            errors: list[str] = []
            for value in paths:
                path = resolve_media_path(value)
                if not path:
                    errors.append(f"非法路径：{value}")
                    continue
                try:
                    path.unlink()
                    deleted.append(str(path))
                except FileNotFoundError:
                    deleted.append(str(path))
                except OSError as exc:
                    errors.append(f"{path.name}: {exc}")
            self.json_response(
                HTTPStatus.OK if not errors else HTTPStatus.BAD_REQUEST,
                {"ok": not errors, "deleted": deleted, "errors": errors, "items": media_library("all")},
            )
        except Exception as exc:
            self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})

    def handle_download_media(self) -> None:
        try:
            payload = self.read_json_payload()
            paths = payload.get("paths") if isinstance(payload.get("paths"), list) else []
            files = [path for path in (resolve_media_path(value) for value in paths) if path and path.exists()]
            if not files:
                self.json_response(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "没有可下载的媒体文件"})
                return

            archive = BytesIO()
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                used_names: set[str] = set()
                for path in files:
                    try:
                        rel = path.relative_to(ROOT).as_posix()
                    except ValueError:
                        rel = path.name
                    arcname = rel
                    if arcname in used_names:
                        arcname = f"{path.stem}_{len(used_names) + 1}{path.suffix}"
                    used_names.add(arcname)
                    zf.write(path, arcname)
            body = archive.getvalue()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="argo-media.zip"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as exc:
            self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})

    def handle_generate_background(self) -> None:
        try:
            payload = self.read_json_payload()
            output_id = safe_name(as_text(payload.get("id"), "background"))

            if as_text(payload.get("backgroundDataUrl")).strip():
                self.json_response(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": "背景生图已改为只支持火山引擎，请使用提示词生成"},
                )
                return

            prompt = as_text(payload.get("prompt")).strip()
            if not prompt:
                self.json_response(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "请填写火山引擎背景提示词"})
                return

            api_key = as_text(payload.get("arkApiKey")).strip() or os.environ.get("ARK_API_KEY") or os.environ.get("VOLCENGINE_API_KEY")
            if not api_key:
                self.json_response(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "请填写火山 API Key，或设置 ARK_API_KEY"})
                return

            request_payload = {
                "model": as_text(payload.get("model"), VOLCENGINE_MODEL),
                "prompt": prompt,
                "size": normalize_volcengine_size(payload.get("size") or VOLCENGINE_DEFAULT_SIZE),
                "response_format": "b64_json",
                "watermark": bool(payload.get("watermark", False)),
            }
            response = requests.post(
                as_text(payload.get("endpoint"), VOLCENGINE_ENDPOINT),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=request_payload,
                timeout=float(payload.get("timeoutSeconds") or 180),
            )
            if response.status_code >= 400:
                self.json_response(
                    HTTPStatus.BAD_GATEWAY,
                    {"ok": False, "error": f"火山引擎生图失败：{response.status_code} {response.text[:800]}"},
                )
                return

            image_data_url = image_response_to_data_url(response.json())
            saved_path = save_data_url(image_data_url, "volc_background", output_id)
            rel = Path(saved_path).relative_to(ROOT).as_posix() if saved_path else ""
            self.json_response(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "provider": "volcengine",
                    "size": request_payload["size"],
                    "imageDataUrl": image_data_url,
                    "output": saved_path,
                    "outputUrl": f"/{rel}" if rel else "",
                },
            )
        except Exception as exc:
            self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})


def main() -> int:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Dao Video Studio backend is running:")
    print(f"  http://{HOST}:{PORT}/index.html")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
