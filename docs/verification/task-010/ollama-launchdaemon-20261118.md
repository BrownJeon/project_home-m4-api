> **최종 상태(2026-11-18 07:06 KST): 무GUI 재부팅 뒤 실제 기능 확인 완료.** [재부팅 결과](headless-reboot-20261118.md)를 따른다. 아래 PID·남은 단계 표기는 재부팅 전 당시 관측 이력이다.

# task-010 — Ollama 실제 LaunchDaemon 전환 증거

2026-11-18 KST, Codex 메인 직접 관찰. 사용자 승인 범위는 기존 두 서버 정리·동일 M4의 단일 daemon 전환이다. sudo/비밀번호는 brownjeon 사용자가 직접 입력했다. 모델·실행파일·계정·gateway 배포는 변경하지 않았다.

## 실제 진행과 현재 상태

- 00:00 이전 조정 operator는 GUI job을 disable하고 앱 서버3735만 TERM한 뒤 체인 검사에서 중단했다. CLI7431과 API는 유지됐지만 직접 LAN11434는 중단됐다. 정확한 검사 실패 원인은 미확정이다. 사전 격리 QA와 실환경 성공은 구분한다.
- 대기 helper는 시간 만료됐고 arm operator도 종료했다. 해당 방식은 폐기했다.
- 사용자가 단순 `/usr/bin/sudo /bin/launchctl bootstrap system /Library/LaunchDaemons/com.miraclepenguin.ollama.plist`를 실행했다. 00:11:07 system PID28497과 기존 CLI7431을 함께 확인했다.
- 00:12:03 메인은 CLI7431의 UID501·serve 인수·실제 앱 바이너리·lstart 및 전체 listener 집합을 재확인하고 SIGTERM했다. CLI는 종료됐고 PID28497 하나만 남았다. 기존 disabled GUI job bootout 성공(code0).
- 00:16:44 재조회: system job running, username brownjeon, PID28497/PPID1/UID501, lstart `Wed Nov 18 00:10:21 2026`, runs1, never exited. 이전3735/7431 부재.
- `lsof` 단일 PID28497, `IPv6 *:11434 (LISTEN)`. 실제 IPv4 loopback·LAN HTTP도 성공했다.
- GUI job `gui/501/com.ollama.ollama` 미등록(launchctl113), print-disabled의 해당 label은 disabled.

## 설치 설정

- `/Library/LaunchDaemons/com.miraclepenguin.ollama.plist`: regular root:wheel0644, SHA256 `f1019d26eda3960285104a677cf757757827084d279e29f476ae9b40140946a7`.
- UserName brownjeon, `/Applications/Ollama.app/Contents/Resources/ollama serve`, HOME `/Users/brownjeon`, OLLAMA_HOST `0.0.0.0:11434`, 모델 `/Users/brownjeon/.ollama/models`.
- 기존 앱 내장0.40.6과 모델 유지. root 실행·업데이트·Homebrew 설치 없음.

## 기능·가속·도달성

| 확인 | 직접 결과 |
|---|---|
| M4 loopback/LAN `/api/version` | HTTP200, version0.40.6 |
| M2 및 Ubuntu LAN `/api/version` | HTTP200, version0.40.6 |
| gateway `/health/deep` | HTTP200, ollama/redis/qdrant 모두true |
| gateway `/v1/embed`, bge-m3 | HTTP200, dim1024/vector_len1024, cached=false, 0.134초 |
| gateway `/v1/generate`, llama3.1:8b | HTTP200, response_chars3, eval_count3, total_duration_ms135, 요청0.163초 |
| `/api/ps` 모델 상주 | bge-m3 size/size_vram689187061, llama3.1:8b size/size_vram5009571839, context4096/2048 |
| 새 daemon stderr | Metal library 초기화, Apple M4 Pro GPU 선택, 33/33 layers GPU offload |

생성은 num_predict8·num_ctx2048·temperature0으로 제한했다. 설치된 두 소형 모델만 사용했고 다운로드는 없었다. 위 수치는 첫 테스트로 모델을 올린 뒤 측정한 warm 결과이며 전환 전과의 속도 비교나 성능 벤치마크가 아니다. 첫 테스트 출력 유실로 구조 검증을 한 번 재실행했다. 기존 API 키는 로컬에서 전달만 했고 값·벡터·응답 본문·전체 환경은 출력/기록하지 않았다. 정상 model runner 자식과 중복 serve는 구분한다.

## 독립 QA와 한계

Tester는 00:17:49 별도 읽기 전용 조회로 job·UID·단일listener·옛PID부재·GUI disabled/미등록·plist 소유/권한/SHA·version/deep를 PASS로 확인했다. LLM 호출·Metal은 메인 직접 검증이며 Tester 범위는 아니다.

**Ollama 현 세션 전환은 완료했지만 전체 task는 진행 중이다.** Redis·OpenClaw·Qdrant와 무GUI 재부팅·그 뒤 Metal/TTS 확인은 남았다. 자동 로그인 없이 재부팅 복귀, 정전 후 FileVault 해제, 전체 서비스 최종 QA 완료를 주장하지 않는다. git commit/push·gateway 재배포 없음.
