# task-010 — 무GUI 재부팅 시험 결과

**2026-11-18 07:03~07:06 KST 직접 관측: PASS.** 사용자가 brownjeon 터미널에서 node_exporter 소유권 정정과 `sudo fdesetup authrestart`를 직접 실행했다. AI의 sudo 실행은 없다. 단일 계획 재부팅의 관측 결과이며 정전 복구·장기 운용을 증명하는 시험은 아니다.

## 실제 부팅과 관측 범위

- boot는 **2026-11-18 07:02:11 KST**로 변경됐다. 최초 SSH 복귀 관측은07:03:04, 상세 메인 관측은07:03:46이다.
- `/dev/console`은 root:wheel(UID0), `gui/501` 도메인은 없음(exit125), `who`의 console 로그인0건이었다. 기능 시험 종료와07:05:58 재조회에도 console UID0이다. **관측 시점에 GUI 세션 없이 서비스와 실제 기능이 동작함을 확인했다. 첫 관측 이전 전체 로그인 이력까지 소급 증명하지 않는다.**
- 새3개 서비스는 모두07:02:18에 시작했고 UID501/brownjeon·PPID1·runs1/never exited였다. 모델 runner 자식은 중복 serve와 구분한다.

| 서비스 | 재부팅 뒤 직접 확인 |
|---|---|
| Ollama | system PID305, 단일 `*:11434`, 앱 내장0.40.6. loopback/LAN 모두HTTP200 |
| Redis | system PID304, loopback IPv4/IPv6:6379, 양쪽PING PONG |
| Qdrant | system PID303, 단일 loopback6333/6334, 1.12.4,13개 컬렉션 모두green·exact count 합계14,109 |
| gateway | 기존 cron으로 PID409/8000 자동 복귀, deep3항목true |
| TTS | 기존 cron으로 PID445/8200 자동 복귀, 아래 실제 합성 PASS |
| node_exporter | system PID306/UID0/PPID1/running, metrics HTTP200·build info 확인 |

## 기존 인증과 실제 기능 (메인)

07:04:36부터 기존 StockInvest 키를 메모리에서만 사용해 시험했다. 키·컬렉션명·payload/vector·생성 본문·내부secret은 출력하지 않았다.

| 시험 | 결과 |
|---|---|
| `/v1/kb/collections` 인증 | 무키401·기존키200, 새 발급 없음 |
| 실제 KB 검색 | HTTP200·hits3·cached=false·score필드, 약1.391초. 기존 컬렉션 해시식별자1da7d77f309c, 매번 새 질의로 캐시 우회 |
| bge-m3 임베딩 | HTTP200·dim1024/vector_len1024·cached=false, 약0.051초 |
| llama3.1:8b 생성 | HTTP200·response_chars2/eval_count2·total_duration_ms3681, 약3.694초. num_predict8/num_ctx2048/temperature0으로 제한 |
| Ollama GPU | 두 모델 size_vram이 각각5,009,571,839/689,187,061bytes로 양수. 부팅 이후 타임스탬프 구간에서 Metal library/GPU선택·33/33 layers GPU offload 확인 |
| TTS 내부 인증 상태 | HTTP200·statusOK·warmedUp=true·device=mps·gpuMb2623·authConfigured=true |
| TTS 실제 합성 | HTTP200·audio/wav77,868bytes·44100Hz/mono38,912frames·약0.882초 음성, 요청 약0.902초 |
| 종료 시 deep/GUI | HTTP200·ollama/redis/qdrant=true, console UID0 |

위 속도는 기능 시험 수치이며 전후 성능 벤치마크가 아니다. 자동 TTS warmup과 KB 검색의 모델 로드를 거친 호출도 포함한다. private 결과는 M4 `/Users/brownjeon/services/home-m4-api/migration-task-010/headless-functional-20261118.json`(0600)에 보존했다.

## 권한·옛 기동 경로·보존

- 새3개 system plist는 root:wheel0644·UserNamebrownjeon이다. 기존 node_exporter 실행파일은 **root:wheel0755**, SHA256 `6fb6678b0ab1cc726b0ca7b9e9b68c696b1e21cfd0969ec84a5c161aa196c47a`로 정정 전과 내용이 같다. 관측한4개 LaunchDaemon 모두 인수인계서4절5번 기준을 충족했다. TheSecondBrain 키 서버·sshd·pf·계정 경계는 변경하지 않았다.
- Colima/limactl/docker 관련 프로세스0, 옛 VM/data디렉터리 존재. 기존 Redis/Colima LaunchAgents 파일 부재도 메인이 재확인했다. GUI 도메인 자체가 없어 재부팅 뒤 override를 disabled라고 직접 재확인했다고 쓰지 않는다. disabled 설정의 이전 실측과 이번 job 미기동 관측을 구분한다.
- 원본 VM/container/data는 최소 **2026-12-02 06:43:44 KST까지** 보존하고 이후에도 삭제는 별도 승인이다. 현재 native의 새 쓰기를 버리는 옛 원본 단순 복귀는 하지 않는다.
- 07:05:58 선택 crontab 재조회: gateway watchdog1·TTS watchdog1·Qdrant backup0. native 수동13개 백업 성공과 자동 스케줄 미등록을 구분한다. OpenClaw는 사용자 결정으로 이전·시험 제외이며 삭제하지 않았다.

