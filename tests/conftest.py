import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))

# 測試直接啟動的子程式（例如以 LibreOffice 內建的 python.exe 產生加密樣本）不寫 .pyc，
# 避免在 vendor/LibreOffice 中留下快取檔後被打包進發佈資料夾。只影響子程式，pytest 本身照常。
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

import factory  # noqa: E402

from universal_converter.engines.libreoffice_engine import LibreOfficeEngine  # noqa: E402
from universal_converter.utils.environment import find_libreoffice  # noqa: E402


@pytest.fixture(scope="session")
def samples(tmp_path_factory) -> dict:
    return factory.build_samples(tmp_path_factory.mktemp("samples"))


@pytest.fixture(scope="session")
def soffice() -> Path:
    path = find_libreoffice()
    if path is None:
        pytest.skip("LibreOffice 不可用")
    return path


@pytest.fixture(scope="session")
def lo_samples(tmp_path_factory, samples, soffice) -> dict:
    return factory.build_libreoffice_samples(tmp_path_factory.mktemp("lo_samples"), soffice, samples)


@pytest.fixture(scope="session")
def lo_engine(soffice, tmp_path_factory):
    eng = LibreOfficeEngine(soffice, pool_size=2, work_root=tmp_path_factory.mktemp("lo_engine"))
    yield eng
    eng.close()
