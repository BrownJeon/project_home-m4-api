---
task_id: task-005
title: KB 컬렉션 삭제가 Qdrant 실패를 삼켜 고아 컬렉션이 남는 버그 — 삭제 정합성·force 삭제·생성 시 고아 감지
status: done
roles_involved: [leader, developer, reviewer, tester]
related_tasks: [task-003-kb-search-outage-20260902]
tags:
  - type/task
  - domain/kb
aliases:
  - 고아 컬렉션
  - kb delete 정합성
created: 2026-09-23
updated: 2026-09-23
---

## 목표 (Leader 작성)

TheCareerMng 의 기반지식 재동기화(그 프로젝트 task-015)에서 `kb.thecareer` 컬렉션 재생성이 막혔다. 사용자 승인(09-23)으로 게이트웨이를 고친다.

**실측한 현상**
1. 클라이언트가 `DELETE /v1/kb/collections/kb.thecareer`(admin) → 200 `{"ok":true}`.
2. 이어서 `POST /v1/kb/collections` → **502** `qdrant error: … 409 (Conflict) … Collection 'kb.thecareer' already exists!`
3. 이후 상태: `GET /v1/kb/collections` → `{"collections":[]}`, `GET /v1/kb/kb.thecareer/stats` → 404 "collection not found". 즉 **Redis 메타는 지워졌고 Qdrant 컬렉션은 남아 있다.**
4. 그 상태에서는 upsert 도 404(메타 없음), 생성도 409(Qdrant 에 있음) — 어느 쪽으로도 복구가 불가능하고, 클라이언트는 벡터를 전혀 올릴 수 없다.

**원인** `app/kb.py` `delete_collection()` 이 Qdrant 삭제 예외를 `except Exception: pass` 로 삼킨 뒤 Redis 메타를 지운다. Qdrant 삭제가 실제로 실패하거나 지연되면 메타만 사라져 정합성이 깨진다.

## Leader 지시사항

### Developer (app/kb.py·app/routes/kb.py·tests)
1. **삭제 정합성**: `delete_collection()` 은 Qdrant 삭제가 성공하거나 "없음(404/NotFound)" 일 때만 Redis 메타를 정리한다. 그 밖의 오류는 **삼키지 않고 올려** 엔드포인트가 502 로 원인을 알린다(내부 호스트 URL 은 노출하지 않는다 — task-002 R2 관례 유지).
2. **고아 정리 경로**: 메타가 없어도 Qdrant 에 컬렉션이 있으면 지울 수 있어야 한다. `DELETE /v1/kb/collections/{name}?force=true`(admin) 로 메타 없는 컬렉션도 삭제하고, 결과에 무엇을 지웠는지(`deleted_qdrant`, `deleted_meta`) 담는다. force 없이 메타가 없으면 지금처럼 404.
3. **생성 시 고아 감지**: `create_collection()` 은 Redis 메타가 없지만 Qdrant 에 같은 이름이 있으면 **모호한 409 대신 조치 가능한 오류**를 준다(예: 409 detail `qdrant collection exists without metadata — DELETE /v1/kb/collections/{name}?force=true`). 임베딩 dim 측정 전에 검사해 불필요한 Ollama 호출을 막는다.
4. (선택, 판단은 developer) 메타가 없고 Qdrant 에 있는 컬렉션을 "입양"하는 경로는 만들지 않는다 — dim·모델 불일치 위험이 커서 명시적 force 삭제 후 재생성이 안전하다. 다른 의견이 있으면 기록에 남길 것.
5. **테스트**: `tests/test_kb.py` 관례에 맞춰 (a) Qdrant 삭제 실패 시 메타가 남고 502, (b) 메타 없음+Qdrant 있음에서 force 삭제 성공, (c) 같은 상황에서 생성 시 조치 가능한 409, (d) 정상 삭제·생성 회귀. 기존 테스트 전부 통과.
6. 로컬 검증: `.venv/bin/pytest tests -q`(필요한 부분만 골라도 됨). **M4 배포는 Leader 가 push 로 수행**한다 — 커밋·push 하지 말 것.

