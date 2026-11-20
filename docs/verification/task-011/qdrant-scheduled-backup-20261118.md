# task-011 — Qdrant 자동 백업 등록·실제 cron 실행

2026-11-18 KST, Codex 메인 직접 실행·관측. 사용자가 등록과 실제 실행 확인을 요청했고, 대상·시각·I/O 영향·보존 범위·임시 검증 항목·되돌림을 사전 고지했다. brownjeon 개인 crontab의 비권한 변경으로 **sudo는 사용하지 않았다**. Qdrant·API를 중지하거나 앱 코드·버전을 바꾸지 않았다.

## 등록된 운영 설정

| 항목 | 실제 설정 |
|---|---|
| 실행 사용자·시각 | brownjeon, 매일 **04:00 KST** (`0 4 * * *`) |
| 실행 파일 | `/Users/brownjeon/services/qdrant-native/backup_qdrant.sh`, UID501/0700 |
| runtime SHA256 | `f60d218baee21be5ac9597db21ddf0ee29ab1681aac06d8d408d9aac4c7619c3` — 이전 검증본 그대로 |
| PATH | `/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin` |
| 보존 정책 | 기존 native snapshot의14일 기준 정리. 한 컬렉션이라도 생성 실패하면 정리 생략 |
| 결과 로그 | `~/services/qdrant-native/logs/qdrant-backup.log`, UID501/0600 |
| cron stdout/stderr | 같은 logs의 `qdrant-backup-cron.log`, **등록 전에** UID501 일반 파일0600·symlink 아님 확인 |
| 고유 marker | `# task-011-qdrant-backup-daily-v1` |
| 기존 cron | 기존 active3개·원문을 그대로 보존하고 일별 항목1개만 추가 |

```cron
0 4 * * * /usr/bin/env PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin /bin/bash /Users/brownjeon/services/qdrant-native/backup_qdrant.sh >> /Users/brownjeon/services/qdrant-native/logs/qdrant-backup-cron.log 2>&1 # task-011-qdrant-backup-daily-v1
```

M4 로컬 시간대는 KST(+0900)다. 다음 정규 시각은 **2026-11-19 04:00 KST**이며 이 미래 회차가 이미 실행됐다고 주장하지 않는다.

## 실제 스케줄러 실행 증거

07:21 KST에 같은 명령을 실행하는 날짜·시각 한정 임시 cron 항목을 등록해 관측했다. 직접 수동 호출을 cron 실행으로 대신하지 않았다.

- 07:21 실행 중 PID1060 `/bin/bash`(UID501) → PID1054 `/bin/sh`(UID501) → PID1053 `/usr/sbin/cron` → cron PID291/PPID1의 부모 관계를 메인이 직접 확인했다.
- 기존 로그 inode·offset 이후 완료 문구는 **ok=13 fail=0 purged=0**였다. 07:21:08.443709 KST에 생성·검증 완료를 관측했다.
- 새 snapshot **13개·합계1,663,616,512 bytes**가 생겼다. 각 컬렉션의 snapshot API 목록과 파일명·바이트 수가13개 모두 일치했다. 이름·본문·payload·vector는 외부 출력하지 않았다.
- 기존13개 snapshot의 identity/크기/mtime은 그대로이며 총26개다. 이번 실행에서 삭제는0건이다.
- gateway deep는 HTTP200, ollama/redis/qdrant 모두true였다.
- 성공·실패 양쪽 cleanup 경로에서 임시 marker만 현재 crontab에서 제거하도록 했고, 실제 종료 상태는 **임시0개·daily1개·기존 원문 그대로**다. 날짜 한정 cron 표현은 연간 반복될 수 있으므로 제거 결과까지 확인했다.

백업 스크립트의 최종 완료 로그·파일/API 산출물·cron 부모관계를 확인했다. 개별 cron child의 wait exit code를 직접 수집한 것은 아니며, 검증용 SSH/Python의 exit0을 cron child exit0으로 바꿔 쓰지 않는다.

## 보호 자료와 확인 범위

crontab 변경 전·설치본·정리 후 사본과 `execution-receipt.json`은 M4 `/Users/brownjeon/services/home-m4-api/backup-task-011/`(0700, 파일0600)에 보존했다. 변경 전 crontab SHA256은 `ed93f0617f326f3f4d8d5eed055f2afc66b7a348079908cd8e9cc490db69d06b`다. 원문 cron 명령·자격증명은 출력하지 않았다.

이번 백업은 native Qdrant와 같은 M4 디스크에 생성하는 collection snapshot이다. 다른 장비 사본·Redis 백업·새 복원 시험·장기 연속 운용·실패 알림 설정을 이번에 구현/검증했다고 주장하지 않는다. 기존 복원 호환성 검증은 [task-010 운영 전환 증거](../task-010/qdrant-production-20261118.md)의 별도 결과다.

옛 VM/container·`~/services/qdrant_storage`·이전 보호 자료는 native snapshot 정리 범위에 포함하지 않는다. **최소2026-12-02 06:43:44 KST까지 보존하고 이후에도 삭제는 별도 승인** 조건을 유지한다. OpenClaw·키 서버·계정·SSH·pf는 변경하지 않았다.

되돌릴 때는 현재 crontab을 다시 읽고 고유 daily marker의 해당 한 줄만 제거해 다른 항목을 보존한 뒤 재조회한다. 과거 crontab 전체를 무조건 덮어쓰거나 기존 snapshot을 삭제하지 않는다. 앱 배포를 유발하는 git commit/push도 하지 않았다.

## 독립 검토와 완료

- Tester는07:22:15~49 별도 읽기 전용으로 현재crontab=private final·기존원문전체행보존·daily1/임시0/active4, runtime동일SHA/UID501/0700,두로그UID501/0600,총26개파일과API크기일치·새13/기존13각1,663,616,512bytes,마지막로그13/0/0·deep3true·옛VM/data존재를확인해PASS로판정했다. 과거cron실시간계보·기존snapshot의과거대비불변은메인receipt대조이며Tester직접과거관측과구분한다. backup프로세스종료코드/복원도Tester미확인이다.
- Reviewer는이검증문서한개에대해전달된실측과문서범위의정적일관성PASS를보고했다. 실제cron/QA를Reviewer가직접실행한것은아니다.
- README와local-llm §9.6.1을실제등록상태로정정했고지정변경diff whitespace검사를통과했다. 앱소스/버전변경·gitcommit/push없음. 요청한자동백업등록과스케줄러실제호출확인은완료했다.
