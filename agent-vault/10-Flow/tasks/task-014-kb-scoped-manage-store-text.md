---
task_id: task-014
title: KB 범위 키의 접두사 컬렉션 관리(R1)·본문 미저장 upsert(R2)·메타 필터 삭제(R3) — TheSecondBrain 의미 검색용
status: done
base_ref: 50ead1f
risk_level: R2
roles_involved: [leader, developer, reviewer, tester, judge, deployer]
related_tasks: [task-005, task-013]
tags:
  - type/task
  - domain/api
  - domain/kb
  - domain/security
  - domain/deploy
aliases:
  - KB 범위 관리 키
  - store_text
  - SecondBrain KB
execution_context:
  schema_version: 1
  origin_tool: claude
  current_tool: claude
  current_procedure: claude_standard
  current_scope: "task-014 전체 — Leader(메인 세션 claude, TheSecondBrain 하위 세션이 home-m4-api 로 옮겨 작업) 가 judge intake·설계 → developer 구현 → reviewer → tester → push 배포 → 키 2개 발급(값 무출력) → S2 세션 통지"
  last_event_id: exec-001
roadmap: linked
created: 2026-11-20
updated: 2026-11-20
---

# task-014 — KB 범위 키의 접두사 컬렉션 관리·본문 미저장 upsert

## 실행 도구·절차 이력

| 이벤트 ID | 시각(KST) | 사건 | 이전 → 현재 담당 / 절차 | 범위·남은 일 | 근거 |
|---|---|---|---|---|---|
| exec-001 | 2026-11-20 ~22:4x(추정) | 이력서 작성·착수(주 작업 인수) | 없음 → claude / claude_standard | Leader = TheSecondBrain 하위 세션(M2). judge intake → 설계 → 구현 → reviewer → tester → 배포 → 키 발급 → 통지. 전부 남음 | TheSecondBrain 메인 세션 위임(사양 `TheSecondBrain/docs/phase1a-s2-spec.md` §3-6 P7-2·P7-3) + 사용자 상시 지시(2026-11-20 "세컨드브레인 하위 세션 작업은 권고안대로 승인 없이 진행하고 기록만") |

## 목표

TheSecondBrain(세컨드브레인) Phase 1a-S2-b 한국어 혼합 검색(결정 6: 바이그램 K2 + bge-m3 의미 검색 RRF)이 이 게이트웨이 KB 를 쓰려면 두 가지가 막혀 있다(사양 §3-6 P7-1 코드 확인).

1. 컬렉션 생성·삭제가 `X-Admin-Token` 전용 → 앱이 프로젝트를 만들 때 컬렉션을 만들 수 없다.
2. upsert 가 본문을 항상 Qdrant payload 에 저장하고 검색이 text 를 돌려준다 → 결정 6 채택 조건 "payload 에 노트 본문을 두지 않는다" 를 지킬 수 없다.

## 범위

- **R1** 범위 키가 관리자 토큰 없이 **자기 접두사 안에서만** 컬렉션 생성·삭제. 접두사 밖은 403.
- **R2** 컬렉션·upsert 에 `store_text: false`(임베딩만, payload 에 본문 없음), 그 컬렉션 검색 응답에서 `text` 생략. **기본값은 현행(본문 저장) 그대로.**
- **R3**(선택, 채택) 메타 필터로 point 삭제.
- 전용 키 2개: `thesecondbrain-kb-dev` = `["secondbrain.dev.*"]`, `thesecondbrain-kb-prod` = `["secondbrain.prod.*"]`. **키 값은 AI 가 보지 않는다**(task-013 OCR 키 선례: M4 에서 변수로만 받아 0600 파일로 직행).
- 문서: `docs/local-llm.md` §9 에 계약 변경점·접속 주소·TLS 여부.

**범위 아님**: `/v1/chat` 의 `kb_collections` 범위 미검사(아래 「발견한 기존 결함」) 수정, 키별 라우트 범위 기능, `:8000` TLS 전환, nginx 변경.

## judge

- intake(2026-11-20 22:5x, 규칙 `dev-rules@0.5.0`): `feature` · 복잡도 2.08 · **R2** · developer **opus** · demo `none`(DM-no-ui) · next `assign`.
- C1 codex_gate: `codex_required=false`(CX-limit-ok, 스위치 on).
- Leader 판단: `app/store.py`·`app/routes/admin.py`(키 발급 스키마) 가 포함돼 judge.md 기준으로도 R2 — intake 와 일치, override 없음.

## 설계 (Leader 확정)

| 항목 | 결정 | 이유 |
|---|---|---|
| R1 권한 부여 방식 | 키 발급 때 **`manage_collections: true` 를 명시한 키만**. 기본 false | 기존 접두사 키(예: n8n `news.*`)에 생성·삭제 권한이 저절로 생기면 다른 프로젝트 권한이 넓어진다 |
| 관리 키의 범위 제약 | `manage_collections=true` 면 `allowed_collections` 가 전부 `<접두사>.*` 꼴이어야 함(`*`·정확 이름 금지, 위반 400) | 전체 허용 키에 관리 권한이 붙는 실수를 발급 시점에 막는다 |
| 관리 허용 이름 | 접두사 범위에 들고 접두사보다 긴 이름만. 정확 이름 범위·`*` 는 관리 권한을 주지 않음 | "자기 접두사 안에서만" |
| 인증 순서 | `X-Admin-Token` 이 있으면 관리자 검사(현행) → 없고 `X-API-Key` 가 있으면 키 경로 → 둘 다 없으면 현행 `require_admin`(503/403) | 기존 관리자 호출·무헤더 403 시험 그대로 |
| 키 경로 모델 | `kb_default_embed_model`·`ollama_default_embed_model` 만(그 밖 400) | 임의 대형 모델을 임베딩으로 불러 모델 교체(task-004) 를 일으키지 않게 |
| 키 경로 개수 상한 | 키의 관리 접두사 안 컬렉션 100개(초과 409) | 키 유출 시 Qdrant 컬렉션 무한 생성 방지 |
| R2 저장 정책 | 컬렉션 메타 `store_text`(기본 true) + upsert `store_text`(생략 시 컬렉션 값). 미저장 컬렉션에 `store_text:true` 요청은 409 | 앱이 실수로 본문을 올려도 컬렉션이 거부 |
| R2 point ID | 본문 미저장 upsert 는 `id` 필수(없으면 422) | 기본 ID 가 본문 sha256 이라 짧은 본문은 ID 로 역추정 가능 |
| R2 검색 응답 | payload 에 `text` 가 없거나 미저장 컬렉션이면 hit 에서 `text` 키 생략. 기존 컬렉션(모든 point 에 text 있음)은 응답 불변 | 계약 "text 생략" |
| chat·analyze KB 주입 | text 없는 hit 은 건너뜀(KeyError 방지) | 미저장 컬렉션을 kb_collections 로 넘겨도 500 이 안 나게 |
| R3 | `POST /v1/kb/{c}/delete-by-filter {"filter":{…}}` — 관리 키(또는 관리자) + 범위 안 컬렉션, 빈 필터·조건 0 거부(400). 응답 `deleted`(삭제 전 정확 개수) | 일반 키의 한 번에 전체 삭제 능력을 새로 만들지 않는다 |
| 감사 로그 | 키 경로 생성·삭제·필터 삭제를 `kb.manage op=… collection=… actor=key key_id=…` 한 줄로(본문·필터 값 없음) | 키 유출 추적 |
| 접속·TLS | KB 는 `:8000` LAN 평문 HTTP 그대로(OCR 의 TLS :8300 과 다름). 문서에 남은 위험과 선택지 기록 | OCR 진입점은 OCR 라우터 하나로 설계됐다(task-013). KB 를 옮기면 그 설계를 바꾼다 |

