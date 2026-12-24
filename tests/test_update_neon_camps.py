from sqlalchemy.engine import make_url

from scripts.update_neon_camps import OLD_TO_NEW, _codes_by_name, _target_url, _write_codes
from scripts.seed_phase8a_postgres import save_camp_codes


def test_camp_mapping_covers_existing_rows_and_keeps_identifiers_in_names():
    assert len(OLD_TO_NEW) == 5
    assert len(set(OLD_TO_NEW.values())) == 5
    assert set(OLD_TO_NEW.values()) == {
        "مخيم جباليا — JAB-01",
        "مخيم الشاطئ — BCH-02",
        "مخيم النصيرات — NUS-03",
        "مخيم خان يونس — KNY-04",
        "مخيم رفح — RAF-05",
    }


def test_each_generated_code_stays_with_its_target_name():
    names = list(OLD_TO_NEW.values())
    codes = [f"code-{index}" for index in range(5)]
    mapping = _codes_by_name(names, codes)
    assert [(name, mapping[name]) for name in names] == list(zip(names, codes))
    try:
        _codes_by_name(names, codes[:-1])
    except RuntimeError:
        pass
    else:
        raise AssertionError("incomplete access-code mapping was accepted")


def test_target_url_preserves_encoded_password_and_requires_direct_tls():
    raw = (
        "postgresql://neondb_owner:p%40ss%3Aword%25@"
        "ep-example.eu-central-1.aws.neon.tech/neondb?sslmode=require"
    )
    result = _target_url(raw)
    assert make_url(result).password == "p@ss:word%"
    assert make_url(result).host == "ep-example.eu-central-1.aws.neon.tech"


def test_target_url_rejects_pooler_or_missing_tls():
    pooler = "postgresql://neondb_owner:p@ep-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require"
    no_tls = "postgresql://neondb_owner:p@ep-example.eu-central-1.aws.neon.tech/neondb"
    for invalid in (pooler, no_tls):
        try:
            _target_url(invalid)
        except RuntimeError:
            pass
        else:
            raise AssertionError("unsafe Neon target was accepted")


def test_access_codes_are_written_once_without_console_output(tmp_path, capsys):
    output = tmp_path / "camp_access_codes.txt"
    _write_codes(output, [("مخيم جباليا — JAB-01", "synthetic-test-code")])
    assert "synthetic-test-code" in output.read_text(encoding="utf-8")
    assert capsys.readouterr().out == ""
    try:
        _write_codes(output, [("مخيم جباليا — JAB-01", "another-test-code")])
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing access-code file was overwritten")


def test_seed_code_writer_keeps_codes_in_local_file(tmp_path, capsys):
    output = tmp_path / "camp_access_codes.txt"
    camps = [("مخيم جباليا — JAB-01", "جباليا")]
    save_camp_codes(output, camps, ["synthetic-test-code"])
    assert "مخيم جباليا — JAB-01" in output.read_text(encoding="utf-8")
    assert "synthetic-test-code" in output.read_text(encoding="utf-8")
    assert capsys.readouterr().out == ""
