"""HTML / Markdown 轉換的資源載入安全。

已實測：LibreOffice 轉換 HTML 時會自動連網下載 CSS、背景圖與圖片，並嵌入 file:/// 指向的本機圖片。
本檔以本機 HTTP 伺服器記錄請求，確認經過 sanitize_html 後「零請求」，且本機檔案不會被嵌入輸出。
"""
from __future__ import annotations

import http.server
import threading

import docx
import pytest
from PIL import Image

from convert_helpers import run
from pdf_tools import total_images
from universal_converter.converters.text_converter import sanitize_html
from universal_converter.models.enums import DocFormat as F

DATA_PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAIAAAACUFjqAAAAEklEQVR4nGP4z8CAB+GTG8HSALfKY52fTcuYAAAAAElFTkSuQmCC")


@pytest.fixture(scope="module")
def server():
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            hits.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", hits
    srv.shutdown()


def evil_html(base: str, local_image_uri: str) -> str:
    return f"""<html><head><link rel="stylesheet" href="{base}/a.css">
<style>@import url({base}/b.css); body {{ background: url({base}/c.png) }}</style>
<base href="{base}/"><meta http-equiv="refresh" content="0;url={base}/r"></head>
<body background="{base}/d.png"><h1 onclick="x()">安全測試</h1><p style="background:url({base}/e.png)">文字</p>
<img src="{base}/f.png"><img srcset="{base}/g.png 2x" src="{DATA_PNG}"><img src="relative.png">
<img src="{local_image_uri}"><object data="{base}/h"></object><embed src="{base}/i"><iframe src="{base}/j"></iframe>
<video poster="{base}/k.png"></video><svg><image href="{base}/l.png"/></svg>
<table background="{base}/m.png"><tr><td background="{base}/n.png">格</td></tr></table>
<input type="image" src="{base}/o.png"><a href="javascript:alert(1)">壞連結</a> <a href="https://example.com/">好連結</a>
<!--[if IE]><link href="{base}/p.css"><![endif]--><script src="{base}/q.js"></script></body></html>"""


@pytest.fixture
def sources(tmp_path, server):
    base, _ = server
    secret = tmp_path / "secret.png"
    Image.new("RGB", (30, 30), (0, 255, 0)).save(secret)
    html = tmp_path / "evil.html"
    html.write_text(evil_html(base, secret.as_uri()), encoding="utf-8")
    md = tmp_path / "evil.md"
    md.write_text(f'# 安全測試\n\n<img src="{base}/md.png">\n\n![x]({base}/md2.png)\n\n'
                  f'<img src="{secret.as_uri()}">\n\n文字\n', encoding="utf-8")
    return {F.HTML: html, F.MD: md}


def test_sanitizer_removes_every_resource_reference(server, tmp_path):
    base, _ = server
    body, title = sanitize_html(evil_html(base, (tmp_path / "s.png").as_uri()))
    assert base not in body and "file:" not in body and "relative.png" not in body
    for bad in ("<script", "<style", "<link", "<iframe", "<object", "<embed", "<svg", "<video", "<input",
                "<base", "<meta", "onclick", "style=", "background=", "srcset", "javascript:", "[if IE]"):
        assert bad not in body, bad
    assert body.count("<img") == 1 and DATA_PNG in body        # 只保留內嵌圖片
    assert 'href="https://example.com/"' in body
    for text in ("安全測試", "文字", "格", "壞連結", "好連結"):
        assert text in body


@pytest.mark.requires_libreoffice
def test_libreoffice_fetches_resources_without_sanitizing(soffice, lo_engine, server, sources):
    """基準：證明清理是必要的。若此測試失敗，代表 LibreOffice 行為改變，需重新評估。"""
    _, hits = server
    before = len(hits)
    out = lo_engine.convert(sources[F.HTML], "pdf", "pdf", 120)
    lo_engine.discard(out)
    assert len(hits) > before


@pytest.mark.requires_libreoffice
@pytest.mark.parametrize("pair", [(F.HTML, F.PDF), (F.HTML, F.DOCX), (F.HTML, F.TXT), (F.HTML, F.MD),
                                  (F.MD, F.PDF), (F.MD, F.DOCX), (F.MD, F.TXT), (F.MD, F.HTML)],
                         ids=lambda p: f"{p[0].value}-{p[1].value}")
def test_no_network_requests_and_no_local_files_embedded(soffice, server, sources, tmp_path, pair):
    source, target = pair
    _, hits = server
    before = len(hits)
    out = run(sources[source], tmp_path / "out", source, target)[0]
    assert hits[before:] == []
    expected_images = 1 if source == F.HTML else 0      # 只有 HTML 中的 data: 圖片
    if target == F.PDF:
        assert total_images(out) == expected_images
    elif target == F.DOCX:
        assert len(docx.Document(str(out)).inline_shapes) == expected_images
    else:
        text = out.read_text(encoding="utf-8-sig")
        assert "secret.png" not in text and "127.0.0.1" not in text
