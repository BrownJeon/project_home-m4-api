#!/usr/bin/env python3
"""Modelfile 빌드 헬퍼.

templates/Modelfile.analyst 의 플레이스홀더를 실제 값으로 치환해 stdout 에 출력.
출력을 Ollama Modelfile 로 파이핑하면 analyst-vN 모델을 바로 생성 가능.

사용법:
    python scripts/build_modelfile.py [OPTIONS] > Modelfile
    ollama create analyst-v1 -f Modelfile

옵션:
    --base_model   베이스 모델 태그 (기본: qwen2.5:14b)
    --adapter      LoRA 어댑터 절대경로 (기본: /models/analyst-lora-v1)
    --template     Modelfile 템플릿 경로 (기본: templates/Modelfile.analyst)

예시:
    # qwen2.5:14b + v1 어댑터
    python scripts/build_modelfile.py > Modelfile
    ollama create analyst-v1 -f Modelfile

    # llama3:8b + v2 어댑터
    python scripts/build_modelfile.py --base_model llama3:8b --adapter /models/analyst-lora-v2 > Modelfile
    ollama create analyst-v2 -f Modelfile

spec 참조: docs/llm-knowledge-base-spec.md §5 Step 2-4
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Modelfile 빌드 — SYSTEM_PROMPT 인라인 주입")
    parser.add_argument(
        "--base_model",
        default="qwen2.5:14b",
        help="Ollama 베이스 모델 태그 (기본: qwen2.5:14b)",
    )
    parser.add_argument(
        "--adapter",
        default="/models/analyst-lora-v1",
        help="LoRA 어댑터 절대경로 (기본: /models/analyst-lora-v1)",
    )
    parser.add_argument(
        "--template",
        default=None,
        help="Modelfile 템플릿 경로 (기본: <project_root>/templates/Modelfile.analyst)",
    )
    # Phase V — LABEL 메타 (선택, 미지정 시 빈 문자열)
    parser.add_argument("--trained_at",    default="", help="ISO8601 학습 완료 시각")
    parser.add_argument("--dataset_lines", default="", help="학습 코퍼스 라인 수")
    parser.add_argument("--output_name",   default="", help="Ollama 모델 태그")
    args = parser.parse_args()

    # 프로젝트 루트 = 이 스크립트의 부모 디렉토리의 부모
    project_root = Path(__file__).resolve().parent.parent

    template_path = Path(args.template) if args.template else project_root / "templates" / "Modelfile.analyst"
    if not template_path.exists():
        print(f"ERROR: 템플릿 파일을 찾을 수 없습니다: {template_path}", file=sys.stderr)
        sys.exit(1)

    # SYSTEM_PROMPT 가져오기 — app.prompts.analyst_chat 모듈에서 직접 import
    # 이 스크립트는 프로젝트 루트에서 실행해야 import 가 성공함
    sys.path.insert(0, str(project_root))
    try:
        from app.prompts.analyst_chat import SYSTEM_PROMPT  # noqa: PLC0415
    except ImportError as e:
        print(
            f"ERROR: app.prompts.analyst_chat 을 import할 수 없습니다.\n"
            f"  프로젝트 루트(home-m4-api/)에서 실행했는지 확인하세요.\n"
            f"  원인: {e}",
            file=sys.stderr,
        )
        sys.exit(1)

    template = template_path.read_text(encoding="utf-8")

    # 플레이스홀더 치환
    output = template.replace("{{BASE_MODEL}}", args.base_model)
    output = output.replace("{{ADAPTER_PATH}}", args.adapter)
    output = output.replace("{{SYSTEM_PROMPT}}", SYSTEM_PROMPT)
    # Phase V — LABEL 메타
    output = output.replace("{{TRAINED_AT}}",    args.trained_at)
    output = output.replace("{{DATASET_LINES}}", args.dataset_lines)
    output = output.replace("{{OUTPUT_NAME}}",   args.output_name)

    print(output, end="")


if __name__ == "__main__":
    main()
