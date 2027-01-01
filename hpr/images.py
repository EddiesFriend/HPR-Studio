"""Image ingestion, display-space transforms and overlay-resistant screenshot matching."""
from __future__ import annotations

from io import BytesIO
from math import ceil, cos, sin, radians, isfinite
from pathlib import Path
import struct

import numpy as np
from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

# At 2560x1440 the UI masks 200 pixels at each end. Fractions are for display only.
SAFE_GUIDES = (
    ("上边缘", 0, 0, 1, 200/1440),
    ("赛事信息", 0, 252/1440, 1340/2560, 468/1440),
    ("奖励", 0, 492/1440, 1250/2560, 672/1440),
    ("提示", 1790/2560, 1038/1440, 1, 1190/1440),
    ("下边缘", 0, 1240/1440, 1, 1),
)
FILTER = Image.Resampling.LANCZOS
FORMATS = ("JPEG", "PNG", "WEBP", "BMP", "TIFF", "DDS", "TGA", "GIF")
MAX_PIXELS = 88_000_000
_TO_BYTE = ((np.arange(65536, dtype=np.uint32) + 128) // 257).astype(np.uint8)


def _gray16(img: Image.Image) -> Image.Image:
    """Map the full unsigned range. Compare a transparency key before rounding."""
    pixels = np.asarray(img)
    gray = Image.fromarray(_TO_BYTE[pixels])
    key = img.info.get("transparency")
    if isinstance(key, int) and 0 <= key <= 65535:
        alpha = np.full(65536, 255, dtype=np.uint8)
        alpha[key] = 0
        gray.putalpha(Image.fromarray(alpha[pixels]))
    return gray


def _keyed_rgb16(stream, src: Image.Image) -> Image.Image:
    """Pillow discards RGB low bytes before applying a 16-bit PNG tRNS key."""
    import av
    stream.seek(0)
    try:
        # The bundled runtime includes the PNG codec and parser, without png_pipe.
        decoder = av.CodecContext.create("png", "r")
        decoder.thread_count = 1
        while chunk := stream.read(256 * 1024):
            packets = decoder.parse(chunk)
            if packets:
                break
        else:
            packets = decoder.parse(None)
        frames = decoder.decode(packets[0]) if packets else []
        frame = frames[0] if frames else None
        if (frame is None or frame.is_corrupt or (frame.width, frame.height) != src.size
                or frame.format.name not in ("rgba64be", "rgba64le")):
            raise ValueError("无法读取 16 位 PNG 的透明色")
        image = Image.fromarray(_TO_BYTE[frame.to_ndarray()])
    except av.error.FFmpegError as exc:
        raise ValueError("16 位 PNG 数据损坏，无法还原透明色") from exc
    for key in ("exif", "icc_profile"):
        if key in src.info:
            image.info[key] = src.info[key]
    return image


def bgra_dds_header(width: int, height: int) -> bytes:
    """Canonical single-level, tightly packed BGRA8 DDS emitted by Studio."""
    return struct.pack("<4s7I44x9I16x", b"DDS ", 124, 0x100F, height, width,
                       width*4, 0, 1, 32, 0x41, 0, 32,
                       0xff0000, 0xff00, 0xff, 0xff000000, 0x1000)


def read_image(path: Path | str) -> Image.Image:
    """Respect camera orientation, ICC profiles and transparency. Never use input byte size as BC limit."""
    try:
        with Path(path).open("rb") as stream, Image.open(stream, formats=FORMATS) as src:
            if src.width * src.height > MAX_PIXELS or max(src.size) > 32768:
                raise ValueError("图片过大，请导出为 8800 万像素以内、单边不超过 32768 像素的图片")
            if src.format == "DDS" and src.mode == "RGBA":
                # The general DDS mask decoder handles arbitrary formats but
                # iterates in Python. Use a native copy for our exact layout only.
                stream.seek(0)
                if stream.read(128) == bgra_dds_header(*src.size):
                    length = src.width * src.height * 4
                    if stream.seek(0, 2) != 128 + length:
                        raise OSError("Invalid BGRA8 DDS length")
                    stream.seek(128)
                    return Image.frombytes("RGBA", src.size, stream.read(length), "raw", "BGRA")
            img = src
            if src.format == "PNG" and src.mode == "RGB" and "transparency" in src.info:
                stream.seek(24)  # PNG IHDR bit depth
                if stream.read(1) == b"\x10":
                    img = _keyed_rgb16(stream, src)
            ImageOps.exif_transpose(img, in_place=True)
            icc = img.info.get("icc_profile")
            if img.mode.startswith("I;16"):
                img = _gray16(img)
            if icc and len(icc) < 8_000_000:
                try:
                    if img.mode in ("P", "PA"):
                        img = img.convert("RGBA")
                    converted = ImageCms.profileToProfile(
                        img.getchannel("L") if img.mode == "LA" else img,
                        ImageCms.ImageCmsProfile(BytesIO(icc)), ImageCms.createProfile("sRGB"),
                        outputMode="RGB",
                    )
                    # ICC transforms act on color. PNG tRNS may define alpha without an A band.
                    if img.mode in ("RGBA", "LA"):
                        converted.putalpha(img.getchannel("A"))
                    elif "transparency" in img.info:
                        converted.putalpha(img.convert("RGBA").getchannel("A"))
                    else:
                        converted.putalpha(255)
                    return converted
                except (ImageCms.PyCMSError, ValueError, OSError):
                    pass
            return img.convert("RGBA")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as err:
        raise ValueError("无法读取图片。请检查是否为完整的 JPG、PNG、WebP 或 DDS 文件。") from err


def _number(params, key, default, low, high):
    raw = params.get(key, default)
    if isinstance(raw, bool):
        raise ValueError(f"编辑参数 {key} 需要数字")
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"编辑参数 {key} 需要数字") from exc
    if not isfinite(value) or not low <= value <= high:
        raise ValueError(f"编辑参数 {key} 超出范围")
    return value


