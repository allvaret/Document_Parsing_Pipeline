import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from resumo import main as cli
from resumo.LLM.errors import SummaryRejectedError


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


def test_resumo_reprovado_e_gravado_com_a_marca(tmp_path, monkeypatch):
    erro = SummaryRejectedError(["motivo"], "texto reprovado")
    erro.result = SimpleNamespace(to_dict=lambda: {"keypoints": ["k"]})
    erro.payload = {"sections": []}

    def reprova(*a, **k):
        raise erro

    provider = SimpleNamespace(name="fake:x", is_available=lambda: True)
    monkeypatch.setattr(cli, "make_provider", lambda *a: provider)
    monkeypatch.setattr(cli, "process_document", reprova)

    assert cli.main(["r.pdf", "--mode", "llm", "--out-dir", str(tmp_path)]) == 1

    [arquivo] = tmp_path.glob("r_*_rejected_result.json")
    data = json.loads(arquivo.read_text(encoding="utf-8"))
    assert data["status"] == "rejected"
    assert data["keypoints"] == ["k"]
    assert data["rejection"]["problems"] == ["motivo"]
    assert data["rejection"]["text"] == "texto reprovado"
