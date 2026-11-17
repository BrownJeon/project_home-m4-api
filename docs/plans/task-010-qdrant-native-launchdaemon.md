> **최종 상태(2026-11-18 07:06 KST): 이전·무GUI 재부팅 검증 완료.** [실제 재부팅 결과](../verification/task-010/headless-reboot-20261118.md)를 따른다. 아래 준비·대기·미실행·이전 PID는 당시 이력이며 완료한 설치/전환 도구를 다시 실행하지 않는다.

> **현재 운영 상태(2026-11-18 06:53 KST): 전환·기능 확인 완료.** 사용자 bootstrap 뒤 native 1.12.4/PID91936·13컬렉션14,109포인트·기존키 인증·실제KB검색·native 수동백업13개를 확인했다. [운영 증거](../verification/task-010/qdrant-production-20261118.md)를 따른다. 자동백업 스케줄은 미등록, 무GUI 재부팅은 남았다. 옛 VM/container/data는 최소2026-12-02 06:43:44 KST까지 보존하고 이후에도 삭제는 별도 승인이다. **아래 준비·실행대기 문구는 당시 이력이며 완료한 전환 도구를 재실행하지 않는다.**

> **설치 확인 완료(2026-11-18 05:53 KST).** root plist SHA/권한/UserName/nofile/config 일치를 확인했고 새 system job은 아직 미등록이다. 현재 최종 실행 도구 검토·QA를 준비하며 기존 production은 유지한다.

> **최신 메인 상태: A 격리 실복원 PASS, B 운영 설정 staging 완료·사용자 root 설치 대기.** [05:17 재시험 증거](../verification/task-010/qdrant-snapshot-compatibility-20261118.md)를 따른다. 아래 A 미실행 표현은 당시 초안 이력이다. 최종 전환 C·무GUI 시험은 아직 미실행이다.

> **현재 메인 실행 상태(2026-11-18): A1/A2 준비 완료, 격리 검증 도구 수정·독립 검토 중.** 공식 macOS 1.12.4 파일과 약250MB 온라인 full snapshot을 M4 로컬에 보존했다. 기존 production Qdrant는 계속 실행 중이며 A3/B/C는 미실행이다. 아래 문서작성자의 미실행 설명은 초안 작성 범위다.

# task-010 — Qdrant v1.12.4 네이티브 LaunchDaemon 이전안

**미실행·검토 초안 — 2026-11-18.** 이번 산출물은 계획 문서 한 개다. 다운로드·snapshot 생성·복원·프로세스/컨테이너/GUI 변경·sudo를 실행하지 않았다. 최신 task 지시에 따라 Codex가 후속 실행을 담당할 수 있지만, 서비스별 사전 고지·독립 검토·사용자 직접 sudo 원칙은 유지한다. 다른 작업자의 변경을 되돌리지 않는다.

근거는 [[task-010-m4-service-launchdaemon-migration]], [기존 백업 스크립트](../../scripts/backup_qdrant.sh), [KB 저장 순서](../../app/kb.py), [운영 문서 §9.6](../local-llm.md)와 메인의 지정 실측 전달이다. 본 문서작성 역할은 M4에 접속하지 않았다.

## 범위와 현재 기준

- **Q2: 같은 Qdrant v1.12.4를 같은 M4의 native 프로세스로 이전**한다. 업그레이드·추가 런타임·새 DB 스키마·모델 재임베딩을 하지 않는다.
- Ollama·Redis는 전환·검증 완료 상태를 유지한다. OpenClaw gateway/daily는 사용자 최신 결정으로 이전에서 제외됐다. OpenClaw 삭제·중지 지시로 확대하지 않는다.
- 기존 `home-m4-qdrant` 컨테이너, Colima VM, `/Users/brownjeon/services/qdrant_storage` 원본은 **전환 시각부터 최소 14일 보존**한다. 기간 경과만으로 삭제하지 않으며 삭제는 별도 승인이다.
- 메인 관찰: 기존 이미지 v1.12.4, image ID `sha256:241edb9d7778327516ef218f8c74e1bd61b5ea42cd4f193cb8d0896199705636`, VM 내 uid0:0, restart `unless-stopped`, host loopback `6333/6334`, 원본 bind `/Users/brownjeon/services/qdrant_storage:/qdrant/storage` RW. running/stopped 컨테이너는 이것 하나였다. 실제 실행 직전 재확인한다.
- Colima는 context `colima`, vz/aarch64/virtiofs, 메모리 4GiB였다. CLI 자식 PATH는 `/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin`을 명시한다. SSH 기본 PATH 오류를 VM 고장으로 오인하지 않는다.
- 13 collections, 합계 13,983 points, 모두 green, aliases 0, 각 1 shard, 12개 1024/Cosine·1개 768/Cosine였다. 이는 **사전 관찰값**이며 합법적인 후속 쓰기로 달라질 수 있다. 최종 합격 기준은 최종 frozen 원본과의 일치다.
- 이름·payload·vector·실제 검색 응답을 채팅·stdout·일반 로그·명령 인수로 출력하지 않는다. 필요한 원문은 M4의 0700 디렉터리/0600 private JSON에만 저장한다. 외부에는 개수·해시 식별자·비교 성공 여부만 보고한다.