### 공통
- `.claude/agents/*` 와 `.claude/settings.json` 에 다른 세션의 미커밋 변경이 있다 — 건드리지 말 것.
- 운영 M4(192.168.219.100)에 직접 접속·수정하지 말 것. 이 서버에서 Qdrant 는 접근 불가다.
- 배포 후 실제 정리(고아 삭제 → 재생성 → 3,024개 업서트)는 Leader 가 한다.

## Developer 기록

- [08:05] 지시 1~6 구현 완료. 커밋·push 하지 않음(작업 트리에만 있음). 운영 M4 접속 없음.
- [08:05] **변경 파일 4개**
  - `app/kb.py` — 예외 2종(`KbQdrantError`, `OrphanCollectionError`) + Qdrant 헬퍼 3개
    (`qdrant_collection_exists`, `_qdrant_delete_collection`, `_is_qdrant_not_found`/`_log_qdrant_failure`),
    `delete_collection(name, force=False) -> dict` 재작성, `create_collection` 에 고아 감지 + Qdrant 생성 예외 래핑
  - `app/routes/kb.py` — `DELETE /v1/kb/collections/{name}?force=` 쿼리 파라미터, 404/502 분기,
    응답에 `deleted_qdrant`/`deleted_meta` 추가. `POST /v1/kb/collections` 에 `KbQdrantError → 502` 분기
  - `app/routes/market_context.py` — `/v1/news/fetch` 의 자동 생성에서 `OrphanCollectionError` 를 삼키지 않고 409 로 올림
  - `tests/test_kb.py` — task-005 회귀 8건 추가 + 기존 `test_delete_collection` 에 새 응답 필드·재생성 검증 보강
- [08:06] **결정 1 — 삭제 순서·정합성**: `has_meta` 확인 → Qdrant 삭제 → *성공했을 때만* Redis 메타 정리.
  Qdrant 실패는 `KbQdrantError` 로 올려 라우트가 502. 메타가 남으므로 재시도로 복구 가능하다.
  (기존 `except Exception: pass` 가 이번 고아의 직접 원인)
- [08:07] **결정 2 — 실존 판단은 `get_collections()` 로**: `collection_exists()`(REST `/collections/{n}/exists`)
  대신 목록 조회로 이름을 대조한다. 운영 M4 에서 실제 동작이 검증된 Qdrant 호출은 `/health/deep` 의
  `get_collections()` 뿐이고(compose 는 v1.12.4 핀이지만 실기동 컨테이너 이미지 버전은 이 서버에서 확인 불가),
  컬렉션이 수십 규모라 비용 차이가 없다. 새 버전 의존성을 만들지 않는 쪽을 택했다.
  → 만약 이 판단이 과하다고 보면 `collection_exists()` 로 바꿔도 로직은 동일하다(교체 지점 1곳).
- [08:08] **결정 3 — 오류 메시지 위생(task-002 R2)**: qdrant-client 예외 문자열에는 업스트림 raw response·
  경우에 따라 URL 이 섞인다. 원문은 `logger.warning("kb.qdrant_failed op=… detail=…")` 한 줄(traceback 없음)로
  서버 로그에만 남기고, 클라이언트에는 `qdrant delete_collection failed (RuntimeError)` 처럼
  **연산명 + 예외종류 + upstream_status** 만 준다. 회귀 테스트가 내부 호스트 문자열 비노출을 검증한다.
- [08:09] **결정 4 — 입양 경로 만들지 않음(Leader 4 에 동의)**: dim·모델을 알 수 없는 컬렉션을 메타만 새로 붙이면
  임베딩 차원·모델 불일치가 검색 품질로 조용히 번진다. 명시적 force 삭제 → 재생성이 안전하다.
  다만 **`create_collection` 의 409 detail 에 복구 명령을 직접 넣어** 클라이언트가 막히지 않게 했다:
  `qdrant collection exists without metadata — DELETE /v1/kb/collections/<name>?force=true then retry`
