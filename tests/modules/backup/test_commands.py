"""export_portfolio and import_portfolio commands."""

import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from modules.portfolio.models import Asset, Holding
from modules.valuation.models import DailyValuation

pytestmark = pytest.mark.django_db


def run(name: str, *args: str) -> str:
    out = StringIO()
    call_command(name, *args, stdout=out, stderr=out)
    return out.getvalue()


def test_export_to_stdout(portfolio: dict[str, Holding]) -> None:
    data = json.loads(run("export_portfolio"))

    assert len(data["assets"]) == 3
    assert len(data["price_points"]) == 1


def test_export_to_file_with_market_data(portfolio: dict[str, Holding], tmp_path: Path) -> None:
    target = tmp_path / "backup.json"

    out = run("export_portfolio", "--with-market-data", "-o", str(target))

    assert out == f"Exported 3 assets, 2 snapshots and 2 prices to {target}.\n"
    assert len(json.loads(target.read_text())["price_points"]) == 2


def test_import_dry_run_then_real(portfolio: dict[str, Holding], tmp_path: Path) -> None:
    target = tmp_path / "backup.json"
    run("export_portfolio", "-o", str(target))
    data = json.loads(target.read_text())
    data["assets"][0]["note"] = "from file"
    target.write_text(json.dumps(data))

    dry = run("import_portfolio", str(target), "--dry-run")
    assert "Assets: 1 updated, 2 unchanged\n" in dry
    assert dry.endswith("Dry run: nothing was saved.\n")
    assert not Asset.objects.filter(note="from file").exists()

    real = run("import_portfolio", str(target))
    assert real.endswith("download prices the file did not include.\n")
    assert Asset.objects.filter(note="from file").exists()
    assert DailyValuation.objects.exists()

    again = run("import_portfolio", str(target))
    assert again.endswith("Nothing changed: the database already matches the file.\n")


def test_import_reports_problems(portfolio: dict[str, Holding], tmp_path: Path) -> None:
    target = tmp_path / "backup.json"
    run("export_portfolio", "-o", str(target))
    data = json.loads(target.read_text())
    data["holdings"][0]["location"] = "Nowhere"
    target.write_text(json.dumps(data))
    err = StringIO()

    with pytest.raises(CommandError, match=r"Nothing imported: 1 problem\(s\)\."):
        call_command("import_portfolio", str(target), stdout=StringIO(), stderr=err)

    assert "Holdings: no location with name Nowhere." in err.getvalue()


def test_import_from_stdin(portfolio: dict[str, Holding], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", StringIO(run("export_portfolio")))

    assert run("import_portfolio", "-").endswith("matches the file.\n")