## 일관성과 중단 경계

1. **A 사전 준비·호환성 시험은 기존 서비스 유지 상태**에서 한다. 온라인 snapshot 이후에도 원본은 바뀔 수 있으므로, 나중의 live 원본 count/search와 초기 복원본을 무조건 같은 시점으로 비교하지 않는다.
2. **C 최종 전환에서는 먼저 old Qdrant를 정상 종료**한다. 그 뒤 원본의 cold copy를 만들고, 복사본만 여는 격리 exporter에서 최종 full snapshot과 비교 기준을 만든다. 온라인 snapshot 뒤 원본에 추가된 정상 쓰기를 버리는 간극을 제거한다.
3. `app/kb.py`의 collection create는 Qdrant 생성 성공 뒤 Redis 메타를 쓴다. delete도 Qdrant 처리 뒤 Redis 메타를 지우며, upsert는 임베딩 뒤 Qdrant에 쓴다. **Redis 전체를 중지하거나 API 전체를 내리지 않는다.** old 종료 전에 수락된 진행 중 작업의 결과·Redis 메타 후처리를 구분하고, 최종 exporter와 Redis collection index/모델/차원을 private 기준으로 복수 시점 대조한다. old 종료 뒤 exporter/복원 검증 동안 및 production 공개 직전에 메타를 간격 관찰해 안정·일치 여부를 기록한다. 변동/새 불일치면 진행을 멈추고 보고한다. 기존 코드에 in-flight 열거 기능이 없으므로 이 관찰은 늦은 pipeline 부재나 두 DB 원자성을 증명하지 않으며 관측시점 일치로만 보고한다. 기존부터 있던 불일치는 이전 실패·데이터 삭제 대상으로 자동 해석하지 않는다.
4. old 종료 후 production 6333 공개 전까지 Qdrant 요청은 실패/대기할 수 있다. 새 native의 격리 포트에는 gateway를 연결하지 않는다. 별도 write-gate 코드·방화벽·클라이언트 설정 변경을 이번 계획의 숨은 전제로 추가하지 않는다.
5. **6333 공개 뒤 native가 새 쓰기를 받았다면 옛 원본으로 단순 복귀하면 그 쓰기를 잃을 수 있다.** 공개 전 복구와 공개 후 최신 쓰기 보존 복구를 아래에서 구분한다.

최종 전환 전에는 KB 검색·적재가 수분, 예상 최대 약 10분 중단될 수 있음을 고지한다. 대용량 복사/복원 사전 측정으로 이 범위를 넘을 것으로 예상되면 중지 전에 시간안을 정정한다. 모델 상주나 연결 존재만으로 새로운 승인/완료 조건을 만들지 않는다. 실제 진행 중 요청 또는 고지 범위를 넘는 영향이 확인되면 그 영향만 추가 판단한다. LLM 일반 호출과 Redis는 계속 유지한다.

## 로컬 배치안

모든 실행·데이터·config·로그는 **M4 로컬 디스크**에 둔다. NFS에서 daemon을 실행하지 않는다. 아래의 `<run-id>`는 실제 한 번 정한 고유 작업 폴더명이며 재시도 때 기존 파일을 덮어쓰지 않는다.

| 용도 | 경로·권한 |
|---|---|
| native 실행 파일 | `/Users/brownjeon/services/qdrant-native/bin/qdrant-1.12.4`, brownjeon, 0700 |
| 설정 | 같은 루트의 `config/preflight.yaml`, `config/final-verify.yaml`, `config/production.yaml`, 0600 |
| 초기 시험 데이터 | 보호된 online-backup/isolated-verification-20261118/test-native-storage, 새 0700 디렉터리 |
| 최종 운영 데이터 | 같은 루트의 `data/production-20261118`, 새 0700 디렉터리 |
| native snapshot/log | 같은 루트의 `snapshots/`, `logs/`, 0700; 파일 0600 |
| 이전 보호 자료 | `/Users/brownjeon/services/home-m4-api/migration-task-010/qdrant-final-20261118/`, 0700 |
| 보호 자료 내부 | archive·수신 SHA·online/final snapshot·private JSON·cold copy·GUI 원본·receipt. 기존 운영 백업 정리 범위와 분리 |
| system plist | `/Library/LaunchDaemons/com.miraclepenguin.qdrant.plist`, root:wheel 0644 실제 파일 |

