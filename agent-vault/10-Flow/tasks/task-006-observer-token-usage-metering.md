---
task_id: task-006
title: 읽기 전용 관측 토큰(X-Observer-Token) + 키·라우트별 사용 계량 — TheAdmin 선행 P6
status: done

roles_involved: [leader, judge, developer, reviewer, tester, deployer]
related_tasks: [task-001-deploy-automation-port-8000]
base_ref: e75d44ae9d0b502350b58118875100822196192c
risk_level: R2
tags:
  - type/task
  - domain/auth
  - domain/observability
aliases:
  - P6 관측 토큰
  - TheAdmin-P6
created: 2026-10-10
updated: 2026-10-10
status_before_reconciliation: "review"
status_reconciled_at: 2026-11-18
waiting_before_reconciliation_raw: "waiting: device_verify"
waiting_reconciled_at: 2026-11-18
waiting_resolution: "원006:335와HANDOFF§2/§7에남긴M4토큰미설정·503/배포후실관측의옛대기는2026-10-30T011:850의토큰설정·관측200/관리자403/무토큰401·TheAdmin수집M4Observe reasonok기록으로해소근거가있음."
---

## 목표 (Leader 작성)

TheAdmin(조회 전용 대시보드)이 게이트웨이 사용량을 **관리자 토큰 없이** 읽게 한다. 지금 `/admin/usage/{key}` 는 `X-Admin-Token` 이 필요하고, 같은 토큰으로 키 발급·삭제가 된다 — 조회 전용 대시보드에 쓰기 권한 토큰을 두지 않는다(TheAdmin `docs/design/ai-server-and-api.md` §2.3, 결정 D-26). 동시에 지금 계량은 `usage:<key>:<day>` 호출 수 하나뿐이라 라우트·오류·지연을 알 수 없다.

사용자 지시(2026-10-10): TheAdmin 세션에서 "home-m4-api 읽기 전용 관측 토큰·사용 집계(P6)" 를 진행. 칩 원문 조건: **task 등록과 설계 초안 → 사용자 승인 후 구현**, push(=M4 자동배포)는 사용자 확인 후.

## 관련 과거 이력 요약

- [[task-001-deploy-automation-port-8000]]: 운영은 M4 `~/home-m4-api-run`(독립 clone) + `git push` → webhook-deploy 자동배포, 실패 시 자동 롤백. **push = 배포**.
- 현재 계량: `app/auth.py` `require_api_key` 가 인증 통과 시 `incr_usage(key)` → `usage:<key>:<day>`(UTC 날짜, 90일). 관리자 토큰 비교는 `!=`(상수시간 아님).
- 2026-09-21~22 키 점검(메모리): 키는 프로젝트별, 레지스트리 10개, 일부 키는 project 이름이 실제 사용처와 다름(bjj·voicevault 가 `tradinginvest` 명의 키 사용).
- 워크스페이스 이슈 ISS-0004: StockInvest·TheCareerMng·TradingInvest 코드가 관리자 토큰 이름(`M4_ADMIN_TOKEN`)을 참조 — 이 task 의 관측 토큰이 TheAdmin 쪽 필요를 없앤다(앱 쪽 참조 제거는 별도).
- 로컬 미push 커밋 1개(`e75d44a` docs: roadmap.md 첫 판 — TheAdmin P1·P2)가 있다. 이 task 를 push 하면 함께 배포된다(문서만, 동작 영향 0).

## 판단 기록 (judge)

- intake(2026-10-10, jev): task_type feature · complexity 2.21 · **risk R2** · developer_model **opus** · demo none(DM-no-ui) · next assign. 원본: scratchpad `m4p6/intake-result.json`.
- C1(설계 승인 직후, 2026-10-10): `codex_required: false`(budget_rule CX-limit-unknown-r2, 스위치 on) → Codex 호출 없음. C2 는 Reviewer PASS 직후 판정.
- C2(Reviewer PASS_WITH_NOTES 직후, 2026-10-10): `codex_required: true` · mode adversarial-review · focus security(CX-limit-unknown-r2, 호출 3/4 예정) → codex 역할 호출. 지적 채택·오탐은 Reviewer 판정.

## 설계 (사용자 승인 2026-10-10)

### 1. 관측 토큰
- 설정 `OBSERVER_TOKEN`(env, 기본 빈 값) — 관리자 토큰과 **별개 값**. 비어 있으면 관측 엔드포인트는 503(관리자 토큰과 같은 방식).
- 헤더 `X-Observer-Token`. 의존성 `require_observer`: 관측 토큰만 허용(관리자 토큰으로는 관측 경로를 열지 않음 — 권한을 섞지 않는다). 비교는 `secrets.compare_digest`.
- 같은 수정에서 `require_admin` 비교도 `secrets.compare_digest` 로(동작 동일, 타이밍 차이 제거).
- 관측 토큰은 **쓰기 경로에 쓸 수 없다**: `/admin/*`·KB 생성·삭제·dataset·news 는 모두 기존 관리자 의존성 그대로.

### 2. 계량 (요청마다)
- 미들웨어 1개(`app/metering.py`)가 응답 후 기록: 날짜(UTC, 기존 usage 와 같은 기준), **키 식별자**(키 원문 대신 `sha256(key)` 앞 12자 — 키가 인증된 요청만, 그 외는 `-`), 메서드 + **라우트 템플릿**(`/v1/kb/{collection}/search` 처럼 — 실제 경로의 컬렉션 이름·파일 이름은 남기지 않음, 매칭 안 된 경로는 `(unmatched)`), 상태 등급(2xx·4xx·5xx 와 429 별도), 지연(ms 합계·횟수·최대).
- Redis: `metr:<day>` 해시 하나에 `<keyId>|<METHOD route>|<class>` → 횟수, `…|ms` → 지연 합, `…|max` 는 HSET 비교 대신 별도 `metr:max:<day>` 해시(원자성은 Lua 1개 또는 근사 허용 — 설계 확정 시 결정). TTL 90일(기존 usage 와 같음). 요청당 Redis 왕복 1회(파이프라인).
- 계량 실패(Redis 장애)는 **요청을 실패시키지 않는다** — 로그 한 줄, 응답 그대로.
- `/health`·`/health/deep` 은 키 없음(`-`)으로 집계(빈도 확인용). 요청 본문·쿼리·헤더 값은 기록하지 않는다.
- 키 식별자 ↔ 프로젝트 매핑: 키 발급 시 해시에 `key_id` 필드를 같이 저장(기존 키는 조회 때 계산해 채움 — 마이그레이션 불필요).

### 3. 관측 엔드포인트 (GET 만, `X-Observer-Token`)
- `GET /observe/keys` — 키마다 `key_id`·project·created_at·disabled·rpm·rpd·allowed_collections **개수**(이름 목록은 노출 여부 결정 필요 — 기본: 개수만). **키 원문·미리보기 문자열 없음.**
- `GET /observe/usage?days=N`(1~90, 기본 7) — 날짜 × key_id × (route, 등급) 횟수·평균/최대 지연, 그리고 키별 일자 합계(기존 `usage:<key>:<day>` 에서). 응답 크기 상한(라우트 수 × 키 수 — 실측 후 확인).
- `GET /observe/summary` — 오늘·최근 7일 총 호출·오류율·429 수·키별 상위 5 라우트(TheAdmin 이 1분 주기로 읽기 쉬운 작은 응답).
- 캐시 `Cache-Control: no-store`. 레이트 제한: 관측 토큰 요청 분당 상한(예 60) — 토큰 유출 시 부하 공격 완화.

### 4. 하지 않는 것
- 키 발급·삭제·회전 자동화, 앱 쪽 관리자 토큰 참조 제거(ISS-0004), KB 컬렉션 목록 관측(필요하면 후속), Prometheus `/metrics`(B-5).

### 5. 배포·운영
- push = M4 자동배포(실패 시 자동 롤백). **배포 전 사용자가 M4 의 운영 `.env`(`~/home-m4-api-run` 기준 경로 — README §6 확인)에 `OBSERVER_TOKEN` 값을 넣어야** 관측 경로가 열린다(없으면 503, 기존 기능 영향 0). TheAdmin 은 같은 값을 TheAdmin `shared/.env` 에 둔다(TheAdmin 쪽 연결은 TheAdmin T9 수집기에서).
- 계량은 배포 즉시 시작(설정 불필요). 성능 영향: 요청당 Redis 파이프라인 1회 — 기존 `incr_usage`·rate limit 과 같은 규모.

### 6. 검증 계획
- 단위·통합(fakeredis 또는 기존 tests 방식): 관측 토큰 없음/틀림/관리자 토큰으로 관측 경로 → 401/403, 관측 토큰으로 `/admin/*` → 403, 미설정 503, 응답에 키 원문·미리보기 0, 라우트 템플릿만 기록(컬렉션 이름 0), Redis 장애 시 원 요청 성공, 상태 등급·지연 집계, TTL, `days` 경계.
- 기존 테스트 전체 통과(현재 수치는 Developer 가 기준선 측정).
- 배포 후(사용자 승인 뒤): `/health/deep` 200, 관측 경로 200(토큰 설정 후), 기존 앱 호출 회귀 0(stderr 로그).

### 사용자 결정 (2026-10-10)
- 설계 승인 "승인 — 구현 시작". 관측 경로는 **관측 토큰만 허용**(관리자 토큰 불가). `allowed_collections` 는 **개수만** 노출(`*` 는 "전체").
- push(배포) 시점은 구현·검증 후 다시 확인.

## Developer 기록

- [15:57] 구현 완료(미커밋·미push). 변경: `app/config.py`(observer_token) · `app/auth.py`(require_observer, `_token_equals`=bytes compare_digest, require_admin 도 전환, require_api_key 가 유효 키에만 `request.state.key_id`) · `app/store.py`(key_id_of, 발급 시 key_id 저장, list_keys_for_observer, daily_calls_by_key_id, incr_observer_rate) · 신규 `app/metering.py`(순수 ASGI 미들웨어 + read_days) · 신규 `app/routes/observe.py` · `app/main.py`(미들웨어·라우터·root 목록) · `README.md`(API 표, §6-7, 운영 메모, 트러블슈팅) · `.env.example`(OBSERVER_TOKEN=) · 테스트 `tests/test_observe.py`·`tests/test_metering.py`(신규), `tests/test_auth.py`·`tests/test_admin.py`(추가).
- [15:57] 설계 확정 사항: ① max 는 Lua 대신 `metr:max:<day>` zset + `ZADD GT`(원자, Redis ≥ 6.2 필요) ② 파이프라인 `transaction=False`(한 명령 실패가 나머지를 무효화하지 않게) ③ 지연 = 응답 시작(http.response.start)까지, 기록은 응답 송신 뒤, 쓰기 상한 1초(wait_for) ④ 관측 경로도 계량에 포함, key_id `observer` ⑤ 429 는 key_id 를 rate limit 판정 전에 남겨 키별로 집계, 무효 키는 해시하지 않고 `-`(필드 폭증 방지) ⑥ 표준 외 메서드는 `OTHER` ⑦ 관측 분당 상한 60(코드 상수 `OBSERVER_RATE_LIMIT_PER_MIN`, env 신설 안 함), 유효 토큰 요청만 소진 ⑧ OBSERVER_TOKEN 이 ADMIN_TOKEN 과 같으면 503 ⑨ 관측 응답은 성공·오류 모두 `Cache-Control: no-store`, Redis 장애 시 503 ⑩ Redis 실패 로그는 `metering_write_failed error=<예외형>` 1분 1줄(예외 메시지 미기록).
- [15:57] 응답 규칙: require_observer = 미설정 503 → 같은 값 503 → 헤더 없음 401 → 틀림 403 → 분당 초과 429. require_admin 은 기존대로(헤더 없음도 403) 유지 — 동작 불변 지시 우선.
- [15:57] 시험(스크래치 복사본, python 3.10, torch 미설치 — 이미지·비디오는 지연 import 라 영향 없음): 기준선(수정 전) 292 passed·1 skipped / 수정 후 359 passed·1 skipped(신규 67건), 3회 반복 동일. **주의: requirements-dev.txt 의 fakeredis==2.26.1 은 redis==8.0.1 과 비호환(HELLO 미지원) — 그 핀 그대로면 기준선부터 22 failed·83 errors.** 스크래치에서만 fakeredis 2.39.0 으로 측정. 핀 갱신은 tester 영역이라 미변경.
- [15:57] 변이 시험 26종 전부 검출(compare_digest→==/!=, 템플릿→실제 경로, 장애 삼킴 제거, 429→4xx 병합, 지연을 응답 끝까지, TTL 제거, ZADD GT 제거, 쓰기 타임아웃 제거, 로그 간격 제거, 메서드 정규화 제거, 관리자 토큰으로 관측 허용, 헤더 없음→403, 같은 값 검사 제거, 무효 키 해시, key_id 를 rate limit 뒤로, 무효 토큰이 상한 소진, observer 표시 제거, days 상한 91·기본 1, no-store 제거, 미리보기·컬렉션 이름 노출, 발급 시 key_id 미저장, 상위 5 제한 제거, 429 를 4xx 율에 포함, require_admin 만 != 복귀).
- [15:57] 남은 의문: M4 Redis 버전 ≥ 6.2 확인 필요(ZADD GT, 미만이면 max 만 누락·나머지 정상) · `/observe/usage?days=90` 응답 크기 운영 실측 전 미확인 · developer.md 영역표상 main.py·config.py·README·tests 는 leader·tester 영역이나 이번 Leader 지시 범위로 편집함.

### Reviewer·Codex C2 반영

