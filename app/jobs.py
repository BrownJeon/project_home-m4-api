"""Phase R: 파일 기반 Fine-tune job registry.

Redis/RQ 의존 없이 `data/jobs/{job_id}.json` 에 상태 영속.
subprocess.Popen 으로 `jobs/finetune.py` 실행, signal.SIGTERM 으로 취소.

상태 머신:
    queued → running → completed | failed | cancelled
              ↘ cancelled (queued 상태에서 즉시 취소)

원자성: 메타 JSON 갱신은 tempfile + os.replace (POSIX rename atomic).
조회 시 마다 `_refresh()` 가 Popen.poll() 로 종료 여부 동기화 — 별도 워커 데몬 불필요.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
_ACTIVE_STATUSES = {"queued", "running"}


def _utcnow() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _atomic_write_json(dest_path: Path, data: dict) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        prefix=f".{dest_path.name}.", suffix=".tmp", dir=str(dest_path.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, dest_path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


class FineTuneJobRegistry:
    """파일 기반 fine-tune job registry. 단일 호스트·단일 워커 가정."""

    def __init__(
        self,
        jobs_dir: Path | str,
        log_dir: Path | str,
        max_concurrent: int = 1,
        max_runtime_seconds: int = 7200,
        max_queued: int = 5,
    ):
        self.jobs_dir = Path(jobs_dir)
        self.log_dir = Path(log_dir)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.max_concurrent = max_concurrent
        self.max_runtime_seconds = max_runtime_seconds
        self.max_queued = max_queued

    # ------------------------------------------------------------------ helpers
    def _job_path(self, job_id: str) -> Path:
        return self.jobs_dir / f"{job_id}.json"

    def _read(self, job_id: str) -> dict | None:
        p = self._job_path(job_id)
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

    def _write(self, job_id: str, data: dict) -> None:
        _atomic_write_json(self._job_path(job_id), data)

    def _is_pid_alive(self, pid: int) -> bool:
        """child PID 가 살아있는지 확인 + zombie 회수.

        waitpid(WNOHANG):
          - (0, 0)            → 아직 실행 중
          - (pid, status)     → 종료, status로 회수 완료
          - ChildProcessError → 자식 아님 (이미 회수됐거나 별도 부모) → kill(0) 확인
        """
        try:
            wpid, _status = os.waitpid(pid, os.WNOHANG)
            if wpid == 0:
                return True   # 실행 중
            return False      # 회수 완료 (종료)
        except ChildProcessError:
            # 자식 관계 없음 → kill 0 신호로 존재 여부만 확인
            try:
                os.kill(pid, 0)
                return True
            except (OSError, ProcessLookupError):
                return False

    def _refresh(self, data: dict) -> dict:
        """running 상태이면 PID 또는 returncode 검사로 종료 여부 동기화.

        상태 전이 (running → terminal) 시 _on_status_change 훅 호출.
        """
        if data.get("status") != "running":
            return data
        prev_status = data.get("status")
        pid = data.get("pid")
        log_path = data.get("log_path")
        # PID 미존재(이전 프로세스 종료) → exit code 회수 불가, 로그 끝으로 판정 보류
        if pid is None or not self._is_pid_alive(int(pid)):
            try:
                tail = ""
                if log_path and Path(log_path).exists():
                    tail = Path(log_path).read_text(encoding="utf-8", errors="ignore")[-200:]
            except OSError:
                tail = ""
            data["status"] = "completed" if "=== 완료" in tail or "=== 완료 ===" in tail else "failed"
            data["finished_at"] = _utcnow()
            self._write(data["job_id"], data)
            self._on_status_change(prev_status, data)
            return data

        # runtime timeout
        started_at = data.get("started_at")
        if started_at:
            try:
                started = datetime.fromisoformat(started_at).timestamp()
                if time.time() - started > self.max_runtime_seconds:
                    self._terminate_pid(int(pid))
                    data["status"] = "failed"
                    data["error"] = f"timeout after {self.max_runtime_seconds}s"
                    data["finished_at"] = _utcnow()
                    self._write(data["job_id"], data)
                    self._on_status_change(prev_status, data)
            except (ValueError, OSError):
                pass
        return data

    def _on_status_change(self, prev_status: str | None, data: dict) -> None:
        """상태 전이 (running → terminal) 시 알림 + 다음 큐 시작.

        notify 모듈 import 는 lazy — 테스트에서 monkeypatch 가능하고,
        notify 실패가 상태 머신에 영향을 주지 않도록.
        """
        new_status = data.get("status")
        if prev_status != "running" or new_status not in _TERMINAL_STATUSES:
            return

        # 1. Telegram 알림 (옵셔널, env 미설정 시 silent skip)
        try:
            from .notify import send_telegram  # lazy import

            severity = "info" if new_status == "completed" else "warning"
            title = f"Fine-tune {new_status}: {data.get('output_name', '?')}"
            body_parts = [
                f"job_id: `{data.get('job_id')}`",
                f"adapter: `{data.get('adapter_dir')}`",
                f"epochs: {data.get('epochs')} / lora_r: {data.get('lora_r')}",
            ]
            if new_status == "failed" and data.get("error"):
                body_parts.append(f"error: {data['error']}")
            send_telegram(severity, title, "\n".join(body_parts))
        except Exception:  # noqa: BLE001 — notify 실패는 무시
            pass

        # 2. 다음 큐 항목 자동 시작 (Phase T 자동 큐잉)
        try:
            self._start_next_queued()
        except Exception:  # noqa: BLE001 — queue 시작 실패가 현재 job 상태에 영향 안 가도록
            pass

    def _terminate_pid(self, pid: int) -> None:
        try:
            os.kill(pid, signal.SIGTERM)
        except (OSError, ProcessLookupError):
            pass

    # ------------------------------------------------------------------ API
    def list_jobs(self) -> list[dict]:
        out: list[dict] = []
        for p in sorted(self.jobs_dir.glob("*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            data = self._refresh(data)
            out.append(data)
        # 최신 submitted_at 우선
        out.sort(key=lambda d: d.get("submitted_at", ""), reverse=True)
        return out

    def get(self, job_id: str) -> dict | None:
        data = self._read(job_id)
        if not data:
            return None
        return self._refresh(data)

    def get_with_log_tail(self, job_id: str, tail_chars: int = 4000) -> dict | None:
        data = self.get(job_id)
        if not data:
            return None
        log_path = data.get("log_path")
        if log_path and Path(log_path).exists():
            try:
                content = Path(log_path).read_text(encoding="utf-8", errors="ignore")
                data["log_tail"] = content[-tail_chars:]
            except OSError:
                data["log_tail"] = ""
        return data

    def count_active(self) -> int:
        return sum(1 for j in self.list_jobs() if j.get("status") in _ACTIVE_STATUSES)

    def submit(
        self,
        *,
        dataset_path: Path,
        base_model: str,
        output_name: str,
        lora_r: int,
        lora_alpha: int,
        epochs: int,
        batch_size: int,
        finetune_script: Path,
        python_executable: str | None = None,
        output_root: Path,
        fake_worker: bool = False,
        dataset_lines: int | None = None,
    ) -> dict:
        """Submit new job.

        - active < max_concurrent → 즉시 spawn (status='running')
        - active 가득 + queue 여유 → status='queued' 로 적재 (워커 미시작)
        - queue 초과 → RuntimeError ("queue full")

        Returns: 메타 dict (status='running' or 'queued' or 'failed')
        """
        all_jobs = self.list_jobs()
        active = sum(1 for j in all_jobs if j.get("status") in _ACTIVE_STATUSES and j.get("status") != "queued")
        # _ACTIVE_STATUSES 는 {queued, running} 둘 다 포함이므로 running 만 다시 카운트
        running = sum(1 for j in all_jobs if j.get("status") == "running")
        queued = sum(1 for j in all_jobs if j.get("status") == "queued")

        job_id = uuid.uuid4().hex[:12]
        log_path = self.log_dir / f"{job_id}.log"
        adapter_dir = output_root / output_name

        meta: dict[str, Any] = {
            "job_id": job_id,
            "status": "queued",
            "submitted_at": _utcnow(),
            "started_at": None,
            "finished_at": None,
            "dataset_path": str(dataset_path),
            "base_model": base_model,
            "output_name": output_name,
            "adapter_dir": str(adapter_dir),
            "lora_r": lora_r,
            "lora_alpha": lora_alpha,
            "epochs": epochs,
            "batch_size": batch_size,
            "log_path": str(log_path),
            "pid": None,
            "fake_worker": fake_worker,
            "finetune_script": str(finetune_script),
            "dataset_lines": dataset_lines,
            "error": None,
        }
        self._write(job_id, meta)

        if running >= self.max_concurrent:
            # 큐 진입 — 워커 미시작
            if queued >= self.max_queued:
                # 메타 정리 후 거부
                self._job_path(job_id).unlink(missing_ok=True)  # type: ignore[call-arg]
                raise RuntimeError(f"queue full ({self.max_queued})")
            return meta  # status='queued' 그대로 반환

        # 즉시 실행
        return self._spawn_worker(meta)

    def _spawn_worker(self, meta: dict) -> dict:
        """queued 또는 신규 메타에 대해 subprocess.Popen 실행 → status='running'.

        실패 시 status='failed' + error 기록.
        """
        job_id = meta["job_id"]
        log_path = Path(meta["log_path"])
        finetune_script = Path(meta["finetune_script"])
        fake_worker = meta.get("fake_worker", False)

        if fake_worker:
            cmd = [
                "bash", "-c",
                f"echo '[fake] start dataset={meta['dataset_path']}' && "
                f"sleep 0.5 && "
                f"echo '[fake] epoch 1/{meta['epochs']}' && "
                f"sleep 0.3 && "
                f"echo '[fake] ollama register {meta['output_name']}' && "
                f"echo '=== 완료 ===' && "
                f"echo 'adapter saved to {meta['adapter_dir']}'"
            ]
        else:
            wrapper = finetune_script.parent.parent / "scripts" / "finetune_and_register.sh"
            cmd = [
                "bash", str(wrapper),
                "--base_model",    meta["base_model"],
                "--dataset",       meta["dataset_path"],
                "--output_dir",    meta["adapter_dir"],
                "--output_name",   meta["output_name"],
                "--lora_r",        str(meta["lora_r"]),
                "--lora_alpha",    str(meta["lora_alpha"]),
                "--epochs",        str(meta["epochs"]),
                "--batch_size",    str(meta["batch_size"]),
                # Phase V — Modelfile LABEL 메타용
                "--dataset_lines", str(meta.get("dataset_lines", "")),
            ]

        log_fp = open(log_path, "w", encoding="utf-8")
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=log_fp,
                stderr=subprocess.STDOUT,
            )
        except Exception as e:
            log_fp.close()
            meta["status"] = "failed"
            meta["error"] = f"spawn failed: {e}"
            meta["finished_at"] = _utcnow()
            self._write(job_id, meta)
            return meta

        meta["status"] = "running"
        meta["started_at"] = _utcnow()
        meta["pid"] = proc.pid
        meta["cmd"] = cmd
        self._write(job_id, meta)
        log_fp.close()
        return meta

    def _start_next_queued(self) -> dict | None:
        """가장 오래 기다린 queued 1개를 spawn. 큐 풀려있을 때만 호출됨."""
        if self.count_running() >= self.max_concurrent:
            return None
        # _read 만 사용 — _refresh 가 running 종료 처리 도중 재진입 방지
        queued: list[dict] = []
        for p in self.jobs_dir.glob("*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if d.get("status") == "queued":
                queued.append(d)
        if not queued:
            return None
        queued.sort(key=lambda j: j.get("submitted_at", ""))
        return self._spawn_worker(queued[0])

    def count_running(self) -> int:
        # _refresh 없이 디스크 메타만 — _on_status_change 에서 재진입 방지
        n = 0
        for p in self.jobs_dir.glob("*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if d.get("status") == "running":
                n += 1
        return n

    def cancel(self, job_id: str) -> dict | None:
        data = self.get(job_id)
        if not data:
            return None
        if data["status"] in _TERMINAL_STATUSES:
            return data  # 이미 종료
        # queued 는 PID 없음 → SIGTERM 생략, 즉시 cancelled
        # running 은 PID 있음 → SIGTERM 후 cancelled
        was_running = data["status"] == "running"
        pid = data.get("pid")
        if pid and was_running:
            self._terminate_pid(int(pid))
        data["status"] = "cancelled"
        data["finished_at"] = _utcnow()
        self._write(job_id, data)
        # running cancel 시 큐 풀 → 다음 시작
        if was_running:
            try:
                self._start_next_queued()
            except Exception:  # noqa: BLE001
                pass
        return data

    def cleanup(self, job_id: str) -> bool:
        """terminal 상태인 job 의 메타·로그 삭제."""
        data = self._read(job_id)
        if not data:
            return False
        if data.get("status") not in _TERMINAL_STATUSES:
            # 안전장치 — 실행 중 job은 cleanup 거부
            return False
        try:
            self._job_path(job_id).unlink(missing_ok=True)  # type: ignore[call-arg]
            log_path = data.get("log_path")
            if log_path:
                Path(log_path).unlink(missing_ok=True)  # type: ignore[call-arg]
        except OSError:
            pass
        return True