원본 경로의 소유권·권한·데이터는 바꾸지 않는다. cold copy 읽기에 권한이 필요하면 사용자에게 **복사 명령만** sudo로 요청하고 소유권 조정도 새 복사본에 한정한다. root가 native 또는 사용자 쓰기 가능한 바이너리를 실행하지 않는다. 파일 도구는 시스템 절대경로를 사용하고, job은 반드시 `UserName=brownjeon`으로 실행한다.

## A. 서비스 유지 상태의 파일 준비·온라인 복원 시험

### A1. 공식 파일과 공간·포트 확인

- 공식 자산: `https://github.com/qdrant/qdrant/releases/download/v1.12.4/qdrant-aarch64-apple-darwin.tar.gz`, 관찰 크기 **22,943,654 bytes**. release API에는 공식 digest가 없었다. 수신 파일의 SHA-256은 재사용·전송 동일성 영수증이며 공식 서명 검증으로 표시하지 않는다.
- HTTPS로 고유 private 임시 파일에 받는다. 내려받기 실패·크기 불일치·archive가 단일 regular `qdrant` member가 아님·절대경로/`..`/symlink/hardlink 포함이면 추출하지 않는다. brownjeon 권한으로 빈 staging에만 추출하고 실행 파일을 0700으로 준비한다. 기존 파일을 덮어쓰거나 보안 정책을 우회하지 않는다.
- 전체 snapshot·cold copy·native 복원·초기 시험본을 동시에 수용할 로컬 공간과 실제 읽기/복원 시간을 확인한다. 오래된 데이터 삭제를 공간 확보 방법으로 자동 선택하지 않는다.
- native 시험용 `127.0.0.1:16333/16334`가 실제로 비었는지 확인한다. 기존 6333/6334와 PID·프로세스 정체를 기록한다. 빈 lsof의 예상 종료 1과 권한/조회 오류를 구분한다.

### A2. 온라인 full snapshot과 비교 기준

`POST /snapshots`로 full-storage snapshot을 만들고 `GET /snapshots/{name}`으로 M4 private 경로에 다운로드한다. 반환 이름·크기·status·전체 HTTP 결과를 private JSON에 보존한다. snapshot 이름은 단일 안전 basename인지 검증한 뒤 경로에 사용하며 URL 인코딩한다. snapshot은 본문을 표시하지 않고 해시·바이트 수로만 식별한다.

초기 baseline을 같은 snapshot 시점에 맞추기 위해, **같은 snapshot을 기존 고정 이미지의 새 격리 reference exporter와 native 시험본 양쪽에 복원**하는 방식을 권고한다. reference는 `--network none`, host publish 없음, 독립 새 storage, 입력 snapshot read-only bind이며 기존 원본을 열지 않는다. 아래 C의 전송 helper를 재사용하므로 다른 패키지/네트워크 노출을 추가하지 않는다. live 원본과의 관찰값은 참고로 별도 기록하며 시점 차이를 손실로 판정하지 않는다.

이미지의 실제 qdrant 실행 경로·entrypoint·지원 옵션을 먼저 확인한다. `/qdrant/qdrant`를 사용할 경우 실제 파일임을 확인하고 명시적 `--entrypoint`로 기동한다. 추정한 이미지 기본 CMD에 옵션을 무작정 덧붙이지 않는다.

### A3. native 격리 복원

전달받은 v1.12.4 `src/main.rs` 확인에 따르면 `--storage-snapshot`, `--config-path`, `--disable-telemetry`가 지원된다. 새 빈 storage에 다음 형태로 brownjeon 권한의 native만 기동한다. 이 코드는 실행 형태를 보이는 **명령안**이며 아직 실행하지 않았다.

```bash
/Users/brownjeon/services/qdrant-native/bin/qdrant-1.12.4 \
  --config-path /Users/brownjeon/services/qdrant-native/config/preflight.yaml \
  --storage-snapshot /Users/brownjeon/services/home-m4-api/migration-task-010/qdrant-online-backup-20261118/full-snapshot-2026-11-17-19-46-54.snapshot \
  --disable-telemetry
```

