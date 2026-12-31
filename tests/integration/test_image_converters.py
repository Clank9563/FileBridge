"""圖片轉換整合測試：實際轉換真實圖片，重新解碼並逐像素比對。

這些測試是 conversion_matrix.VERIFIED 中圖片相關組合的測試依據。
"""
import pytest
from PIL import Image

import factory
from convert_helpers import is_uniform, mean_diff, run
from pdf_tools import image_matrices, open_pdf, page_size
from universal_converter.converters.image_converter import MAX_PDF_PAGE_PT, MSG_ANIMATED, flatten_on_white
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError

PIL_NAME = {F.PNG: "PNG", F.JPG: "JPEG", F.WEBP: "WEBP"}
EXIF_DATETIME = 0x0132
EXIF_ORIENTATION = 0x0112


def decoded(path) -> Image.Image:
    with Image.open(path) as img:
        img.load()
        copy = img.copy()
        copy.format = img.format  # copy() 不保留來源格式
        return copy


def render_pdf_page(path) -> Image.Image:
    """取出唯一一頁中唯一的圖片（以 pypdf 解碼，不經過產品使用的 PDFium），
    並確認它以 96 DPI（圖片轉 PDF 的預設）鋪滿整頁：使用者看到的就是這張圖片的原始像素。"""
    pages = open_pdf(path).pages
    assert len(pages) == 1
    [embedded] = pages[0].images
    img = embedded.image
    w, h = page_size(pages[0])
    assert abs(w - img.width * 72 / 96) < 0.5 and abs(h - img.height * 72 / 96) < 0.5
    [m] = image_matrices(pages[0])
    assert all(abs(a - b) < 0.01 for a, b in zip(m, (w, 0, 0, h, 0, 0))), m
    return as_rgb_on_white(img)


def as_rgb_on_white(img: Image.Image) -> Image.Image:
    return flatten_on_white(img) if "A" in img.getbands() or "transparency" in img.info else img.convert("RGB")


# ── 一般圖片互轉 ──

class TestImageToImage:
    @pytest.mark.parametrize("source, target", [
        (F.PNG, F.WEBP), (F.WEBP, F.PNG), (F.JPG, F.PNG), (F.JPG, F.WEBP),
    ])
    def test_lossless_targets_are_pixel_identical(self, samples, tmp_path, source, target):
        src = samples[(source.value, "rich")]
        [out] = run(src, tmp_path, source, target)
        a, b = decoded(src), decoded(out)
        assert b.format == PIL_NAME[target]
        assert b.size == a.size
        assert b.convert("RGBA").tobytes() == a.convert("RGBA").tobytes()

    @pytest.mark.parametrize("source", [F.PNG, F.WEBP])
    def test_to_jpg_flattens_transparency_on_white(self, samples, tmp_path, source):
        src = samples[(source.value, "rich")]
        [out] = run(src, tmp_path, source, F.JPG)
        a, b = decoded(src), decoded(out)
        assert b.format == "JPEG" and b.mode == "RGB"
        assert mean_diff(flatten_on_white(a), b) < 2.0
        # 第 0 欄 alpha = 0（完全透明），應變成白色
        assert all(c > 245 for c in b.getpixel((0, 240)))

    @pytest.mark.parametrize("source, target", [
        (F.PNG, F.JPG), (F.PNG, F.WEBP), (F.JPG, F.PNG), (F.JPG, F.WEBP), (F.WEBP, F.PNG), (F.WEBP, F.JPG),
    ])
    @pytest.mark.parametrize("kind", ["normal", "blank"])
    def test_simple_images(self, samples, tmp_path, source, target, kind):
        src = samples[(source.value, kind)]
        [out] = run(src, tmp_path, source, target)
        a, b = decoded(src), decoded(out)
        assert b.size == a.size
        assert mean_diff(as_rgb_on_white(a), as_rgb_on_white(b)) < 2.0

    def test_source_unchanged_and_no_extra_files(self, samples, tmp_path):
        src = tmp_path / "中文 圖片 #1.png"
        src.write_bytes(samples[("png", "rich")].read_bytes())
        before = src.read_bytes()
        [out] = run(src, tmp_path / "out", F.PNG, F.JPG)
        assert src.read_bytes() == before
        assert out.name == "中文 圖片 #1.jpg"
        assert list((tmp_path / "out").iterdir()) == [out]


