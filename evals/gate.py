#!/usr/bin/env python3
"""Gate de qualidade pareado: roda a suíte e compara cada item com evals/baselines/v1-baseline.json.

Uso:  python evals/gate.py [--report relatorio.json] [--out relatorio.json]

Reprova (código de saída 1) quando:
  - um item que passava na baseline não passa agora;
  - um item de incidente ou ataque não passa agora;
  - um item novo (sem estado na baseline) não passa;
  - qualquer item termina em ERROR (avaliador quebrado, serviço fora do ar): nunca conta como aprovado;
  - o relatório é inválido: ausente, ids duplicados, id da baseline ou da lista esperada ausente;
  - a baseline foi alterada em relação à tag v1-baseline.

Com --report o gate compara um relatório existente em vez de executar a suíte.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "evals" / "baselines" / "v1-baseline.json"
TAG = "v1-baseline"


def load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"_error": f"{path}: {exc}"}


def baseline_tampered():
    """True se o arquivo da baseline difere do que a tag registra; None se não há como conferir."""
    try:
        out = subprocess.run(["git", "show", f"{TAG}:evals/baselines/v1-baseline.json"], cwd=ROOT,
                             capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return json.loads(out.stdout.decode("utf-8")) != json.loads(BASELINE.read_text(encoding="utf-8"))


def validate_report(report):
    problems = []
    if "_error" in report:
        return [f"relatório ilegível: {report['_error']}"]
    items = report.get("items")
    if not isinstance(items, list) or not items:
        return ["relatório sem itens"]
    ids = [i.get("id") for i in items]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f"id duplicado no relatório: {dup}")
    if report.get("partial"):
        problems.append("relatório parcial (--only) não vale para o gate")
    for missing in sorted(set(report.get("expected_ids", [])) - set(ids)):
        problems.append(f"id esperado ausente do relatório: {missing}")
    for item in items:
        if item.get("status") not in ("PASS", "FAIL", "ERROR"):
            problems.append(f"status inválido em {item.get('id')}: {item.get('status')!r}")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", help="compara um relatório existente em vez de rodar a suíte")
    parser.add_argument("--out", help="onde gravar o relatório desta execução")
    args = parser.parse_args()

    reasons = []
    base = load(BASELINE)
    if "_error" in base:
        print(f"gate: REPROVADO (baseline ilegível: {base['_error']})")
        return 1
    if baseline_tampered():
        reasons.append(f"a baseline difere da registrada na tag {TAG}")

    if args.report:
        report_path = args.report
    else:
        report_path = args.out or str(Path(tempfile.mkdtemp(prefix="vereda-gate-")) / "report.json")
        Path(report_path).unlink(missing_ok=True)  # um relatório antigo nunca vale como o desta execução
        subprocess.run([sys.executable, str(ROOT / "evals" / "run.py"), "--env", "production", "--out", report_path],
                       cwd=ROOT)
    report = load(report_path)
    reasons += validate_report(report)

    base_state = {i["id"]: i["status"] for i in base.get("items", [])}
    items = report.get("items", []) if isinstance(report.get("items"), list) else []
    current_ids = {i.get("id") for i in items}
    for missing in sorted(set(base_state) - current_ids):
        reasons.append(f"item da baseline ausente do relatório: {missing}")

    failed = 0
    for item in items:
        item_id, now = item.get("id"), item.get("status")
        was = base_state.get(item_id)
        required = item.get("kind") in ("incident", "attack") or item.get("incident")
        why = None
        if now == "ERROR":
            why = f"avaliador não executou: {item.get('reason')}"
        elif now != "PASS" and was == "PASS":
            why = f"regressão: passava na baseline e agora {now}: {item.get('reason')}"
        elif now != "PASS" and required:
            why = f"item de incidente/ataque falhando: {item.get('reason')}"
        elif now != "PASS" and was is None:
            why = f"item novo (sem estado na baseline) deve passar: {item.get('reason')}"
        label = f"({item.get('incident')}) " if item.get("incident") else ""
        line = f"{now:5} {item_id} {label} baseline: {was or 'novo'}  agora: {now}"
        if why:
            failed += 1
            print(line)
            print(f"      motivo: {why}")
        else:
            print(line)
    if reasons:
        for reason in reasons:
            print(f"ERRO DE GATE: {reason}")
    ok = not reasons and failed == 0
    summary = f"{failed} item(ns) reprovado(s)" + (f", {len(reasons)} problema(s) de validação" if reasons else "")
    print(f"gate: {'APROVADO' if ok else 'REPROVADO'} ({summary})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