## 독립 검증과 완료 범위

Tester가07:04:03~16 별도 읽기 전용으로 boot/console·GUI부재,3개 job/UID/ports/version,Redis양PONG,Qdrant13/14,109/green,deep,rootplist,옛VM/data존재,Colima미기동,node_exporter소유권/SHA/metrics를 PASS로 확인했다. Tester는 실제키·모델·KB검색·TTS 호출을 하지 않았으며 메인 기능 시험과 구분한다.

Ollama 중복 정리·Ollama/Redis/Qdrant LaunchDaemon 전환·계획 재부팅 후 무GUI 실제 기능 확인은 완료했다. gateway 앱 코드·버전은 변경하지 않았고 git commit/push·webhook 배포도 없다. 정전 등 비계획 부팅 때 FileVault를 직접 해제해야 하는 한계와 자동백업 미등록은 유지된다.

---

## 당시 준비 기록 (06:55~06:59, 아래 미실행 표현은 과거 상태)

**2026-11-18 06:55 KST 현재: 준비만 완료, 재부팅·무GUI 시험은 미실행.**

## 재부팅 전 관측

- FileVault On, `fdesetup supportsauthrestart` true. `/dev/console` 소유자는 brownjeon, 현재 boot는2026-10-19 17:09:43이다.
- Ollama·Redis·Qdrant가 system LaunchDaemon으로 brownjeon에서 실행되고 gateway deep3항목 true다. Qdrant 기존 키 인증·실제 uncached KB검색과 새 경로 수동 백업을 확인했다. [Qdrant 증거](qdrant-production-20261118.md).
- gateway는 기존 로컬 clone·cron watchdog, TTS도 기존 로컬 clone·cron watchdog을 유지한다. TTS는 재부팅 전 내부 인증 health/detail200, statusOK·warmedUp=true·device=mps·authConfigured=true·gpuMb2647, voices3을 확인했다. 짧은 일본어 합성은 HTTP200·audio/wav73772bytes·44100Hz/mono36864frames(약0.836초), 요청시간 약10.529초다. 내부 secret·음성 파일·응답 본문은 출력하지 않았다.
- OpenClaw는 사용자 결정으로 이전·이번 시험 대상에서 제외하며 삭제·기동 설정 변경은 하지 않는다.

## 권한 점검과 열린 결정

`/Library/LaunchDaemons`에서 관측한4개 중 새3개는 `UserName=brownjeon`, root:wheel0644다. 기존 node_exporter는 UserName 없음(root)이고 실행 파일 `/usr/local/bin/node_exporter`가 brownjeon:wheel0755라 인수인계서4절5번 기준에 어긋난다. 상위 `/usr/local/bin`과 그 상위는 root:wheel0755, 파일은 일반 파일이며 추가 ACL은 없다. SHA256 `6fb6678b0ab1cc726b0ca7b9e9b68c696b1e21cfd0969ec84a5c161aa196c47a`.

2026-11-18 06:59 KST 사용자가 **파일 소유권만 root:wheel로 정정**하기로 결정했다. **실제 변경·검증은 아직 대기 중이다.** 사용자 직접 입력 명령은 `/usr/bin/sudo /usr/sbin/chown root:wheel /usr/local/bin/node_exporter`이며 서비스 재시작은 필요하지 않다. 이 명령을 AI가 실행하거나 기존 소유권을 이미 정정했다고 주장하지 않는다.

## 사용자 직접 재부팅과 이후 확인

M4 brownjeon의 대화형 터미널에서 사용자만 다음 명령과 인증을 입력한다.

```bash
/usr/bin/sudo /usr/bin/fdesetup authrestart
```

SSH/API가 잠시 끊기며 재부팅 뒤 화면 로그인은 하지 않는다. 메인은 기존 Ubuntu 경유 SSH가 돌아오면 다음을 확인한다.

1. boot 시각 변경·console owner·GUI 로그인 부재를 기록한다. 관측하지 못한 기간까지 무GUI라고 소급 단정하지 않는다.
2. Ollama/Redis/Qdrant system job·실행 사용자·단일 리슨·원래 비활성화된 GUI 경로 부재를 확인한다.
3. deep3항목, 무키401/기존키200, 실제 uncached KB검색을 확인한다.
4. 기존 모델 임베딩·생성과 Ollama GPU 사용, 내부 인증 TTS 합성·MPS 상태를 확인한다.
5. Colima 재기동 부재·옛 VM/data 보존 및 최종 LaunchDaemon 권한 점검 결과를 구분해 기록한다.

접속이 복귀하지 않으면 사용자가 모니터로 부팅/디스크 해제 상태를 확인한다. GUI에 로그인해 복구하면 해당 회차를 무GUI 성공으로 표시하지 않는다. FileVault가 켜진 정전·비계획 재부팅의 수동 해제 한계는 유지된다.

운영문서 정적 Reviewer 검토는 PASS이며 실제 SSH/기능 QA와 별개다. Reviewer가 지정 섹션 검색 중 README 관련 언급 일부와 compose 서비스 정의 일부도 읽었음을 보고했다. 범위 밖 수정·외부 검토 전송은 없었다. 이번 변경 범위의 diff whitespace 검사는 통과했다. 저장소 전체 검사에는 다른 기존 설정 파일의 trailing whitespace가 남아 있어 별도 구분하고 수정하지 않았다.