## 발견한 기존 결함 (이번 범위 아님 — 후속 제안)

- `/v1/chat` 의 `kb_collections` 는 키 `allowed_collections` 를 **검사하지 않는다**(`app/routes/chat.py` `_gather_kb_context_for_chat` 호출부). 어떤 키든 다른 프로젝트 컬렉션 본문을 채팅 문맥으로 끌어올 수 있다. analyze 는 검사한다. R2 미저장 컬렉션은 본문이 없어 이 경로로 새지 않는다. 고치면 범위 밖 컬렉션을 쓰던 기존 호출이 깨질 수 있어 영향 조사 뒤 별도 task 로 제안한다.

## 완료 기준

- [x] R1·R2·R3 구현, 신규 시험 + 기존 전체 pytest 통과, 기존 KB 사용처 응답 불변(시험 기준 — 배포 뒤 소비 프로젝트 실호출은 미관측)
- [x] Reviewer PASS(-with-Minor 4회) · Tester PASS
- [x] 운영 반영(push → `>>> OK sha=…` 일치, `/health`·`/health/deep`, uvicorn 1개) — 기존 컬렉션 검색 1건은 소비 프로젝트 키가 없어 미실행
- [x] 키 2개 발급(값 무출력), 옮길 위치 안내
- [x] TheSecondBrain S2 세션 통지(커밋·배포 시각·계약 변경점·키 이름)

## 작업 로그

- [~22:4x(추정)][claude/leader] 이력서 작성, judge intake R2·C1 Codex 불필요. 설계 확정(위 표).
- [~22:5x(추정)][developer/claude Opus — 메인 세션이 developer 역할 수행] **구현 완료 — Reviewer 대기.** 운영 변경·M4 접속·키 발급·commit·push·`.env` 열람 없음. 작업 기기 M2.
  - 변경: `app/store.py`(키 `manage_collections` 필드·`is_manage_prefix_scope`·`collection_in_manage_scope`, 일반 키 발급·목록 응답 형태 불변) · `app/routes/admin.py`(발급 요청 `manage_collections` + 접두사형 범위 검증 422) · `app/auth.py`(`require_kb_manager`·`assert_manage_scope`, 관리 라우트의 무효 키 401→403 통일) · `app/kb.py`(`store_text` 메타·upsert 정책·검색 text 생략·엄격 필터·`delete_by_filter`) · `app/routes/kb.py`(생성·삭제 라우트 인증 교체, 모델 제한·키별 100개 상한·감사 로그, `delete-by-filter` 라우트) · `app/routes/chat.py`·`analyze.py`(text 없는 hit 건너뜀) · `docs/local-llm.md` §9.9.
  - 설계 중 바꾼 것: 관리 라우트에서 무효·회수 키를 403 으로 통일(처음 구현은 401) — 기존 `test_qa_task006`(자격 없음 기준선과 같은 거부) 불변식 때문. 문서·시험에 반영.
  - 실행한 검사(실제 결과): 기존 전체 pytest(변경 후, 신규 제외) **726 passed · 1 skipped**(기준선과 동일) → 신규 `tests/test_kb_manage.py` **45 passed** → 전체 **771 passed · 1 skipped**(`~/.node-local/m4api-venv/bin/python -m pytest -p no:cacheprovider -W ignore -q`). lint 도구(ruff) 미실행.