- [08:10] **판단 — 지시 범위 밖 1곳 수정**: `app/routes/market_context.py` `/v1/news/fetch` 의 자동 컬렉션 생성이
  `except ValueError: pass` 로 삼키고 있어, 고아 상태에서 `OrphanCollectionError`(ValueError 상속)가 조용히 먹히고
  곧바로 upsert 가 404 → `502 KB upsert error` 로 뭉개진다. 지시 3의 취지(조치 가능한 오류)가 이 경로에서만
  사라지므로 4줄로 409 전파를 넣었다. Reviewer 가 범위 이탈로 보면 되돌릴 수 있다(독립 변경).
- [08:11] **역방향 고아(메타만 남고 Qdrant 없음)**: `deleted_qdrant=false, deleted_meta=true` 로 200 + 메타 정리.
  회귀 테스트 포함(`test_delete_collection_missing_in_qdrant_cleans_meta`).
- [08:12] **API 호환**: `force` 는 선택 쿼리 파라미터(기본 false)로 기존 호출 동작 불변. 응답은
  `{"ok":true,"deleted":"<name>"}` 유지 + `deleted_qdrant`/`deleted_meta` **추가**만 했다. 404 detail 문자열도 동일.
- [08:20] **테스트 환경 주의(tester 인계)**: 이 우분투 서버의 프로젝트 `.venv` 는 **M4(macOS/homebrew python3.14)의 것**이고,
  NFS 가 `noexec` 로 마운트돼 `.so` 를 못 올린다 → `.venv/bin/pytest` 는 이 서버에서 실행 불가.
  또 `/tmp/home-m4-test-venv`(이전 세션 것)는 `fakeredis==2.26.1` + `redis==8.0.1` 조합이 `unknown command 'hello'`
  로 **모든 Redis 경로가 깨진다**(내 변경과 무관한 환경 문제, 그 venv 로는 81 error/16 failed).
  그래서 스크래치패드에 별도 venv 를 만들어 검증했다(`fakeredis` 만 2.38.0, 나머지는 requirements 핀 그대로):
  `python3 -m venv <scratch>/venv && pip install fastapi==0.138.2 httpx==0.28.1 redis==8.0.1 pydantic==2.13.4 pydantic-settings==2.14.2 python-dotenv==1.2.2 qdrant-client==1.18.0 python-multipart==0.0.32 pytest==8.3.4 pytest-asyncio==0.25.0 "fakeredis[json]" respx==0.22.0 jsonschema==4.23.0`
  → `requirements-dev.txt` 의 `fakeredis==2.26.1` 핀은 tester 영역이라 건드리지 않았다. **핀 갱신 필요 여부 판단 요청.**
- [08:22] **테스트 결과**: 변경 전 기준선 `284 passed, 1 skipped` → 변경 후 **`292 passed, 1 skipped`**(신규 8건, 회귀 0건).
  KB·오류·타임아웃 계열만: `tests/test_kb.py test_kb_filter.py test_kb_scope.py test_kb_soak.py test_errors.py test_timeouts.py` → `79 passed, 1 skipped`.
  신규 8건: Qdrant 삭제 실패 시 메타 보존+502+URL 비노출 / force 삭제 2건(`force=true`,`force=1`) /
  force 도 admin 필수(403) / 양쪽 없음 force→404 / 역방향 고아 정리 / 생성 시 고아 409(+임베딩 호출 0회) /
  Qdrant 생성 실패 시 메타 미생성+502.
- [08:24] **Leader 인계(배포 후 정리 명령)** — `kb.thecareer` 실제 복구 순서는 최종 보고에 정리. 핵심은
  `DELETE /admin … ?force=true` → `POST /v1/kb/collections` → `GET /v1/kb/kb.thecareer/stats` 확인.
