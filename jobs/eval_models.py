"""모델 후보 평가 스크립트 — Phase 2 Step 2-2.

M4 운영자가 직접 실행. 모델이 미설치된 경우 graceful skip.

사용법:
    # M4 에서 실행 (ollama 설치 + 모델 사전 pull 필요)
    cd ~/services/home-m4-api
    python jobs/eval_models.py

    # 특정 모델만
    python jobs/eval_models.py --models qwen2.5:14b-instruct

    # 결과 디렉토리 지정
    python jobs/eval_models.py --output_dir /tmp/eval

모델 사전 pull:
    ollama pull llama3:8b
    ollama pull qwen2.5:14b-instruct
    ollama pull glm-4-9b-chat
    (pull 안 된 모델은 자동 skip)

spec 참조: docs/llm-knowledge-base-spec.md §5 Step 2-2
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ------------------------------------------------------------------------
# 평가 대상 모델 (미설치 시 자동 skip)
# ------------------------------------------------------------------------
DEFAULT_MODELS = [
    "llama3:8b",
    "qwen2.5:14b-instruct",
    "glm-4-9b-chat",
]

# 응답 스키마 — spec §1.5
_REQUIRED_TOP_KEYS = {"selectedIndices", "confidence", "ev", "reasoning", "warnings"}
_REQUIRED_EV_KEYS = {"pWin", "rWin", "rLoss", "evPct"}


def _parse_result(content: str) -> dict | None:
    """JSON 파싱 시도. 실패 시 None 반환."""
    # 코드펜스 제거
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        cleaned = "\n".join(
            line for line in lines if not line.strip().startswith("```")
        ).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # JSON 블록만 추출 시도
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                pass
    return None


def _check_key_accuracy(parsed: dict) -> bool:
    """top-level + ev 내부 키가 모두 존재하면 True."""
    if not _REQUIRED_TOP_KEYS.issubset(parsed.keys()):
        return False
    ev = parsed.get("ev", {})
    if not isinstance(ev, dict):
        return False
    return _REQUIRED_EV_KEYS.issubset(ev.keys())


def _check_ev_mention(reasoning: str) -> bool:
    """reasoning 텍스트에 EV 공식 언급이 있는지 확인."""
    lower = reasoning.lower()
    return any(kw in lower for kw in ("ev", "evpct", "기대값", "pwin", "rwin"))


# task-002 R3-#5: 기존 기본값 60초는 정상 모델을 "실패"로 오판했다.
# 이 스크립트의 평가 샘플은 1.2KB 급으로 짧지만, 실측상 **동일 프롬프트가 13.8~80.8초**로
# 약 6배 변동한다(모델 evict→reload + Ollama -np 1 직렬 대기). 즉 짧은 프롬프트만으로도
# 60초를 넘긴다. 관측 최대 80.8초의 약 3.7배를 기본 예산으로 잡는다.
# 오프라인 배치라 공유서버 동시성에 영향이 없고(Ollama 가 어차피 직렬화),
# 잘못된 "실패" 판정은 모델 선택이라는 장기 결정을 오염시킨다.
DEFAULT_EVAL_TIMEOUT = 300.0


def _ollama_chat(
    base_url: str,
    model: str,
    messages: list[dict],
    timeout: float = DEFAULT_EVAL_TIMEOUT,
) -> dict[str, Any]:
    """Ollama /api/chat 호출 — import 없이 httpx 직접 사용."""
    import httpx  # noqa: PLC0415

    url = f"{base_url.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "messages": messages,
        "options": {"temperature": 0.3},
        "stream": False,
    }
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        return resp.json()


def _is_model_available(base_url: str, model: str) -> bool:
    """ollama /api/tags 로 모델 존재 여부 확인."""
    import httpx  # noqa: PLC0415

    try:
        resp = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=5.0)
        if resp.status_code != 200:
            return False
        tags = resp.json().get("models", [])
        names = [t.get("name", "") for t in tags]
        return any(model in name for name in names)
    except Exception:
        return False


def _eval_model(base_url: str, model: str, samples: list[dict], timeout: float = DEFAULT_EVAL_TIMEOUT) -> dict:
    """단일 모델 × N 샘플 평가. 결과 dict 반환."""
    # Phase 1 SYSTEM_PROMPT 인젝션
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app.prompts.analyst_chat import SYSTEM_PROMPT  # noqa: PLC0415
    from app.routes.chat import inject_system_prompt  # noqa: PLC0415

    results = []
    for sample in samples:
        messages = inject_system_prompt([{"role": "user", "content": sample["prompt"]}])
        try:
            resp = _ollama_chat(base_url, model, messages, timeout=timeout)
            content = resp.get("message", {}).get("content", "")
            duration_ms = (resp.get("total_duration") or 0) // 1_000_000

            parsed = _parse_result(content)
            json_ok = parsed is not None
            key_ok = _check_key_accuracy(parsed) if parsed else False
            reasoning_len = len(parsed.get("reasoning", "")) if parsed else 0
            ev_mention = _check_ev_mention(parsed.get("reasoning", "")) if parsed else False

            results.append(
                {
                    "label": sample["label"],
                    "json_ok": json_ok,
                    "key_accuracy": key_ok,
                    "duration_ms": duration_ms,
                    "reasoning_len": reasoning_len,
                    "ev_mention": ev_mention,
                    "error": None,
                }
            )
        except Exception as exc:
            results.append(
                {
                    "label": sample["label"],
                    "json_ok": False,
                    "key_accuracy": False,
                    "duration_ms": 0,
                    "reasoning_len": 0,
                    "ev_mention": False,
                    "error": str(exc),
                }
            )

    n = len(results)
    durations = [r["duration_ms"] for r in results if r["duration_ms"] > 0]
    p50 = int(statistics.median(durations)) if durations else 0
    p95 = int(sorted(durations)[int(len(durations) * 0.95)] if len(durations) >= 2 else (durations[0] if durations else 0))

    return {
        "model": model,
        "n": n,
        "json_ok_rate": sum(r["json_ok"] for r in results) / n if n else 0,
        "key_accuracy_rate": sum(r["key_accuracy"] for r in results) / n if n else 0,
        "p50_ms": p50,
        "p95_ms": p95,
        "avg_reasoning_len": int(sum(r["reasoning_len"] for r in results) / n) if n else 0,
        "ev_mention_rate": sum(r["ev_mention"] for r in results) / n if n else 0,
        "per_sample": results,
    }


def _render_markdown(results: list[dict], date_str: str) -> str:
    """평가 결과를 마크다운 표로 렌더링."""
    lines = [
        f"# 모델 평가 결과 — {date_str}",
        "",
        "spec: docs/llm-knowledge-base-spec.md §5 Step 2-2",
        "",
        "## 요약 표",
        "",
        "| 모델 | json_ok_rate | key_accuracy | p50_ms | p95_ms | avg_reasoning_len | ev_mention_rate |",
        "|---|---|---|---|---|---|---|",
    ]

    for r in results:
        if r.get("skipped"):
            lines.append(
                f"| {r['model']} | SKIP (모델 미설치) | - | - | - | - | - |"
            )
        else:
            lines.append(
                f"| {r['model']} "
                f"| {r['json_ok_rate']:.0%} "
                f"| {r['key_accuracy_rate']:.0%} "
                f"| {r['p50_ms']} ms "
                f"| {r['p95_ms']} ms "
                f"| {r['avg_reasoning_len']} chars "
                f"| {r['ev_mention_rate']:.0%} |"
            )

    lines += [
        "",
        "## 샘플별 상세",
        "",
    ]

    for r in results:
        if r.get("skipped"):
            continue
        lines.append(f"### {r['model']}")
        lines.append("")
        lines.append("| 샘플 | json_ok | key_accuracy | duration_ms | reasoning_len | ev_mention | error |")
        lines.append("|---|---|---|---|---|---|---|")
        for s in r.get("per_sample", []):
            lines.append(
                f"| {s['label']} "
                f"| {'O' if s['json_ok'] else 'X'} "
                f"| {'O' if s['key_accuracy'] else 'X'} "
                f"| {s['duration_ms']} "
                f"| {s['reasoning_len']} "
                f"| {'O' if s['ev_mention'] else 'X'} "
                f"| {s.get('error') or '-'} |"
            )
        lines.append("")

    lines += [
        "## 모델 pull 가이드 (M4 에서 실행)",
        "",
        "```bash",
        "ollama pull llama3:8b",
        "ollama pull qwen2.5:14b-instruct",
        "ollama pull glm-4-9b-chat",
        "```",
        "",
        "## 실행 방법",
        "",
        "```bash",
        "cd ~/services/home-m4-api",
        "python jobs/eval_models.py",
        "# 결과: docs/model-eval/eval-YYYY-MM-DD.md",
        "```",
    ]

    return "\n".join(lines)


def main() -> None:
    import argparse  # noqa: PLC0415

    # eval_samples.py 위치 경로 추가
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

    parser = argparse.ArgumentParser(description="Ollama 모델 후보 평가 (Phase 2 Step 2-2)")
    parser.add_argument("--ollama_base", default="http://localhost:11434")
    parser.add_argument(
        "--models",
        default=",".join(DEFAULT_MODELS),
        help="쉼표 구분 모델 목록",
    )
    parser.add_argument("--output_dir", default="./docs/model-eval")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_EVAL_TIMEOUT,
        help=f"모델당 /api/chat read 타임아웃(초). 기본 {DEFAULT_EVAL_TIMEOUT:g}",
    )
    args = parser.parse_args()

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 샘플 로드
    try:
        from jobs.eval_samples import EVAL_SAMPLES  # noqa: PLC0415
    except ImportError:
        print("WARNING: jobs/eval_samples.py 를 찾을 수 없습니다. fallback 샘플 1건 사용.", file=sys.stderr)
        EVAL_SAMPLES = [
            {
                "label": "fallback_basic",
                "prompt": (
                    "투자 성향: aggressive\n"
                    "종목: TEST\n"
                    "RSI: 30, EMA20>EMA60\n"
                    "후보: [0] rsi-oversold-v1 매수\n"
                    "보유: 미보유\n"
                    '응답 JSON: {"selectedIndices":[],"confidence":0,'
                    '"ev":{"pWin":0,"rWin":0,"rLoss":0,"evPct":0},'
                    '"reasoning":"","warnings":[]}'
                ),
            }
        ]

    print(f"평가 시작: {len(models)} 모델 × {len(EVAL_SAMPLES)} 샘플")
    all_results = []

    for model in models:
        print(f"  [{model}] 가용성 확인 중...", end=" ")
        if not _is_model_available(args.ollama_base, model):
            print("SKIP (미설치)")
            all_results.append({"model": model, "skipped": True})
            continue
        print("OK, 평가 중...")
        result = _eval_model(args.ollama_base, model, EVAL_SAMPLES, timeout=args.timeout)
        all_results.append(result)
        print(
            f"    json_ok={result['json_ok_rate']:.0%} "
            f"key_acc={result['key_accuracy_rate']:.0%} "
            f"p50={result['p50_ms']}ms"
        )

    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    md_path = output_dir / f"eval-{date_str}.md"
    md_content = _render_markdown(all_results, date_str)
    md_path.write_text(md_content, encoding="utf-8")
    print(f"\n결과 저장: {md_path}")


if __name__ == "__main__":
    main()