- [23:0x][reviewer/claude Sonnet] **판정 PASS-with-Minor (Critical 0 · High 0 · Medium 1 · Low 3).** 검토 범위: `app/store.py`·`auth.py`·`kb.py`·`routes/kb.py`·`routes/admin.py`·`routes/chat.py`·`routes/analyze.py` diff 전부, `tests/test_kb_manage.py` 전문. `docs/local-llm.md` §9.9 는 정독하지 않음(미확인). 코드 수정·commit·M4/Ubuntu 접속·`.env` 열람 없음. 실행: 전체 pytest **771 passed · 1 skipped**(기존 `test_qa_task006`·`test_kb`·`test_admin` 포함 통과), 임시 탐침 시험(스크래치패드, 저장소 밖)으로 경로·필터 입력 실측.
  - **M1 (Medium) `app/kb.py:_build_qdrant_filter(strict=True)` ~L380-415 · 필터 삭제의 엄격 검사 구멍**: 숫자가 아닌 float(`{"a":1.5}`)·혼합 목록(`[1,"x"]`)·bool 목록(`[true]`)·NaN·`{"gte":"x"}` 는 strict 검사를 통과해 `MatchValue/MatchAny/Range` 생성 시 pydantic `ValidationError` 가 터진다 → `delete_by_filter` 가 `InvalidFilter` 가 아닌 예외로 올려 라우트가 **500**(설계의 "해석 불가 필터 400" 위반). 삭제는 일어나지 않아 안전 방향이지만 시험(`test_delete_by_filter_rejects_unusable_filter`)에 이 입력이 없어 놓쳤다. 재현: `kb._build_qdrant_filter({"a":1.5}, strict=True)`. 권고: strict 에서 값 형식을 Qdrant 가 받는 형태(`str|int|bool` 정확 일치, 목록은 전부 str 또는 전부 int, 범위는 전부 숫자 또는 전부 문자열)로 좁히고 `ValidationError` 를 `InvalidFilter` 로 변환; 시험에 float·혼합 목록·NaN 추가.
  - **L1 (Low) 필터 삭제가 "전체 삭제 금지"를 강제하지 않음** (`kb.py` delete_by_filter 주석 "컬렉션 전체 삭제는 삭제 라우트로만"): `{"ingested_at":{"gte":"1970-01-01T00:00:00Z"}}` 는 항상 존재하는 필드라 전부 지운다(실측 deleted 1/1). 관리 키는 같은 범위의 컬렉션을 통째로 지울 수 있으므로 **새 권한은 아님**(권한 상승 없음) — 문구만 "빈 필터 거부"로 정정하거나 무시. 일치 개수는 count→delete 사이 경합으로 근사값(문서화 권장).
  - **L2 (Low) 응답 계약의 가산 변경**: 컬렉션 생성·목록·stats 응답에 `store_text`, upsert 응답에 `store_text` 필드가 모든 컬렉션(기존 포함)에 새로 붙는다. 기존 키/필드는 불변이고 검색 hit 키 순서·내용도 기존 컬렉션에서 동일(시험 `test_default_collection_behaviour_unchanged` 로 확인). 엄격한 스키마(extra 금지)로 파싱하는 소비자가 있으면 영향 — VoiceVault·StockInvest·n8n 은 이 저장소 밖이라 **미확인**. 관리자 키 발급·목록 응답은 관리 키가 아니면 불변(확인).
  - **L3 (Low) 검색 응답 캐시**: `response_cache_ttl>0` 이면 `delete-by-filter` 뒤에도 TTL 동안 삭제된 point 의 hit(및 저장 컬렉션이면 본문)이 캐시에서 나온다. 기존 `delete_item`·컬렉션 삭제도 동일한 기존 한계이고 기본 TTL 0 — 이번 변경이 만든 문제는 아님, 운영에서 TTL 을 켜면 "삭제 즉시 반영" 기대와 어긋남을 문서에 한 줄 권고.
  - **확인한 것(문제 없음)**: ① 새 권한: `*`·정확 이름·접두사 키는 `manage_collections` 필드가 없으면 생성·삭제·필터 삭제 모두 403(시험 + 코드: `get_api_key` 기본 False). 관리 키 발급은 전부 `<접두사>.*` 범위만 허용(`*`·`.*`·정확 이름·공백 포함 422). 범위 판정은 `startswith(접두사+".")`+더 긴 이름이라 접두사 자체·`secondbrain.devx.`·대소문자(`Secondbrain.dev.x`→403) 모두 차단. ② 경로 매개변수: `%2e%2e%2f`·`%2F` 는 디코딩 뒤 `/` 가 되어 라우트 불일치 404, `%3F`·`%00`·`%20` 은 범위 검사 통과 후 존재 확인(`get_collections` 이름 정확 일치)에서 404 — 접두사 밖으로 닿는 경로 없음. 생성은 이름 정규식(`[A-Za-z0-9_.\-]`)으로 `?`·`/`·비ASCII·공백 422. ③ 범위 검사는 존재 확인보다 먼저(404/403 로 존재 노출 없음, force 포함). ④ 본문 미저장: Qdrant payload 에 `text` 없음(시험이 scroll 로 직접 확인), id 필수 검사·409 충돌 검사가 임베딩 호출 전(시험이 호출 횟수로 확인), hit 에서 `text` 키 생략, chat·analyze 는 text 없는 hit 을 건너뛰어 KeyError 없음, 기존 컬렉션에서는 결과 동일. 감사 로그는 key_id·project·컬렉션·개수만(키 원문·본문·필터 값 없음, 시험 확인); 오류 메시지·id 에 본문 없음(id 는 클라이언트 지정 필수). ⑤ 인증 순서: `X-Admin-Token` 헤더 있으면 관리자만(빈 문자열·오답 403), 없고 키만 있으면 키 경로, 둘 다 없으면 기존 `require_admin`(503/403); 무효·회수·빈 키 403, 429(Retry-After)·503 은 그대로 전달.
  - **확인 못 한 것**: 실제 Qdrant HTTP 클라이언트의 경로 인코딩(시험은 in-memory), 분당 상한 429 경로의 관리 라우트 전용 시험(코드상 `require_api_key` 재사용으로 통과 추정), 키 경로 컬렉션 상한의 동시 생성 경합(TOCTOU — 최대 몇 개 초과 가능, 영향 작음), docs §9.9 본문, 외부 소비 프로젝트 실제 파서.
  - **시험 평가**: 권한 경계(접두사 밖·유사 접두사·접두사 자체·기존 3종 키·발급 검증)와 본문 미저장(payload 직접 조회)은 실제로 성질을 검증한다. 빠진 경계: 필터 값 형식(M1), 대소문자/인코딩 경로 이름, 429 경로, 상한 동시성. 시험 보강 후 delta 재검증 권고.
  - high_risk_areas(QA): `app/kb.py` `_build_qdrant_filter` strict 분기·`delete_by_filter`, `app/routes/kb.py` 필터 삭제 라우트 입력 검증, `app/auth.py` `require_kb_manager` 분기.
- [~23:0x(추정)][developer/claude Opus — 메인 세션] **REV-014-1 반영 — Reviewer delta 재검증 대기.** M1(채택): `_build_qdrant_filter(strict=True)` 가 Qdrant 형식으로 좁힘 — 정확 일치 str·int·bool(실수 불가) / 목록은 전부 str 또는 전부 int / 범위는 전부 유한 숫자 또는 전부 날짜 문자열, Qdrant 모델 `ValidationError`·`ValueError`·`TypeError` 를 `InvalidFilter`(400) 로 변환. L1(채택): `delete_by_filter` 주석·라우트 주석·문서 §9.9 를 "빈 필터만 막고 넓은 조건은 전부 지울 수 있음, 개수는 근사값" 으로 정정. L2·L3: 수용(가산 필드·기존 캐시 한계, 문서 §9.9 알려진 한계에 이미 기록).
  - 시험 추가: 거부 입력 6종(실수·혼합 목록·불리언 목록·날짜 아닌 범위 문자열·숫자/문자 섞인 범위·중첩 목록) + NaN·Infinity 2건 + 날짜 범위·불리언 정확 일치 정상 삭제 1건. 실행 결과: 신규 파일 **54 passed**, 전체 **780 passed · 1 skipped**. 바뀐 파일은 `app/kb.py`·`app/routes/kb.py`(주석)·`docs/local-llm.md`·`tests/test_kb_manage.py` — 의도한 범위 안.
