"""產生程式圖示 resources/app.ico 與預覽圖 resources/app.png（以 Pillow 繪製，可重複產生）。

設計：藍色圓角底、兩張重疊的文件（後方半透明代表來源、前方代表輸出），右下角橘色循環箭頭代表轉換。
執行：.venv\\Scripts\\python.exe scripts\\make_icon.py
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024   # 以大尺寸繪製再縮小，邊緣較平滑
OUT = Path(__file__).resolve().parents[1] / "resources"
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def _gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(img)
    for y in range(size):
        t = y / (size - 1)
        d.line([(0, y), (size, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return img


def _document(layer: Image.Image, x: int, y: int, w: int, h: int, fill, lines: bool) -> None:
    """有折角的文件。"""
    d = ImageDraw.Draw(layer)
    fold = w // 4
    d.rounded_rectangle([x, y, x + w, y + h], radius=40, fill=fill)
    # 右上角折角：先挖掉，再畫折起的三角形
    d.polygon([(x + w - fold, y), (x + w + 1, y), (x + w + 1, y + fold)], fill=(0, 0, 0, 0))
    d.polygon([(x + w - fold, y), (x + w - fold, y + fold), (x + w, y + fold)], fill=(191, 219, 254, fill[3]))
    if lines:
        lx, lw, lh = x + 70, w - 140, 34
        for i, frac in enumerate([0.55, 1.0, 1.0, 0.8, 1.0, 0.6]):
            ly = y + 150 + i * 80
            color = (37, 99, 235, 255) if i == 0 else (148, 163, 184, 255)
            d.rounded_rectangle([lx, ly, lx + int(lw * frac), ly + lh], radius=lh // 2, fill=color)


def _arrow_arc(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, start: float, end: float, width: int, color) -> None:
    """一段圓弧，末端加上箭頭。角度以度為單位，順時針。"""
    d.arc([cx - r, cy - r, cx + r, cy + r], start, end, fill=color, width=width)
    a = math.radians(end)
    tip_r = r - width / 2
    px, py = cx + tip_r * math.cos(a), cy + tip_r * math.sin(a)
    tx, ty = -math.sin(a), math.cos(a)          # 切線方向（順時針前進方向）
    nx, ny = math.cos(a), math.sin(a)           # 法線方向
    head = width * 1.9
    d.polygon([
        (px + tx * head, py + ty * head),
        (px + nx * head, py + ny * head),
        (px - nx * head, py - ny * head),
    ], fill=color)


def draw() -> Image.Image:
    bg = _gradient(S, (37, 99, 235), (14, 165, 233)).convert("RGBA")
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([24, 24, S - 24, S - 24], radius=210, fill=255)
    icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    icon.paste(bg, (0, 0), mask)

    docs = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    _document(docs, 150, 130, 440, 580, (255, 255, 255, 120), lines=False)   # 來源文件
    _document(docs, 330, 250, 460, 620, (255, 255, 255, 255), lines=True)    # 輸出文件
    icon = Image.alpha_composite(icon, docs)

    # 右下角轉換徽章
    badge = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(badge)
    cx, cy, r = 730, 740, 200
    d.ellipse([cx - r - 22, cy - r - 22, cx + r + 22, cy + r + 22], fill=(255, 255, 255, 255))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(245, 158, 11, 255))
    white = (255, 255, 255, 255)
    _arrow_arc(d, cx, cy, 120, 200, 320, 46, white)
    _arrow_arc(d, cx, cy, 120, 20, 140, 46, white)
    return Image.alpha_composite(icon, badge)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    img = draw()
    img.resize((256, 256), Image.Resampling.LANCZOS).save(OUT / "app.png")
    img.save(OUT / "app.ico", sizes=[(s, s) for s in SIZES])
    print(f"已產生 {OUT / 'app.ico'}、{OUT / 'app.png'}")


if __name__ == "__main__":
    main()