최소 config의 의미는 아래와 같다. 실제 `<run-id>`를 치환하고 사용 버전에서 파싱·적용된 경로/포트를 확인한다. snapshot 입력과 storage를 겹치지 않는다.

```yaml
storage:
  storage_path: /Users/brownjeon/services/qdrant-native/data/preflight-<run-id>
  snapshots_path: /Users/brownjeon/services/qdrant-native/snapshots
service:
  host: 127.0.0.1
  http_port: 16333
  grpc_port: 16334
```

reference와 native에 아래 공통 비교를 적용한다. 복원·비교 실패면 production을 건드리지 않고 중단한다. 통과 후 시험 native는 직전 PID·uid·실제 파일·인수·시작 시각을 재확인해 정상 종료하고, 시험용 PID·16333/16334가 정리됐는지 확인한다. PID를 고정하거나 `pkill/killall`을 쓰지 않는다. reference도 이번에 만든 정확한 container ID만 정상 종료·제거한다. 시험 snapshot과 증거는 보존한다.

## 공통 비교 기준 — private 자료, 자동 검증 도구는 후속 구현

| 비교 | 기준 |
|---|---|
| 버전·상태 | 양쪽 version 1.12.4, 모든 collection green. HTTP 200뿐 아니라 API status/result 확인 |
| 식별자·alias | collection 집합·alias의 canonical private JSON 일치; stdout은 해시/개수/일치 bool만 |
| 개수 | collection별 `POST .../points/count`의 `exact=true` 결과 일치. 초기 13,983을 최종 고정값으로 사용하지 않음 |
| schema | vector 차원·거리·이름 구조, shard·관련 collection 설정, payload index schema 비교. 가변 최적화 진행 수치를 정적 schema와 섞지 않음 |
| 검색 | 각 nonempty collection에서 검증된 scroll로 얻은 최대 3개의 저장 vector를 private하게 읽어 동일 vector/topK 요청. payload 없이 IDs·scores를 비교; 새 Ollama 임베딩 호출 없음 |
| 수치 | 상위 score 정렬·공통 ID score는 `abs_tol=1e-5`, `rel_tol=1e-5` 사전 기준. 서로 다른 ID는 양쪽 cutoff score와 같은 동률 경계에서만 허용하고 tie count를 별도 기록. 통과시키려고 오차를 사후 확대하지 않음 |
| 빈 collection | exact count 0·schema/alias 비교로 표시. 실행하지 않은 검색을 PASS로 만들지 않음 |
| 전체 논리 데이터 | frozen 양쪽의 모든 point ID·payload·모든 vector를 batch로 순회한다. ID 유일성·중복 cursor·pagination 진전·exact count 상한을 검증하고, canonical JSON의 per-point SHA256을 순서 독립 XOR+sum(mod 2^256)+count로 집계해 최종 SHA256을 비교한다. 객체 key는정렬하고 배열순서는보존하며 비유한수는거부한다. named/sparse 구조도전체포함하되 현재자료는dense뿐이다. 응답/누적바이트·페이지·전체시간한도를사전에정해초과시실패하며원문은출력하지않는다. |
| snapshot | 생성 파일·다운로드/`docker cp` 파일의 크기·SHA 영수증 일치. count/search 비교는 모든 payload 바이트 전수 검증과 구분 |

검색 요청은 v1.12.4가 지원하는 실제 query API와 해당 vector 구조에 맞춘다. sample IDs·vector·점수 원문은 private JSON만 사용한다. 생성·임베딩이나 collection 재생성으로 시험 데이터를 만들지 않는다.

## B. production 설정·plist 준비 — 아직 전환하지 않음

A 통과 후 `production.yaml`은 새 운영 storage, native snapshot 경로와 loopback `6333/6334`를 지정한다. 최종 검증용 `final-verify.yaml`은 **같은 새 운영 storage**에 격리 포트 `16333/16334`를 지정한다. 두 native가 같은 storage를 동시에 열지 않는다.