- [23:5x][reviewer/claude Sonnet] **REV-014-2 delta 재검증 — 판정 PASS-with-Minor (Critical 0 · High 0 · Medium 0 · Low 1).** 범위: `app/kb.py` `_build_qdrant_filter`·`delete_by_filter`·새 import, `routes/kb.py` `DeleteByFilterRequest` 주석, `tests/test_kb_manage.py` `test_delete_by_filter_*`, `docs/local-llm.md` §9.9 5). 코드 수정·commit·원격 접속·`.env` 열람 없음. 실행: 전체 pytest **780 passed · 1 skipped**(88초).
  - (1) M1 해소 확인(저장소 밖 탐침 30여 입력, strict): `{"a":1.5}`·`[1,"x"]`·`[true]`·`{"gte":"x"}`·NaN/Infinity(값·범위)·혼합 범위·bool 범위·빈 dict/목록·None·중첩 목록·미지 연산자·빈 키/비문자열 키·`"2026-13-45"`·NUL·초장문 날짜 문자열 모두 `InvalidFilter`(→400)이고, 예외가 새는 입력은 0건. 라우트 `except InvalidFilter`→400, 비-JSON 상수(NaN/Infinity)는 시험이 400/422 로 확인. 거부 시험은 삭제 0건(point 3개 유지)까지 단언.
  - (2) 검색 경로 불변: 엄격 검사·`try/except` 는 `if strict:` 블록 안(끝에 `continue`)이라 strict=False 는 기존 분기만 탄다. 비엄격 탐침: `None`→건너뜀, 문자열·목록·숫자/날짜 범위 → 기존과 같은 조건 생성, `{"a":1.5}`·`[1,"x"]` 는 예전처럼 ValidationError(검색 쪽 기존 동작, 이번 변경이 바꾸지 않음). 엄격 분기가 내부에서 재귀 호출하는 `_build_qdrant_filter({key: val})` 는 비엄격 경로.
  - (3) 정상 필터 동작: 문자열·정수·불리언 정확 일치, 문자열/정수 목록, 숫자·ISO 날짜 범위 모두 조건 생성, 시험(`removes_only_matching`·`date_range_and_bool`)이 실제 삭제 개수·남은 point 로 확인.
  - (4) L1 문구: 코드 주석·라우트 주석·§9.9 모두 "빈 필터만 막고 넓은 조건은 전부 지울 수 있음, 개수는 근사값" 으로 실제 동작과 일치. 확인.
  - **Low N1** `kb.py` 엄격 검사가 int 크기를 제한하지 않음: `{"a":10**30}`·`[10**30]`·`{"gte":10**30}` 는 400 없이 통과해 Qdrant 서버에서 거부될 수 있다(그 경우 `KbQdrantError`→502, 500 아님, 삭제 안 됨). 실제 서버 거동은 인메모리 시험에서 재현 못 해 **미확인**. 필요하면 정수를 int64 범위로 제한(권고, 비차단).
  - 확인 못 한 것: 실제 Qdrant 서버의 초대형 정수·특수 문자 키 처리. high_risk_areas(QA): N1 입력 1회, `a.b` 같은 점 포함 키(조건 생성은 되나 의미는 미검증).
- [~23:08(추정)][claude/leader] REV-014-2 Low N1(int64 초과 정수가 400 대신 502, 삭제 없음) **수용** — 안전한 실패, 재순환 비용 대비 이득 작음. 남은 위험에 기록. judge C2 codex_gate: `codex_required=true`·`adversarial-review`·focus `security`(CX-limit-unknown-r2, 호출 0/4) → Codex C2 실행(래퍼, 읽기 전용).

## Codex 검토

### [2026-11-20 23:09(14:09 UTC 시작, 370초)] C2 adversarial-review focus=security — done
- judge 판정: 작업 로그 [~23:08] 항목(codex_required=true, CX-limit-unknown-r2) / 호출 차수: 1/4
- 대상: repo=/Volumes/homes/brownjeon/project/home-m4-api base=50ead1f(task_file) snapshot=4fcfc91 (files_modified_in_snapshot 없음, 370초)
- 지적 4건:
  - [medium] app/routes/kb.py:163 — 캐시 켠 상태에서 본문 포함 검색을 캐시한 뒤 같은 id 를 store_text:false 로 덮을 때 → 옛 text 가 TTL 동안 응답에 노출 (권고: 컬렉션 세대를 캐시 키에 반영하거나 무효화)
  - [medium] app/kb.py:311 — upsert 가 임베딩을 기다리는 동안 같은 컬렉션이 삭제 후 store_text:false 로 재생성될 때 → 미저장 컬렉션에 본문이 실제로 저장 (권고: 컬렉션 잠금 또는 세대별 분리)
  - [medium] app/routes/kb.py:94 — 접두사 안 99개에서 서로 다른 이름 동시 생성 → 100개 상한 우회 (권고: 원자적 예약)
  - [low] app/kb.py:387 — 범위에 10**400 같은 큰 정수 → math.isfinite OverflowError 로 500 (권고: 숫자 범위 검사·OverflowError 변환)
- 검토하지 못한 범위: 허용 범위 밖 캐시·전역 오류 처리·Ollama 클라이언트·소비 프로젝트 / 실제 FastAPI·프록시 경로 인코딩·중복 헤더 / 운영 Redis·Qdrant·로그·백업 상태와 전체 pytest 재실행
- 원본: /Volumes/homes/brownjeon/project/.claude/state/codex-review/runs/20261120T140913Z-task-014-C2/raw.txt

## 작업 로그(계속)

- [~23:17(추정)][developer/claude Opus — 메인 세션] **Codex C2 4건 반영(채택 판정은 Reviewer 대기).** 운영 사실 확인(비밀 아닌 설정만): M4 `RESPONSE_CACHE_TTL=0`, 워치독 `--workers 1` — C2-1·C2-3 은 현재 운영에서 잠재 상태.
  - C2-1: `kbgen:<name>` 세대 카운터 — 생성·삭제·upsert·point 삭제·필터 삭제가 끝난 뒤 INCR, 검색 캐시 키에 세대 포함(캐시 켜졌을 때만 조회). 삭제 때도 세대 키 보존.
  - C2-2: upsert 가 Qdrant 쓰기 직전 메타 재조회 — `created_at` 이 바뀌었거나 미저장으로 바뀌었으면 409 `CollectionChanged`(쓰지 않음).
  - C2-3: 키 경로 생성에 관리 범위별 Redis 잠금(`kb:manage-create:<sha12(정렬된 범위)>`, SET NX EX 120, 토큰 비교 후 해제). 잠겨 있으면 409(재시도).
  - C2-4·REV-014-2 N1: 엄격 필터 정수를 int64 범위로 제한, 숫자 검사가 OverflowError 를 내지 않게.
  - 시험 +9(캐시 무효화 2·재확인 2·잠금 1·int64 4), 신규 파일 63 passed, 전체 **789 passed · 1 skipped**. 문서 §9.9 에 7) 검색 캐시 세대·409 두 경우·int64·남은 창 반영.
