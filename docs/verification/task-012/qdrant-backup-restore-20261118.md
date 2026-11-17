# task-012 — 자동 백업 스냅샷 격리 복원·데이터/검색 검증

**2026-11-18 07:47:59 KST 판정: PASS.** [task-011](../task-011/qdrant-scheduled-backup-20261118.md)의07:21 실제 cron이 생성한 collection snapshot13개를 별도 native Qdrant에 복원하고 운영의 읽기 전용 조회 결과와 대조했다. 메인이 실제 시험을 실행했고 Tester가 별도 읽기 전용 사후 QA를 수행했다.

## 원본과 격리 경계

- 자동 백업 실행 영수증의 시각 구간·컬렉션별 snapshot API·파일 크기로 source13개를 선택했다. 합계 **1,663,616,512 bytes**다. 원본은 nofollow 읽기만 수행하고, 복사 전후 identity·SHA256과 사본 SHA256을 확인했다.
- 새 시험 루트는 M4 `/Users/brownjeon/services/home-m4-api/restore-task-012-20261118/`(0700)다. `input/` 사본은0400, config/로그/결과 증거는0600으로 보존했다. 복원 storage·snapshot 경로·작업 디렉터리는 모두 이 새 루트 내부다. 기존 운영 설정 파일을 그대로 사용하지 않았다.
- 같은 **Qdrant1.12.4** 실행 파일(SHA256 `9c35aa93e2bc44260e991e1b220cd59e3eed82e7ac12133ae33dabfdd6a8f9b9`)로 임시 프로세스 하나를 띄웠다. loopback **16333/16334**, nofile65536·nice10·telemetryoff·별도 `config/isolated.yaml`이며 명시적 `temp_path`는 두지 않았다.
- 운영6333은 collection/alias/config/snapshot 조회와 points count/scroll/search의 정확한 read-only API 경로만 허용했다. 복원 PUT는 자기 시험 PID가 소유한16333과 복사한 file URI에만 허용했다. 운영에 PUT/DELETE/PATCH·생성/적재 요청을 보내지 않았다.
- 운영 서비스·cron·기존 VM·운영 데이터는 변경하지 않았다. Docker/Colima/기존 VM을 기동하지 않았고 기존 VM/data 내부 파일도 열지 않았다. 따라서 그 내부 전체 파일의 사후 해시 불변을 직접 입증했다고 주장하지 않는다.

## 실제 복원과 데이터 대조

| 검사 | 결과 |
|---|---|
| 격리 복원 | collection snapshot13개 순차 복원,13개 모두green |
| 포인트 | exact count 합계 **14,109**, 컬렉션별 일치 |
| 전체 논리 데이터 | 각 컬렉션 전체 ID·vector·payload를 scroll해 canonical 논리 digest 대조, **13/13 일치** |
| 설정 | collection config·vector schema·payload index schema 일치 |
| 검색 | 컬렉션마다 저장 벡터3개, 총 **39/예상39** 질의의 exact top5 결과 동등 |
| 검색 허용 기준 | 점수 abs/rel1e-5, 공통 경계 점수의 동점 허용. 이번 boundary tie0 |
| source 사후 확인 |13개 모두 SHA256·identity 불변, 복사본과 해시 일치 |
| 시험 종료 | Popen exit0, cleanup_ok=true·normal_termination=true·forced_termination=false |

논리 digest는 모든 포인트의 canonical JSON SHA를 개수·고유ID 검사와 순서 독립 누적 방식으로 대조했다. 물리 인덱스/저장 파일 전체가 바이트 단위로 같은지를 뜻하지 않는다. 운영 읽기와 복원본이 각 검증 시점에 일치했으며, 동시 쓰기 부재·collection snapshot집합과 Redis의 원자적 백업을 증명하지 않는다.

39개는 실제 저장 벡터를 이용한 Qdrant 검색 표본이다. 가능한 모든 질의·gateway 텍스트/임베딩 end-to-end·미래의 모든 백업을 이번 한 번으로 검증한 것은 아니다. 운영 gateway나 Ollama 설정을 바꾸지 않았다.

## 운영 보호와 사후 상태

실행 전후 보호 관측값은 동일했다.

- Ollama PID305/runs1, Redis PID304/runs1, Qdrant PID303/runs1.
- cron SHA256 `f0d1f29782aee718240931eddf7c8ec399085424f60feb58e26b17a5f534b607`, backup script SHA256 `f60d218baee21be5ac9597db21ddf0ee29ab1681aac06d8d408d9aac4c7619c3`.
- gateway `/health/deep`의 ollama/redis/qdrant 모두true.
- 종료 후16333/16334 빈 포트·시험 프로세스 부재. Colima/limactl/docker 프로세스도 없었다.

증거는 새 시험 루트의 `result.json`, `comparison.json`, `stages.jsonl`, `logs/`에 private 보존했다. 모듈·도구는 SHA 고정본을 사용했다.

- 실행 helper: `scripts/launchd/verify-qdrant-collection-backups.py`, SHA256 `c65c0c8601a1cf13d0a83049210cae0e55737d1401b4dbe29891bbdbe9049234`.
- 기존 비교 모듈 SHA256 `91215b1eb9d04635060af581cb9f061823734f9feee68dc82d1db4ca7dea8939`의 순수 inventory/search만 재사용했다. 기존 main/Docker 로직을 호출하지 않았고 import bytecode도 기존 증거 폴더에 쓰지 않았다.
- 초기 helper의 사전 정적/mock QA 결함6건을 실행 전에 수정했다. 최종 SHA는 Reviewer 정적 재검토와 Tester 격리 회귀를 통과했다. 초기 초안으로 M4 복원을 실행하지 않았다.

## 독립 QA와 완료 범위

Tester는07:49 별도 읽기 전용으로 원본/사본13쌍을 다시 해시해 전체 SHA·원본identity 일치,0400/0700/0600 권한, 현재3개job·cron/script SHA·deep, 시험포트 해제·관련 프로세스 부재를 직접 확인해 PASS를 보고했다.13개 복원·14,109포인트 논리대조·39개 검색·exit0은 메인의 private 실행 영수증과 대조했으며 Tester가 복원/검색을 다시 실행한 것이 아니다.

요청한 해당 자동 백업13개의 격리 복원·데이터/검색 확인은 완료했다. 시험 프로세스는 종료했고 원본 백업과 시험 자료는 보존했다. 기존 자산 최소2026-12-02 06:43:44KST 보존·이후 삭제 별도 승인 조건은 유지한다. sudo·앱 코드/버전 변경·git commit/push는 없다.
