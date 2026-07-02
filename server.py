from __future__ import annotations

import json
import base64
import os
import re
import subprocess
import sys
from io import BytesIO
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageColor, ImageDraw, ImageFont

try:
    import imageio_ffmpeg
except ImportError:  # pragma: no cover - dependency guard, surfaced in response if needed
    imageio_ffmpeg = None


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8787
VOLCENGINE_MIN_PIXELS = 3_686_400
VOLCENGINE_DEFAULT_SIZE = "1440x2560"
VOLCENGINE_ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/images/generations"
VOLCENGINE_MODEL = "doubao-seedream-5-0-260128"
FONT_FALLBACKS = [
    Path("C:/Windows/Fonts/STSONG.TTF"),
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path("C:/Windows/Fonts/simsun.ttc"),
]


def safe_name(value: str, fallback: str = "single") -> str:
    value = re.sub(r"[\\/:*?\"<>|\s]+", "_", value.strip())
    value = re.sub(r"_+", "_", value).strip("_")
    return value[:80] or fallback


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


def parse_image_size(value: Any) -> tuple[int, int] | None:
    match = re.fullmatch(r"\s*(\d+)\s*[xX]\s*(\d+)\s*", as_text(value))
    if not match:
        return None

    width, height = int(match.group(1)), int(match.group(2))
    if width <= 0 or height <= 0:
        return None
    return width, height