- [23:26][reviewer/claude Sonnet] **REV-014-3 Codex C2 지적 판정 + 반영 delta 검증 — PASS-with-Minor (Critical 0 · High 0 · Medium 0 · Low 3).** 범위: `app/kb.py`(세대·create/delete/upsert 재확인·delete_item·delete_by_filter·`_build_qdrant_filter`·`CollectionChanged`), `app/routes/kb.py`(create 잠금·`kb_search` 캐시·upsert 409 매핑), `tests/test_kb_manage.py` 「Codex C2 반영」, `docs/local-llm.md` §9.9 7)·알려진 한계. 코드 수정·commit·원격 접속·`.env` 열람 없음. 실행: 전체 pytest **789 passed · 1 skipped**(64초), 필터 탐침 11입력(저장소 밖).
  - **Codex 지적 판정**
    | # | 지적 | 판정 | 근거 |
    |---|---|---|---|
    | C2-1 medium | 캐시 켠 채 본문 포함 검색 캐시 뒤 같은 id 를 store_text:false 로 덮으면 옛 text 가 TTL 동안 노출 | **채택** | 수정 전 캐시 키는 `req.model_dump()` 뿐이라 쓰기 후에도 같은 키가 살아남는 것을 코드로 확인. 시험 `invalidated_by_store_text_false_overwrite` 가 반영 전 시나리오를 그대로 재현·통과. 운영 TTL=0 이라 현재는 잠재(기존 L3 한계와 같은 뿌리) |
    | C2-2 medium | upsert 임베딩 대기 중 삭제→미저장 재생성이면 미저장 컬렉션에 본문 저장 | **채택** | 정책 검사는 메타를 한 번만 읽고 임베딩(순차 수 초) 뒤 쓰므로 실제 창이 있었음. 관리 키는 자기 범위 컬렉션을 삭제·재생성할 수 있어 현실적. 단 완전 해소가 아니라 **창 축소(await 1회 폭)** — 부분 해소로 판정하되 수용 가능 |
    | C2-3 medium | 99개에서 서로 다른 이름 동시 생성 → 100개 상한 우회 | **채택(심각도 low~medium)** | 개수 확인~`kb.create_collection` 사이에 await 이 여러 번(Ollama·Qdrant) 있어 **`--workers 1` 에서도 이벤트 루프가 끼어들어 실제로 경합**. Developer 로그의 "C2-3 은 운영에서 잠재"는 부정확 — 워커 1개가 막아 주지 않는다. 다만 초과 폭은 동시 요청 수, 상한 자체가 키 유출 완화용 소프트 가드 |
    | C2-4 low | 큰 정수(10**400)에서 `math.isfinite` OverflowError → 500 | **채택** | 이전 `_num` 이 int 를 `math.isfinite` 에 넘기는 구조였음. 현재는 int 를 `_int`(int64 범위)로 먼저 판정. 탐침: 10**400·-(2**63)-1·2**63 → 400, 2**63-1·1e308 → 정상, 1e400(=inf) → 400. REV-014-2 N1 도 함께 해소 |
  - **delta 검증**
    - (1) **캐시 꺼짐(운영 TTL=0) 불변 — 확인.** `kb_search` 는 `cache.cache_enabled()` 가 거짓이면 `get_generation`(Redis 호출)을 아예 부르지 않고 `cache_key=None` 으로 `set_cached` 도 건너뛴다. 응답 본문·형식은 수정 전과 동일(`{"hits":…}`, `cached` 키 없음). 캐시 켰을 때만 키 형식이 바뀌어 첫 적중이 한 번 빗나감(문서에 기재). upsert·삭제 응답 본문은 불변.
    - (2) **세대 증가가 쓰기 뒤 — 확인.** `upsert_items`(client.upsert 뒤)·`delete_item`(delete 뒤)·`delete_by_filter`(try 블록 뒤, 실패 시 증가 안 함)·`delete_collection`(메타 삭제 뒤)·`create_collection`(파이프라인 안, Qdrant 생성 뒤). 경쟁 추론: 검색이 세대 N 을 읽고 쓰기 이전 데이터를 읽어 `gen=N` 키에 캐시해도, 쓰기 뒤 세대가 N+1 이라 그 키는 다시 읽히지 않는다. 세대 N+1 을 읽은 검색은 쓰기 완료 뒤에 Qdrant 를 읽으므로 옛 결과가 새 세대 키에 들어갈 수 없다. 컬렉션 삭제가 `kbgen:` 을 지우지 않아 재생성 뒤 부활도 없음(시험 `not_revived_after_recreate`).
    - (3) **upsert 재확인 — 확인.** `created_at` 비교 + 미저장 전환 검사, 이미 삭제됐으면 404(LookupError). `CollectionChanged`(ValueError 계열)는 `except (StoreTextConflict, CollectionChanged)`→409 로 매핑되며 `RuntimeError`→502 분기에 걸리지 않는다. 시험은 2회째 메타 조회를 바꿔 쓰기 0건·409 를 단언. 남은 창: 재확인~Qdrant 쓰기 사이 await 1회(문서 한계 ③에 기록, 수용).
    - (4) **생성 잠금 — 확인(Minor 있음).** `decode_responses=True` 라 `get==token` 비교가 유효. 잠금은 scope 검사·모델 검사(400/403) **뒤**, `try/finally` **앞**에서 `SET NX EX 120` — 잠금을 못 잡으면 해제 시도 없이 409 이므로 남의 잠금을 지우지 않음(시험: 남의 토큰은 그대로). 한도 409·이미 있음 409·Qdrant 502·임베딩 예외 모두 `finally` 에서 토큰이 일치할 때만 삭제(시험이 성공·이미 있음 경로 해제 확인). 관리자 경로는 `actor=="key"` 분기 밖이라 잠금·상한과 무관(변경 없음).
    - (5) **int64·필터 — 확인.** 탐침 11입력에서 예외 누출 0건. 단 검색(비엄격) 경로의 `{"a":{"gte":10**400}}` 는 기존처럼 `ValidationError`(검색 500)로 남는다 — 이번 변경이 만든 것이 아니고 지적 범위(삭제 필터) 밖.
  - **Low N1** `routes/kb.py` 잠금 해제가 `GET` 후 `DELETE` 의 비원자 2단계: 사이에 만료·재획득이 끼면 남의 잠금을 지울 수 있다(창 µs, TTL 120초). 권고(비차단): Lua compare-and-delete 또는 `redis.eval`.
  - **Low N2** 잠금 TTL 120초가 `create_collection` 최악 지속시간(Qdrant 조회 30초 + Ollama dim 측정 + Qdrant 생성 30초 한도)보다 길다는 근거는 코드 주석뿐 — 이 환경의 Ollama 타임아웃 값은 **미확인**. 만료되면 상한 우회 창이 다시 열릴 뿐 안전 악화는 없음.
  - **Low N3** 잠금 키가 "정렬한 범위 문자열의 해시"라 범위가 겹치지만 다른 키(`a.*` 키와 `a.b.*` 키)는 서로 다른 잠금을 쓴다 → 겹치는 범위에서는 키별 상한이 여전히 근사. 관리 키는 관리자가 직접 발급하는 소수라 영향 작음, 문서 한 줄 권고.
  - 참고(차단 아님): 캐시 꺼짐에서도 upsert·삭제가 이제 Redis `HGETALL`(재확인)+`INCR` 를 추가로 호출하고 `kbgen:*` 키가 컬렉션마다 남는다(삭제 후에도). Qdrant 쓰기 성공 뒤 `INCR` 가 실패하면 클라이언트는 500 을 받지만 데이터는 쓰여 있다(id 지정 upsert 는 재시도해도 멱등). 기존에도 Redis 가 필수 의존이라 수용.
  - 확인 못 한 것: 실제 Qdrant 서버의 int64 경계 거동, 실 Redis 에서의 `SET NX EX`+동시성 재현(시험은 fake_redis·순차 호출), 운영 TTL>0 에서의 실부하.
  - high_risk_areas(QA): ① `app/routes/kb.py` 생성 잠금 — 같은 범위 동시 2요청에서 하나만 통과·나머지 409, 실패 후 재시도 가능(잠금 잔류 없음) ② `app/routes/kb.py` `kb_search`+`app/kb.py` 세대 — TTL>0 에서 upsert(`store_text:false` 덮기)·삭제 뒤 옛 text 미노출, TTL=0 에서 기존 검색 응답 불변 ③ `app/kb.py` `_build_qdrant_filter` strict — int64 경계(2**63-1 정상, 2**63 400)·1e400.