def resize_rgba(image: Image.Image, size: tuple[int, int], *, box=None) -> Image.Image:
    """Lanczos with non-quantised premultiplication for low-coverage texels."""
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    if image.size == size and (box is None or box == (0, 0, *size)):
        return image.copy()
    alpha = image.getchannel("A")
    low, high = alpha.getextrema()
    if low == high:
        rgb = image.convert("RGB").resize(size, FILTER, box=box)
        rgb.putalpha(low)
        return rgb
    # Process one channel at a time. An 8-bit premultiplied intermediate could
    # retain only two values per channel at coverage 1/255, even for a flat fill.
    weights = np.asarray(alpha)
    a = np.asarray(alpha.convert("F").resize(size, FILTER, box=box))
    rgba = np.zeros((size[1], size[0], 4), dtype=np.uint8)
    rgba[:, :, 3] = np.rint(a).clip(0, 255)
    scale = np.divide(1, a, out=np.zeros_like(a), where=rgba[:, :, 3] != 0)
    for n in range(3):
        weighted = np.multiply(np.asarray(image.getchannel(n)), weights, dtype=np.float32)
        sample = np.asarray(Image.fromarray(weighted).resize(size, FILTER, box=box))
        rgba[:, :, n] = np.rint(sample * scale).clip(0, 255)
        del weighted
    return Image.fromarray(rgba)


def _axis_aligned(src, size, sx, sy, x, y):
    """Intersect in destination coordinates, then sample a fractional source box once."""
    w, h = size
    left, top = x - src.width*sx/2, y - src.height*sy/2
    x0, x1 = max(0, ceil(left-.5)), min(w, ceil(2*x-left-.5))
    y0, y1 = max(0, ceil(top-.5)), min(h, ceil(2*y-top-.5))
    if x1 <= x0 or y1 <= y0:
        return Image.new("RGBA", size)
    region = (max(0., (x0-left)/sx), max(0., (y0-top)/sy),
              min(src.width, (x1-left)/sx), min(src.height, (y1-top)/sy))
    scaled = resize_rgba(src, (x1-x0, y1-y0), box=region)
    if scaled.size == size:
        return scaled
    canvas = Image.new("RGBA", size)
    canvas.paste(scaled, (x0, y0))
    return canvas


def placement(source_size, viewport, params, *, transparent=False):
    """The same display-space projection drives quality estimates and final sampling."""
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValueError("图片编辑参数无效")
    w, h = viewport
    zoom = _number(params, "zoom", 1, .03, 40)
    theta = radians(_number(params, "angle", 0, -360, 360))
    x = (.5 + _number(params, "x", 0, -40, 40)) * w
    y = (.5 + _number(params, "y", 0, -40, 40)) * h
    fit = params.get("fit", "contain" if transparent else "cover")
    if fit not in ("cover", "contain", "stretch"):
        raise ValueError("不支持该画面比例")
    sw = w / source_size[0]
    sh = h / source_size[1]
    if fit != "stretch":
        sw = sh = (max if fit == "cover" else min)(sw, sh)
    return x, y, zoom*sw, zoom*sh, theta