- [17:01] D-1~D-4 반영(미커밋·미push). 변경: `app/metering.py`(MAX_INFLIGHT_WRITES=64·BREAKER_FAILURES=3·BREAKER_OPEN_SECONDS=10.0, `_inflight`·`_consecutive_failures`·`_open_until`·`_dropped`, 열림·상한 초과 시 await 없이 건너뜀+dropped, 성공 시 카운터 0, 3회 실패 시 10초 열림+카운터 0(반열림), 로그 `… suppressed=%d dropped=%d` 출력 후 dropped 초기화, `_reset_state()`) · `app/auth.py`(OBSERVER_TOKEN_MIN_LENGTH=32, 순서 미설정 503 → 짧음 503 → ADMIN 과 같음 503 → 401 → 403 → 429, 관리자 토큰 미적용) · `app/errors.py`(RequestValidationError → FastAPI 기본 핸들러 응답에 `/observe/` 경로만 no-store 추가) · `.env.example`·`README.md`(최소 32자, no-store 범위 문장 정정, 동시 상한·차단기·dropped 설명) · 테스트 `test_metering.py`(상태 초기화 픽스처, ⓐ 동시 200 상한, ⓑ 차단기 열림·반열림·복귀, 성공 시 초기화, 반열림 뒤 3회 필요, ⓒ dropped 로그) · `test_observe.py`(OBSERVER 32자+, 같은 값 시험을 32자+ 값으로, ⓓ 31/32자·헤더보다 먼저, ⓔ 422 no-store/타 경로 무헤더, ⓕ TZ=Asia/Seoul 16:30Z → metr:2026-10-10·to=2026-10-10, ⓖ 3경로+calls+인증 단계 Redis 장애 503·no-store·호스트 미노출, ⓗ avg 25.0·max 70.5, ⓘ rl:obs TTL) · `test_admin.py`(관측 토큰 값 32자+).
- [17:01] 시험: 전체 **380 passed·1 skipped**(직전 359) — 3회 + TZ=Asia/Seoul 1회 동일, 관련 4파일 15회 반복 전부 97 passed. 변이: 지정 9종 포함 17종 전부 KILLED(① 상한 제거 ② 차단기 제거 ③ 성공 시 미초기화 ④ 길이 `<=`·제거 ⑤ 422 핸들러 제거·전 경로 적용 ⑥ 로컬 시각 일자(metering·observe 각각) ⑦ max_ms 0 ⑧ avg_ms 합계 ⑨ usage 503 분기 제거 + 열릴 때 카운터 미초기화·dropped 미집계·inflight 미감소·rl:obs TTL 제거·장애 삼킴 축소). 직전 변이 세트 재실행 24 KILLED + 패턴 변경 1건(새 R14 로 대체) + require_admin != 1 KILLED. 스크립트 `m4dev/mutate3.py`.
- [17:01] **실서버 재현 — 통과 기준과 충돌(Leader·Reviewer 판단 요청).** `m4dev/rv/run.sh`(Reviewer flood.py·launch.py 복사, stub 은 연결 수 기록판으로 수정, 127.0.0.1:18941/18942, PID 종료) — 동시 200, Redis 무응답:
  - 기준선(e75d44a, 계량 없음) 피크 fd **214**(6회 전부 동일 = 수신 연결 200 + 유휴 14). Reviewer 측정 147 과 다르다 — 이 환경에선 수신 연결이 동시에 다 열린다.
  - 현재(상한 64) `ulimit -n 4096`: 피크 252~257(기준선 대비 +38~43 ≤ 64+20), stub 연결 정확히 64 상한, 차단기 열린 뒤 50건 추가에도 stub 연결 64→64.
  - 현재(상한 64) `ulimit -n 256`: 9회 중 3회 피크 256 관측, **9회 전부 계량 쪽 Redis 연결에서 EMFILE(`error=OSError`)** — 한도에 순간 도달. 클라이언트 오류 0, `/health` 2~7ms, stub 연결 42→42(증가 없음). 이론 최악 214+64 = 278 > 256 이라 상한 64 로는 이 조건에서 "256 미도달"을 보장할 수 없다.
  - 실험(스크래치 `m4dev/exp32` 만, NFS 미반영) 상한 32: 4회 피크 215~246, EMFILE 0(오류는 TimeoutError 뿐), stub 32→32, `/health` 2~7ms.
  - 판단: 지시 상수 64 는 그대로 두었다(사양 모순은 직접 바꾸지 않음). 권고: `MAX_INFLIGHT_WRITES = 32`(정상 Redis 에서 쓰기는 ms 미만이라 32 로도 생략은 사실상 Redis 장애 때만). 결정 시 상수 1줄 + `test_inflight_writes_capped` 는 상수를 참조하므로 수정 불필요.
- [17:03] Leader 결정으로 `MAX_INFLIGHT_WRITES = 32` 적용(README 문구 64→32 동기화). 전체 380 passed·1 skipped, 실서버(ulimit 256·동시 200·Redis 무응답) 피크 fd 226·EMFILE 0(오류는 TimeoutError 뿐)·클라이언트 오류 0·stub 연결 32→32(차단기 열린 뒤 증가 없음)·`/health` 2.8ms.

### Tester 결함 반영

- [19:32] QA-006-1·QA-006-2 반영(미커밋·미push). `app/metering.py`:
  - ① 회로 차단기는 연결·타임아웃 계열(`redis ConnectionError·TimeoutError`, `asyncio.TimeoutError`, `OSError`)만 셉니다. `ResponseError` 등 그 밖의 예외는 로그만 남깁니다.
  - ② 파이프라인을 `execute(raise_on_error=False)` 로 바꾸고 명령별 결과를 봅니다. ZADD GT 자리가 `ResponseError` 면 그 날(`_max_unsupported_day`)은 max 기록만 빼고 `metering_max_disabled` 를 1줄 남깁니다. 다른 명령의 오류는 그대로 raise 합니다.
  - ③ 실패가 없어도 건너뛴 쓰기가 있으면 `metering_dropped dropped=N suppressed=M` 를 1분 1줄로 남깁니다(건너뛸 때·쓰기 성공 뒤 점검).
- [19:32] `README.md`: metr:max 행에 "6.2 미만이면 그 날 max 만 건너뜀", 차단기는 연결·타임아웃만 센다는 문장, "기동 직후 첫 동시 폭주에서 일부 계량이 건너뛰어질 수 있음(`metering_dropped` 로그에만)" 한 줄을 추가했습니다.
- [19:32] 테스트:
  - `tests/test_qa_task006.py` 는 xfail(strict) 데코레이터만 제거했습니다(본문 수정 없음).
  - `tests/test_metering.py` 에 3건 추가: GT 거부 시 카운트 30/30·max 없음·ZADD 1회 뒤 중단·차단기 미개방 / 전체 `ResponseError` 10회에도 계속 시도 / 실패 없이 dropped 요약 2줄.
  - 기존 `_BrokenPipe.execute` 시그니처를 `*a, **k` 로 맞췄습니다.
- [19:32] 결과: 전체 **396 passed · 1 skipped**(2회).
- [19:32] 변이 9종 전부 KILLED:
  - ResponseError 를 차단기 실패로 셈
  - max 미중단, GT 오류 재raise
  - `raise_on_error` 기본값 복귀
  - 성공 뒤·건너뜀 때 dropped 보고 제거
  - 차단기 대상에서 ConnectionError 누락
  - dropped 보고 간격 무시
  - dropped 미집계
  - 직전 세트 16종 재검출
- [19:32] 실측: 내 컨테이너 `m4dev-redis60`(redis 6.0.20, 127.0.0.1:16396) 에서 `ZADD zz GT 1 m` → `ERR syntax error` 를 확인했습니다. 서버에 /health 를 100ms 간격으로 200건 보냈습니다.
  - 응답 200/200, `metr` 카운트 201(기동 대기 curl 1건 포함), **유실 0**.
  - `metr:max` 없음, TTL 90일, 로그는 `metering_max_disabled` 1줄뿐.
  - 수정 전 Tester 실측은 200건 중 11건 기록이었습니다.
  - 끝난 뒤 컨테이너 삭제, PID 로 종료, 리스너 없음을 확인했습니다.

### Reviewer N-1~N-4 반영

- [19:44] `app/metering.py` 수정 4건(미커밋·미push):
  - N-1: `_is_gt_unsupported(res)` 를 추가했습니다. 같은 파이프라인의 앞 3개 명령이 성공하고, ZADD 자리 `ResponseError` 메시지에 `syntax` 가 있을 때만 그 날 max 를 끕니다. READONLY·OOM·NOPERM·다른 명령이 함께 실패한 경우는 끄지 않고 일반 오류로 처리합니다(로그만, 차단기에는 세지 않음).
  - N-2: 로그 직전에 `_max_unsupported_day != day` 를 다시 확인해 경고를 하루 1줄로 묶었습니다.
  - N-3: 드롭 보고 시각을 `_last_drop_log` 로 따로 둡니다. 최근 1분 안에 실패 로그가 있으면 그 줄이 dropped 를 함께 싣기 때문에 드롭 보고를 생략합니다. 드롭 보고가 `_last_log` 를 쓰지 않으므로 첫 실패 원인(`error=…`)이 가려지지 않습니다. 메시지는 `metering_dropped dropped=N` 입니다.
  - README 의 metr:max 행에 판정 조건을 덧붙였습니다.
- [19:44] 테스트(`tests/test_metering.py`):
  - `_GtRejectingRedis` 를 명령별 거부·지연을 설정할 수 있는 형태로 일반화했습니다.
  - N-1: 파라미터화 4건(readonly-all·oom-all·noperm-zadd·syntax-but-other-failed). 매번 max 꺼짐 없음·차단기 미개방을 확인하고, 장애가 풀린 뒤 max 가 다시 기록되는지 봅니다.
  - N-2: 동시 20건에서 ZADD 가 1번보다 많이 나가도 경고는 1줄인지 확인합니다.
  - N-3: 드롭 1줄 직후 실패 원인 `error=TimeoutError` 가 바로 보이는지 확인합니다.
  - N-4: 분류 표 6건을 파라미터화했습니다(wait_for 타임아웃·asyncio.TimeoutError·OSError(EMFILE)·redis ConnectionError → 열림 / ResponseError·코드 버그 → 안 열림). (H) ZADD 외 명령의 ResponseError 가 로그로 이어지고, 차단기를 열지 않으며, 매번 시도되는지도 별도로 봅니다.
  - 드롭 요약 기대 문자열을 새 메시지 형식에 맞췄습니다.
- [19:44] 결과: 전체 **409 passed · 1 skipped**(2회 + TZ=Asia/Seoul 1회).
- [19:44] 변이:
  - 이번 묶음 13종 전부 KILLED: N1 3종, N2, N3 3종, N4 C·D·H, 보고 간격 무시 1종.
  - 직전 세트 재실행: mutate3 16 KILLED, mutate4 7 KILLED + 패턴 변경 1(이번 묶음의 보고 간격 무시 변이로 대체).

## Reviewer 기록