- [~23:24(추정)][claude/leader] REV-014-3 수용: Codex 4건 채택(C2-2 는 부분 해소 — 재확인~쓰기 await 1회 창 수용). **정정**: 앞 developer 항목의 "C2-3 은 운영에서 잠재" 는 틀렸다 — `--workers 1` 이어도 개수 확인~생성 사이 await 에서 이벤트 루프가 끼어들어 경합이 실제로 가능했다(Reviewer 지적). Low N1(잠금 해제 GET→DEL 비원자)·N2(잠금 TTL 120초 vs 생성 최악 소요 — 임베딩 읽기 60초 + Qdrant 30초 < 120초)·N3(겹치는 범위의 서로 다른 키는 상한이 근사) 수용, 남은 위험에 기록. → Tester 배정.
- [23:30][tester/claude Haiku] **판정 PASS (항목 7개 전부 PASS · 결함 0건 · Critical 0 · High 0 · Medium 0 · Low 1 관찰).** 작업 트리(커밋 전, 50ead1f 기준 미커밋 변경) 그대로 실행. 저장소 소스·테스트 파일 수정 없음. 실행 기기 M2, M4·Ubuntu 접속·`.env` 열람 없음.
  - (1) 전체 회귀 **789 passed · 1 skipped**(58.7초) — 기대값과 일치.
  - (2) KB 사용처 회귀 `test_kb test_kb_filter test_kb_scope test_chat test_analyze test_admin test_qa_task006 test_cache` **107 passed**. 참고로 `tests/test_kb_manage.py` 단독 **63 passed**.
  - (3) 동시 생성 잠금 **PASS**. 탐침(저장소 밖 `scratchpad/qa-014/test_probe_concurrency.py`, conftest 픽스처 `-p tests.conftest` 재사용, 임베딩 respx 0.3초 지연): 같은 관리 키로 `secondbrain.dev.p-1`·`p-2` 를 `asyncio.gather` 동시 요청 → `[200, 409]`, 409 본문 `another collection create for this key scope is in progress; retry`. 잠금 키 `kb:manage-create:*` 잔류 0. 409 쪽 재시도 → 200, 재시도 뒤 잔류 0.
  - (4) 캐시 세대 **PASS**. TTL=300: 같은 쿼리 두 번째 응답 `cached=true`(캐시 실제 작동 확인) → id `11111111-…` 를 `store_text:false` 로 덮음 → 재검색 응답 `{"hits":[{"id","score","metadata"}]}`, 옛 `OLDTEXT` 없음, `cached` 키 없음, hit 에 `text` 없음. TTL=0: 응답 최상위 키 `['hits']`, hit 키 `{id,score,text,metadata}` 정확 일치, `cached` 없음(2회 모두).
  - (5) 필터 삭제 경계 **PASS**. `{"rev":2**63-1}` → 200, `deleted=1`(남은 point 3→2). `2**63`·`10**400`·`-(2**63)-1` → 400(메시지 "exact match takes a string, integer or boolean"), 각 시도 전후 point 개수 동일(삭제 0). 빈 필터 `{}` → 400, 본문 `{}` → 422.
  - (6) 권한 경계 **PASS**. 관리 키(`secondbrain.dev.*`, manage=true)로 `secondbrain.prod.x`·`news.macro`·`secondbrain.dev`·`secondbrain.dev.`·`secondbrain.devx.y` 생성 전부 403. 기존 컬렉션 `secondbrain.prod.x`·`news.macro` 에 대해 DELETE·delete-by-filter 전부 403. `*` 키·접두사 키(플래그 없음) 생성 403. 무효 키 생성·삭제 403.
  - (7) 본문 무잔존 **PASS**. `store_text:false` 컬렉션 upsert 뒤 Qdrant scroll payload 는 `{"metadata":{"ingested_at":…}}`(text 키 없음), 검색 응답(질의를 본문 문자열로 함)에 본문 없음. `kb.manage` 감사 로그 2줄(`op=create`·`op=delete_by_filter deleted=0`)에 키 원문·본문 문자열 없음(`key_id` 해시 12자만).
  - **관찰 1 (Low, 기존 경로·본 task 범위 밖·미확인)**: upsert 가 클라이언트 `id` 를 검증 없이 Qdrant 에 넘긴다. UUID 가 아닌 id(예: `doc-1`)는 in-memory 클라이언트에서 `ValueError`(라우트가 잡지 않아 500 상당)가 난다. 실 Qdrant 서버의 응답 코드는 **미확인**(502 로 매핑될 가능성 높음 — 추정). 본 task 의 계약 문서가 id 형식을 정하지 않으므로 영향은 "앱이 UUID 를 보내야 함"이다. 권고: 앱 계약에 UUID 형식 명시 또는 라우트에서 422 로 선검증(후속 제안, 이번 판정에 불포함).
  - **재현 절차(관찰 1)**: 관리 키로 컬렉션 생성 뒤 `POST /v1/kb/<c>/upsert` 본문 `{"items":[{"id":"doc-1","text":"x"}]}` → 실 서버 거동 확인 필요.
  - **시험 범위 한계**: 실 Qdrant HTTP 경로 인코딩·int64 경계의 서버 측 거동·실 Redis 의 `SET NX EX` 경합은 in-memory·fakeredis 라 미검증(reviewer 의 확인 못 한 목록과 동일). 탐침은 순차 실행 확인 수준이며 운영 TTL>0 실부하는 미검증.
  - 탐침 파일 보관: `/private/tmp/claude-501/-Volumes-homes-brownjeon-project-TheSecondBrain/67cec99d-d38c-409d-bbaf-2f38b74395b4/scratchpad/qa-014/test_probe_concurrency.py`, `…/qa-014/test_probe_rest.py` (저장소 밖, 재실행은 `PYTHONPATH=<repo> python -m pytest -p tests.conftest -o asyncio_mode=auto --rootdir=<scratchpad/qa-014> <파일>`).