- [08:25] 미수행(의도적): 커밋·push, M4 접속, `README.md`·`docs/local-llm.md` §9 갱신(leader 영역 — `force` 파라미터
  문서화 필요), `requirements-dev.txt` 핀 변경(tester 영역), `.claude/*`(다른 세션 미커밋 변경).

## Reviewer 기록

- [08:35] **판정: PASS-with-conditions** (Critical 0 / High 0 / Medium 2 / Low 1). 배포 가능. 조건은 블로킹이 아니라 후속 트래킹 권고.
- [08:35] **정합성 검증(중점 1)**: `app/kb.py` 를 라인 단위로 읽고 로직 추적.
  - `delete_collection()`: `_qdrant_delete_collection()` 이 `KbQdrantError` 를 던지면 예외가 그대로 route 까지 전파되고
    Redis 메타 삭제 pipeline(`pipe.delete/srem`)은 그 **이전**에 위치해 실행되지 않는다 → 메타 보존 확인(코드 리딩 + `test_delete_collection_qdrant_failure_keeps_meta` 통과로 재확인, GET stats/collections 로 메타 잔존 직접 단언).
  - "없음(404/NotFound)"만 성공 처리: `_is_qdrant_not_found()` 가 `status_code==404` 우선 체크 후 문자열 폴백. `qdrant-client==1.18.0` 의
    `UnexpectedResponse.__init__`(REST 백엔드, 운영이 실제 쓰는 경로) 소스를 직접 확인 — `self.status_code` 속성이 실제로 존재해 타입 추정이 아님.
  - 역방향 고아(메타만 남음): `has_meta=True` 면 Qdrant 존재 여부와 무관하게 메타를 정리(`deleted_qdrant=False, deleted_meta=True`) —
    Leader 지시 1 "Qdrant 가 성공하거나 없음일 때만 정리"의 "없음"에 해당해 지시 범위 내. `test_delete_collection_missing_in_qdrant_cleans_meta` 로 확인.
  - `create_collection()`: 0단계 고아 감지(`qdrant_collection_exists`)가 Ollama 임베딩 호출(1단계) **이전**에 위치 —
    `test_create_collection_orphan_gives_actionable_409` 이 `respx_mock_embeddings.calls.call_count` 불변으로 실측.
  - 예외 분류가 "없음"을 성공으로 잘못 처리하는 경우 없음 — `_is_qdrant_not_found` 가 아닌 예외는 전부 `KbQdrantError` 로 재상승.
- [08:36] **보안·정보 노출(중점 2)**: `KbQdrantError.__init__` 은 `type(exc).__name__` + `upstream_status` 만 detail 에 담고 원문은
  `_log_qdrant_failure` 로 서버 로그(200자 절단, traceback 없음)에만 남긴다 — task-002 R2 관례와 일치. 새 테스트 2건이 monkeypatch 로
  `RuntimeError("... http://internal-qdrant-host:6333/...")` 를 주입해 응답 detail 에 호스트 문자열이 없음을 직접 단언(재현·확인 완료).
  `force` 는 라우트 전체가 `Depends(require_admin)` 이라 별도 취약점 없음(`test_force_delete_admin_required` 로 확인, api-key 로는 403).
  **LOW 잔존 발견(신규 아님)**: `app/routes/kb.py` `kb_create_collection` 의 최하단 `except Exception as e: raise HTTPException(502, detail=f"qdrant error: {e}")`
  가 이번 diff 에서 그대로 남아 있다 — task-005 이전부터 있던 코드고, 이번 변경으로 사실상 도달 경로가 줄었지만(Qdrant 관련 실패 두 지점은
  이제 `KbQdrantError` 로 먼저 가로채짐), Redis 등 예기치 못한 예외가 여기로 떨어지면 원문이 그대로 detail 에 노출된다. task-005 범위는 아니지만
  같은 리뷰 관점(오류 메시지 위생)이라 기록. 블로킹 아님 — 후속 task 권고.
