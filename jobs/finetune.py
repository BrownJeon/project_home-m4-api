"""LoRA Fine-tune 스켈레톤 — Phase 2 Step 2-3.

실제 학습은 데이터셋 도착 후 M4 에서 직접 실행.
이 파일은 코드 구조·인터페이스만 확정. 실행 가능하나 학습 전 데이터 경로 필수.

사용법:
    # requirements-finetune.txt 별도 venv 에서 실행
    python -m venv .venv-finetune
    source .venv-finetune/bin/activate
    pip install -r requirements-finetune.txt

    python jobs/finetune.py \
      --base_model qwen2.5-14b-instruct \
      --dataset "./data/trainset/trainset-*.jsonl" \
      --output_dir /models/analyst-lora-v1 \
      --lora_r 16 --lora_alpha 32 \
      --epochs 3 --batch_size 4

    # validation loss curve: {output_dir}/val_loss.csv

입력 JSONL 포맷 (두 가지 모두 지원):
  1. messages 포맷:
     {"messages":[{"role":"system","content":"..."},{"role":"user","content":"..."},{"role":"assistant","content":"..."}]}

  2. instruction 포맷 (spec §4.1):
     {"instruction":"...","input":"","output":"...","metadata":{"signal_id":1234,...}}

validation split: 10% 자동 분리
평가 후 {output_dir}/val_loss.csv 출력

spec 참조: docs/llm-knowledge-base-spec.md §5 Step 2-3
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import random
import sys
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# 경량 헬퍼 — heavyweight import 없이 동작 (import smoke 가능)
# ---------------------------------------------------------------------------

def _load_jsonl(path: str) -> list[dict]:
    records = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return records


def _normalize_record(record: dict, system_prompt: str) -> dict | None:
    """두 가지 JSONL 포맷을 messages 포맷으로 정규화."""
    if "messages" in record:
        return record

    if "instruction" in record and "output" in record:
        instruction = record["instruction"]
        output = record["output"]
        return {
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": instruction},
                {"role": "assistant", "content": output},
            ]
        }

    return None


def _load_dataset(glob_pattern: str, system_prompt: str) -> list[dict]:
    """glob 패턴으로 JSONL 파일 목록 로드 후 정규화."""
    files = sorted(glob.glob(glob_pattern))
    if not files:
        raise FileNotFoundError(f"데이터셋 파일을 찾을 수 없습니다: {glob_pattern}")

    all_records: list[dict] = []
    for path in files:
        raw = _load_jsonl(path)
        for r in raw:
            normalized = _normalize_record(r, system_prompt)
            if normalized:
                all_records.append(normalized)

    print(f"  총 {len(all_records)}건 로드 ({len(files)}개 파일)")
    return all_records


def _split_dataset(records: list[dict], val_ratio: float = 0.1) -> tuple[list, list]:
    """train / val 10% 분리."""
    random.shuffle(records)
    n_val = max(1, int(len(records) * val_ratio))
    return records[n_val:], records[:n_val]


def _write_val_loss_csv(output_dir: str, loss_curve: list[dict]) -> None:
    """validation loss curve → CSV."""
    csv_path = Path(output_dir) / "val_loss.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["epoch", "step", "val_loss"])
        writer.writeheader()
        writer.writerows(loss_curve)
    print(f"  val_loss.csv 저장: {csv_path}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="LoRA Fine-tune 스켈레톤 (Phase 2 Step 2-3)"
    )
    parser.add_argument(
        "--base_model",
        required=True,
        help="HuggingFace 모델 ID 또는 로컬 경로 (예: Qwen/Qwen2.5-14B-Instruct)",
    )
    parser.add_argument(
        "--dataset",
        required=True,
        help="JSONL 데이터셋 glob 패턴 (예: ./data/trainset/trainset-*.jsonl)",
    )
    parser.add_argument(
        "--output_dir",
        required=True,
        help="LoRA 어댑터 저장 디렉토리 (예: /models/analyst-lora-v1)",
    )
    parser.add_argument("--lora_r", type=int, default=16, help="LoRA rank (기본 16)")
    parser.add_argument("--lora_alpha", type=int, default=32, help="LoRA alpha (기본 32)")
    parser.add_argument("--epochs", type=int, default=3, help="학습 에폭 수 (기본 3)")
    parser.add_argument("--batch_size", type=int, default=4, help="배치 크기 (기본 4)")
    return parser.parse_args()


# ---------------------------------------------------------------------------
# 메인 — heavyweight import 는 여기서만
# ---------------------------------------------------------------------------

def main() -> None:
    args = _parse_args()

    print("=== LoRA Fine-tune 시작 ===")
    print(f"  base_model : {args.base_model}")
    print(f"  dataset    : {args.dataset}")
    print(f"  output_dir : {args.output_dir}")
    print(f"  lora_r/alpha: {args.lora_r}/{args.lora_alpha}")
    print(f"  epochs/batch: {args.epochs}/{args.batch_size}")

    # heavyweight import
    try:
        import torch  # noqa: PLC0415
        from datasets import Dataset  # noqa: PLC0415
        from peft import LoraConfig, get_peft_model  # noqa: PLC0415
        from transformers import (  # noqa: PLC0415
            AutoModelForCausalLM,
            AutoTokenizer,
            TrainingArguments,
        )
        from trl import SFTTrainer  # noqa: PLC0415
    except ImportError as e:
        print(
            f"\nERROR: 필수 패키지 누락: {e}\n"
            "  requirements-finetune.txt 를 별도 venv 에 설치해주세요:\n"
            "    python -m venv .venv-finetune\n"
            "    source .venv-finetune/bin/activate\n"
            "    pip install -r requirements-finetune.txt",
            file=sys.stderr,
        )
        sys.exit(1)

    # SYSTEM_PROMPT 로드
    project_root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(project_root))
    from app.prompts.analyst_chat import SYSTEM_PROMPT  # noqa: PLC0415

    # 데이터셋 로드
    print("\n[1/5] 데이터셋 로드 중...")
    all_records = _load_dataset(args.dataset, SYSTEM_PROMPT)
    train_records, val_records = _split_dataset(all_records, val_ratio=0.1)
    print(f"  train: {len(train_records)}건 / val: {len(val_records)}건")

    # 토크나이저 로드
    print("\n[2/5] 토크나이저 로드 중...")
    tokenizer = AutoTokenizer.from_pretrained(args.base_model, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    # 모델 로드
    print("\n[3/5] 베이스 모델 로드 중...")
    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        torch_dtype=torch.float16,
        device_map="auto",
        trust_remote_code=True,
    )

    # LoRA 설정
    lora_config = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        target_modules="all-linear",
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    # 데이터셋 변환
    def _format_messages(record: dict) -> str:
        """messages 리스트 → 학습용 텍스트."""
        msgs = record.get("messages", [])
        parts = []
        for m in msgs:
            role = m.get("role", "user")
            content = m.get("content", "")
            parts.append(f"<|{role}|>\n{content}")
        return "\n".join(parts) + "\n<|end|>"

    train_texts = [_format_messages(r) for r in train_records]
    val_texts = [_format_messages(r) for r in val_records]

    train_dataset = Dataset.from_dict({"text": train_texts})
    val_dataset = Dataset.from_dict({"text": val_texts})

    # 학습 설정
    print("\n[4/5] 학습 시작...")
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    training_args = TrainingArguments(
        output_dir=str(output_dir),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        evaluation_strategy="epoch",
        save_strategy="epoch",
        logging_steps=10,
        learning_rate=2e-4,
        fp16=True,
        report_to="none",
    )

    trainer = SFTTrainer(
        model=model,
        args=training_args,
        train_dataset=train_dataset,
        eval_dataset=val_dataset,
        dataset_text_field="text",
        tokenizer=tokenizer,
        max_seq_length=4096,
    )

    train_result = trainer.train()

    # val loss curve 저장
    print("\n[5/5] 결과 저장 중...")
    loss_curve = []
    for log in trainer.state.log_history:
        if "eval_loss" in log:
            loss_curve.append(
                {
                    "epoch": log.get("epoch", 0),
                    "step": log.get("step", 0),
                    "val_loss": log.get("eval_loss", 0),
                }
            )
    _write_val_loss_csv(str(output_dir), loss_curve)

    trainer.save_model(str(output_dir))
    print(f"\n=== 완료 ===")
    print(f"  어댑터 저장: {output_dir}")
    print(f"  train_loss : {train_result.training_loss:.4f}")
    print(f"  val_loss.csv: {output_dir / 'val_loss.csv'}")
    print(
        f"\nOllama 등록:\n"
        f"  python scripts/build_modelfile.py --adapter {output_dir} > Modelfile\n"
        f"  ollama create analyst-v1 -f Modelfile"
    )


if __name__ == "__main__":
    main()