검토할 plist의 핵심은 다음과 같다. 실제 config·bin·로그 경로, 소유·권한·symlink 부재와 root 실행 방지, 빈/기존 system label·override·설치 대상 여부를 확인한다. 기존 대상이 있으면 덮어쓰지 않고 원본 보존 후 검토한다.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.miraclepenguin.qdrant</string>
  <key>UserName</key><string>brownjeon</string>
  <key>ProgramArguments</key><array>
    <string>/Users/brownjeon/services/qdrant-native/bin/qdrant-1.12.4</string>
    <string>--config-path</string><string>/Users/brownjeon/services/qdrant-native/config/production.yaml</string>
    <string>--disable-telemetry</string>
  </array>
  <key>EnvironmentVariables</key><dict><key>HOME</key><string>/Users/brownjeon</string></dict>
  <key>WorkingDirectory</key><string>/Users/brownjeon/services/qdrant-native</string>
  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/>
  <key>SoftResourceLimits</key><dict><key>NumberOfFiles</key><integer>65536</integer></dict>
  <key>HardResourceLimits</key><dict><key>NumberOfFiles</key><integer>65536</integer></dict>
  <key>StandardOutPath</key><string>/Users/brownjeon/services/qdrant-native/logs/stdout.log</string>
  <key>StandardErrorPath</key><string>/Users/brownjeon/services/qdrant-native/logs/stderr.log</string>