- [08:37] **호환성(중점 3)**: `force` 기본값 `False`(쿼리 미지정 시 기존과 동일 동작) 확인. 404 detail 문자열 `"collection not found"` 그대로 유지
  (구 코드 대조). 응답은 `{"ok": True, "deleted": name}` 유지 + `deleted_qdrant`/`deleted_meta` **추가만** — `test_delete_collection` 갱신분으로 확인.
  `kb.delete_collection()` 반환형 bool→dict 변경의 다른 호출자 존재 여부: `grep -rn "delete_collection" --include=*.py .` 로 전수 검색 —
  운영 코드 내 호출자는 `app/routes/kb.py` 의 `kb_delete_collection` **한 곳**뿐(다른 라우트·잡·스크립트에서 참조 없음). 회귀 없음.
- [08:38] **범위 밖 변경(중점 4) — `app/routes/market_context.py`**: 유지를 권고한다.
  - 기존 `except ValueError: pass` 는 "이미 생성됨(동시 호출 경합)"을 관용하려는 의도였는데, `OrphanCollectionError` 도 `ValueError` 를 상속해
    같은 절에서 함께 삼켜지고 있었다. 그 결과 `/v1/news/fetch` 자동 생성 경로에서 고아 상태가 조용히 넘어가 바로 다음 `kb.upsert_items()` 가
    404 로 터지고 `except Exception → 502 "KB upsert error"` 로 뭉개진다 — task-005 가 고치려는 것과 **동일한 결함군**(모호한 오류로 인한 복구 불가)이
    두 번째 진입점에서도 재현되는 구조였다. 4줄로 `OrphanCollectionError` 만 먼저 가로채 409 + 복구 명령을 그대로 전달하고, 기존 "이미 존재" 관용은
    그대로 둔 것은 최소침습적이고 타당하다.
  - 파일 소유권 확인: `CLAUDE.md` 코드 영역 규약상 `app/routes/*`(prompts 제외)는 developer 영역 — 다른 역할의 담당 파일을 건드린 것이 아니다.
    Leader 의 task-005 지시서에 명시되지 않았을 뿐, 파일 소유권 침범은 아니다.
  - **MEDIUM 발견**: 이 4줄에 대한 회귀 테스트가 없다. `tests/test_market_context.py` 를 확인했으나 `orphan`/`OrphanCollectionError` 관련 케이스가
    전무하다. 로직은 단순(신규 예외 타입 1개를 상위 절에서 가로채는 것뿐)하고 코드 리딩으로 정합성은 확인했지만, 회귀 안전망은 비어 있다.
    **권고**: 배포는 막지 않되, `test_market_context.py` 에 "메타 없음 + Qdrant 있음 상태에서 `/v1/news/fetch` 호출 → 409" 케이스 1건을
    후속(같은 task 또는 별도 후속 task)으로 추가할 것.
- [08:39] **테스트 타당성(중점 5)**: 새 8건 모두 실제 결함을 잡는 실측 테스트로 확인 — 진짜 `qdrant-client`(`:memory:` 모드, conftest 의
  `qdrant_inmemory` 픽스처)와 `fakeredis` 를 사용하고, monkeypatch 로 실패를 주입한 뒤 HTTP 응답 상태코드·detail 문자열·DB 최종 상태(GET stats/collections,
  `qdrant_inmemory.collection_exists()` 직접 조회)까지 검증한다 — assert 가 mock 호출 여부에만 그치는 타절로지컬 테스트가 아니다.
  **기준선 284 → 292 재현**: 스크래치패드에 Developer 와 동일한 구성(`fakeredis` 만 무핀, 나머지 `requirements.txt`/`requirements-dev.txt` 핀 그대로)의
  독립 venv 를 만들어 두 번 실행 — (1) 현재 작업 트리 `pytest tests -q` → **292 passed, 1 skipped**, (2) `app/kb.py`·`app/routes/kb.py`·
  `app/routes/market_context.py`·`tests/test_kb.py` 4개 파일만 `git show HEAD:<path>` 로 되돌린 격리 사본(실제 작업 트리는 미변경)에서
  동일 명령 → **284 passed, 1 skipped**. Developer 주장과 정확히 일치, 회귀 0건 확인.
