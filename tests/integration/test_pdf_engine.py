"""PDF 引擎（pypdfium2 / PDFium + pypdf）：結構損壞偵測、圖片嵌入、多執行緒安全。"""
from __future__ import annotations

import re
import threading
from pathlib import Path

import pypdf
import pytest
from PIL import Image, ImageChops

from convert_helpers import run
from universal_converter.engines import pdf_engine
from universal_converter.models.enums import DocFormat as F, ErrorCode, ValidationStatus as V
from universal_converter.models.errors import ConverterError
from universal_converter.validators.input_validator import InputValidator
from universal_converter.validators.pdf_integrity import MSG_DAMAGED


def _lost_object_pdf(samples, tmp_path: Path) -> Path:
    """xref 損壞且第 2 頁的一個內容物件遺失：PDFium 仍可開啟，但該頁內容不完整。"""
    src = samples[("pdf", "rich")]
    num = pypdf.PdfReader(src).pages[1].raw_get("/Contents").idnum   # 第 2 頁的內容串流
    data = src.read_bytes()
    data = data[: data.rindex(b"startxref")]
    data = re.sub(rb"(?<![0-9])%d 0 obj.*?endobj\s*" % num, b"", data, count=1, flags=re.S)   # 整個物件從檔案中消失
    out = tmp_path / "lost.pdf"
    out.write_bytes(data)
    return out


def test_lost_object_pdf_opens_in_pdfium_but_is_detected(samples, tmp_path):
    src = _lost_object_pdf(samples, tmp_path)
    with pdf_engine.open_document(src) as doc:      # 前提：PDFium 會自動修復並開啟，不會自己報錯
        assert len(doc) == 3
    repaired, missing = pdf_engine.structure_check(src)
    assert repaired and missing


def test_lost_object_pdf_is_invalid_input(samples, tmp_path):
    r = InputValidator().validate(_lost_object_pdf(samples, tmp_path))
    assert r.status == V.INVALID and r.error_code == ErrorCode.CORRUPTED_FILE
    assert r.message == MSG_DAMAGED


@pytest.mark.parametrize("target", [F.PNG, F.TXT, F.DOCX])
def test_lost_object_pdf_is_not_converted(samples, tmp_path, target):
    src = _lost_object_pdf(samples, tmp_path)
    with pytest.raises(ConverterError) as exc:
        run(src, tmp_path / "out", F.PDF, target)
    assert exc.value.code == ErrorCode.CORRUPTED_FILE
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("kind", ["normal", "rich", "special", "blank"])
def test_intact_pdfs_are_not_flagged(samples, kind):
    assert pdf_engine.structure_check(samples[("pdf", kind)]) == (False, [])


def test_encrypted_pdf_structure_is_not_flagged(tmp_path):
    import factory
    src = tmp_path / "enc.pdf"
    factory.make_encrypted_pdf(src)      # AES-256：pypdf 需要額外套件才能解密，但結構完好
    assert pdf_engine.structure_check(src) == (False, [])


@pytest.mark.parametrize("mode", ["RGBA", "LA", "L", "1", "P", "RGB"])
def test_image_to_pdf_keeps_pixels_and_transparency(tmp_path, mode):
    """各種色彩模式嵌入 PDF 後渲染（白底）應與 Pillow 以白底合成的結果一致。"""
    base = Image.new("RGBA", (60, 40), (0, 0, 0, 0))
    for x in range(60):
        for y in range(40):
            base.putpixel((x, y), (x * 4, y * 6, 128, 255 if x < 30 else 90))
    img = base.convert(mode) if mode != "RGBA" else base
    src = tmp_path / f"in_{mode}.png"
    img.save(src)
    [out] = run(src, tmp_path / "out", F.PNG, F.PDF)
    with pdf_engine.open_document(out) as doc:
        rendered = pdf_engine.render_to_size(doc[0], img.size)
    expected = Image.new("RGBA", img.size, "white")
    expected.alpha_composite(Image.open(src).convert("RGBA"))
    diff = max(hi for _, hi in ImageChops.difference(rendered, expected.convert("RGB")).getextrema())
    assert diff <= 3, diff


def test_concurrent_pdf_validation_and_conversion(samples, tmp_path):
    """GUI 會同時驗證新加入的檔案並轉換其他檔案；PDFium 不可同時呼叫，必須由引擎鎖序列化，不得當掉或出錯。"""
    errors: list[BaseException] = []

    def validate():
        try:
            for _ in range(10):
                assert InputValidator().validate(samples[("pdf", "rich")]).status == V.VALID
        except BaseException as exc:      # noqa: BLE001  執行緒中的錯誤收集後在主執行緒判斷
            errors.append(exc)

    def convert(i: int):
        try:
            for j in range(3):
                run(samples[("pdf", "rich")], tmp_path / f"t{i}_{j}", F.PDF, F.PNG if j % 2 else F.TXT)
        except BaseException as exc:      # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=validate) for _ in range(2)]
    threads += [threading.Thread(target=convert, args=(i,)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=300)
    assert not any(t.is_alive() for t in threads)
    assert errors == []
