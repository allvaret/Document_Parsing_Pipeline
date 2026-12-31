import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from resumo import main as cli


def test_cada_execucao_grava_arquivos_datados_sem_sobrescrever(tmp_path, monkeypatch):
    horas = iter([datetime(2026, 1, 2, 10, 0, 0), datetime(2026, 1, 2, 10, 0, 1)])
    fuso = timezone(timedelta(hours=-3))

    class Relogio:
        @staticmethod
        def now():
            return next(horas).replace(tzinfo=fuso)

    result = SimpleNamespace(
        company=SimpleNamespace(name="X", name_method="teste"),
        report=SimpleNamespace(period="1T26", report_type=SimpleNamespace(value="OUTRO")),
        keypoints=(), summaries=(),
        to_dict=lambda: {"keypoints": []},
        missing_storage_keys=lambda: [],
    )
    monkeypatch.setattr(cli, "datetime", Relogio)
    monkeypatch.setattr(cli, "process_document", lambda *a, **k: (result, {"sections": []}))
    args = ["r.pdf", "--mode", "heuristic", "--out-dir", str(tmp_path)]

    assert cli.main(args) == 0
    assert cli.main(args) == 0

    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "r_20260102-100000_result.json", "r_20260102-100000_sections.json",
        "r_20260102-100001_result.json", "r_20260102-100001_sections.json",
    ]
    data = json.loads((tmp_path / "r_20260102-100000_result.json").read_text(encoding="utf-8"))
    assert data == {"generated_at": "2026-01-02T10:00:00-03:00", "keypoints": []}
