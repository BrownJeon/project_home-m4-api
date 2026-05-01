#!/usr/bin/env bash
# fine-tune 실행 → 성공 시 Modelfile 빌드 + ollama create.
#
# Phase R 의 FineTuneJobRegistry 가 이 wrapper 를 호출. 종료 코드 0 이면 'completed',
# 그 외는 'failed' 로 jobs.py 가 자동 분류.
#
# 인자:
#   --base_model    베이스 모델 (Ollama 태그, 예: qwen2.5:14b)
#   --dataset       학습 JSONL 경로
#   --output_dir    LoRA 어댑터 저장 디렉토리
#   --output_name   Ollama 등록 모델 태그 (예: analyst-domestic-2026-05-01)
#   --lora_r        LoRA rank (기본 16)
#   --lora_alpha    LoRA alpha (기본 32)
#   --epochs        학습 에폭 (기본 3)
#   --batch_size    배치 크기 (기본 4)
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"

BASE_MODEL=""; DATASET=""; OUTPUT_DIR=""; OUTPUT_NAME=""
LORA_R=16; LORA_ALPHA=32; EPOCHS=3; BATCH_SIZE=4
DATASET_LINES=""
while [ $# -gt 0 ]; do
  case "$1" in
    --base_model)    BASE_MODEL="$2";    shift 2;;
    --dataset)       DATASET="$2";       shift 2;;
    --output_dir)    OUTPUT_DIR="$2";    shift 2;;
    --output_name)   OUTPUT_NAME="$2";   shift 2;;
    --lora_r)        LORA_R="$2";        shift 2;;
    --lora_alpha)    LORA_ALPHA="$2";    shift 2;;
    --epochs)        EPOCHS="$2";        shift 2;;
    --batch_size)    BATCH_SIZE="$2";    shift 2;;
    --dataset_lines) DATASET_LINES="$2"; shift 2;;
    *) echo "[finetune_and_register] unknown arg: $1" >&2; exit 2;;
  esac
done

if [ -z "$BASE_MODEL" ] || [ -z "$DATASET" ] || [ -z "$OUTPUT_DIR" ] || [ -z "$OUTPUT_NAME" ]; then
  echo "[finetune_and_register] required args missing" >&2
  echo "  required: --base_model --dataset --output_dir --output_name" >&2
  exit 2
fi

cd "$PROJECT_DIR"

PYTHON="${PYTHON:-python3}"
OLLAMA_BIN="${OLLAMA_BIN:-ollama}"

echo "=== [finetune_and_register] step 1/3: LoRA fine-tune ==="
echo "  base_model=$BASE_MODEL"
echo "  dataset=$DATASET"
echo "  output_dir=$OUTPUT_DIR"
echo "  output_name=$OUTPUT_NAME"
"$PYTHON" jobs/finetune.py \
  --base_model "$BASE_MODEL" \
  --dataset    "$DATASET" \
  --output_dir "$OUTPUT_DIR" \
  --lora_r     "$LORA_R" \
  --lora_alpha "$LORA_ALPHA" \
  --epochs     "$EPOCHS" \
  --batch_size "$BATCH_SIZE"

echo "=== [finetune_and_register] step 2/4: Modelfile 빌드 ==="
MODELFILE="${OUTPUT_DIR}/Modelfile"
TRAINED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
"$PYTHON" scripts/build_modelfile.py \
  --base_model    "$BASE_MODEL" \
  --adapter       "$OUTPUT_DIR" \
  --trained_at    "$TRAINED_AT" \
  --dataset_lines "$DATASET_LINES" \
  --output_name   "$OUTPUT_NAME" \
  > "$MODELFILE"
echo "  Modelfile saved → $MODELFILE"

echo "=== [finetune_and_register] step 3/4: Ollama 등록 ==="
"$OLLAMA_BIN" create "$OUTPUT_NAME" -f "$MODELFILE"

echo "=== [finetune_and_register] step 4/4: Ollama 모델 로드 검증 ==="
# `ollama show <name> --modelfile` 은 모델이 등록되었고 가용한지 확인 (네트워크 다운로드 없음).
# 실패 시 set -e 가 즉시 exit → registry 가 status='failed' 분류.
"$OLLAMA_BIN" show "$OUTPUT_NAME" --modelfile > /dev/null
echo "verified: $OUTPUT_NAME loadable"

echo "=== 완료 ==="
echo "ollama_tag=$OUTPUT_NAME adapter=$OUTPUT_DIR"