</dict></plist>
```

**상시 job에는 `--storage-snapshot`을 넣지 않는다.** 자동 재기동마다 복원을 반복하는 구성으로 만들지 않는다.

검토한 XML을 M4 보호 staging에0600으로준비하고 사용자에게 대상부재/symlink가드 뒤 `/usr/bin/sudo /usr/bin/install -o root -g wheel -m 0644 <검토된staged파일> /Library/LaunchDaemons/com.miraclepenguin.qdrant.plist`를제시한다. 메인은root설치물전체바이트·검토SHA·일반파일·root:wheel0644·UserName·인자·config/local경로를직접대조한다. staging조회와설치가원자적이라고주장하지않고 **설치후불일치면bootstrap하지않는다.** 검증된root소유파일만기동하므로사용자쓰기가능stage파일의변경을그대로신뢰하지않는다. 각실패뒤다음명령을이어가지않는다. 이 단계에서 bootstrap하지 않으므로 KB는 계속 기존 서비스를 사용한다.

## C. 최종 전환 — 정상 종료 뒤의 frozen 원본으로 다시 복원

| 순서 | 실행·중단 조건 |
|---|---|
| C1 | 구체 명령·중단 범위를 고지한다. image/container ID·bind 원본·restart 정책·현재 collection/Redis 메타 기준·진행 중 KB 요청을 재확인한다. 다른 컨테이너가 생겼다면 Colima 정지 영향을 재검토하고 임의로 내리지 않는다. |
| C2 | `gui/501/com.miraclepenguin.colima`와 원래 사용자 plist를 확인한다. 원상태를 저장하고 `enabled/false`·`disabled/true` 두 표기를 정확한 label로 구분한다. job이not-running임을확인하고 원래 enabled였을 때만 disable→결과확인한다. **이시점bootout/파일이동은하지않는다.** 확인되지않은자식그룹정리로VM이먼저내려가는것을피한다. GUI정리는C7에서VM정지후진행한다. 상태확인불가면변경하지않고중단하며 disable과bootout은구분한다. |
| C3 | 정확한 기존 container에 충분한 종료 제한으로 원래restart정책을보호기록한뒤 `docker update --restart=no <정확ID>`를확인한다. 실제imageentrypoint는PID1bash의TERMtrap뒤wait가143으로끝날수있으므로직접Dockerstop을첫신호로쓰지않는다. 컨테이너내실제Qdrantchild PID의exe/start_ticks를직전재검증해직접SIGTERM하고dockerwait/정상exit0/noOOM/stopped를확인한다. 각update/exec/wait직전fullID/image/mount/policy기대값도재확인한다. SIGKILL·timeout·exit137 등을 정상 저장으로 표시하지 않는다. 컨테이너를 삭제하거나 원본에 chown하지 않는다. |
| C4 | old storage를 새 private **cold copy**로 복사하고 파일 개수·바이트·private manifest 등 복사 영수증을 만든다. 원본은 그대로 둔다. 이 이후 원본은 old 복구 외의 프로세스가 열지 않는다. |
| C5 | 고정 image ID의 새 임시 exporter를 `--network none`, publish 없음, restart=no로 실행한다. **cold copy만 RW bind**하고 원본 mount는 절대 주지 않는다. config에서 storage와 snapshot 출력 경로를 명시한다. telemetry를 끄며 native/system 작업은 실행하지 않는다. |
| C6 | exporter에서 full snapshot을 생성하고 최종 collection/count/schema/alias·저장 vector 기반 검색 기준을 수집한다. snapshot은 `docker cp`로 M4 private 폴더에 보존하고 크기·해시·private JSON을 검증한다. Redis 메타 후처리/정합성도 이 frozen 기준과 대조한다. |
| C7 | exporter를살린채 **fresh production storage**에최종snapshot을 final-verify.yaml(16333/16334)로복원한다. 같은frozen exporter와전체논리데이터/검색동등기준을직접대조한다. live원본이나이전online시험본을production으로승격하지않는다. |
| C8 | 검증native를정상TERM/exit0으로종료하고자기exporter도정확ID정상stop/remove·attachclient정리를확인한다. 그뒤colima stop으로VM을정지하고 GUIcolima bootout/원본plist보존이동을완료한다. 6333/4·시험16333/4와기록된colimaDNS53리스너해제를확인하며무관프로세스를종료하지않는다. |
| C9 | Redis제한KB메타를간격재관찰하고frozen collection/schema와현재관측시점의정합성·기존차이여부를기록한다. 새불일치/변동은자동수정/삭제없이중단한다. 늦은pipeline不存在나두DB원자성은보장하지않는다. 원본컨테이너는restart=no로정지보존하고원래unless-stopped정책은복구영수증에저장한다. |
| C10 | 운영store writer와모든대상포트가없고 rootplist/config/UID/nofile가맞으며systemjob이아직없음을재확인한다. receipt에원본fullID/정책/VM/data및최종snapshot/hash/검증결과를기록한다. 실제운영공개시각은아직TBD이므로14일보존종료시각은공개후기입하고그전에는삭제하지않는다. 사용자에게단순sudo bootstrap만제시한다. 실패때는원본현재running/stopped/policy와자기자원정리상태를보고하고메인이관측상태로복구를판단한다. |

```bash
# M4 brownjeon 사용자가 직접 sudo 입력. AI가 sudo를 대신 실행하지 않음.
/usr/bin/sudo /bin/launchctl bootstrap system /Library/LaunchDaemons/com.miraclepenguin.qdrant.plist
```

sudo 실패를 성공으로 표시하거나 자동 재시도하지 않는다. bootstrap 뒤에는 system job PID와 native 실제 실행 파일·인수·uid501/PPID1, 단일 프로세스의 loopback 6333/6334를 확인한다. old VM/container는 stopped 상태를 유지한다. snapshot 복원이 daemon 기동 때 다시 실행되지 않는지도 확인한다.

`/health/deep`는 HTTP 200뿐 아니라 **ollama/redis/qdrant 각각 true**를 확인한다. 기존 Redis 메타를 쓰는 실제 KB 검색을 private하게 한 번 검증하며 key·검색 payload를 출력하지 않는다. production 노출 뒤 새 writes가 들어올 수 있음을 복구 판단에 반영한다. 독립 QA는 실제 수행 범위를 기록하고, 무GUI/authrestart·장기 지속성은 후속 검증으로 남긴다.

### exporter 통신 helper의 후속 구현 계약

이미지에는 curl/wget/Python이 없고 `/bin/bash`가 있다. M4 Python stdlib이고정`--context colima`및예상localDockerendpoint를검증한후 **정확한 신규 exporter container ID**에 `docker exec -i ... /bin/bash`를 사용하고 `/dev/tcp/127.0.0.1/6333`로 HTTP를 전달한다. host port publish나 네트워크 권한 확대를 하지 않는다. reference/exporter는log-driver none으로일반Docker로그에private이름이남지않게하고,필요한native로그는0700/0600경로로만보존한다. 검색은 POST도 필요하므로 GET만 지원하는 도구로 잘못 제한하지 않는다.

- HTTP request는 길이를 바이트로 계산한 `Content-Length`, `Connection: close`, URL 인코딩된 경로를 사용한다. 요청/응답 원문을 command line·stdout으로 내보내지 않는다.
- M4에서 `http.client.HTTPResponse` 등으로 상태·Content-Length/chunked framing을 해석한다. 청크 구분자를 JSON에 섞어 파싱하지 않으며, 비정상 status·오류 응답·timeout·잘린 body는 실패다.
- subprocess 제한 시간·입출력 크기 제한·private 파일 권한·안전한 snapshot basename·일관된 오류 처리를 검토·격리 QA한다. 결과는 개수/해시/성공 bool만 보고한다.
- 이는 별도 후속 도구 구현이며 **이 계획 작성으로 실행·QA된 것이 아니다.** A의 reference와 C의 final exporter에 재사용한다.

## 실패 시 복구와 데이터 보존

**production 6333 공개 전:** 만들어진 native job이 있으면 사용자 직접 sudo로 disable/bootout한다. native PID·포트·storage writer가 없음을 확인한다. 실제 VM/container가이미정상실행중이면그대로검증하며불필요한start를반복하지않는다. stopped인경우에만기존PATH/명시적colima context로VM을기동하고 **보존한 기존 container ID**가stopped일때start한다. old가비정상/SIGKILL/exit137종료했거나정상종료가미확인이라면원본재기동전에정지된원본의보호사본을먼저확보한다. 사본확보가불가하면한계와복구선택을사용자에게알리고원본을자동변경하지않는다. 기존 원본 bind·버전·loopback·KB/deep 상태를 확인한다. GUI plist를 원래 경로/권한으로 복구하고 enabled 상태였으면 enable한다. Colima가 이미 running일 때 `RunAtLoad`를 무조건 다시 제출하지 말고 원래 job의 등록 상태와 중복 실행 영향을 확인한다. 생성한 native 자료와 실패 증거도 지우지 않는다.

**production 공개 뒤:** native에 새 쓰기가 없음을 확인한 경우에만 위 단순 복구를 쓴다. 새 쓰기가 있거나 여부를 확정하지 못한 경우에는 옛 원본으로 즉시 돌려 무손실 복구했다고 주장하지 않는다. 새 native storage·snapshot을 보존하고, native 정상 정지 후 격리 포트에서 최신 snapshot을 확보하는 등 **최신 상태를 살리는 복구안**을 먼저 정한다. 원본 14일 보존 조건 때문에 old 원본에 새 snapshot을 덮어쓰지 않는다. 필요하면 새 복구 경로/컨테이너를 검토하며 고지 범위를 넘는 중단과 선택은 사용자에게 알린다.

어느 경우에도 `colima delete`, 기존 `docker rm`, image prune, 원본/VM 디렉터리 삭제를 실행하지 않는다. 14일 영수증에는 전환 KST·최소 보존 종료 시각·보존 대상 경로/ID·삭제 별도 승인을 기록한다. 임시 exporter remove는 이번에 새로 만든 정확한 ID에 한정하며 기존 컨테이너 보존과 구분한다.

## 백업 스크립트·운영문서 후속 정정

현재 작성 범위는 계획 문서 하나이므로 아래 코드를 수정하거나 cron을 등록하지 않는다.

- `backup_qdrant.sh`의 기본 URI를 실제 native loopback에 맞추고 `QDRANT_SNAPSHOT_DIR`을 새 native snapshot 경로로 분리한다. 컨테이너 내부 `file:///qdrant/...` 복원 예시는 native의 실제 파일 경로로 정정한다.
- 기존 스크립트는 collection별 snapshot이며 이 이전의 full-storage snapshot과 구분한다. `mapfile`이 요구하는 Bash 실행 조건도 실제 M4 interpreter로 확인한다. 이를 이유로 새 Bash/패키지를 자동 설치하지 않는다.
- 기존 `rm -mtime` 정리는 **migration 보호 경로·old VM/container/data를 포함하지 않아야 한다.** mtime이 오래됐다는 이유로 전환 직후 기존 자산을 지우면 전환 시각부터 14일 보존 조건을 어긴다. 보존 기간 경과도 삭제 승인으로 간주하지 않는다.
- §9.6.1의 cron 미등록은 기존 미해결이다. 기본값/경로 정정이나 수동 snapshot 성공을 자동 백업 운영 완료로 표시하지 않으며, 새 cron을 임의 등록하지 않는다.