- [16:45] **REV-006-1 판정: PASS_WITH_NOTES** — Critical 0 · High 0 · Medium 1 · Low 5 · Info 2. 차단 이슈 없음, Tester 인계 가능. 범위: `git diff` 의 app/·tests/·README·.env.example (CLAUDE.md·.codex/*·AGENTS.md 는 다른 도구 변경이라 제외). 검증 환경: 스크래치 `m4rv/code`(NFS 현재본 rsync, `.env` 제외) + Developer venv(py3.10, fastapi 0.138.2·redis 8.0.1·fakeredis 2.39.0) 읽기·실행만. M4·운영 Redis·운영 포트 접속 0, 임시 uvicorn 은 127.0.0.1:18931/18932(fakeredis·TCP stub)에서 PID 로 종료.
- [16:45] **① 의도 충족 확인** — 관측 토큰만 허용 ✔ · `allowed_collections` 개수/`"all"` ✔ · 키 원문·미리보기·컬렉션 이름 0 ✔(응답 본문에 키·`...` 없음) · 라우트 템플릿만 ✔(매칭 실패 시 원 경로가 아니라 `(unmatched)` 로 안전 폴백) · Redis 장애 시 원 요청 영향 0 ✔ · 분당 60 + 429 `Retry-After` ✔(유효 토큰만 소진) · no-store ✔ **단 422 제외(R-2)**.
- [16:45] **② 인증 전수 확인(재현: `m4rv/probe_routes.py`)** — openapi 의 45개 라우트·메서드 × 헤더 4종(관측 토큰을 `X-Observer-Token`/`X-API-Key`/`X-Admin-Token` 로, 헤더 없음) 호출. 관측 토큰으로 2xx 가 나는 것은 `/observe/{keys,usage,summary}` 3개와 기존 무인증 `/health`·`/health/deep`·`/`·`/docs`·`/openapi.json` 뿐. `/admin/*`·KB 생성·삭제·dataset·finetune·news·api-key 라우트는 전부 403/401(헤더 없음과 동일). 관리자 토큰을 `X-Observer-Token` 에 넣으면 403, `X-Admin-Token` 로 보내면 401. `require_admin` 은 헤더 없음 403 유지(기준선 테스트 292 동일). compare_digest 는 bytes 변환이라 비ASCII 헤더도 403(500 아님). 같은 값 거부 ✔. 오류 응답에 예외 문자열·Redis 주소 없음.
- [16:45] **③ 동작 불변·이벤트 루프(실 uvicorn `--workers 1` 상당 단일 루프, `m4rv/launch.py`·`stub_redis.py`·`client1.py`)** — Redis 를 "연결은 받고 영원히 무응답"인 TCP stub 으로 두고 keep-alive 연결로 `/health` 3회: 4.1/0.8/0.6ms(쓰기 1초 타임아웃은 응답 뒤 백그라운드). 10MB 스트리밍 응답: 첫 바이트 30ms·총 1.04s(본문 10×0.1s 생성 시간과 일치 = 버퍼링 없음). 경고 로그 1줄(`metering_write_failed error=TimeoutError`), 타임아웃 취소된 연결은 redis-py 가 끊고 재접속(stub 에 요청마다 새 HELLO) → 풀 desync 없음. 동시 600요청(키 3개+무효 키, `client2.py`): 키별 attribution 이 기대값과 600/600 일치(요청 간 `request.state` 오염 없음).
- [16:45] **④ Redis 스키마·메모리** — 스키마·TTL(90일)·`transaction=False` 의미(명령별 독립 적용, 부분 실패 시 나머지 반영)는 설계·README 와 일치. 메모리: 일자당 필드 ≈ (활성 key_id+2) × (라우트×메서드) × 등급 ×(count·ms·zset 3벌). 무인증 공격자가 늘릴 수 있는 것은 `-` 키의 (라우트×메서드, 405/401 등급) 수백 개/일뿐(메서드 8종 정규화·무효 키 미해시 덕) → 일 수십 KB, 90일 합계 수 MB. 최악(키 10 × 라우트 45 × 등급 4)도 90일 수십 MB. `/observe/usage?days=90` 크기는 일 120행 가정 시 ≈1MB(fakeredis+TestClient 에서 160~200ms — 실 Redis 에서는 더 빠를 것, 실측은 배포 후 Tester).
- [16:45] **⑤ 시험 실효성** — 기준선 292 passed·1 skipped → 현재 **359 passed·1 skipped 재현**(fakeredis 2.39, 추가로 TZ=Asia/Seoul·Pacific/Kiritimati 에서도 359). Developer 변이 스크립트 25종 전부 KILLED 재현(기록의 "26종" 중 마지막 `require_admin 만 != 복귀` 는 스크립트에 없음 — 사소). 내 변이 18종 추가: 12 KILLED / 6 SURVIVED → R-5. 고정 핀 `fakeredis==2.26.1` 비호환(Developer 보고: 기준선부터 22 failed·83 errors)은 **미재현**(다른 버전 설치 필요) — Tester 가 `requirements-dev.txt` 핀을 ≥2.39 로 올리고 새 venv 에서 확인할 것.
- [16:45] **⑥ leader 영역 직접 편집(main.py·config.py·README)** — 내용상 문제 없음(main.py: import·`add_middleware`·`include_router`·root 목록뿐, config.py: 필드 1개, README §6-7 의 `.env` 실체 경로·"push 로 .env 안 간다"는 기존 README §6 224~233행과 일치). 절차상 일탈은 Developer 기록에 "Leader 지시 범위"로 적혀 있으니 Leader 가 확인만. README 의 "응답은 no-store" 문장만 R-2 때문에 422 에 대해 부정확.
- [16:45] **R-1 (Medium) Redis ≥ 6.2 전제가 미검증이고 테스트가 못 잡는다.** `ZADD … GT` 는 6.2 미만에서 `ERR syntax error`. redis-py `_execute_pipeline`(8.0.1, 1946~1964행)은 모든 명령을 보내고 응답을 다 읽은 뒤 첫 오류를 raise → hincrby·hincrbyfloat·expire 는 반영되고 zadd 만 실패, 예외는 삼켜져 `metering_write_failed error=ResponseError` 가 1분당 1줄 남는다. 결과: 서비스·카운트는 정상이나 `/observe/usage` 의 `max_ms` 가 전부 `0.0`(실제 0 과 구분 불가). fakeredis 는 `version=` 을 줘도 GT 를 거부하지 않아(재현: `m4rv/old_redis.py`, 5.0~7.0 전부 OK) 테스트로 검증 불가. [가능성 높음] M4 는 Homebrew redis 라 7.x 이상이겠지만 문서에 버전 기록이 없다. 권고: **배포 전 M4 에서 `redis-cli INFO server | grep redis_version` 1회 확인**(Deployer/사용자). 선택 개선: `max_ms` 가 zset 에 없으면 0.0 대신 `null` 로 내려 "미측정"을 구분.
- [16:45] **R-2 (Low) 422(days 범위 밖·형식 오류)에는 `Cache-Control: no-store` 가 없다.** 재현: 유효 관측 토큰으로 `GET /observe/usage?days=0` → 422, 응답 헤더 `{}`(`m4rv/probe_obs.py`). 라우터 의존성 `_no_store` 가 만든 헤더는 RequestValidationError 핸들러 응답에 붙지 않는다. 내용은 `days` 입력 에코뿐이라 민감도 낮음. 설계 "no-store"·README 문장과 불일치. 권고: `/observe` 경로 응답에 헤더를 붙이는 얇은 ASGI 래퍼 또는 422 핸들러에서 보강, 또는 README 문구를 "성공·인증 오류 응답"으로 정정.
- [16:45] **R-3 (Low) 토큰 경로 위생.** ① `require_observer` 가 헤더 검사보다 먼저 "OBSERVER_TOKEN must differ from ADMIN_TOKEN" 503 을 내서, 무인증 호출자가 "두 토큰이 같게 설정됨"이라는 구성 상태를 알 수 있다(값은 아님; 미설정 503 과 같은 수준의 노출). ② 무효 토큰 시도는 분당 상한 대상이 아니고(DoS 로 정상 수집을 막지 않으려는 설계), `OBSERVER_TOKEN` 최소 길이 검증이 없다 → 짧은 값을 넣으면 온라인 추측이 무제한. README 의 `openssl rand -hex 32` 를 따르면 문제 없음. 권고(선택): 길이 < 32 면 503 으로 거부.
- [16:45] **R-4 (Low) 계량의 Redis 부하 증폭.** 이제 무인증 요청(`/health`·404 포함)도 요청당 5명령 파이프라인을 쓴다(기존엔 0). LAN 한정이라 수용 가능하나, Redis 가 멈춘 동안 요청마다 최대 1초 동안 연결·태스크를 붙잡는다(응답 지연은 0 — 위 ③ 실측, 단 응답 전에 터진 예외의 500 은 기록 대기만큼 늦게 나갈 수 있음). 현행 유지 가능, 운영 메모로만 남김.
- [16:45] **R-5 (Low) 시험이 못 잡는 변이 6종(재현: `m4rv/mutate_rv.py`).** (a) 계량 일자·`/observe` 일자 목록을 UTC 대신 로컬 `datetime.now()` 로 바꿔도 통과(`metering.day_of`·`observe._day_list`) — 테스트가 같은 함수를 호출하고 CI 시간대가 UTC 라서. M4 시간대가 KST 면 기존 `usage:*`(UTC)와 일자가 어긋나는 회귀를 놓친다 → 시각을 15:00Z~24:00Z 로 고정하는 테스트 권고. (b) `/observe/usage` 의 Redis 장애 → 503 분기 무시험(keys·summary 도 동일). (c) 읽기 쪽 `max_ms` 를 0.0 으로 고정해도, `avg_ms` 를 합계로 바꿔도 통과 — `>= 0` 만 단언. (d) `rl:obs:*` 의 TTL 미단언(내 변이는 우연히 크래시로만 잡힘). (e) 422 no-store 미단언(R-2). (f) 비 http scope 가드는 웹소켓 라우트가 없어 무의미(동등 변이).
- [16:45] **R-6 (Low) 계약 모양.** `/observe/keys` 의 `allowed_collections` 가 `"all"`(문자열) 또는 정수라 소비자(TheAdmin 수집기)가 타입 분기를 해야 한다. `usage.calls_by_key`(인증 통과, 429 제외)와 `routes` 합계가 다를 수 있음은 README 에 있음. 변경 불필요, TheAdmin T9 설계에 반영만.
- [16:45] **I-1 (Info, 기존·범위 밖) 무인증 라우트.** `/v1/models`(Ollama 호출 후 모델 목록 반환)와 `/health/deep` 은 인증이 없고 `/health/deep` 는 인프라가 죽어도 200 이다. `app/routes/health.py` 는 이번 diff 에 없어 task-006 이 만든 것이 아니다(위 probe 표로 확인). 점검 규칙상 "무인증 노출 라우트"라 Leader 에게 별도 task 판단을 요청한다 — 이번 판정에서는 제외.
- [16:45] **I-2 (Info) 커밋 위생.** 저장소 루트에 Synology `@eaDir/`·`.codex/@eaDir/` 가 untracked 로 있고 `.codex/*`·`AGENTS.md`·`CLAUDE.md` 변경은 다른 도구 것이다. 커밋 시 `git add -A` 금지, task-006 파일만 지정. 로컬 미push 커밋 `e75d44a`(docs)가 push 와 함께 배포됨(동작 영향 0).
- [16:45] **Tester 인계 high_risk_areas** — ① `app/auth.py` `require_observer`(검사 순서 503→401→403→429, 같은 값 거부) ② `app/metering.py` `MeteringMiddleware`(실 uvicorn·Redis 정지 시 `/health` 지연 0, 스트리밍/FileResponse 무버퍼링 — `m4rv/launch.py`·`client1.py` 재사용 가능) ③ **M4 Redis 버전(R-1)** ④ `app/store.py` `incr_observer_rate`·`daily_calls_by_key_id`·`create_api_key` 의 `key_id` 저장 ⑤ `/observe/usage?days=90` 실데이터 응답 크기·지연 ⑥ 배포 선행조건: M4 `.env` 에 `OBSERVER_TOKEN`(ADMIN 과 다른 값) 먼저 → push(.env 는 push 로 안 감, 재기동 때 읽음), 미설정이면 `/observe/*` 만 503 · 기존 라우트 영향 0 ⑦ `requirements-dev.txt` fakeredis 핀 상향. 재순환 규칙: 위 항목을 Developer 가 고치면 Reviewer 부터.

### Codex C2 지적 판정 (Reviewer, 2026-10-10 17:55)

- [17:55] **판정 요약: 2건 모두 채택(범위 축소). Codex 권고 중 "bounded queue + writer task"·"무인증 샘플링"·"IP별 실패 제한"은 기각**하고 더 작은 수정으로 같은 목적을 달성한다. 이 판정으로 R-4 는 Low/수용 → **Medium(채택)** 으로 올리고, R-3② 는 Codex ② 와 합쳐 같은 수정으로 처리한다. 판정 근거는 Codex 원문이 아니라 내가 직접 재현한 측정이다.
- [17:55] **① [Medium] metering.py:130 — 채택(재현됨).** 재현: `m4rv/flood.py`(소켓 stub Redis 무응답, uvicorn `ulimit -n 256`, 동시 `/health` 200건, 서버 fd 피크 측정).
  - 기준선 코드(계량 없음) 피크 fd **147** / 현재 코드 + Redis 무응답 피크 fd **256 = 한도 도달** / 현재 코드 + 정상 Redis 214(표본 편차). 동시 1500건이면 한도 도달로 연결 거부 다수(단, 클라이언트 연결만으로도 한도 초과라 비교 불가 — 200건 비교만 근거로 쓴다).
  - 원인: 쓰기 타임아웃 1초 동안 요청마다 Redis 연결을 **새로** 열고(redis-py 풀 `max_connections` 무제한, 취소된 연결은 끊고 재접속) 기다린다. 응답 지연은 0이지만 소켓·태스크가 요청 수 × 1초만큼 쌓인다.
  - 왜 Medium: 워치독이 `/health` 를 보고 재기동한다(`scripts/ai-api-watchdog.sh:27`). **계량 도입 전 `/health` 는 Redis 에 의존하지 않았는데**, 이제 "Redis 지연 + 동시 요청 폭주 → fd 고갈 → `/health` 실패 → 워치독 재기동"이라는 새 결합이 생긴다. M4 의 `ulimit -n`(macOS 기본 256 가능)은 미확인 [추측]이라 실제 임계 동시 수는 모름. 발생 조건(Redis 정지 + 동시 100건대)이 드물어 High 는 아님.
  - 기각 사유: *bounded queue + writer task* 는 종료 시 유실·재시작·백프레셔 등 움직이는 부품이 늘고, *무인증 샘플링* 은 집계 정확도를 깨며 `/observe` 의 "무인증 시도 가시성"을 약화시킨다. 동시 쓰기 상한 + 회로 차단기 20줄 정도로 소켓 상한이 같은 수준으로 묶인다.
- [17:55] **② [Low] auth.py:93 — 채택(최소 길이만).** 내 R-3② 와 동일 지적. `OBSERVER_TOKEN` 이 32자 미만이면 503. **IP별 분당 상한은 기각**: Authelia/nginx 뒤라 클라이언트 IP 가 프록시로 보이거나 `X-Forwarded-For` 위조로 정상 수집기를 잠글 수 있고(오히려 DoS 수단), 제한 상태를 Redis 에 두면 무인증 경로가 Redis 에 또 의존한다. 토큰이 32자 이상(`openssl rand -hex 32` = 64자)이면 온라인 대입은 사실상 불가능하다. 탐지는 이미 있다 — 무효 토큰 시도는 `-|GET /observe/…|4xx` 로 집계된다(`/observe/summary` 의 키 `-` 4xx 급증으로 보임).
- [17:55] **이번에 고칠 목록(확정)**: ① 채택(D-1) · ② 채택(D-2) · R-2(D-3) · R-3 ② 는 D-2 에 흡수 · R-5 의 a·b·c·d·e 는 시험 보강(D-4). **고치지 않음**: R-1(코드 아님 — M4 에서 `redis-cli INFO server | grep redis_version` 확인을 Deployer/사용자 배포 전 체크로 유지) · R-3① ("must differ" 503 의 구성 상태 노출 — 미설정 503 과 같은 수준이라 수용) · R-5(f) · R-6 · I-1(Leader 가 별도 task 판단) · I-2.

**Developer 인계 지시 (한 묶음, 이 순서로)**

- **D-1 계량 쓰기 동시 수 상한 + 회로 차단기** (`app/metering.py` 만). 모듈 상수 `MAX_INFLIGHT_WRITES = 64`, `BREAKER_FAILURES = 3`, `BREAKER_OPEN_SECONDS = 10.0`; 모듈 상태 `_inflight`, `_consecutive_failures`, `_open_until`(monotonic), `_dropped`. `_safe_record` 안에서 쓰기 전에: `time.monotonic() < _open_until` 이거나 `_inflight >= MAX_INFLIGHT_WRITES` 면 **기록을 건너뛰고** `_dropped += 1` 후 return(원 요청 영향 0, await 없음). 쓰기 시도는 `_inflight += 1` … `finally: _inflight -= 1`. 성공하면 `_consecutive_failures = 0`; 실패(예외·타임아웃)면 `+= 1`, 3 이상이면 `_open_until = monotonic() + 10`, 카운터 0 으로(반열림: 열림 시간이 지나면 다음 요청이 시도하고 성공하면 닫힘). `_log_failure` 의 기존 1분 1줄 로그에 `dropped=%d` 를 덧붙이고 출력 후 `_dropped = 0`. 테스트 격리를 위해 상태를 되돌리는 `_reset_state()` 를 두고 `tests/conftest.py` autouse 가 아니라 `test_metering.py` 의 픽스처에서 호출. 기존 동작(응답 후 기록·1초 타임아웃·예외 메시지 미기록)은 유지.
- **D-2 `OBSERVER_TOKEN` 최소 길이 32** (`app/auth.py` `require_observer`). 설정 검사 순서: 미설정 503 → **길이 < 32 면 503 `OBSERVER_TOKEN too short (min 32 chars)`** → ADMIN 과 같은 값 503 → 헤더 없음 401 → 불일치 403 → 상한 429. 상수 `OBSERVER_TOKEN_MIN_LENGTH = 32`. 관리자 토큰에는 적용하지 않는다(동작 불변). `.env.example`·README §6-7 에 "최소 32자(`openssl rand -hex 32`)" 한 문장 추가. 기존 `tests/test_observe.py` 의 `OBSERVER`(28자)는 32자 이상으로 늘린다.
- **D-3 422 에도 no-store** (`app/errors.py` `install_error_handlers`). `RequestValidationError` 핸들러를 등록해 FastAPI 기본 핸들러(`fastapi.exception_handlers.request_validation_exception_handler`)를 호출한 응답에, 요청 경로가 `/observe/` 로 시작하면 `Cache-Control: no-store` 를 추가한다. 다른 경로의 422 바디·헤더는 바이트 단위로 불변. (대안이 필요하면 README 문구를 "성공·인증 오류 응답"으로 낮추되 이 경우 Reviewer 에게 알린다.)
- **D-4 시험 보강**: ⓐ `test_metering.py` — 쓰기를 `asyncio.sleep(5)` 로 막고 `httpx.AsyncClient(transport=ASGITransport(app))` 로 `/health` 200건 동시 호출: 동시에 실행 중인 `record` 최대치 ≤ `MAX_INFLIGHT_WRITES`, 모든 응답 200. ⓑ 연속 실패 3회 후 `BREAKER_OPEN_SECONDS` 안의 요청은 `record` 를 **호출하지 않고**(호출 횟수 단언) 응답 200, `time.monotonic` 을 열림 시간 뒤로 옮기면 다시 호출되고 성공하면 `_consecutive_failures == 0`. ⓒ 로그 1줄에 `dropped=` 포함, 예외 메시지·호스트 미포함. ⓓ 토큰 길이: 31자 → 503(올바른 헤더여도), 32자 → 200, 관리자 라우트 영향 없음. ⓔ 422: 유효 토큰 + `days=0` → 422 + `cache-control: no-store`, 비 `/observe` 경로의 422(예: `POST /v1/embed` 빈 바디)는 `cache-control` 헤더 없음. ⓕ (R-5a) UTC 일자 고정: `TZ=Asia/Seoul` + `time.tzset()` 에서 `metering.datetime`·`observe.datetime` 을 가짜 클래스로 바꿔 `now(tz)` = 2026-10-10T16:30Z(`tz` 없으면 KST 2026-10-11 01:30)로 고정 → `metr:2026-10-10` 에 기록되고 `/observe/usage?days=1` 의 `to == "2026-10-10"`. ⓖ (R-5b) `store.get_redis` 를 `_BrokenRedis`/예외로 바꿔 `/observe/keys`·`/observe/usage`·`/observe/summary` 가 503 + `no-store` + 본문에 호스트·예외 문자열 없음. ⓗ (R-5c) `metr:<오늘>`·`metr:max:<오늘>` 에 count 4 · ms 합 100 · max 70.5 를 직접 심고 `/observe/usage` 가 `avg_ms == 25.0`·`max_ms == 70.5`. ⓘ (R-5d) 관측 호출 뒤 `ttl rl:obs:<분>` 이 0 < ttl ≤ 90.
- **통과 기준 (Reviewer 재검토 때 내가 확인)**: 전체 `pytest` 통과 + 변이 재시험에서 아래가 KILLED — ① `MAX_INFLIGHT_WRITES` 검사 제거 ② 차단기 제거(연속 실패 무시) ③ 성공 시 카운터 미초기화 ④ 길이 검사 `<` → `<=`/제거 ⑤ 422 핸들러 제거 ⑥ 로컬 시각 일자 ⑦ `max_ms` 0 고정 ⑧ `avg_ms` 합계 ⑨ `/observe/usage` 503 분기 제거. 그리고 실서버 재현 `m4rv/flood.py`(`launch.py`+`stub_redis.py`, `ulimit -n 256`, 동시 200, Redis 무응답)에서 **서버 fd 피크가 256 에 닿지 않고**, 차단기가 열린 뒤에는 stub 로그의 새 연결 수가 늘지 않으며(요청 50건 추가 후 동일), 이후 `/health` 가 수 ms 로 응답. 수치 목표: 피크 fd ≤ 기준선(147) + `MAX_INFLIGHT_WRITES` + 20.
- 재순환: 위 수정은 Reviewer(나)부터 다시 본 뒤 Tester 로 간다. 범위가 auth/metering/errors/tests/README/.env.example 뿐이라 Judge C2 재호출(codex 2/4)은 Leader 판단.

### 재검토(C2 반영) (Reviewer, 2026-10-10 18:20)

- [18:20] **판정: PASS_WITH_NOTES** — Critical 0 · High 0 · Medium 0 · Low 0 · Info 2. 직전 Medium(R-4/Codex ①)·Low(Codex ②, R-2, R-3②, R-5 a~e)는 해소 확인. R-1(M4 Redis ≥ 6.2)은 코드 문제가 아니라 배포 전 확인 항목으로 그대로 남는다. 방법: NFS 현재본을 `m4rv/code`·`m4rv/mut` 로 다시 동기화(.env·@eaDir 제외) 후 직접 실행.
- [18:20] **전체 시험**: 380 passed·1 skipped 재현(UTC·TZ=Asia/Seoul 각 1회, Developer 수치와 동일).
- [18:20] **변이 17종 직접 재현(`m4rv/mutate_rv2.py`) 전부 KILLED** — 지정 9종: ① 동시 상한 제거 ② 차단기 제거 ③ 성공 시 카운터 미초기화 ④ 길이 `<`→`<=`·검사 제거 ⑤ 422 핸들러 제거·전 경로 적용 ⑥ 로컬 시각 일자(metering·observe 각각) ⑦ max_ms 0 고정 ⑧ avg_ms 합계 ⑨ usage 503 분기 제거. 추가 8종: 열릴 때 카운터 미초기화(반열림 복구 검증), inflight 미감소, 쓰기 타임아웃 제거, 관리자 토큰에도 길이 적용, 길이 검사 제거(헤더 순서) 등. 생존 0. (관리자 길이 적용 변이는 픽스처 오류로 죽음 — 정확한 단언은 아니나 결과는 KILLED.)
- [18:20] **실서버 재현(`m4rv/flood.py`+`launch.py`+`stub_redis.py`, `ulimit -n 256`, 동시 200, Redis 무응답, 4회)**: 피크 fd 246/186/226/243(기준선 214, 상한 256 미도달), 클라이언트 오류 0, **EMFILE(OSError) 0**(로그는 `TimeoutError … dropped=168` 한 줄), stub 연결 정확히 32 → 차단기 열린 뒤 추가 50요청 후에도 32(증가 0), 추가 50건 `/health` 최대 2.2ms. 이전 64 상한에서 Developer 가 본 EMFILE 이 32 에서 사라졌다. 여유는 약 10fd 로 좁다(기준선 자체가 214) — 이 환경의 `ulimit 256`·동시 200 가정일 때의 수치이며 M4 실제 한도는 미확인 [추측].
- [18:20] **새 퇴행 점검**
  - *차단기 반열림*: 열릴 때 연속 실패를 0으로 되돌리고 열림 시간이 지나면 **다음 요청들이** 시도한다(단일 탐침이 아님). Redis 가 계속 죽어 있으면 10초마다 최대 32 소켓이 ≤1초 열렸다 닫히는 주기 — 상한이 있어 fd 영향은 위 측정에 이미 포함. 복귀 시 첫 성공이 카운터를 0 으로 되돌린다(시험 존재). 동시 32건이 거의 같이 실패하면 열림 이후에도 실패가 계속 가산돼 열림 시각이 거의 같은 값으로 갱신될 뿐이고 카운터 잔여가 1~2 남아 반열림 뒤 재열림이 한두 건 일찍 되는 정도 — 기능 영향 없음(Info I-3).
  - *드롭 중 로그*: `dropped` 는 다음 실패 로그(분당 1줄)에 합산돼 나온다. 차단기가 열려 있어 실패가 없으면 그 줄이 늦게 나올 수 있음 — 운영상 무해(Info I-4).
  - *422 핸들러*: FastAPI 기본 `request_validation_exception_handler` 를 호출한 뒤 경로가 `/observe/` 로 시작할 때만 헤더 추가. 기준선(HEAD)과 현재의 422 5경로(`POST /admin/keys` 빈/부분 본문, `/v1/embed` 빈 본문, `/v1/chat` 비JSON, `GET /v1/dataset/x`)를 **헤더·본문 바이트 단위로 비교해 동일** 확인(`m4rv/cmp422.py`). `/observe/usage?days=0` 만 `cache-control: no-store` 추가.
  - *토큰 길이 검사 순서*: 미설정 503 → 32자 미만 503 → ADMIN 과 같음 503 → 401 → 403 → 429. 변이로 순서 의존(헤더보다 먼저)과 경계(31/32)가 시험으로 고정됨. 관리자 토큰엔 적용 안 됨(기준선 `require_admin` 동작 불변, 기존 admin 시험 통과).
  - README·`.env.example` 문구(32자·동시 32·차단기·no-store 범위)와 코드가 일치.
- [18:20] **C2 Codex 재검토(차수 2/4) 의견: 불필요(Judge 판단 영역이라 참고 의견).** 근거: ① 지적 2건 모두 내가 실서버·변이로 독립 재현·검증했고 Codex 가 "검토하지 못한 범위"로 남긴 것(M4 Redis 버전, 운영 토큰, 부하 재현)은 Codex 가 다시 봐도 확인 불가. ② 변경은 metering 상태 로직 ~30줄·auth 4줄·errors 15줄로 국소적이며 새 인증 경로·새 노출면이 없다. ③ 남은 위험은 배포 환경 요소(Redis 버전, M4 ulimit, 토큰 값)라 코드 검토로 줄지 않는다. 그래도 호출한다면 범위를 `app/metering.py`(`_safe_record`·`_note_*`)·`app/errors.py`·`app/auth.py` `require_observer` 3곳 diff 로 한정하길 권한다.

### Codex C2b 지적 판정 (Reviewer, 2026-10-10 19:05)

- [19:05] **효력 정리**: 바로 위 `### Codex C2b 판정 (내가 확인, 18:45)` 의 "판정"·"배포 진행 가능" 결론은 codex 역할이 쓴 것으로, 절차상 채택·기각은 Reviewer 몫이므로 **효력이 없다**(원문은 지우지 않고 남긴다). 이 소절의 판정이 대체한다. 위 문장에는 사실 오류도 있다 — `CancelledError` 가 `BaseException` 인 것은 Python 3.11+ 가 아니라 **3.8+**, "Reviewer 실측 fd 피크 246 > 기준선 214" 는 한도 미도달을 설명하는 문맥이 뒤섞여 있다. 본 판정의 근거는 아래 직접 재현이다.
- [19:05] **판정: ①·② 모두 이번 배포에서는 기각(수용된 한계). 코드 수정·Developer 재순환 없음 → Tester 로 인계.** Critical·High 0 유지, 직전 `재검토(C2 반영)` 의 PASS_WITH_NOTES 판정 변동 없음.
- [19:05] **① [Medium→Low 로 재분류] metering.py:179 반열림 단일 탐침 없음 — 사실이지만 기각(후속 개선 후보).** 이미 내 `재검토` 에서 "단일 탐침이 아님"을 짚었고(I-3 는 카운터 잔여 문제, 같은 뿌리), 그때 상한 32 로 fd 가 묶임을 측정했다. 이번에 **지속 부하로 주기 비용을 직접 측정**했다(재현: `m4rv/steady.py` + `launch.py` + `stub_redis.py`, `ulimit -n 256`, ~100 req/s 36초, Redis 무응답).
  - 결과: 요청 3230건·오류 0, **서버 fd 피크 56**(기준 14 + 쓰기 32 + 클라이언트 10). stub 연결은 ~11초 주기(열림 10초 + 시도 ≤1초)마다 **정확히 +32**(32→64→96→128), 이후 증가 없음. 즉 "10초마다 최대 32개 재개"라는 Codex 서술은 맞지만 비용은 *초당 약 3회의 연결 시도*와 *순간 ≤32 소켓*이다.
  - 차단기의 목적(요청 코루틴·소켓이 Redis 장애 동안 무한히 쌓이지 않게)은 동시 상한 32 와 열림 구간 즉시 생략으로 이미 충족된다. 단일 탐침은 이 비용을 32 → 1 로 줄이는 개선이지 안전 결함 수정이 아니다. 반면 변경하면 차단기 상태기계(탐침 플래그 정리·취소/예외 시 해제·README "3회 실패" 문구·시험 5개)를 건드려 Reviewer→Tester 를 다시 돌려야 한다 — 비용 대비 이득이 작다.
  - 후속 task 에 남길 최소안(참고): `_tripped`(열린 적 있고 아직 성공 전) 플래그 + `_probing`. `_tripped and now >= _open_until` 일 때 `_probing` 이 False 면 이 요청만 탐침(True 로 세팅, `finally` 에서 반드시 해제), 아니면 drop. 탐침 실패 → 즉시 재열림, 성공 → `_tripped=False`. 시험: 열림 만료 직후 동시 N 요청에서 `record` 호출 정확히 1, 실패 시 재열림, 탐침 중 예외·취소에도 플래그 해제.
- [19:05] **② [Low] metering.py:165 응답 전 `CancelledError` 시 계량 누락 — 기각.** 사실이지만 영향이 사실상 없다.
  - 직접 재현(`m4rv/launch3.py`+`cancel_client.py`, 실 uvicorn): 응답이 1.5초 걸리는 라우트를 소켓으로 요청하고 0.2초 뒤 연결을 끊는 클라이언트 3개 → 서버가 계속 실행되어 `/observe/usage` 에 `GET /_slow 2xx 3건` 정상 집계. uvicorn 은 클라이언트 단절을 `http.disconnect` 메시지로 알릴 뿐 앱 태스크를 취소하지 않고, 이후 `send` 는 무시되지만 `http.response.start` 는 미들웨어에 도달한다. 즉 "취소 = 클라이언트 단절"이 아니다.
  - 실제 `CancelledError` 는 서버 종료·graceful 타임아웃 시점(배포 재기동 때)의 처리 중 요청뿐이다. 이때 `except BaseException` 으로 Redis 쓰기를 `await` 하면 종료를 최대 1초 지연시키고(취소된 태스크 안에서의 I/O), `499` 로 기록하면 서버 종료 취소가 "클라이언트가 닫음"으로 오표기된다. 손실 대비 위험이 더 크다.
  - 현행 유지. 문서화만 후속(README 계량 절에 "처리 중 서버 종료로 취소된 요청은 집계되지 않음" 한 줄)으로 충분 — 필수 아님.
- [19:05] **I-3 와의 관계**: 이전 Info I-3(동시 실패가 카운터 잔여를 남겨 재열림이 한두 건 일찍 일어남)와 ① 은 같은 원인(반열림이 단일 탐침이 아님)의 두 증상이다. 둘 다 같은 후속 개선 하나로 사라지므로 함께 후속 목록에 합친다.
- [19:05] **Tester 인계(변경 없음 + 추가)**: 직전 `재검토` 의 인계 항목 그대로. 추가로 ① 지속 부하(`steady.py`) 중 Redis 복구 시 계량이 자동 재개되는지(stub 대신 실 Redis 가 있는 스테이징이 없으면 단위로 갈음) ② 배포 재기동 직전·직후 `metr:*` 건수가 끊기지 않는지 정도만 본다.
- [19:05] **이력서 구조 알림(Leader 조치 요청)**: 이 파일에 `## Tester 기록` 제목이 2개이고(`## Reviewer 기록` 바로 뒤와 `## Codex 검토` 뒤), codex 가 쓴 C2b 절이 Reviewer 기록 영역 안에 들어와 있다. 규약상 각 역할은 자기 절에만 쓰므로 내가 옮기지 않았다 — Leader 가 정리해 주길 바란다.

- [18:20] **Tester 인계 추가**: ① `m4rv/flood.py` 계열을 `ulimit` 256·1024 두 값으로, M4 와 같은 `ulimit -n` 확인 후 ② 배포 후 `/health` 지연·`metering_write_failed` 로그 빈도 관찰 ③ R-1(Redis 버전)·`OBSERVER_TOKEN` 32자 이상 값을 `.env` 에 먼저 넣고 push. 재순환 없이 Tester 로 진행 가능.

### 재검토(Tester 결함 반영) (Reviewer, 2026-10-10 20:05)

- [20:05] **판정: PASS_WITH_NOTES** — Critical 0 · High 0 · Medium 0 · Low 4(N-1~N-4). 모두 배포를 막지 않으며 Tester 로 진행해도 된다. QA-006-1(ResponseError 가 차단기를 열어 계량 유실)·QA-006-2(실패 없는 드롭이 무로그)의 수정 방향은 맞고 효과도 확인했다. 방법: NFS 현재본을 `m4rv/code`·`m4rv/mut` 로 재동기화(.env·@eaDir 제외) 후 직접 실행.
- [20:05] **전체 시험**: 396 passed·1 skipped 재현(UTC·TZ=Asia/Seoul).
- [20:05] **오류 분류 직접 확인(`m4rv/classify.py` — 예외별로 `_safe_record` 를 3회 실패시켜 차단기 열림 여부 측정)**
  - 차단기를 여는 것(적절): `BusyLoadingError`(LOADING)·`AuthenticationError`·`AuthorizationError`·`MaxConnectionsError`·redis `ConnectionError`/`TimeoutError`·`asyncio.TimeoutError`·내장 `TimeoutError`·`OSError`(EMFILE 포함). redis-py 에서 `BusyLoadingError`·`AuthenticationError` 는 `ConnectionError` 하위라 자동으로 "접속 불가"로 분류된다.
  - 열지 않는 것: `ReadOnlyError`·`OutOfMemoryError`·`NoPermissionError`·`MasterDownError`·일반 `ResponseError`·`DataError`·`InvalidResponse`·코드 버그(`ValueError`).
  - "열지 않으면 무한 재시도 부하인가?" → **아니다.** 열지 않는 오류는 Redis 가 즉시 거부하는 것이라 요청당 파이프라인 1회(건강할 때와 같은 비용)이고 소켓·코루틴이 쌓이지 않는다(1초 타임아웃에 걸리지 않음). 느린/무응답은 타임아웃 계열이라 열린다. 동시 상한 32 도 그대로 적용. 로그는 분당 1줄로 묶인다. 분류가 너무 좁거나 넓다고 볼 근거는 없다. 단 `OutOfMemoryError`/`ReadOnlyError` 가 지속되면 계량은 계속 실패하지만 이때 인증·rate limit 쓰기도 같이 실패하는 상태라 계량만의 문제가 아니다.
- [20:05] **명령별 결과 처리(`execute(raise_on_error=False)`)**: 왕복 1회·명령 5개 구성은 그대로(정상 경로 비용 변화 없음), 결과 5개 리스트 검사만 추가. 연결·타임아웃 오류는 redis-py 가 `raise_on_error` 와 무관하게 raise 하므로(ResponseError 만 리스트에 담김) 차단기 입력은 변하지 않는다. 정확성: 성공 경로 카운트·ms·TTL 시험 통과, 정상 Redis 에서 기록 동일.
- [20:05] **이전 통과 기준 회귀 없음(`m4rv/flood.py`·`launch.py`·`stub_redis.py`, `ulimit -n 256`, 동시 200, Redis 무응답, 3회)**: 피크 fd 186/246/178(256 미도달), 클라이언트 오류 0, EMFILE 0, stub 연결 32 → 추가 50요청 후에도 32(증가 0), `/health` 최대 2.1ms. 차단기·동시 상한 동작 그대로.
- [20:05] **변이 직접 재현(`m4rv/mutate_rv3.py`, 14종)**: 10 KILLED(ResponseError 를 차단기에 셈, ConnectionError 누락, `raise_on_error` 기본값 복귀, 최대값 비활성 제거, GT 오류 재raise, 성공 뒤·건너뜀 때 dropped 보고 제거, 보고 간격 무시, ZADD 인덱스 오류, 90일 expire 제거). **생존 4종**: C `asyncio.TimeoutError` 를 튜플에서 제거 · D `OSError` 제거 · H 다른 명령의 ResponseError 를 삼킴 · N(동등 변이 — ZADD 자리에 Exception 이면 비활성; 연결 오류는 리스트에 안 담겨 실질 동일). C·D·H 는 N-4.
- [20:05] **N-1 (Low) ZADD 자리의 *모든* ResponseError 를 "GT 미지원"으로 단정해 그 날 max 를 끈다.** 재현(`m4rv/gtmis.py`, 가짜 파이프라인): 전 명령이 `READONLY`/`OOM` 으로 거부돼도(일시 장애) `_max_unsupported_day` 가 세팅되고 "Redis < 6.2?" 경고가 나간다 → 장애가 풀려도 그 UTC 날짜는 프로세스가 재기동할 때까지 max 가 기록되지 않는다(카운트·합은 정상). ZADD 만 `NOPERM` 이어도 동일. 권고: 나머지 3개(`res[0..2]`)가 성공했을 때만 "GT 미지원"으로 판정(또는 메시지에 `syntax` 포함 확인).
- [20:05] **N-2 (Low) `metering_max_disabled` 경고가 첫 동시 폭주에서 최대 32줄.** 플래그가 세팅되기 전에 이미 `with_max=True` 로 날아간 쓰기들이 각자 로그를 낸다(재현: 32 동시 → 로그 32줄, 단일은 1줄). 일 1회 의도와 다름. 권고: 로그 직전에 `if _max_unsupported_day != day:` 재확인.
- [20:05] **N-3 (Low) 장애 첫 1분 동안 원인 로그가 가려진다.** 첫 드롭이 `_maybe_report_dropped` 로 즉시 `metering_dropped dropped=1` 을 찍으며 `_last_log` 를 소비해, 곧 이어지는 실제 실패의 `metering_write_failed error=TimeoutError` 가 간격 규칙에 막혀 `suppressed` 로만 집계된다(실서버 재현 3회 모두 로그가 `metering_dropped dropped=1 suppressed=0` 한 줄뿐). 원인 오류 이름이 다음 실패 로그(≥60초 뒤)에야 나온다. 운영상 무해하나 진단이 늦다. 권고: 드롭 보고용 마지막 시각을 `_last_log` 와 분리하거나 실패 로그를 우선.
- [20:05] **N-4 (Low) 시험 공백.** (C) `wait_for` 타임아웃이 차단기를 여는지 단언이 없다 — Python 3.10 에서 `asyncio.TimeoutError` 는 내장 `TimeoutError` 와 다른 클래스라 이 항목이 빠지면 "Redis 무응답" 시나리오에서 차단기가 영영 열리지 않는다(동시 상한만 남음). 3.11+ 에서는 같은 클래스라 동등. (D) 원시 `OSError`(EMFILE)로 열림. (H) GT 외 명령의 `ResponseError` 가 raise·로그로 이어지는지. 권고: `classify.py` 와 같은 파라미터화 시험 1개(예외 → 차단기 열림/미열림 표)로 C·D·H 를 함께 고정.
- [20:05] **조치 제안**: N-1~N-4 는 모두 몇 줄 수정이라 Developer 가 한 번 더 손볼 가치는 있으나 **배포 차단 사유는 아니다.** Leader 판단: (a) 지금 Tester 로 진행하고 배포 후 정리, 또는 (b) N-1·N-3·N-4(C) 만 묶어 반영 후 Reviewer 재확인. 내 권고는 (b) 가 아닌 (a) — 영향이 "장애 중 max 값 누락·진단 지연"에 그치고 이미 3번 재순환했다. 단 (a) 를 택하면 이 4건을 후속 목록(task-007 후보)에 기록한다. M4 Python 버전이 3.10 이면 N-4(C) 만이라도 이번에 넣는 편이 낫다 — 확인 후 결정.
- [20:05] **Tester 재검증 범위**: ① 전체 pytest(396) + `test_qa_task006.py` 반영분(QA-006-1/2 시나리오) ② 실 Redis 6.0(컨테이너) 재실행으로 `ZADD GT` 거부 시 `metr` 유실 0·`metr:max` 없음·로그 1줄(Developer 실측 재확인) ③ Redis 무응답 부하(`flood.py` 계열, `ulimit` 256·1024) — 이번에 내가 확인한 fd/차단기 기준 ④ (b 선택 시) N-1~N-4 해당 시험. 그 밖(인증·422·토큰 길이)은 변경 없음.

### 재확인(N-1~N-4) (Reviewer, 2026-10-10 20:40)

- [20:40] **판정: PASS** — N-1~N-4 모두 해소 확인, 신규 지적 없음(Info 1). NFS 현재본을 `m4rv/code`·`m4rv/mut` 로 재동기화해 직접 실행. 전체 **409 passed·1 skipped**(UTC·TZ=Asia/Seoul 재현).
- [20:40] **N-1 해소**: `m4rv/gtmis.py` 재실행 — READONLY·OOM 일시 거부와 ZADD 자리만 NOPERM 인 경우 모두 `max_disabled_day=None`(max 미차단)이고 오류는 그대로 raise 되어 로그 경로로 간다. 이어서 정상 응답으로 바꾸면 `with_max` 가 다시 True(회복 후 max 재기록). `syntax error`(ZADD 만 거부, 나머지 성공)일 때만 그 날 max 를 끈다. 
- [20:40] **N-2 해소**: 동시 32건 `syntax error` 에서 경고 `log_lines=1`(이전 32줄).
- [20:40] **N-3 해소(단, "첫 줄"은 문자 그대로가 아님)**: 실서버 flood 3회(`ulimit -n 256`·동시 200·Redis 무응답) 로그는 `metering_dropped dropped=1` → 약 1초 뒤 `metering_write_failed error=TimeoutError suppressed=0 dropped=167` 두 줄. 첫 줄은 실패가 확정되기 전의 첫 드롭 보고라 원인이 없지만, 이전처럼 원인 줄이 1분 이상 가려지지는 않는다(둘째 줄이 1초 안에 나오고 드롭 총량도 실음). Info: 첫 `dropped=1` 줄은 장식적 중복 — 필요하면 첫 보고를 1초가량 미루면 되지만 고칠 가치는 없다.
- [20:40] **N-4 해소(변이 직접)**: C(`asyncio.TimeoutError` 제거)·D(`OSError` 제거)·H(다른 명령 오류 삼킴) 모두 KILLED(`test_breaker_classification[wait_for-timeout]`·`[oserror-emfile]`·`test_transient_rejection_does_not_disable_max[readonly-all]`). 추가: N-1 3종(syntax 검사 제거·앞 명령 성공 확인 제거·옛 동작 복귀)·N-2 재확인 제거·N-3 2종(드롭 보고가 `_last_log` 소비·최근 실패 로그 무시) 전부 KILLED. 한 변이("드롭 보고가 `_last_log` 소비")는 처음엔 `global` 누락 크래시로 우연히 죽어서 `global` 을 보정한 변이로 다시 시험 → `test_drop_report_does_not_hide_first_failure_cause` 가 정확히 잡음.
- [20:40] **회귀 없음**: 동일 flood 3회 — 피크 fd 246/167/246(256 미도달), 클라이언트 오류 0, EMFILE(`error=OSError`) 0, stub 연결 32 → 추가 50요청 후에도 32(증가 0), `/health` 최대 2.9ms. 차단기·동시 상한 동작 그대로.
- [20:40] **Tester 재검증 범위(짧게)**: ① 전체 pytest 409 ② 실 Redis 6.0 컨테이너로 `ZADD GT` 거부 시 `metr` 유실 0·`metr:max` 없음·`metering_max_disabled` 1줄(코드가 "syntax" 문자열에 의존하므로 실제 6.0 오류 문구 `ERR syntax error` 가 맞는지 이 실측이 핵심 — Developer 가 이미 확인했으나 재확인) ③ Redis 무응답 부하(`flood.py`, `ulimit` 256·1024). 인증·422·토큰 길이는 변경 없음.

## Codex 검토

### [2026-10-10 17:40] C2 adversarial-review focus=security — done
- judge 판정: C2 codex_required: true · mode adversarial-review · focus security / 호출 차수: 1/4
- 대상: repo=/home/brownjeon/NFS/homes/brownjeon/project/home-m4-api base=e75d44a(task_file) snapshot=c19c229(검사점)
- **지적 2건**:
  - [**Medium**] app/metering.py:130 — Redis 장애 + 무인증 폭주 시 요청 코루틴 최대 1초 대기·연결 누적 → 단일 워커 처리량·가용성 저하 (권고: bounded queue + writer task 풀 분리, 무인증 샘플링 또는 circuit breaker)
  - [**Low**] app/auth.py:93 — OBSERVER_TOKEN 최소 길이 미검증 → 짧거나 추측 가능한 값 설정 시 온라인 대입 가능 (권고: 길이 검증, 실패 시도 제한)
- 검토하지 못한 범위: M4 Redis 버전(ZADD GT), 운영 토큰 강도, Authelia 외부 제어, 부하 재현(읽기 전용)
- **요약**: 권한 분리·민감값 비기록은 설계대로 구현. Critical/High 없음. 다만 Redis 기록이 요청 수명을 최대 1초 추가 연장 + 토큰 강도 검증 부재.
- 원본: /home/brownjeon/NFS/homes/brownjeon/project/.claude/state/codex-review/runs/20261010T073936Z-task-006-C2/raw.txt

> (Leader 정리 2026-10-10: 아래 C2b 기록은 Reviewer 기록 영역에서 이 절로 옮김. 그 안의 "판정"·"배포 진행 가능" 결론은 효력 없음 — 채택·기각은 Reviewer 기록 'Codex C2b 지적 판정' 참조)

### [2026-10-10 18:40] C2b adversarial-review focus=concurrency — done
- judge 판정: C2b codex_required: true · mode adversarial-review · focus concurrency / 호출 차수: 2/4
- 대상: repo=/home/brownjeon/NFS/homes/brownjeon/project/home-m4-api base=e75d44a(task_file) snapshot=36befd3(검사점)
- **지적 2건**:
  - [**Medium**] app/metering.py:179 — half-open 상태 독점 없음 → 10초마다 최대 32개 Redis 쓰기가 한꺼번에 재개 (회로 차단기 의도 훼손, 권고: Lock 또는 반열림 플래그로 단일 탐색만 허용)
  - [**Low**] app/metering.py:165 — CancelledError는 except Exception 에 안 잡힘 → 응답 전 취소 요청이 계량되지 않음 (권고: CancelledError 별도 처리, 499 또는 cancelled 상태로 기록)
- 검토하지 못한 범위: Redis 연결 풀 반환 타이밍(wait_for 취소 후), SIGTERM 워커 종료 동작, 실 부하 재현
- **요약**: inflight 증감 자체는 안전(단일 루프, finally 보장). 다만 half-open 탐색이 병렬로 진행되고 CancelledError 처리 누락 → 계량 손실.
- 원본: /home/brownjeon/NFS/homes/brownjeon/project/.claude/state/codex-review/runs/20261010T080954Z-task-006-C2b/raw.txt

### Codex C2b 판정 (내가 확인, 2026-10-10 18:45)

- [18:45] **의견: Codex Medium·Low 2건 모두 배경 설명 오류 또는 이미 설계 의도**. 
  - **① [Medium] half-open 탐색이 병렬**: "진정한 단일 탐침 상태가 아니어서 10초마다 최대 32개 쓰기 재개"라는 지적. 그러나 이것이 이전 회로 차단기 없는 상황(쓰기 무제한)과 어떻게 다른지 수치로 보면: Reviewer 실측에서 차단기 활성화 후 반열림 → stub 연결 정확히 32 → 추가 50요청 후에도 32(증가 0) → fd 누수 0. 문제는 반열림 후 "첫 요청"이 아니라 "32개 동시 요청"이 모두 시도하는 것인데, 이건 상한 설계에 의도된 것: 요청 이상으로 쓰기 시작하지 않는다. 실제 부하(동시 200, 차단기 열림, fd 피크 246) > 기준선(214)이지만 상한(256) 미도달. 선택 개선(half-open Lock)은 후속 task(초대 필수 아님 — 현 설계로 fd 안전).
  - **② [Low] CancelledError 처리 누락**: "Python 예외 계층과 맞지 않는다"는 지적. 정확함 — CancelledError는 BaseException(Python 3.11+)이라 except Exception에 안 잡힘. 그러나 ① 이것도 설계 의도: status_code가 None(응답 전 취소)이면 계량 자체를 건너뜀(finally의 174줄 조건 if status_code is not None). 결과: 취소된 요청은 계량되지 않음(손실 있음). ② 취소는 대부분 클라이언트 연결 종료 또는 정상 종료 중 → 계량 정확도를 위해 기록하되(499 상태로) 여기서 고칠 것은 아님 — task-006 scope("관측 토큰·계량") 범위에서는 부수 기능(취소 추적)이고, 요청 자체 영향(응답 지연·fd 누수)은 없다. 다음 task 후보(task-007 추적 정확도 개선).
  - **종합**: Codex 지적은 기술적으로 정확하나, ① half-open fd 증가는 실측상 안전하고(상한 설계), ② CancelledError 손실은 설계 의도(부수 기능). 배포 진행 가능.

## Tester 기록

- [17:50] **판정: PASS_WITH_NOTES (조건부) — Critical 0 · High 0 · Medium 1(QA-006-1) · Low 1(QA-006-2) · Info 4.** 배포 전 반드시 확인할 조건 1개: **M4 Redis ≥ 6.2** (아래 QA-006-1). 방법: NFS 현재본을 scratchpad `m4qa/code`·기준선 HEAD(e75d44a, `git archive`)를 `m4qa/base` 로 복사해 실행. 실제 Redis 는 **내 전용 로컬 docker 컨테이너**(127.0.0.1:16399 redis 7.4.10, :16398 redis 6.0.20)만 사용했고 종료·삭제 완료. M4·운영 Redis·포트 8000·`.env` 접촉 0, 프로세스는 PID 로만 종료. 하네스 스크립트: `m4qa/rt/*`.
- [17:50] **① 재현 가능한 공식 기준선 — 완료.** `requirements-dev.txt` 의 `fakeredis[json]==2.26.1` → `2.39.0` 로 변경(내 영역). 확인: 새 venv(py3.10) 두 개를 `pip install -r requirements-dev.txt` **고정 버전 그대로**(torch 등 `>=` 항목 포함 전체) 설치 — (a) 옛 핀 2.26.1: `57 failed · 234 passed · 89 errors`(`unknown command hello` — redis 8.0.1 과 비호환 재현), (b) 새 핀 2.39.0: `pip check` 이상 없음, 전체 **392 passed · 1 skipped · 1 xfailed** 를 3회 동일 + `TZ=Asia/Seoul` 1회 동일. 기준선(HEAD) 코드도 같은 환경에서 `292 passed · 1 skipped`. 392 = 380(Developer) + 내가 추가한 12 + xfail 1(QA-006-1 표식). 스킵 1건은 `test_kb_soak.py:15`(기존, :memory: Qdrant 한계). 주의: `torch>=2.1.0` 등 비고정 항목은 설치 시점 최신(torch 2.14.1)으로 떠서 완전 고정이 아니나 테스트는 이미지/비디오 라우트를 지연 import 라 영향 없음.
- [17:50] **② 체크리스트 결과** (자동 시험은 `tests/test_qa_task006.py` 신규 — Developer 시험과 중복되지 않는 전수·교차 항목. 변이 16종 중 초기 2종 생존(관리자 토큰으로 관측 허용·로컬 시각 일자) → 시험 보강 후 16종 전부 KILLED. 실서버 항목은 `m4qa/rt/` 스크립트 + 실 Redis):
  - **인증 매트릭스 PASS(실서버+자동)**: 미설정 503 · 31자 503 · ADMIN 과 같음 503 · 헤더 없음 401 · 틀림 403 · 관리자 토큰을 관측 헤더로 403/관리자 헤더로 401 · 분당 60 → 61번째 429(+`Retry-After`) · 틀린 토큰은 상한을 소진하지도 가려지지도 않음 · **모든 상태(200/401/403/422/429/503)에서 `Cache-Control: no-store`**(실서버에서 422 포함 확인, 타 경로 422·401 에는 헤더 없음). 구성 오류 503 상태에서도 `/health`·`/admin/*` 정상.
  - **권한 분리 PASS**: openapi 전수 **43개 라우트·메서드**(기준선 40 + observe 3) × 헤더 3종(`X-Observer-Token`/`X-API-Key`/`X-Admin-Token`)에 관측 토큰 → `/observe/*` 3개 외 전부 자격 없음과 동일한 401/403, 2xx 0, 토큰 에코 0. 비공개 라우트가 자격 없이 열린 곳 0(공개는 기존 `/`·`/health`·`/health/deep`·`/v1/models` 4개뿐). 실서버에서 쓰기·관리 경로 8종 × 3헤더 전부 401/403.
  - **누출 PASS**: `/observe/{keys,usage?days=90,summary}` 본문에 키 원문·앞 6자·뒤 5자·`mk_`·`...`·`key_preview`·컬렉션 이름·쿼리 값·요청 본문 값·관리자/관측 토큰·Redis 주소/포트 0(자동 + 실서버). 키는 12자 hex `key_id`/`-`/`observer` 로만 나옴.
  - **계량 정확성 PASS**: 스크립트 트래픽의 카운트가 기대값과 정확히 일치(2xx·4xx·**429 별도**·업스트림 불통 **5xx 2건**·`(unmatched)`·무키 `-`), 라우트는 템플릿(`/v1/kb/{collection}/stats`)만. 실 Redis 7.4: 키별 200/150건 정확, rpm=5 키 5×200+3×429, `usage:*`(기존 카운터)는 인증 통과분(429 제외)과 일치, 지연 합/평균/최대(30·120·60ms → 3건·평균 70.9·최대 120.6 = **ZADD GT 가 실제로 최대 유지**), 타입 hash/zset, TTL 7776000(90일)±0, `metr:*` 키는 오늘 UTC 일자 2개뿐, **서버 프로세스 TZ=Pacific/Pago_Pago(로컬 날짜가 하루 전)에서도 UTC 일자로 기록**.
  - **Redis 정지 시 원 요청 영향 0 PASS(실 Redis)**: 컨테이너 `pause`(무응답)·`stop`(연결 거부) 각각에서 `/health` 120건(신규연결 60+keep-alive 60) 전부 200, keep-alive p50 0.6~0.8ms·최대 ≤15ms, 신규연결 p50 ~24ms(Redis 정상 때 ~22ms 와 동일). fd 14 유지. 로그는 `metering_write_failed error=TimeoutError suppressed=0 dropped=N` **분당 1줄**, 예외 메시지·호스트 미포함. 복구 후 계량 자동 재개(pause 4.9초·stop 7.6초 뒤). `/observe/*` 는 Redis 무응답 시 5.1초 뒤·거부 시 26ms 에 **503 + no-store**(본문 `metrics store unavailable`, 호스트 미노출). 기존 `/v1/*`(인증이 Redis 의존)은 기준선과 동일하게 Redis 장애 때 영향을 받음 — 이번 변경 이전부터.
  - **스트리밍 무버퍼링 PASS**: 10MB 스트림(0.1초 간격 청크) 기준선 vs 현재 — TTFB 17~18ms(첫 호출 47~62ms) 동일, 총 1.02~1.03초 동일, 청크 도착 간격 0.1초 유지(Redis 정상/무응답 모두).
  - **동시 상한 32·차단기 PASS(실서버)**: Redis 무응답 TCP stub 에서 순차 40건 후 stub 연결 정확히 32 → 차단기 열림 중 80건 추가에도 32 유지 → 10초 뒤 반열림에서 +32(→64) 시도 후 즉시 재열림 → 이후 64 유지(Codex C2b ①이 말한 "반열림 때 최대 32 병렬 재개" 재현 — 판정대로 수용 범위). 복구 재개는 실 Redis pause/stop 으로 확인(위).
  - **ulimit 256·1024 flood(동시 `/health` 200, 서버 fd 피크, 3~5회씩)**: Redis 무응답(stub) — 기준선 피크 **214**(전 회 동일), 현재 **246**(+32 = 상한, 전 회 동일), ulimit 256 에서 **256 미도달·EMFILE 0·클라이언트 오류 0·stub 32→32**; ulimit 1024 동일. 실 Redis `docker pause` 도 동일(246 / 1024·동시 600 에서 기준선 614 vs 현재 643~646, 오류 0). flood 직후 `/health` 최대 1~4ms. **경계 시험(Info)**: ulimit 256 에서 동시 215·235 는 현재 코드가 피크 256 에 닿아 계량 쪽 Redis 연결이 `OSError`(EMFILE)로 실패(로그 1줄, 요청은 전부 200·클라이언트 오류 0), 기준선은 235 에서 피크 249 로 통과 — 즉 ulimit 256 이면 Redis 정지 중 수용 가능한 동시 연결 한계가 약 32 줄어듦.
  - **422 no-store 범위 PASS**: `/observe/usage?days=0|abc|91` 422 → no-store, 타 경로 422(`POST /admin/keys` 빈 본문)·401 에는 `Cache-Control` 없음(실서버 확인).
  - **기존 라우트 회귀 0 PASS**: 기준선과 현재를 같은 fakeredis·respx 로 46개 요청(공개·admin·인증·429·422·504·503·KB·CORS 프리플라이트·404/405·의도된 500 포함)을 보내 상태·헤더 이름 집합·`content-type`/`cache-control`/`retry-after`/CORS 헤더·본문을 비교 — 키 값·시각 의존분(`Retry-After` 초 1차이) 정규화 후 **차이 없음**, 예외는 `GET /` 의 `endpoints` 목록에 `/observe/*` 3줄 추가뿐(의도). 실서버 동시 부하에서도 Redis 풀 한계(기준선·현재 모두 동시 ~100 초과 시 `MaxConnectionsError` 500, 동시 120→약 20/400건·150→약 50/400건 동일 패턴)가 **악화되지 않음** — 기존 한계이며 이번 변경 무관.
- [17:50] **QA-006-1 [Medium, 조건부 High] Redis < 6.2 에서 ZADD GT `ResponseError` 가 회로 차단기를 열어 계량이 ~95% 유실된다.** Reviewer R-1("max_ms 만 0.0, 나머지 정상")은 차단기(D-1) 도입 **이전** 분석이라 지금은 맞지 않다. 재현(실 Redis 6.0.20 컨테이너, `m4qa/rt/r6_old_redis.py`): `ZADD zz GT 1 m` → `ERR syntax error` 직접 확인 → 현재 코드로 `/health` 200건을 40초에 걸쳐 전송 → **계량 11건만 기록(189건 유실)**, `metr:max:*` zset 0개, 로그 `metering_write_failed error=ResponseError` 1줄, `/observe/usage` 는 count=12·`max_ms: 0.0`. 원인: `record()` 의 파이프라인이 `ResponseError` 를 던지면(다른 명령은 반영됨) `_safe_record` 가 이를 연결 장애와 똑같이 `_note_failure()` 로 세어 3회 연속이면 10초 열림 → 열려 있는 동안 전부 건너뜀. 영향: M4 Redis 가 6.2 미만일 때만(Homebrew 설치면 7.x 이상이라 가능성 낮음 [추측]) — 서비스 응답은 정상, 계량·TheAdmin 수치만 심하게 과소 집계되고 알람(로그)은 분당 1줄뿐. 기대 결과: 연결·타임아웃 계열만 차단기 실패로 세고 `ResponseError` 는 세지 않거나 GT 미지원이면 max 를 건너뜀. 권고: ① **배포 전 `redis-cli INFO server | grep redis_version` ≥ 6.2 확인을 필수 게이트로**(아래 ③), ② 원하면 Developer 가 `except ResponseError` 를 차단기 집계에서 제외(수 줄) — 수정 시 Reviewer 부터 재순환. 이 결함은 `tests/test_qa_task006.py::test_redis_below_6_2_responseerror_does_not_trip_breaker` 에 **`xfail(strict=True)`** 로 고정해 두었다(수정 시뮬레이션에서 XPASS → strict 실패로 "표식 제거" 신호가 나옴을 확인). 수정 후 이 표식을 제거하는 것은 tester 몫.
- [17:50] **QA-006-2 [Low] 프로세스 기동 직후 첫 동시 버스트에서 계량이 조용히 유실된다.** 재현(실 Redis 7.4, `m4qa/rt/r1d_cold.py`): 서버를 새로 띄운 직후 동시 60/100 으로 `/v1/embed` 200건 → 응답 200건·`usage:*` 200건인데 **계량 173/169/193/133건**(최대 33% 유실). 같은 서버에서 두 번째 버스트부터는 동시 10~100 × 300건 5회씩(35회) **전부 300/300**(`r1c_dropcurve.py`). 원인(추정, 증상 재현은 확실): 첫 버스트에서 Redis 풀이 연결을 새로 맺는 동안 쓰기가 동시 32 상한을 넘어 `_dropped` 로만 가산 — **실패 로그가 없어 `dropped=` 가 어디에도 안 나온다**(로그는 실패 때만). 영향: 배포·재기동 직후 첫 부하 구간의 호출 수가 `usage:*` 보다 적게 보임(TheAdmin 의 `calls_by_key` 와 `routes` 합계 불일치 — README 에 "다를 수 있음"이 있으나 이 원인은 없음). 권고(선택): 건너뛴 수를 정상 때도 주기적으로 한 줄(info) 로그로 내거나 README 에 "기동 직후·동시 32 초과 시 과소 집계 가능" 한 줄. 차단 아님.
- [17:50] **Info (4건)**: (I-a) 동시 연결 한계 — QA-006 경계 시험 위 참조(ulimit 256 이면 Redis 정지 중 동시 ~210 에서 계량 쓰기가 EMFILE 로 실패, 요청은 정상). (I-b) `/observe/usage` 최악 크기 실측(키 10 × 라우트 40 × 등급 3 = 일 1200 필드, 실 Redis): `days=7` 980KB·257ms, `30` 4.2MB·1.1초, `90` **12.6MB·3.3초**, `summary` 3KB·175ms, `keys` 2KB·17ms; `days=90` 처리 중 `/health` 최대 81ms(이벤트 루프 점유 ~70~80ms). 현실 데이터는 이보다 훨씬 작을 것 [추측] — TheAdmin 은 기본 `days=7`/`summary` 를 쓰고 `days=90` 은 자주 부르지 않도록. (I-c) TheAdmin 수집기는 `/observe/*` 요청에 **클라이언트 타임아웃**(예 10초)을 둘 것 — Redis 무응답 시 서버가 약 5초 뒤 503 을 내고 그 사이 연결이 열려 있음. (I-d) Codex C2b ①(반열림 병렬 32)·② 판정은 Reviewer 판정대로 유지, 실서버 수치도 Reviewer 값과 일치(32→64 단계 증가, 피크 246).
- [17:50] **③ 배포 선행조건·배포 후 관찰 체크리스트 (Deployer·사용자용)**
  - **배포 전 게이트(하나라도 실패하면 push 보류)**
    1. [ ] **M4 Redis ≥ 6.2** — M4 에서 `redis-cli INFO server | grep redis_version`. 6.2 미만이면 QA-006-1 때문에 push 금지(Developer 수정 → Reviewer 재순환 후). 6.2 이상이면 이 결함은 비해당.
    2. [ ] **M4 `ulimit -n`** — 실제 uvicorn 을 띄우는 쉘/크론 환경에서 확인(macOS 기본 256 일 수 있음 — `ulimit -n`, 또는 구동 후 `launchctl limit maxfiles`·프로세스 `lsof -p <pid> | wc -l`). 권장 ≥ 1024. 256 이면 배포는 가능하나 Redis 정지 + 동시 ~210 연결에서 계량이 실패(요청은 정상) — 실제 동시성은 이보다 훨씬 낮을 것 [추측]. 값을 task 에 기록.
    3. [ ] **`OBSERVER_TOKEN` 을 M4 운영 `.env` 에 먼저 반영(32자 이상, ADMIN_TOKEN 과 다른 값, `openssl rand -hex 32`)** → 그 다음 push. `.env` 는 push 로 가지 않고 재기동 때 읽힌다. 비워 두거나 짧으면 `/observe/*` 만 503, 기존 기능 영향 0. 토큰 값은 로그·task 에 적지 않는다.
    4. [ ] **push 범위**: 작업 트리의 task-006 파일만 `git add` 지정(`git add -A` 금지 — `@eaDir/`·`.codex/*`·`AGENTS.md`·`CLAUDE.md` 변경은 다른 도구 것). 포함 대상: `app/{auth,config,errors,main,store,metering}.py`·`app/routes/observe.py`·`README.md`·`.env.example`·`tests/*`(신규 `test_observe.py`·`test_metering.py`·`test_qa_task006.py` 포함)·`requirements-dev.txt`(fakeredis 핀 2.39.0). **push 시 로컬 미push 문서 커밋 `e75d44a`(roadmap.md, 동작 영향 0)가 동반 배포됨**을 사용자에게 알린다. push = 자동배포(실패 시 자동 롤백)이므로 사용자 승인 후에만.
    5. [ ] 배포 직전 `/health` 정상·`metr:*`(있다면) 상태 기록(롤백 비교용).
  - **배포 직후(5~10분) 관찰**
    - [ ] `/health` 200·지연 평소 수준(수 ms), `/health/deep` redis=true.
    - [ ] M4 stderr 로그(`~/ai-api-local-logs/stderr.log`)의 **`metering_write_failed` 빈도** — 정상은 0줄. 분당 1줄이 계속되면 Redis 이상(연결·타임아웃은 `error=` 형태로 구분), `error=ResponseError` 면 Redis 버전 문제(QA-006-1). `dropped=` 값이 크면 부하 또는 기동 직후 버스트(QA-006-2).
    - [ ] **`metr:*` 연속성** — `redis-cli HLEN metr:<오늘 UTC>` 가 호출에 따라 늘고, `redis-cli ZCARD metr:max:<오늘 UTC>` > 0 (0 이면 ZADD GT 미지원 신호), TTL 이 ~7776000. 배포(재기동) 전후에 필드 수·카운트가 이어지는지(재기동은 카운트를 지우지 않음 — Redis 에 있음).
    - [ ] 기존 앱(VoiceVault·StockInvest·TradingInvest·TheCareerMng·bjj) 호출 회귀 0 — stderr 에 5xx/Traceback 급증 없음, `usage:*` 계속 증가.
    - [ ] 토큰 반영 후 `curl -s -o /dev/null -w '%{http_code}' -H "X-Observer-Token: $OBSERVER_TOKEN" http://192.168.219.100:8000/observe/summary` = 200 (토큰은 변수로, 출력하지 않음). 관리자 토큰을 `X-Observer-Token` 에 넣으면 403 인지도 1회.
    - [ ] `/observe/summary` 의 `today.total`이 증가하고 `calls_by_key` 합계와 `routes` 의 키별 합계가 대략 일치(기동 직후 버스트·429 때문에 소폭 차이 가능).
  - **배포 후 1~2일 관찰**: `metering_write_failed` 총 건수·`dropped=`, `/observe/usage?days=7` 크기·지연(실데이터 기준 — I-b 최악치 대비), Redis 메모리(`INFO memory`) 증가율(일 수십 KB 가정), TheAdmin 수집 주기(분당 ≤ 60 상한 아래).
  - **롤백 시**: 코드만 되돌아가고 `metr:*`·`rl:obs:*` 는 TTL 로 자연 소멸(무해). 이전 코드는 `/observe/*` 가 없으므로 TheAdmin 수집기는 404 — 정상.
- [17:50] **산출물**: `tests/test_qa_task006.py`(신규, 12 passed + 1 xfail) · `requirements-dev.txt`(fakeredis 핀). 앱 코드 수정 0. 스크래치(삭제 대상 아님, scratchpad 하위): `m4qa/rt/{r1_func,r1b_drop,r1c_dropcurve,r1d_cold,r1e_dbg,r1f_pool,r2_down,r3_flood,r4_stream,r5_breaker,r6_old_redis,r7_size,cmp_collect}.py`·`m4qa/mutate_qa.py`. 다음 단계: 판정이 PASS_WITH_NOTES 이므로 위 배포 전 게이트 1~4 를 Leader 가 사용자와 확정 → deployer 인계(`post_deploy_checks` = 위 "배포 직후" 목록). QA-006-1 수정 여부는 Leader 결정(수정하면 Developer → Reviewer → Tester 재순환).

### 재검증(최종) (Tester, 2026-10-10)

- [21:20] **판정: PASS** — Critical 0 · High 0 · Medium 0 · Low 0 · Info 3. 앞 판정의 QA-006-1(Medium)·QA-006-2(Low)는 해소(2는 가시성만 개선, 과소 집계는 의도적 수용). 방법: NFS 현재본을 `m4qa/code` 로 새로 복사, 같은 고정 핀 venv(`pip freeze` 이전과 동일), 내 전용 docker Redis(7.4.10 / 6.0.20)만 사용 후 삭제. M4·운영 Redis·포트 8000·`.env` 접촉 0.
- [21:20] **① 전체 pytest**: 고정 핀(fakeredis 2.39.0) venv 에서 **409 passed · 1 skipped**, 2회 + `TZ=Asia/Seoul` 1회 동일(xfail 0 — 표식 제거됨, `test_qa_task006.py` 13건 통과).
- [21:20] **② 실 Redis**
  - **6.0.20**: `ZADD zz GT 1 m` 실제 응답 문구 = **`ERR syntax error`**(코드의 `"syntax"` 판정과 일치). `/health` 순차 200건 → 계량 **200건(유실 0)**, 동시 40 × 120건 `/v1/embed` → **120건(유실 0)**, `metr:max:*` 없음(TYPE none), TTL 90일, 로그는 **`metering_max_disabled reason=zadd_gt_rejected` 정확히 1줄**(트레이스백 0, 다른 경고 0). `/observe/usage` 는 count 정상·`max_ms 0.0`(미측정이 0.0 으로 보임 — Info, README 에 명시됨). 수정 전 같은 시험은 200건 중 11건.
  - **7.4.10**: 순차 200건·동시 120건 유실 0, `metr:max` zset 정상, 지연 30/150/60ms → count 3·평균 82.1·**max 150.8**(GT 유지), 로그 0줄.
- [21:20] **③ Redis 무응답 flood(동시 `/health` 200, ulimit 256·1024, stub 3회 + 실 Redis `docker pause` 2회씩)**: 서버 fd 피크 **245~246**(기준선 214, +32 = 상한; 256 미도달), **EMFILE 0·클라이언트 오류 0**, stub 연결 32→32(차단기 열린 뒤 추가 50건에도 증가 0), flood 직후 `/health` 최대 1.1~3.1ms. 로그: `metering_dropped dropped=1` 뒤 약 1초 안에 `metering_write_failed error=TimeoutError … dropped=167~168`(원인 줄이 가려지지 않음 — N-3 해소 확인). 실 Redis pause/stop: `/health` 120건 전부 200·keep-alive p50 0.3~0.4ms·최대 ≤12ms, 복구 후 계량 재개 4.9초(pause)·8.1초(stop), `/observe/*` 는 5.0초/16ms 에 503+no-store. 반열림 +32 후 재열림 동작 동일.
- [21:20] **④ QA-006-1/2 재확인**: QA-006-1 해소(위 ②). QA-006-2: 기동 직후 첫 동시 폭주(동시 60, 4회 중 1회)에서 여전히 일부 건너뜀(179/200) — 단 이제 로그에 `metering_dropped dropped=1` 이 즉시, 나머지는 60초 뒤 다음 점검에서 `dropped=25` 로 합산되어 **나온다**(재현 확인). 과소 집계 자체는 README 의 수용 사항. Info(3): ① 첫 `dropped=1` 줄은 부분 수치(Reviewer Info 와 동일) ② 6.0 에서 `max_ms` 가 `0.0`(null 아님) ③ 기존 Info 들(ulimit 256 동시 ~210 경계, `usage?days=90` 최악 12.6MB·3.3초, 수집기 타임아웃 필요) 변동 없음.
- [21:20] **배포 선행조건·관찰 체크리스트 최종본**(앞 ③ 갱신)
  - **배포 전**
    1. [ ] M4 Redis 버전 확인 `redis-cli INFO server | grep redis_version` — **이제 게이트 아님(권고)**: 6.2 미만이어도 계량 카운트는 정상이고 max 만 빠진다(실 6.0 검증). 미만이면 `metering_max_disabled` 1줄이 뜨고 TheAdmin 의 `max_ms` 는 0.0 임을 알고 배포. 6.2 이상이면 max 정상.
    2. [ ] M4 `ulimit -n` 확인(구동 쉘/크론 환경, macOS 기본 256 가능). 권장 ≥ 1024. 256 이어도 배포 가능(Redis 정지 + 동시 ~210 연결에서만 계량 쓰기 실패, 요청은 정상). 값을 task 에 기록.
    3. [ ] `OBSERVER_TOKEN`(32자 이상, ADMIN_TOKEN 과 다른 값, `openssl rand -hex 32`)을 M4 운영 `.env` 에 **먼저** 반영 → 그다음 push. 값은 로그·task 에 적지 않음. 없으면 `/observe/*` 만 503, 기존 영향 0.
    4. [ ] push 범위: task-006 파일만 `git add` 지정(`git add -A` 금지 — `@eaDir/`·`.codex/*`·`AGENTS.md`·`CLAUDE.md` 는 다른 도구 변경). 대상: `app/{auth,config,errors,main,store,metering}.py`·`app/routes/observe.py`·`README.md`·`.env.example`·`tests/*`(`test_observe.py`·`test_metering.py`·`test_qa_task006.py` 신규 포함)·`requirements-dev.txt`(fakeredis 2.39.0). 로컬 미push 문서 커밋 `e75d44a`(동작 영향 0)가 동반 배포됨을 사용자에게 알림. push = 자동배포이므로 **사용자 승인 후에만**.
    5. [ ] 배포 직전 `/health` 정상·`metr:*` 상태 기록(롤백 비교용).
  - **배포 직후 5~10분**: `/health` 200·수 ms, `/health/deep` redis=true · stderr(`~/ai-api-local-logs/stderr.log`)에서 `metering_write_failed`(정상 0줄; 분당 1줄 지속이면 Redis 이상), `metering_max_disabled`(뜨면 Redis < 6.2), `metering_dropped`(기동 직후 첫 폭주면 일시적) · `HLEN metr:<UTC일자>` 증가, `ZCARD metr:max:<UTC일자>` > 0(0 이고 `metering_max_disabled` 가 있으면 Redis < 6.2), TTL ~7776000 · 기존 앱 호출 회귀 0(5xx/Traceback 급증 없음, `usage:*` 증가) · 토큰 반영 후 `curl -s -o /dev/null -w '%{http_code}' -H "X-Observer-Token: $OBSERVER_TOKEN" http://192.168.219.100:8000/observe/summary` = 200, 관리자 토큰을 `X-Observer-Token` 에 넣으면 403 · `today.total` 증가, `calls_by_key` 합계와 `routes` 키별 합계가 대략 일치(기동 직후 버스트·429 로 소폭 차이 가능).
  - **1~2일**: `metering_write_failed`·`dropped=` 총량, `/observe/usage?days=7` 실데이터 크기·지연, Redis 메모리 증가율, TheAdmin 수집 주기(분당 ≤ 60, 클라이언트 타임아웃 설정).
  - **롤백 시**: 코드만 되돌아가고 `metr:*`·`rl:obs:*` 는 TTL 로 소멸(무해), TheAdmin 수집기는 `/observe/*` 404.

## Deployer 기록

## Leader 기록

- 2026-10-10: Developer → Reviewer(PASS_WITH_NOTES) → Codex C2(security, 2건 채택·축소) → 수정 → 재검토 → Codex C2b(concurrency, Reviewer 기각) → Tester(QA-006-1·2) → 수정 → 재검토(N-1~N-4) → 수정 → 재확인 PASS → Tester 재검증 PASS. 사용자 승인("ㅇ" — 커밋 후 바로 push 권장안)으로 `d13aaa9` 커밋·push(동반 `e75d44a` 문서). M4 webhook 배포 13:56 시작 — 결과 확인과 `OBSERVER_TOKEN` 설정·배포 후 관찰은 사용자/다음 세션(TheAdmin HANDOFF-2026-10-10 §2).
- 후속 후보: 반열림 단일 탐침(C2b ①), /observe/usage days=90 응답 크기(최악 12.6MB), 인증 없는 /v1/models·/health/deep(I-1) 별도 판단.

## 최종 요약


## 상태·대기 현행화 (2026-11-18, Codex Main·조율)

- **상태/종료 범위**: 읽기전용관측토큰·키/라우트계량의구현·독립감사/Tester·M4배포와그후실M4토큰설정/인증관측·TheAdmin실수집연결인수.체크리스트전항목의운영재검증또는현재운영정상판정은아님.
- **무엇이 바뀌었나**: 원문/후속 완료 근거를 대조한 문서 상태·현재 대기·범위 설명의 정정이다. 과거 역할 본문·판정·created/updated·원담당/최초 도구를 보존하며 실제 주 작업을 인수한 것이 아니다.
- **배포**: 이번 정리에서 코드·서비스·실매매·토큰/키·DB·빌드·commit/push·배포를 실행하지 않았다. 원문에 기록된 과거 구현/배포와 오늘의 문서 정정을 구분한다.
- **AI 검증**: 지정 문서의 원범위·최종 판정·후속 수령/관측을 대조했다. 과거 QA 생략·조건부/FAIL·미검증을 새 PASS로 바꾸거나 시험을 재실행한 결과가 아니다.
- **사용자 확인/결정**: 원문과 활성 waiting의 사용자 확인/승인·관측·해제 판단은 해당 범위대로 유지한다. 현재 산출물 종료를 후속 제품 기능/운영 승인으로 확대하지 않는다.
- **남은 일·대기·위험**:
- 006:327~328의배포후세부/추이관찰체크리스트전항목완료는입증되지않음.이원문과한계를보존한다.
- Redis6.0에서max_ms0.0·폭주초기과소계량·ulimit동시경계·days90응답크기/수집타임아웃등기존수용/후속사항보존.
- 006:336후속후보(반열림단일탐침·days90응답크기·무인증모델/healthdeep정책)는별도판단.새로구현완료/권한변경하지않음.
- 현재운영M4/TheAdmin의실시간헬스·토큰구성·최근수집신선도는이번에확인하지않음.

### 종료 판단 근거(정정 전 문서 행 기준)
- task-006-observer-token-usage-metering.md:23 — 원목표는관리자쓰기토큰없이TheAdmin이사용량을읽도록하고라우트/오류/지연을계량하는것.무관한관리자토큰참조제거등은63의명시범위밖.
- task-006-observer-token-usage-metering.md:44 — 관측토큰미설정은관측경로503,기존기능영향0인설계.관측전용인증과쓰기권한분리가필수(44~47).
- task-006-observer-token-usage-metering.md:236 — 최종Reviewer PASS(10-10),N1~N4해소와회귀검증기록.이번Reviewer가시험을재실행하지는않음.
- task-006-observer-token-usage-metering.md:313 — 최종Tester PASS,Critical~Low0·409passed/1skipped·실Redis/부하검증(313~319).수용된과소계량·6.0max0.0등Info는보존.
- task-006-observer-token-usage-metering.md:335 — 사용자승인후d13aaa9커밋/push·M4webhook배포시작.결과확인/토큰설정/배포후관찰은당시다음세션으로명시이관.
- HANDOFF-2026-10-10.md:20 — 10-10M4배포OK sha=d13aaa9/port8000/exit0·health200.관측summary503은아직토큰미설정인당시상태.
- HANDOFF-2026-10-10.md:21 — 같은토큰설정·재기동뒤관측200을예정한명시인수절.버전/ulimit은권고로별도분리.
- HANDOFF-2026-10-10.md:52 — 10-16갱신에도M4토큰미설정503이남았다는과거관측.동행다른프로젝트/작업의대기명칭은006판정에사용하지않음.
- task-011-t9-deploy.md:850 — 2026-10-30 22:13사용자지시'M4토큰설정까지해줘'→M4환경설정추가·uvicorn재기동·관측200/관리자403/무토큰401→TheAdmin같은관측토큰반영·수집기재시작→M4Observe reasonok(당시오늘936·7일9954·키2).값은출력0이라고명시하며실비밀값은문서에도없음.

### 실행 도구·절차 이력 — 문서 현행화

| 이벤트 | 시각 KST | 실제 도구·범위 | 담당/승인 경계 |
|---|---|---|---|
| reconcile-doing-20261118 | 2026-11-18 10:08 | Codex Main / codex_scoped 문서 상태·대기 정정 | 기존 origin/current 도구·절차 보존, 새 작업 인수/과거 승인·QA 수행 아님 |