- [08:40] **테스트 환경(중점 6)**: `.venv/bin/python3` 확인 — `/opt/homebrew/opt/python@3.14/...` 로 가는 깨진 심볼릭 링크(M4/macOS 전용,
  이 우분투 서버에서 실행 불가) 재확인, Developer 보고와 일치. `fakeredis==2.26.1` + `redis==8.0.1` 조합은 별도 격리 venv 에서 직접 재현 —
  `FakeStrictRedis().ping()` 이 `ResponseError: unknown command 'hello'` 로 즉시 실패(코드 변경 없이 pip install 조합만으로 재현, task-005 결함과 무관).
  무핀 `fakeredis`(2.38.0 해소)는 동일 조건에서 정상 동작. **의견**: `requirements-dev.txt` 의 `fakeredis==2.26.1` 은 이미 확정된 `redis==8.0.1`
  과 근본적으로 안 맞는 낡은 핀이다 — RESP3 `HELLO` 핸드셰이크를 지원하는 버전(예 2.3x 대)으로 올리는 것을 권고한다. 다만 이 파일은
  CLAUDE.md 규약상 tester 소유 영역이라 여기서 직접 고치지 않았고, 고치지도 않을 것(금지 사항 준수) — tester/leader 에게 후속 조치로 넘김.
- [08:41] **미확인/범위 밖 메모**: `.claude/agents/reviewer.md`(mode 변경만, 내용 diff 없음)와 `.claude/settings.json`(hooks 경로를
  `$CLAUDE_PROJECT_DIR` 상대경로로 변경)은 task-005 와 무관한 다른 세션의 미커밋 변경 — Leader 지시대로 건드리지 않았고 내용도 검토 대상에서 제외.

## Tester 기록

## 최종 요약 (사용자용 — Leader가 전체 작업 종료 후 한 번에 작성)


- **왜 했나**: TheCareerMng 의 기반지식 재동기화(그 프로젝트 task-015)가 막혔다. `kb.thecareer` 컬렉션 삭제 뒤 재생성이 409 로 거부되고, 이후 상태는 "게이트웨이는 없다고 하는데 Qdrant 에는 있는" 교착이었다(업서트 404·생성 409).
- **원인**: `delete_collection()` 이 Qdrant 삭제 예외를 `except Exception: pass` 로 삼킨 뒤 Redis 메타만 지웠다.
- **고친 것**: Qdrant 삭제가 성공하거나 "없음" 일 때만 메타 정리(그 밖 실패는 502 + 메타 보존), `?force=true` 로 메타 없는 고아 컬렉션 정리, 생성 시 고아를 dim 측정 전에 감지해 복구 명령을 담은 409, 오류 메시지에서 업스트림 본문·내부 URL 제거, `/v1/news/fetch` 자동 생성도 같은 오류를 삼키지 않게.
- **검증·배포**: 테스트 284 → 292(회귀 0), reviewer PASS-with-conditions → 배포 `729c559`. 배포 후 실제 복구: 생성 시도 409(복구 안내 확인) → `?force=true` 삭제(`deleted_qdrant:true`) → 재생성(bge-m3, dim 1024) → TheCareerMng 벡터 4,297건 업로드 성공.
- **남은 권고**: `/v1/news/fetch` 고아 409 회귀 테스트 추가, `requirements-dev.txt` 의 `fakeredis==2.26.1` 핀 상향(redis 8.0.1 과 비호환), `kb_create_collection` 의 포괄 `except Exception` 원문 노출 여지 정리.