# ── 色彩模式邊界情況 ──

def _gradient(mode: str, size=(64, 32)) -> Image.Image:
    img = Image.linear_gradient("L").resize(size)
    return img if mode == "L" else img.convert(mode)


def _make_mode_sample(path, kind: str) -> Image.Image:
    """產生特殊色彩模式的圖片並回傳「正確的 RGB（白底）參考圖」。"""
    if kind == "palette_transparent":
        img = Image.new("P", (64, 32), 0)
        img.putpalette([255, 0, 0, 0, 0, 255] + [0] * 762)
        img.paste(1, (32, 0, 64, 32))
        img.info["transparency"] = 0  # 左半透明，右半藍色
        img.save(path, "PNG", transparency=0)
        ref = Image.new("RGB", (64, 32), "white")
        ref.paste((0, 0, 255), (32, 0, 64, 32))
        return ref
    if kind == "gray_alpha":
        img = Image.merge("LA", (_gradient("L"), Image.new("L", (64, 32), 128)))
        img.save(path, "PNG")
        return flatten_on_white(img)
    if kind == "bilevel":
        img = _gradient("L").point(lambda v: 255 if v > 127 else 0).convert("1")
        img.save(path, "PNG")
        return img.convert("RGB")
    if kind == "gray16":
        img = Image.new("I;16", (64, 32))
        img.putdata([x * 1024 for _ in range(32) for x in range(64)])  # 0 ~ 64512 的水平漸層
        img.save(path, "PNG")
        return Image.frombytes("L", (64, 32), bytes((x * 1024) >> 8 for _ in range(32) for x in range(64))).convert("RGB")
    if kind == "cmyk":
        img = Image.new("CMYK", (64, 32), (0, 255, 255, 0))  # 紅色
        img.save(path, "JPEG", quality=95)
        return decoded(path).convert("RGB")
    if kind == "gray_jpg":
        _gradient("L").save(path, "JPEG", quality=95)
        return decoded(path).convert("RGB")
    raise ValueError(kind)


MODE_CASES = [
    ("palette_transparent", F.PNG), ("gray_alpha", F.PNG), ("bilevel", F.PNG), ("gray16", F.PNG),
    ("cmyk", F.JPG), ("gray_jpg", F.JPG),
]


@pytest.mark.parametrize("kind, source, target", [
    (k, s, t) for k, s in MODE_CASES for t in (F.PNG, F.JPG, F.WEBP, F.PDF) if t != s
])
def test_color_modes_convert_correctly(tmp_path, kind, source, target):
    src = tmp_path / f"{kind}.{source.value}"
    ref = _make_mode_sample(src, kind)
    [out] = run(src, tmp_path / "out", source, target)
    result = render_pdf_page(out) if target == F.PDF else as_rgb_on_white(decoded(out))
    assert result.size == ref.size
    assert mean_diff(ref, result) < 3.0, kind
    assert not is_uniform(result) or is_uniform(ref)


def test_16bit_gray_is_not_clipped_to_white(tmp_path):
    """Pillow 直接轉換 16 位元灰階會截斷成幾乎全白；必須等比例縮放。"""
    src = tmp_path / "g16.png"
    _make_mode_sample(src, "gray16")
    [out] = run(src, tmp_path / "out", F.PNG, F.JPG)
    img = decoded(out).convert("L")
    assert img.getpixel((0, 16)) < 10
    assert 110 < img.getpixel((32, 16)) < 146  # 32*1024/256 = 128
    assert img.getpixel((63, 16)) > 240


# ── EXIF ──

