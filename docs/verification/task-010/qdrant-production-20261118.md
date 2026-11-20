> **최종 상태(2026-11-18 07:06 KST): 무GUI 재부팅 뒤 실제 기능 확인 완료.** [재부팅 결과](headless-reboot-20261118.md)를 따른다. 아래 PID·남은 단계 표기는 재부팅 전 당시 관측 이력이다.

# task-010 — Qdrant 네이티브 운영 전환 확인

2026-11-18 KST. Codex 메인이 전환·기능을 직접 확인했고, root 설치·bootstrap은 사용자가 직접 입력했다. Qdrant 버전은 기존과 같은 **1.12.4**, gateway 주소와 기존 API 키를 유지했다. 무GUI 재부팅 시험은 아직 남았다.

## 최종 데이터와 운영 기동

| 항목 | 직접 확인한 결과 |
|---|---|
| 최종 전환 | 06:35:08~06:37:25 C 도구 exit0/READY. 원본 정상 종료 뒤 cold copy의 격리 exporter에서 최종 snapshot 생성 |
| 최종 snapshot | 1,663,626,240 bytes, SHA256 `06e69e0074e07fc2056aeefdfc62f625fe52a9c6854b15db1812984aab2ac295` |
| 데이터 대조 | 13개 컬렉션·14,109포인트의 전체 ID/vector/payload 논리 digest, schema/count/aliases 일치. exact 검색은 점수 허용오차 1e-5·경계 동점을 포함한 동등성 통과 |
| Redis 정합 관측 | frozen 기준과 모델/차원 메타를 복수 시점 대조, 06:39:01 별도 공개 직전 재조회도 13개 일치. 늦은 pipeline 부재나 두 DB 원자성의 증명은 아님 |
| 사용자 bootstrap | 새 프로세스 06:40:46 시작, 06:41:39 메인 확인. `system/com.miraclepenguin.qdrant` running, PID91936, UID501/brownjeon, PPID1, runs1/never exited |
| 리슨·버전 | 같은 PID가 127.0.0.1:6333/6334 리슨. API 1.12.4, commit `5b578c4f34188f0474f901e49d4726213596433d` |
| 운영 데이터·deep | 13개 컬렉션 모두 green, exact count 합계14,109. gateway `/health/deep` HTTP200, ollama/redis/qdrant 모두 true |
| 기존 키 인증 | `/v1/kb/collections` 무키401, 기존 StockInvest `AI_API_KEY`200. 새 키 발급·키값 출력 없음 |
| 실제 KB 검색 | 기존 컬렉션에 `query="M4 서비스 이전 검증", top_k=3` 요청, HTTP200·hits3·cached=false·score 필드 확인. 식별자/검색 본문/벡터는 출력하지 않음 |

Tester는 06:44:06~15 별도 읽기 전용으로 job·UID·설치물·버전·단일 소켓·13/14,109·green·deep·옛 GUI 비활성화·VM/data 보존을 PASS로 확인했다. 키 인증과 실제 검색은 메인 실측이며 Tester의 확인 범위와 구분한다.

## 설정과 실패 이력

- root plist는 root:wheel0644, SHA `9f98175d35f94510d205e00c4977b148143df91b2165c2c976dc191320c86310`. `UserName=brownjeon`, soft/hard NumberOfFiles65536, native binary·production config·`--disable-telemetry`를 사용한다. 매번 snapshot을 복원하는 인자는 없다.
- production config SHA `f80c84a10cfdcc1479c26ceb74615fbe58de64c27077a6d416c09765c3fa2ef0`, final-verify config SHA `00e730f4590adba0861f6a555746948b82cecb94a3f62c8aa48bdbd027a5e244`. 두 설정 모두 명시적 `temp_path`를 두지 않는다.
- 첫 C는 06:20~06:21 공유 `temp_path`에서 full/collection snapshot 추출이 겹쳐 exit101로 실패했다. native 운영 포트 공개 전 정리하고 06:24:44 옛 서비스/deep를 복구했다. 약4분40초 KB 중단과 실패 산출물을 보존했다.
- 앞 A 시험과 운영 설정의 `temp_path` 차이를 메인이 놓쳤다. 해당 줄을 제거한 실제 설정으로 같은 최종 snapshot을 06:32:12~54 재복원해13/14,109·green·정상종료를 확인하고, 최신 원본으로 C를 새로 실행했다. 실패본·재시험본은 공개용 데이터로 승격하지 않았다.
- 최종 C의 old 종료부터 새 운영 기동까지 KB 중단은 약5분38초다. 일반 LLM 호출·Redis·gateway watchdog 경로는 유지했다.

## 보존과 복구 경계

- 옛 container `63d56c63618880bcb2847931ce43aa69e8380d59ddd891fdea1880d9b43fc4c7`은 정지·restart=no, 원 정책 unless-stopped는 private 영수증에 보존했다. Colima VM은 정지, 옛 GUI job은 bootout/disabled, 원 agent는 보호 폴더로 이동 보존했다. VM·container·원형 `~/services/qdrant_storage` 삭제 없음.
- 원형 SOURCE identity/hash는 exporter 종료 뒤에도 재확인했다. cold copy는 exporter가 쓰는 작업 복사본으로, immutable 물리 백업이라고 표시하지 않는다.
- 최소 보존은 운영 기동을 확인한 보수적 기준시각 **2026-11-18 06:43:44 KST부터 2026-12-02 06:43:44 KST까지**다. 기간이 지난 뒤에도 삭제는 별도 승인이다.
- private 증거 루트: `/Users/brownjeon/services/home-m4-api/migration-task-010/qdrant-final-20261118/`(0700, 증거0600). `ready-receipt.json`의 production_started=false는 공개 전 기록이고, 현재 공개/보존 기준은 `publication-retention-receipt.json`에 별도 기록했다.
- 공개 후 새 쓰기를 받은 native에서 옛 데이터로 단순 복귀하면 새 쓰기를 잃을 수 있다. 복구 시 현재 native snapshot·쓰기 상태를 먼저 보존하고 복구 지점을 정한다.

## 새 경로 백업

- `~/services/qdrant-native/backup_qdrant.sh` SHA `f60d218baee21be5ac9597db21ddf0ee29ab1681aac06d8d408d9aac4c7619c3`, owner501/0700. native snapshots/logs 경로를 사용한다.
- 06:43:44~51 수동 실행 exit0, **ok=13 fail=0 purged=0**. snapshot13개 합계1,663,616,512bytes, 로그0600을 확인했다. 기존14일 초과 파일이 없는 것을 확인한 뒤 시험했다.
- **cron/LaunchAgent 자동 백업 등록은 0이며 이번에 등록하지 않았다.** 수동 백업 성공을 자동 백업 운용 확인으로 표시하지 않는다. 옛 VM/data/이전 증거는 이 백업 스크립트의 정리 대상이 아니다.

OpenClaw는 사용자 결정으로 이전에서 제외했다. 계정·SSH·pf·TheSecondBrain 키 서버 변경, 앱 버전 변경, git commit/push는 하지 않았다.