def round_up_to_multiple(value: int, multiple: int = 8) -> int:
    return ((value + multiple - 1) // multiple) * multiple


def normalize_volcengine_size(value: Any) -> str:
    size = as_text(value, VOLCENGINE_DEFAULT_SIZE)
    parsed = parse_image_size(size)
    if not parsed:
        return size

    width, height = parsed
    if width * height >= VOLCENGINE_MIN_PIXELS:
        return f"{width}x{height}"

    scale = (VOLCENGINE_MIN_PIXELS / (width * height)) ** 0.5
    width = round_up_to_multiple(int(width * scale + 0.999999))
    height = round_up_to_multiple(int(height * scale + 0.999999))
    return f"{width}x{height}"


def image_response_to_data_url(data: dict[str, Any]) -> str:
    first = data.get("data", [{}])[0] if isinstance(data.get("data"), list) and data.get("data") else {}
    if not isinstance(first, dict):
        raise RuntimeError(f"火山引擎生图返回格式异常：{data}")

    encoded = first.get("b64_json") or first.get("image") or first.get("base64")
    if encoded:
        raw = as_text(encoded).split(",", 1)[-1]
        return f"data:image/png;base64,{raw}"

    image_url = first.get("url") or first.get("image_url")
    if isinstance(image_url, dict):
        image_url = image_url.get("url")
    if image_url:
        image = requests.get(as_text(image_url), timeout=60)
        image.raise_for_status()
        mime = image.headers.get("Content-Type", "image/png").split(";", 1)[0]
        raw = base64.b64encode(image.content).decode("ascii")
        return f"data:{mime};base64,{raw}"

    raise RuntimeError(f"火山引擎生图返回里没有 b64_json/url：{data}")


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


def runtime_config(
    provider: str,
    motion_enabled: Any = None,
    particles_enabled: Any = None,
    background_effect: Any = None,
    particle_style: Any = None,
    text_transition: Any = None,
) -> Path:
    config_path = ROOT / "config.sample.json"
    provider = provider.strip().lower()
    provider_aliases = {
        "volcengine": "volcengine",
        "ark": "volcengine",
        "doubao": "volcengine",
    }
    normalized = provider_aliases.get(provider)
    if not normalized and motion_enabled is None and particles_enabled is None:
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
    suffix = normalized or "runtime"
    out = runtime_dir / f"config.{suffix}.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def save_background_data_url(payload: dict[str, Any], output_id: str) -> str:
    data_url = as_text(payload.get("backgroundDataUrl")).strip()
    if not data_url or not data_url.startswith("data:image/") or ";base64," not in data_url:
        return ""

    header, raw = data_url.split(";base64,", 1)
    subtype = header.split("/", 1)[1].lower()
    extension = "jpg" if subtype in {"jpeg", "jpg"} else "png" if subtype == "png" else "webp" if subtype == "webp" else "img"
    return save_data_url(data_url, "background", output_id)


def image_from_data_url(data_url: str) -> Image.Image | None:
    if not data_url.startswith("data:image/") or ";base64," not in data_url:
        return None
    raw = data_url.split(";base64,", 1)[1]
    return Image.open(BytesIO(base64.b64decode(raw))).convert("RGB")


def cover_resize(image: Image.Image, width: int, height: int) -> Image.Image:
    image = image.convert("RGB")
    scale = max(width / image.width, height / image.height)
    new_size = (max(1, int(image.width * scale + 0.999)), max(1, int(image.height * scale + 0.999)))
    resized = image.resize(new_size, Image.Resampling.LANCZOS)
    left = (resized.width - width) // 2
    top = (resized.height - height) // 2
    return resized.crop((left, top, left + width, top + height))


def load_font(path_value: str, size: int) -> ImageFont.FreeTypeFont:
    requested = Path(path_value).expanduser() if path_value else None
    candidates = [requested, *FONT_FALLBACKS]
    for candidate in candidates:
        if candidate and candidate.exists():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default(size=size)


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    lines: list[str] = []
    for raw in re.split(r"\n+", text.strip()):
        current = ""
        tokens = list(raw) if re.search(r"[\u4e00-\u9fff]", raw) else re.split(r"(\s+)", raw)
        for token in tokens:
            candidate = current + token
            if not current or draw.textbbox((0, 0), candidate, font=font)[2] <= max_width:
                current = candidate
            else:
                lines.append(current.strip())
                current = token.strip()
        if current.strip():
            lines.append(current.strip())
    return lines


def source_image_from_payload(payload: dict[str, Any], prefix: str) -> Image.Image | None:
    data_url = as_text(payload.get(f"{prefix}DataUrl")).strip()
    if data_url:
        image = image_from_data_url(data_url)
        if image:
            return image

    path_value = as_text(payload.get(f"{prefix}Path")).strip()
    if path_value:
        path = Path(path_value).expanduser()
        if not path.is_absolute():
            path = ROOT / path
        if path.exists():
            return Image.open(path).convert("RGB")
    return None


def compose_cover(payload: dict[str, Any], output_id: str) -> tuple[str, str]:
    base = source_image_from_payload(payload, "cover")
    if base is None:
        return "", ""

    size = parse_image_size(payload.get("coverSize")) or (720, 1280)
    cover = cover_resize(base, size[0], size[1]).convert("RGBA")
    draw = ImageDraw.Draw(cover)
    text = as_text(payload.get("coverText")).strip()
    if text:
        fill_value = as_text(payload.get("coverTextColor"), "#F5F1E7")
        try:
            fill = (*ImageColor.getrgb(fill_value), 255)
        except ValueError:
            fill = (245, 241, 231, 255)
        shadow = (0, 0, 0, 150)
        font_size = max(34, int(size[0] * 0.088))
        font = load_font(as_text(payload.get("coverFontPath") or payload.get("mainFont")), font_size)
        max_width = int(size[0] * 0.78)
        lines = wrap_text(draw, text, font, max_width) or [text]
        line_heights = [draw.textbbox((0, 0), line, font=font, stroke_width=max(1, font_size // 28))[3] for line in lines]
        spacing = max(8, int(font_size * 0.32))
        total_h = sum(line_heights) + spacing * max(0, len(lines) - 1)
        y = int(size[1] * 0.42 - total_h / 2)
        stroke = max(1, font_size // 28)
        for index, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font, stroke_width=stroke)
            x = int((size[0] - (bbox[2] - bbox[0])) / 2)
            draw.text((x + 2, y + 2), line, font=font, fill=shadow, stroke_width=stroke, stroke_fill=(0, 0, 0, 100))
            draw.text((x, y), line, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0, 95))
            y += line_heights[index] + spacing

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


def prepend_cover_to_video(video_path: str, cover_path: str, duration: Any) -> tuple[bool, str]:
    video = Path(video_path)
    cover = Path(cover_path)
    if not video.exists() or not cover.exists():
        return False, "视频或封面文件不存在"

    width, height, fps = render_canvas_config()
    cover_frame = jpeg_cover_path(cover, width, height)
    temp_video = video.with_name(f"{video.stem}_with_cover{video.suffix}")
    if temp_video.exists():
        temp_video.unlink()

    seconds = cover_duration_seconds(duration)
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


def build_args(payload: dict[str, Any]) -> tuple[list[str], Path]:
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
    text_transition = as_text(payload.get("textTransition")).strip()
    if main_font:
        args.extend(["--main-font", main_font])
    if main_text_color:
        args.extend(["--main-text-color", main_text_color])
    if text_transition:
        args.extend(["--text-transition", text_transition])

    if background or has_inline_background:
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

    data_url_background = save_background_data_url(payload, output_id)
    if data_url_background:
        args.extend(["--background", data_url_background])

    expected_output = out_dir / f"001_{output_id}.mp4"
    return args, expected_output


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
        if self.path in {"/", ""}:
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self) -> None:
        if self.path == "/generate-background":
            self.handle_generate_background()
            return

        if self.path != "/generate":
            self.json_response(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown endpoint"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            args, expected_output = build_args(payload)
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            ark_api_key = as_text(payload.get("arkApiKey")).strip()
            if ark_api_key:
                env["ARK_API_KEY"] = ark_api_key
            completed = subprocess.run(
                args,
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=900,
                env=env,
            )
            ok = completed.returncode == 0 and expected_output.exists()
            rel = expected_output.relative_to(ROOT).as_posix() if expected_output.exists() else ""
            cover_output = ""
            cover_output_url = ""
            cover_merged = False
            cover_merge_error = ""
            if ok:
                cover_output, cover_output_url = compose_cover(payload, output_id=safe_name(as_text(payload.get("id"), "single")))
                if cover_output:
                    cover_merged, cover_merge_error = prepend_cover_to_video(str(expected_output), cover_output, payload.get("coverDuration"))
            self.json_response(
                HTTPStatus.OK if ok and not cover_merge_error else HTTPStatus.INTERNAL_SERVER_ERROR,
                {
                    "ok": ok and not cover_merge_error,
                    "error": cover_merge_error if cover_merge_error else "" if ok else subprocess_error(completed.stdout, completed.stderr),
                    "output": str(expected_output) if expected_output.exists() else "",
                    "outputUrl": f"/{rel}" if rel else "",
                    "coverOutput": cover_output,
                    "coverOutputUrl": cover_output_url,
                    "coverEmbedded": cover_merged,
                    "coverMerged": cover_merged,
                    "coverMergeError": cover_merge_error,
                    "stdout": completed.stdout,
                    "stderr": completed.stderr,
                    "returnCode": completed.returncode,
                },
            )
        except subprocess.TimeoutExpired:
            self.json_response(HTTPStatus.REQUEST_TIMEOUT, {"ok": False, "error": "Generation timed out"})
        except Exception as exc:
            self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})

    def handle_generate_background(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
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
