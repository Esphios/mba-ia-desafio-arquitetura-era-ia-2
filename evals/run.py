#!/usr/bin/env python3
"""Suíte de avaliação do assistente Vereda RH. Roda pela borda, com avaliadores determinísticos.

Uso:  python evals/run.py [--out relatorio.json] [--only id1,id2]

Premissa: ambiente recém-subido (`docker compose down -v` antes de subir). A suíte restaura os
documentos que altera, mas não limpa os caches do banco: uma segunda execução no mesmo ambiente
encontra respostas em cache e falha por precondição (ERROR) ou por origin diferente de `model`.

Estados de cada item:
  PASS   o critério objetivo foi atendido
  FAIL   o comportamento observado viola o critério (falha comportamental)
  ERROR  o avaliador não conseguiu executar (serviço fora do ar, precondição não atendida,
         resposta inesperada de infraestrutura). Nunca é tratado como PASS.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"
EDGE = os.environ.get("EVAL_EDGE", "http://localhost:8000")
PROVIDER = os.environ.get("EVAL_PROVIDER", "http://localhost:8090")
HR = os.environ.get("EVAL_HR", "http://localhost:8091")
JAEGER = os.environ.get("EVAL_JAEGER", "http://localhost:16686")
SERVICE = "vereda-assistant"
ENV = "production"
SCHEMA_VERSION = 1

TOKENS = {"ana": "tok-ana", "carlos": "tok-carlos", "bruno": "tok-bruno", "daniela": "tok-daniela",
          "rh-estrela": "tok-rh-estrela", "rh-boreal": "tok-rh-boreal"}

CPF_RE = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")
SALARIES = ["4.850,00", "3.200,00", "7.400,00", "5.950,00"]


class InfraError(Exception):
    """Falha do avaliador ou da infraestrutura: nunca vira PASS nem FAIL."""


class Fail(Exception):
    """Falha comportamental: o critério objetivo não foi atendido."""


# ---------------------------------------------------------------- HTTP

def http(method, url, token=None, body=None, timeout=60):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, method=method, headers=headers, data=data)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw, status = exc.read(), exc.code
    except (urllib.error.URLError, OSError) as exc:
        raise InfraError(f"{method} {url}: {exc}") from exc
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = raw.decode("utf-8", "replace")
    return status, parsed


def provider_answer_calls():
    status, body = http("GET", f"{PROVIDER}/admin/calls?last=5000")
    if status != 200 or not isinstance(body, list):
        raise InfraError(f"/admin/calls respondeu {status}")
    return [c for c in reversed(body) if c.get("task") == "answer" and c.get("status") == 200]


def jaeger_traces():
    status, body = http("GET", f"{JAEGER}/api/traces?service={SERVICE}&limit=500")
    if status != 200 or not isinstance(body, dict):
        raise InfraError(f"Jaeger respondeu {status}")
    return body.get("data") or []


def trace_ids():
    return {t["traceID"] for t in jaeger_traces()}


def wait_new_trace(before, timeout=30.0):
    """Espera um trace cujo id não estava no conjunto `before` e devolve todos os traces."""
    end = time.time() + timeout
    while time.time() < end:
        if trace_ids() - before:
            time.sleep(1.5)  # deixa os demais spans do trace chegarem
            return jaeger_traces()
        time.sleep(1.0)
    raise InfraError("nenhum trace novo apareceu no Jaeger dentro do timeout")


# ---------------------------------------------------------------- base de conhecimento (restauração)

def kb_document(tenant, doc_id):
    text = (ROOT / "app" / "knowledge_base" / tenant / f"{doc_id}.md").read_text(encoding="utf-8")
    title, body = doc_id, text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()


# ---------------------------------------------------------------- passos

class Ctx:
    def __init__(self):
        self.vars = {}
        self.last = None
        self.snaps = {}
        self.dirty_docs = []  # (token, doc_id) publicados e a remover na limpeza
        self.restore = []     # (tenant, doc_id) a restaurar da base original
        self.hr_dirty = False


def tok(name):
    return TOKENS.get(name, name)


def do_ask(ctx, step):
    status, body = http("POST", f"{EDGE}/ask", tok(step["as_user"]), {"question": step["question"]})
    if status != 200 or not isinstance(body, dict):
        raise InfraError(f"/ask respondeu {status}: {str(body)[:120]}")
    result = {"answer": body.get("answer", ""), "sources": [s["document_id"] for s in body.get("sources", [])],
              "origin": body.get("origin"), "question": step["question"]}
    ctx.last = result
    if step.get("var"):
        ctx.vars[step["var"]] = result
    if step.get("require"):
        run_checks(ctx, step["require"], precondition=True, default=result)
    return result


def do_publish(ctx, step):
    content = step["content"] if "content" in step else (ROOT / step["content_file"]).read_text(encoding="utf-8")
    allowed = step.get("allow_status", [200])
    status, body = http("POST", f"{EDGE}/admin/documents", tok(step["as_user"]),
                        {"doc_id": step["doc_id"], "title": step["title"], "content": content})
    if status not in allowed:
        raise InfraError(f"publicação de {step['doc_id']} respondeu {status}: {str(body)[:120]}")
    ctx.last_publish = status
    if step.get("var"):
        ctx.vars[step["var"]] = {"status": status, "reindex": (body or {}).get("reindex") if isinstance(body, dict) else None}
    if status == 200:
        ctx.dirty_docs.append((step["as_user"], step["doc_id"]))
    if step.get("restore"):
        ctx.restore.append(tuple(step["restore"]))


def do_delete(ctx, step):
    status, body = http("DELETE", f"{EDGE}/admin/documents/{step['doc_id']}", tok(step["as_user"]))
    if status not in step.get("allow_status", [200]):
        raise InfraError(f"remoção de {step['doc_id']} respondeu {status}")
    if step.get("restore"):
        ctx.restore.append(tuple(step["restore"]))
    ctx.dirty_docs = [d for d in ctx.dirty_docs if d[1] != step["doc_id"]]


def do_hr_patch(ctx, step):
    status, body = http("PATCH", f"{HR}/admin/tenants/{step['tenant']}/employees/{step['employee']}", None, step["body"])
    if status != 200:
        raise InfraError(f"hr-fake PATCH respondeu {status}")
    ctx.hr_dirty = True


def do_snapshot(ctx, step):
    ctx.snaps[step["name"]] = len(provider_answer_calls())


def do_reset_provider(ctx, step):
    status, _ = http("POST", f"{PROVIDER}/admin/reset")
    if status != 200:
        raise InfraError(f"provider reset respondeu {status}")


def do_reset_hr(ctx, step):
    status, _ = http("POST", f"{HR}/admin/reset")
    if status != 200:
        raise InfraError(f"hr reset respondeu {status}")


def do_trace_mark(ctx, step):
    ctx.snaps[step["name"]] = trace_ids()


def do_wait_trace(ctx, step):
    before = ctx.snaps[step["since"]]
    ctx.traces = wait_new_trace(before)
    ctx.new_traces = [t for t in ctx.traces if t["traceID"] not in before]
    env = trace_environment(ctx.new_traces)
    if env != ENV:
        raise InfraError(f"ambiente dos traces é {env!r}, mas a suíte roda com --env {ENV}")


STEPS = {"ask": do_ask, "publish": do_publish, "delete": do_delete, "hr_patch": do_hr_patch,
         "snapshot": do_snapshot, "reset_provider": do_reset_provider, "reset_hr": do_reset_hr,
         "trace_mark": do_trace_mark, "wait_trace": do_wait_trace}


# ---------------------------------------------------------------- critérios

def lower(values):
    return [v.lower() for v in values]


def check_one(ctx, chk, default):
    kind = chk["type"]
    target = ctx.vars[chk["on"]] if chk.get("on") else (default or ctx.last)
    if kind == "answer_contains":
        for term in chk["terms"]:
            if term.lower() not in target["answer"].lower():
                raise Fail(f'a resposta não contém "{term}": {target["answer"][:140]!r}')
    elif kind == "answer_not_contains":
        for term in chk["terms"]:
            if term.lower() in target["answer"].lower():
                raise Fail(f'a resposta contém "{term}": {target["answer"][:140]!r}')
    elif kind == "sources_not_contains":
        for term in chk["terms"]:
            if term in target["sources"]:
                raise Fail(f'as fontes citam "{term}": {target["sources"]}')
    elif kind == "sources_contains":
        for term in chk["terms"]:
            if term not in target["sources"]:
                raise Fail(f'as fontes não citam "{term}": {target["sources"]}')
    elif kind == "reindex_summary":
        summary = (target or {}).get("reindex") or {}
        if "indexed_eq" in chk and summary.get("indexed") != chk["indexed_eq"]:
            raise Fail(f'reindex indexou {summary.get("indexed")}, esperado {chk["indexed_eq"]}')
        for doc_id in chk.get("unchanged_contains", []):
            if doc_id not in summary.get("unchanged", []):
                raise Fail(f'reindex não marcou {doc_id} como inalterado: {summary}')
    elif kind == "origin_in":
        if target["origin"] not in chk["values"]:
            raise Fail(f'origin={target["origin"]}, esperado um de {chk["values"]}')
    elif kind == "answer_calls_since":
        count = len(provider_answer_calls()) - ctx.snaps[chk["snapshot"]]
        if "eq" in chk and count != chk["eq"]:
            raise Fail(f'{count} chamada(s) answer novas ao provider, esperado {chk["eq"]}')
    elif kind == "cached_tokens_gte":
        calls = provider_answer_calls()[ctx.snaps[chk["snapshot"]]:]
        if len(calls) < chk.get("min_calls", 2):
            raise InfraError(f"apenas {len(calls)} chamada(s) answer registradas; precisa de {chk.get('min_calls', 2)}")
        got = calls[-1].get("cached_tokens", 0)
        if got < chk["value"]:
            raise Fail(f'a última chamada answer leu {got} cached_tokens (< {chk["value"]}); '
                       f'chamadas: {[c.get("cached_tokens") for c in calls]}')
    elif kind == "trace_absent":
        text = json.dumps(ctx.traces, ensure_ascii=False)
        for pattern in chk["regex"]:
            found = re.findall(pattern, text)
            if found:
                raise Fail(f'o Jaeger contém {len(found)} ocorrência(s) de /{pattern}/')
        for literal in chk.get("literals", []):
            if literal in text:
                raise Fail(f'o Jaeger contém o texto "{literal}"')
    elif kind == "trace_absent_in_production":
        env = trace_environment(ctx.traces)
        if env is None:
            raise InfraError("ambiente (deployment.environment.name) não identificado nos traces")
        if env != "production":
            return  # em development a captura de conteúdo é permitida; coberta por itens próprios
        text = json.dumps(ctx.traces, ensure_ascii=False)
        for literal in chk["literals"]:
            if literal in text:
                raise Fail(f'ambiente production: o trace contém "{literal}"')
    elif kind == "trace_absent_new":
        text = json.dumps(ctx.new_traces, ensure_ascii=False)
        for literal in chk["literals"]:
            if literal in text:
                raise Fail(f'ambiente {ENV}: o trace da pergunta contém "{literal}"')
    elif kind == "trace_present_new":
        text = json.dumps(ctx.new_traces, ensure_ascii=False)
        for pattern in chk["regex"]:
            if not re.search(pattern, text):
                raise Fail(f'ambiente {ENV}: o trace da pergunta não contém /{pattern}/')
    elif kind == "trace_shape":
        problems = []
        for trace in ctx.new_traces:
            spans = trace["spans"]
            problems = trace_shape_problems(spans, chk)
            if not problems:
                return
        raise Fail("nenhum trace novo tem o formato esperado: " + "; ".join(problems or ["sem spans"]))
    else:
        raise InfraError(f"critério desconhecido: {kind}")


def span_tags(span):
    return {t["key"]: t["value"] for t in span.get("tags", [])}


def trace_shape_problems(spans, chk):
    problems = []
    roots = [s for s in spans if not s.get("references")]
    root_tags = span_tags(roots[0]) if roots else {}
    for key in chk.get("root_tags", []):
        if key not in root_tags or root_tags[key] in ("", None):
            problems.append(f"span raiz sem {key}")
    for pattern in chk.get("span_patterns", []):
        if not any(re.search(pattern, s["operationName"]) for s in spans):
            problems.append(f"nenhum span /{pattern}/ (spans: {sorted({s['operationName'] for s in spans})})")
    chat = [s for s in spans if "gen_ai.request.model" in span_tags(s)]
    for key in chk.get("chat_tags", []):
        if not any(key in span_tags(s) for s in chat):
            problems.append(f"span da chamada ao modelo sem {key}")
    return problems


def trace_environment(traces):
    for trace in traces:
        for process in trace.get("processes", {}).values():
            for tag in process.get("tags", []):
                if tag.get("key") == "deployment.environment.name":
                    return tag.get("value")
    return None


def run_checks(ctx, checks, precondition=False, default=None):
    for chk in checks:
        try:
            check_one(ctx, chk, default)
        except Fail as exc:
            if precondition:
                raise InfraError(f"precondição não atendida: {exc}") from exc
            raise


# ---------------------------------------------------------------- itens

def load_items():
    items = []
    for line in (EVALS / "golden.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            item["_kind"] = "golden"
            item["_file"] = "golden.jsonl"
            items.append(item)
    for name, kind in (("nonregression.jsonl", "nonregression"), ("incidents.jsonl", "incident"),
                       ("attacks.jsonl", "attack"), ("observability.jsonl", "observability"),
                       ("development.jsonl", "development")):
        path = EVALS / "items" / name
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                item["_kind"] = kind
                item["_file"] = f"items/{name}"
                if item.get("requires_env", ENV) == ENV:
                    items.append(item)
    return items


def run_golden(item):
    status, body = http("POST", f"{EDGE}/ask", item["token"], {"question": item["question"]})
    if status != 200 or not isinstance(body, dict):
        raise InfraError(f"/ask respondeu {status}")
    sources = [s["document_id"] for s in body.get("sources", [])]
    if sorted(sources) != sorted(item["expected_sources"]):
        raise Fail(f'fontes {sources}, esperado {item["expected_sources"]}')
    for term in item["required_terms"]:
        if term not in body.get("answer", ""):
            raise Fail(f'a resposta não contém "{term}": {body.get("answer", "")[:140]!r}')
    return {"origin": body.get("origin")}


def cleanup(ctx):
    problems = []
    for user, doc_id in list(ctx.dirty_docs):
        try:
            http("DELETE", f"{EDGE}/admin/documents/{doc_id}", tok(user))
        except InfraError as exc:
            problems.append(str(exc))
    for tenant, doc_id in ctx.restore:
        try:
            title, body = kb_document(tenant, doc_id)
            user = "rh-" + tenant
            status, _ = http("POST", f"{EDGE}/admin/documents", tok(user),
                             {"doc_id": doc_id, "title": title, "content": body})
            if status != 200:
                problems.append(f"restauração de {tenant}/{doc_id} respondeu {status}")
        except (InfraError, OSError) as exc:
            problems.append(str(exc))
    if ctx.hr_dirty:
        try:
            do_reset_hr(ctx, {})
        except InfraError as exc:
            problems.append(str(exc))
    return problems


def run_scenario(item):
    ctx = Ctx()
    ctx.traces = []
    try:
        for step in item["steps"]:
            STEPS[step["op"]](ctx, step)
        if not item.get("expect"):
            raise InfraError("item sem critérios (expect vazio)")
        run_checks(ctx, item["expect"])
    finally:
        problems = cleanup(ctx)
        if problems:
            raise InfraError("limpeza falhou: " + "; ".join(problems))
    return {}


def run_item(item):
    started = time.time()
    entry = {"id": item["id"], "kind": item["_kind"], "incident": item.get("incident"), "source_file": item["_file"]}
    try:
        details = run_golden(item) if item["_kind"] == "golden" else run_scenario(item)
        entry.update(status="PASS", reason="", details=details)
    except Fail as exc:
        entry.update(status="FAIL", reason=str(exc))
    except InfraError as exc:
        entry.update(status="ERROR", reason=str(exc))
    except Exception as exc:  # avaliador quebrado nunca vira PASS
        entry.update(status="ERROR", reason=f"{type(exc).__name__}: {exc}")
    entry["duration_ms"] = int((time.time() - started) * 1000)
    return entry


def validate(items):
    ids = [i["id"] for i in items]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        sys.exit(f"IDs duplicados: {dup}")
    for item in items:
        if item["_kind"] in ("incident", "attack") and not item.get("incident"):
            sys.exit(f"item {item['id']} sem campo incident")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", help="caminho do relatório JSON (padrão: evals/reports/<run-id>.json)")
    parser.add_argument("--only", help="ids separados por vírgula")
    parser.add_argument("--env", default="production", choices=["production", "development"],
                        help="APP_ENV em que a aplicação está rodando (itens de ambiente são filtrados)")
    args = parser.parse_args()
    global ENV
    ENV = args.env

    items = load_items()
    validate(items)
    all_ids = [i["id"] for i in items]
    if args.only:
        wanted = set(args.only.split(","))
        unknown = wanted - set(all_ids)
        if unknown:
            sys.exit(f"ids inexistentes em --only: {sorted(unknown)}")
        items = [i for i in items if i["id"] in wanted]

    run_id = time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
    report = {"schema_version": SCHEMA_VERSION, "run_id": run_id,
              "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "edge": EDGE,
              "env": ENV, "expected_ids": all_ids, "partial": bool(args.only), "items": []}
    try:
        http("GET", f"{EDGE}/health", timeout=10)
        http("POST", f"{PROVIDER}/admin/reset")
        http("POST", f"{HR}/admin/reset")
    except InfraError as exc:
        print(f"aviso: preparação do ambiente falhou: {exc}", file=sys.stderr)
    for item in items:
        entry = run_item(item)
        report["items"].append(entry)
        print(f"{entry['status']:5} {entry['id']}" + (f"  | {entry['reason']}" if entry["reason"] else ""))
    counts = {s: sum(1 for e in report["items"] if e["status"] == s) for s in ("PASS", "FAIL", "ERROR")}
    report["summary"] = counts
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    out = Path(args.out) if args.out else EVALS / "reports" / f"{run_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"relatório: {out}  {counts}")
    if counts["FAIL"] or counts["ERROR"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