def render(image: Image.Image, size: tuple[int, int], params: dict | None = None,
           *, transparent=False, viewport: tuple[int, int] | None = None) -> Image.Image:
    """Edit in display space but sample directly at the final texture dimensions."""
    if params is None:
        params = {}
    w, h = viewport or size
    dx, dy = w/size[0], h/size[1]
    x, y, sx, sy, theta = placement(image.size, (w,h), params, transparent=transparent)
    src = image.convert("RGBA") if image.mode != "RGBA" else image
    if not theta % radians(90):
        steps = round(theta/radians(90)) % 4
        if steps:
            src = src.transpose((Image.Transpose.ROTATE_270, Image.Transpose.ROTATE_180,
                                 Image.Transpose.ROTATE_90)[steps-1])
            if steps % 2:
                sx, sy = sy, sx
        result = _axis_aligned(src, size, sx/dx, sy/dy, x/dx, y/dy)
    else:
        # Bicubic affine sampling alone aliases high frequencies during a
        # reduction. Prefilter only shrinking axes, accounting for texture aspect.
        c, s = cos(theta), sin(theta)
        fx = min(1., 1.3*sx*((c/dx)**2 + (s/dy)**2)**.5)
        fy = min(1., 1.3*sy*((s/dx)**2 + (c/dy)**2)**.5)
        if min(fx, fy) < 1:
            reduced = (max(1, round(src.width*fx)), max(1, round(src.height*fy)))
            small = resize_rgba(src, reduced)
            sx *= src.width / small.width
            sy *= src.height / small.height
            src = small
        a, b, d, e = c/sx, s/sx, -s/sy, c/sy
        matrix = (a*dx, b*dy, src.width*.5-a*x-b*y, d*dx, e*dy, src.height*.5-d*x-e*y)
        result = src.transform(size, Image.Transform.AFFINE, matrix, Image.Resampling.BICUBIC)
    if transparent:
        if not result.getbbox():
            raise ValueError("画布内没有可见图案，请调整缩放或位置")
        return result
    bg = Image.new("RGB", size, params.get("matte", "#000000"))
    bg.paste(result, mask=result.getchannel("A"))
    return bg


def descriptor(image: Image.Image) -> np.ndarray:
    """96×54 RGB signal. Independent of UI overlays, black bars and source resolutions."""
    return np.asarray(image.convert("RGB").resize((96, 54), FILTER), dtype=np.uint8)


def correlate(query: Image.Image, catalog: dict[str, np.ndarray], *, limit=8):
    if not catalog:
        return []
    if limit <= 0:
        raise ValueError("候选数量须为正数")
    images = [query]
    # Borderless 16:9, a cropped visible band, and screenshots retaining a wide desktop border.
    w, h = query.size
    if abs(w/h - 16/9) > .02:
        images.append(ImageOps.fit(query, (960, 540)))
    if 2.1 <= w/h <= 2.8:
        images.append(ImageOps.pad(query, (960, 540)))
    mask = np.ones((54, 96), dtype=bool)
    for _, x1, y1, x2, y2 in SAFE_GUIDES:
        mask[max(0, int(y1*54)-1):int(y2*54)+2, max(0, int(x1*96)-1):int(x2*96)+2] = False
    def features(rgb):
        samples = rgb[mask].astype("float32")
        luma = samples @ np.array([.299, .587, .114], dtype="float32")
        luma -= luma.mean()
        return luma / max(.00001, np.linalg.norm(luma)), samples
    signals = [features(descriptor(q)) for q in images]
    scores = []
    for ref, sample in catalog.items():
        luma, colors = features(sample)
        def compare(input_luma, input_rgb):
            # Correlation tolerates game brightness differences. Trim the largest residuals for HUD text.
            delta = np.abs(colors-input_rgb).mean(axis=1)
            trim = int(.85 * len(delta))
            residual = np.partition(delta, trim)[:trim].mean()
            return .80 * max(0., float(luma @ input_luma)) + .20 * max(0., 1.-float(residual)/128.)
        score = max(compare(*s) for s in signals)
        scores.append(dict(id=ref, similarity=round(min(score, 1.)*100, 2), status="candidate"))
    return sorted(scores, key=lambda r: -r["similarity"])[:limit]

