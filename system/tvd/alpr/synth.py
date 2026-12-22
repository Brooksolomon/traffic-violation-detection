"""Synthetic unified-layout plate generator (SDD 3.11 training data source 1).

Foreign footage has foreign plates, so the recogniser is trained on synthetic plates and
evaluated on real still photos. Layout geometry below is approximate:
TODO: match colours, proportions and font to real plates and Directive 1050/2025.

Usage:
  python -m tvd.alpr.synth --out data/synth_plates --n 5000 [--font /path/Font-Bold.ttf]
Writes PNGs and labels.csv (filename,text).
"""
from __future__ import annotations

import argparse
import csv
import random
import string
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _font(path: str | None, size: int):
    for p in ([path] if path else []) + ["Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                                         "DejaVuSans-Bold.ttf"]:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def plate_text() -> str:
    return "".join(random.choices(string.ascii_uppercase, k=3)) + "".join(random.choices(string.digits, k=4))


def render(font_path: str | None) -> tuple[np.ndarray, str]:
    text = plate_text()
    img = Image.new("RGB", (520, 120), (245, 245, 245))
    d = ImageDraw.Draw(img)
    d.rectangle([2, 2, 517, 117], outline=(0, 0, 0), width=4)
    d.rectangle([6, 6, 70, 113], fill=(0, 90, 170))  # national band (approximate)
    d.text((90, 18), f"{text[:3]} {text[3:]}", font=_font(font_path, 78), fill=(10, 10, 10))
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR), text


def augment(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    j = 0.08
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = (src + np.random.uniform(-j, j, src.shape) * [w, h]).astype(np.float32)
    img = cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h),
                              borderMode=cv2.BORDER_REPLICATE)
    if random.random() < 0.7:
        k = random.choice([3, 5, 7])
        img = cv2.GaussianBlur(img, (k, k), 0)
    alpha, beta = random.uniform(0.5, 1.3), random.uniform(-40, 40)
    img = np.clip(img.astype(np.float32) * alpha + beta, 0, 255).astype(np.uint8)
    noise = np.random.normal(0, random.uniform(0, 12), img.shape)
    img = np.clip(img + noise, 0, 255).astype(np.uint8)
    scale = random.uniform(0.25, 0.8)  # simulate low pixel width
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, enc = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, random.randint(25, 90)])
    return cv2.imdecode(enc, cv2.IMREAD_COLOR)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/synth_plates")
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--font")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "labels.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["filename", "text"])
        for i in range(a.n):
            img, text = render(a.font)
            name = f"{i:06d}.png"
            cv2.imwrite(str(out / name), augment(img))
            w.writerow([name, text])
    print(f"wrote {a.n} plates to {out}")


if __name__ == "__main__":
    main()