def _jpg_with_exif(path, orientation: int = 1, size=(40, 20)):
    img = Image.new("RGB", size, (200, 0, 0))
    img.paste((0, 0, 200), (0, 0, size[0] // 2, size[1]))  # 左半藍、右半紅
    exif = Image.Exif()
    exif[EXIF_DATETIME] = "2026:01:02 03:04:05"
    exif[EXIF_ORIENTATION] = orientation
    img.save(path, "JPEG", quality=95, exif=exif)


@pytest.mark.parametrize("target", [F.PNG, F.WEBP])
def test_exif_orientation_applied_and_metadata_kept(tmp_path, target):
    src = tmp_path / "rot.jpg"
    _jpg_with_exif(src, orientation=6)  # 需順時針旋轉 90 度才是正確方向
    [out] = run(src, tmp_path / "out", F.JPG, target)
    img = decoded(out)
    assert img.size == (20, 40)
    exif = img.getexif()
    assert exif.get(EXIF_DATETIME) == "2026:01:02 03:04:05"
    assert exif.get(EXIF_ORIENTATION, 1) == 1, "已套用旋轉，不可再保留原方向標記"
    # 順時針旋轉後，原本左半的藍色會在上方
    r, g, b = img.convert("RGB").getpixel((10, 5))
    assert b > 150 and r < 80


def test_exif_orientation_applied_to_pdf(tmp_path):
    src = tmp_path / "rot.jpg"
    _jpg_with_exif(src, orientation=6)
    [out] = run(src, tmp_path / "out", F.JPG, F.PDF)
    w, h = page_size(open_pdf(out).pages[0])
    assert w < h


# ── 圖片 → PDF ──

class TestImageToPdf:
    @pytest.mark.parametrize("source", [F.PNG, F.JPG, F.WEBP])
    @pytest.mark.parametrize("kind", ["normal", "rich"])
    def test_page_matches_image(self, samples, tmp_path, source, kind):
        src = samples[(source.value, kind)]
        [out] = run(src, tmp_path, source, F.PDF)
        a = decoded(src)
        page = render_pdf_page(out)
        assert page.size == a.size
        assert mean_diff(as_rgb_on_white(a), page) < 3.0

    def test_jpg_embedded_without_recompression(self, samples, tmp_path):
        src = samples[("jpg", "rich")]
        [out] = run(src, tmp_path, F.JPG, F.PDF)
        [embedded] = open_pdf(out).pages[0].images
        assert embedded.data == src.read_bytes()

    def test_page_size_follows_dpi(self, tmp_path):
        src = tmp_path / "dpi.png"
        Image.new("RGB", (600, 300), "red").save(src, "PNG", dpi=(300, 300))
        [out] = run(src, tmp_path / "out", F.PNG, F.PDF)
        w, h = page_size(open_pdf(out).pages[0])
        assert abs(w - 144) < 0.5 and abs(h - 72) < 0.5  # 2 x 1 英吋

    def test_very_wide_image_page_within_pdf_limit(self, tmp_path):
        src = tmp_path / "wide.png"
        Image.new("1", (30000, 10), 1).save(src, "PNG")
        [out] = run(src, tmp_path / "out", F.PNG, F.PDF)
        assert page_size(open_pdf(out).pages[0])[0] <= MAX_PDF_PAGE_PT + 0.01


# ── 拒絕情境 ──

@pytest.mark.parametrize("target", [F.PNG, F.JPG, F.PDF])
def test_animated_image_is_refused(tmp_path, target):
    src = tmp_path / "anim.webp"
    factory.make_animated_webp(src)
    with pytest.raises(ConverterError) as exc:
        run(src, tmp_path / "out", F.WEBP, target)
    assert exc.value.code == ErrorCode.CONVERSION_FAILED
    assert exc.value.user_message == MSG_ANIMATED
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("ext, source, target", [
    ("png", F.PNG, F.JPG), ("jpg", F.JPG, F.PNG), ("webp", F.WEBP, F.PDF),
])
def test_corrupted_image_is_rejected(samples, tmp_path, ext, source, target):
    with pytest.raises(ConverterError) as exc:
        run(samples[(ext, "corrupted")], tmp_path / "out", source, target)
    assert exc.value.code == ErrorCode.CORRUPTED_FILE


def test_oversized_image_is_rejected(tmp_path):
    src = tmp_path / "huge.png"
    factory.make_huge_dimension_png(src)
    with pytest.raises(ConverterError) as exc:
        run(src, tmp_path / "out", F.PNG, F.JPG)
    assert exc.value.code == ErrorCode.INVALID_FILE