이 계획의 완료는 문서 초안 작성이다. A/B/C 실행·snapshot 호환성·데이터 비교·운영 전환·독립 QA·무GUI 시험은 아직 수행하지 않았다.

## 메인 준비 증거

- 공식HTTPS archive22943654bytes, localSHA0ef254473a46500f1d49eb1a212575d820b331d9afcfda1bd9ad20b5e030a3c7. 단일regularqdrant를추출하고Mach-Oarm64/--version1.12.4확인, binarySHA9c35aa93e2bc44260e991e1b220cd59e3eed82e7ac12133ae33dabfdd6a8f9b9. 공식digest미제공이므로서명검증으로표기하지않는다.
- 2026-11-18 04:46~47 onlinefullsnapshot 생성/download250267136bytes, SHA8bc0795b9bb6160a0b3fca9892770a220af53b28f38716936f2b4ccce3d201ba. 위privateonlinebackup에manifest/inventory각0600보존. 사용자데이터원문출력없음. 기존production정상유지.
- 04:50 현재M4여유223.69GiB, VMoverlay여유약18GiB. 테스트16333/4빈포트. 현재crontab의Qdrant/snapshot관련등록0개. 실제백업script는services/home-m4-api와home-m4-api-run두경로에존재하며관련LaunchAgent여부는추가확인한다.