- [~23:31(추정)][claude/leader] Tester PASS 수신(7/7, 결함 0). 관찰 1(비 UUID id → 처리 안 된 예외, 기존 동작·범위 밖)은 TheSecondBrain 통지에 "point id 는 UUID" 로 계약 명시. 커밋 범위: 이 task 파일 14개(로드맵은 이 줄 하나만 인덱스에 — 다른 세션의 미커밋 보류 표시는 건드리지 않음). 사용자 상시 지시(2026-11-20, 세컨드브레인 하위 작업 무승인·기록)에 따라 사전 고지 후 push = 운영 배포.
- [23:36][claude/leader] **시각 정정**: 이 이력서의 메인 세션 항목 시각(처음 22:5x·23:1x·23:4x·23:5x·00:1x·00:3x·00:5x 로 적은 것)은 시계를 확인하지 않은 추정값이라 틀렸다. 실제 기준점(`date`·배포 로그): Codex C2 시작 14:09Z=23:09, push 23:32:34, 배포 `>>> OK` 14:33Z=23:33. 그 기준으로 `~HH:MM(추정)` 으로 고쳤다. 다른 역할이 쓴 시각은 손대지 않았다.
- [23:33~23:35][claude/leader] **운영 반영 1차** — push `674f888..cb769c4`(23:32:34, 함께 나간 커밋: task-013 기록 3개 `649bc45`·`52875ee`·`50ead1f`). webhook `>>> OK sha=cb769c409b02 port=8000`(14:33:12~27Z, exit=0) + `>>> OCR OK … port=8300`. `/health` ok · `/health/deep` ollama·redis·qdrant true · M4 클론 `cb769c4` · uvicorn(8000) 1개 · 8001 리슨 0. 경고: qdrant-client 1.18.0 ↔ 서버 1.12.4 버전 불일치 UserWarning(기존부터, 이번 변경과 무관).
  - **키 2개 발급(값 무출력)**: M4 에서 `.env` 의 관리자 토큰을 변수로만 읽어(curl 헤더는 프로세스 치환 파일로, argv 에 안 실림) `POST 127.0.0.1:8000/admin/keys` → 응답 형식 검증 후 키만 표준 출력 → 호출 측 0600 파일. `thesecondbrain-kb-dev`(`["secondbrain.dev.*"]`, manage) → M2 `~/.config/thesecondbrain/kb-api-key-dev`(0600, 46B, `mk_`) · `thesecondbrain-kb-prod`(`["secondbrain.prod.*"]`, manage) → Ubuntu `~/.config/thesecondbrain/kb-api-key-prod`(0600, 46B, `mk_`). `.env` 에는 쓰지 않았다(사용자가 옮김).
  - **운영 연기 시험(dev 키, M2→M4 :8000, 실 Qdrant 1.12.4)** 17/17 PASS: 목록 자기 접두사만 · prod·news 접두사 생성 403 · 기존 news.macro 삭제·검색 403 · 시험 컬렉션(store_text=false, bge-m3 1024차원) 생성 · upsert 200 · id 없음 422 · store_text=true 409 · 검색 hit 키 {id,score,metadata}·본문 문자열 없음 · 다른 project_id 필터 0건 · 빈 필터 400 · **필터 삭제 deleted=1(실서버 count+FilterSelector)** · 남은 point 1 · int64 밖 400 · 컬렉션 삭제 · 삭제 뒤 404. 별도로 시험 컬렉션 하나 더 만들어 **M4 loopback Qdrant scroll 로 payload 키 = `metadata` 만, 본문 문자열 없음** 확인 후 삭제. prod 키(Ubuntu→M4 실제 경로) 5/5 PASS(목록·범위 밖 403 만, 컬렉션 생성 없음).
  - **발견 결함**: 운영 stderr/stdout 에 `kb.manage` 감사 줄 **0건** — `:8000` 앱은 `app.*` 로거 출력 설정이 없어 INFO 가 버려진다(시험 caplog 는 이를 못 잡음). 수정: 전용 로거 `app.kb.audit` 에 stderr 핸들러 직접 부착 + 시험 1건(전역 설정 없이 출력·관리자 경로 무기록·키 원문 없음). 전체 **790 passed · 1 skipped**. → Reviewer delta → Tester 지점 확인 → 재배포.

