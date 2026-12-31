from universal_converter.utils.selftest import run_selftest


def test_selftest_passes_in_dev_environment(capsys):
    assert run_selftest() == 0
    assert "SELFTEST PASSED" in capsys.readouterr().out