## 격리 검증 구현·보고 범위

현재 verifier는 `scripts/launchd/verify-qdrant-snapshot.py`, SHA c4d85977704092b936c749da9daeb729b1133f3c1fad471b4b42c0e52aef6c1f다. 고정Colima context/로컬socket·image ID·자기소유container nonce·private workspace·실제loopback/PID를검증한다. batch256/collection최대5000points/64pages/응답32MiB/전체APIbody1GiB/전체30분·readiness120초의사전상한이있으며초과는실패다. 입력은이미보존된고정snapshot(현재각collection<5000)이다. 반복cursor·중복ID·count초과/미달·진전없는page를거부하고모든논리point를streamingdigest비교한다. cursor값자체의추가수치오름차순은필수로삼지않는다.

검색의 `exact=true`는조회알고리즘설정이며,결과판정은사전1e-5오차/동률경계허용의검색동등기준이다. `search_match`는이기준통과이고엄격한ID순서/부동소수점비트동일을뜻하지않는다. 개별ID순서의엄격동일bool은현재미기록이므로그범위를확인완료로주장하지않는다. 데이터보존의핵심근거는ID/payload/vector전체의논리digest동일이다.

05:07 현재실제crontab관련0,관련Qdrantbackup LaunchAgent파일0·로드작업없음. 기존script두경로는같은SHA8f8fe72d2c5b36f58b6684e22a489656bd7a03a5a13c3d0c41b370af66edc9a4다. 시스템Bash3.2라기존mapfile실행조건도부적합하다. native전환뒤경로/portable루프/보존경로정리차단을보완하되새cron등록은하지않는다. 원본보호자료에자동retention을적용하지않는다.

## A/B 현재 실행 결과

A첫시험은Macnofile256에서errno24로실패했고증거보존/자기임시자원정리를완료했다. 기존Docker의nofile65536을근거로testnativechild/reference개별한도65536을적용한05:17~18 재시험은13collections13983points전체논리해시/검색동등성/정상종료와정리PASS였다. 코드SHA91215b1e...dea8939의실제결과와정적/격리QA범위를구분한다.

B는정적검토된소스3개를05:20:43M4에준비했다. stagedplist `/Users/brownjeon/services/home-m4-api/migration-task-010/com.miraclepenguin.qdrant.plist` uid5010600/SHA9f98175d35f94510d205e00c4977b148143df91b2165c2c976dc191320c86310. native/config/production.yaml SHA67a48daa4f215aea9e5c7fe168dac5d36ec838c136b90d3925d0654390d98bcb, final-verify.yaml SHA0e2c72d993c6169daa6f97230a667b4e4916424a71d5b122fb0ba3c32fcf8ca9(각0600). data상위/tmp0700만준비했고production-20261118본체는fresh복원을위해미생성이다. 새system파일/job/override는아직없다.

사용자다음명령은대상부재/링크가드뒤root:wheel0644 install한건이다. 메인이root설치물SHA/UserName/limits/paths를검증하기전까지기존서비스를내리지않고bootstrap하지않는다.

- 최종native백업script SHAf60d218baee21be5ac9597db21ddf0ee29ab1681aac06d8d408d9aac4c7619c3는Reviewer정적/Tester격리QA PASS후M4native/backup_qdrant.sh0700으로준비했다. M4 Bash-n만실행했고snapshot생성/자동삭제/cron등록은실행하지않았다. sourcelegacy두M4script도변경하지않았다. runtime수동검증은native전환후단계다.

## 설치 뒤 최종 실행 방식 보완

05:53:51 root설치물9f981...20c86310·root:wheel0644·UserNamebrownjeon·soft/hard65536·인자/두configSHA/freshproductionstore부재·새systemjob/override부재 확인. 기존deep세항목true,유일기존containerup/colimaGUIjobnotrunning/exit0.

실제entrypoint는backgroundQdrant를wait하고TERMtrap이자식에신호를보낸다. PID1의wait중단가능성을피해restart를No로둔뒤실제child를정상종료한다. 현재원본fullID63d56c63618880bcb2847931ce43aa69e8380d59ddd891fdea1880d9b43fc4c7·child7/exe/qdrant/qdrant/start_ticks628은실행직전다시확인한다. 정책변경뒤실패하면현재policy상태를숨기지않고복구때원정책unless-stopped를복원한다. 원본파일/권한/데이터는변경하지않는다.