- [2026-11-20 23:39][reviewer/claude Sonnet] REV-014-4 감사 로거 delta 재검증 — **PASS-with-Minor**. 전체 시험 790 passed·1 skipped(58.9s). (1) 전역 logging 설정 없는 새 프로세스에서 `_audit_manage` 호출 시 stderr 로 `asctime INFO kb.manage op=… key_id=… project=…` 줄이 실제 출력됨(직접 실행 확인). uvicorn 기본 dictConfig 는 `disable_existing_loggers=False` 라 기동 후에도 유지(코드 기억 기반, 운영 미실측 — 배포 뒤 로그 1건 확인 필요). (2) extra 는 호출부 3곳 모두 store_text(bool)·force(bool)·deleted(int)뿐, 키 원문·본문·필터 값 없음; 나머지 필드는 collection·key_id(해시)·project. (3) `reload` 2회 뒤에도 핸들러 1개(`if not handlers` 가드 유효). 루트 로거를 나중에 basicConfig 하면 같은 줄이 한 번 더 찍힘(실측: 루트 포맷 `INFO:app.kb.audit:…`) — 현재 앱에 루트 설정 없고 감사 목적상 중복은 무해, 저위험 Minor(m1: 필요 시 `propagate=False` 로 바꾸되 caplog 시험이 깨지므로 시험 수정 동반). (4) 다른 로거·라우트 영향 없음: 변경은 `app.kb.audit` 한 로거, 기존 `logger` 다른 사용처 없음. (5) 새 시험은 수정 전 코드에서 실패해야 함(감사 로거에 핸들러·INFO 레벨 없음 → 첫 assert 실패, 논리 확인; 파일 수정 금지라 실제 되돌려 실행은 안 함). Minor m2: 신규 시험은 `handlers[0]`·`setStream` 에 의존해 핸들러 구성이 바뀌면 깨짐(경미).
- [23:39][claude/leader] REV-014-4 수용(m1 루트 설정 시 중복 가능·m2 시험의 핸들러 구성 의존 — 낮음). QA 지점 확인은 **재배포 뒤 운영 stderr 감사 줄 실측으로 대신**한다(Tester 미소환 — 수정 지점이 운영 로깅 경로라 로컬 재실행은 Reviewer 실행과 중복). 사전 고지 후 2차 push.
- [23:41][claude/leader] **운영 반영 2차** push `cb769c4..fcebffb`(23:40:22) → webhook `>>> OK sha=fcebffba5290 port=8000`·`>>> OCR OK … port=8300`(14:40:46~14:41:05Z, exit=0). `/health` ok · `/health/deep` 3 true · 클론 `fcebffb` · uvicorn 1 · 8001 0. **QA 지점 확인(운영 실측)**: dev 키로 시험 컬렉션 생성·삭제 1회 → M4 stderr 에 `kb.manage op=create …` · `op=delete …` 2줄(`key_id=965f589ac651`, `project=thesecondbrain-kb-dev`), 감사 줄 중 `mk_` 0건. 시험 컬렉션 삭제 완료.
- [23:42][claude/leader] 키 식별자(계량·감사 로그용 해시): dev `965f589ac651` · prod `61e12fe360d4`. 배포 뒤 ~9분 접근 로그의 다른 프로젝트 호출은 `GET /v1/models`·`/observe/summary` 200 뿐 — KB·chat 소비 호출은 **미관측**(배포 전에는 StockInvest `signals.stockinvest` upsert·search, news.* search, chat 200 이 있었다).

## 최종 요약

### [task-014] 세컨드브레인 의미 검색용 KB 변경(관리 키·본문 미저장·필터 삭제) + 전용 키 2개

- **상태**: 완료(운영 반영됨)
- **무엇이 바뀌었나**: ① 발급 때 `manage_collections:true` 를 준 키만 관리자 토큰 없이 자기 접두사(`secondbrain.dev.*` 등) 안에서 KB 컬렉션을 만들고 지운다(밖은 403). ② 컬렉션·upsert 에 `store_text:false` — Qdrant 에 본문을 두지 않고 검색 응답에서 `text` 를 뺀다(id 필수). ③ `POST /v1/kb/{c}/delete-by-filter` 메타 필터 삭제. ④ 검색 캐시에 컬렉션 세대를 넣어 쓰기 뒤 옛 응답이 안 나오게, 키 경로 생성 잠금·100개 상한, 감사 로그. 기본값은 모두 이전 동작 그대로.
- **배포**: `cb769c4`(23:32 push, 23:33 `>>> OK`) → `fcebffb`(23:40 push, 23:41 `>>> OK`, 감사 로그 출력 수정). 방식 git push → webhook(M4 :8000 재기동 + OCR :8300). 결과 ok·롤백 없음. **같은 배포에 실린 다른 작업**: task-013 기록 커밋 3개(`649bc45`·`52875ee`·`50ead1f`, 문서만). 이 요약 커밋은 로컬에만(기록만이라 push 안 함 — 다음 배포 때 함께 나간다).
- **AI 가 검증한 것**: pytest 790 passed·1 skipped(신규 64) · Reviewer 4회(PASS-with-Minor) · Codex C2 적대적 검토 지적 4건 채택·반영 · Tester PASS 7/7(실제 동시 생성 경합 포함) · 운영 연기 시험 dev 17/17·prod 5/5 · 실 Qdrant payload 키 = metadata 만 · 운영 감사 줄 2건(키 원문 없음).
- **AI 가 못 한 것**: 배포 뒤 다른 프로젝트(VoiceVault·StockInvest 등)의 실제 KB·chat 호출 관측(배포 뒤 ~9분간 호출 없음) · 키 회수 뒤 401(실제 키를 회수하지 않음) · 실 Redis 에서의 잠금 경합(시험은 fakeredis).
- **👉 사용자가 확인할 것**: ① M2 `~/.config/thesecondbrain/kb-api-key-dev` → M2 `TheSecondBrain/.env` 의 `KB_API_KEY` ② Ubuntu `~/.config/thesecondbrain/kb-api-key-prod` → Ubuntu `/home/brownjeon/apps/thesecondbrain/shared/.env` 의 `KB_API_KEY`. 옮긴 뒤 원본 파일은 지워도 된다. 정상 기준: 세컨드브레인 S2-b 개발 서버에서 의미 검색 연결 시 컬렉션 생성 200.
- **👉 사용자가 결정할 것**: (선택) nginx 에서 `/v1/kb/secondbrain.` 외부 차단 — 지금은 `api.미라클펭귄.com` 으로도 KB 라우트가 열려 있어 관리 키가 새면 외부에서 접두사 안 컬렉션을 지울 수 있다. 권고: 차단(OCR 차단과 같은 방식, Ubuntu sudo).
- **남은 일**: `/v1/chat` 의 `kb_collections` 범위 미검사(기존 결함) 별도 task · 위 nginx 차단(선택).
- **이슈·위험**: KB 는 LAN 평문 HTTP(노트 조각·질의가 LAN 을 평문으로 지남) · 이 키로 chat·embed 등 다른 라우트 호출 가능 · upsert 재확인~쓰기·잠금 해제 GET→DEL 사이 짧은 창 · UUID 가 아닌 문자열 id 는 처리 안 된 예외(기존 동작) · qdrant-client 1.18 ↔ 서버 1.12.4 버전 경고(기존).
