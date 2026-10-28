---
task_id: task-009
title: 뉴스 수집 응답에 기사 메타(링크·GUID·발행시각·피드) 추가 + KB 저장에 출처 메타 보존 + 저장 없는 조회(peek) 모드
status: done
waiting: []
roles_involved: [leader, judge, developer, reviewer, tester, codex, deployer]
related_tasks: [task-007-news-kb-date-normalize-and-us-feed, task-008-news-multi-feed]
external_tasks: ["StockInvest T-114 기업정보 통합 2차 설계 §7 단계 1b (D2)", "StockInvest T-105 뉴스 반영 0건"]
base_ref: 70e7a93
risk_level: R2
tags:
  - type/task
  - domain/kb
  - domain/news
aliases:
  - 뉴스기사메타
  - 뉴스peek
created: 2026-10-28
updated: 2026-10-28
---

## 목표 (Leader 작성)

**한 문장**: M4 뉴스 수집이 기사별 출처 메타(링크·GUID·발행시각·피드)를 응답과 KB 에 남기고, KB 저장 없이 피드 상태만 조회하는 `peek` 모드를 추가해 호출자(StockInvest)가 "언제 처음 봤는가"를 자기 DB 에 영구 보존할 수 있게 한다.

**배경 (상황 → 근거)**: StockInvest 에서 오늘 SK하이닉스 배당 기사(연합뉴스 11:04)가 분석에 반영되지 않았다. 원인은 파싱 오류가 아니라 수집 시각(06:00 하루 1회)과 건수(20건)였다([[task-008-news-multi-feed]] 이후 상태, StockInvest T-105 기록). 더 근본적으로, 현재 M4 는 기사 URL·GUID·발행처를 저장하지 않고 같은 본문이 다시 적재되면 `ingested_at` 이 덮어쓰기되어 **최초 관측 증거가 되살릴 수 없게 사라진다**(코드: 포인트 ID = 본문 sha256, payload 전체 교체 — `app/kb.py::make_point_id`·`upsert_items`).

**사용자 지시 (원문, 2026-10-28)**: "D2에 대해서 푸시진행해주고 나머지는 권고안대로 진행해줘." — D2 = StockInvest 기업정보 통합 2차 설계서 §10 의 "뉴스 최초 관측 증거 확보 방식: M4 응답에 `items` 추가 + `peek` 모드(하위 호환)". **이 task 의 M4 push 는 위 지시로 승인됨**(범위: 이 task 의 커밋 + 아직 push 안 된 문서 커밋 `70e7a93`). 승인자 = 사용자, 시각 = 18:1x KST, 이 지시가 허용하지 않는 것: 사양 밖 변경·환경변수 신설·다른 엔드포인트 변경.

## 현재 구조 (코드 확인 — 2026-10-28 18:1x)

- `POST /v1/news/fetch`(admin 토큰) → 시장별 피드 여러 개를 병렬 수신 → `_parse_rss`(제목·설명·pubDate 만 읽음) → `_merge_round_robin(limit)` → `kb.upsert_items`(항목마다 임베딩 순차, 평균 0.07초 실측).
- 응답: `upserted, skipped, collection, source_url, date_unparsed, sources[], fresh`. **기사 단위 정보는 없다.**
- KB payload `metadata`: `source, title, market, date(ISO), pub_date_raw` + 서버가 `ingested_at` 주입.

## 설계 (Leader — Developer 구현 사양)

**원칙**: 모두 **가산·하위 호환**. 기존 필드·동작 불변. 새 환경변수·의존성 없음.

1. **요청**: `NewsFetchRequest` 에 `mode: Literal["ingest","peek"] = "ingest"` 추가. 기본값이라 기존 호출은 그대로.
2. **파서**: `_parse_rss(xml_text, market, limit, feed_host=None)` — 호출부 시그니처 호환을 위해 새 인자는 선택. 항목마다 추가로 읽는 값:
   - `link`: `<link>` 텍스트(공백 제거). 없으면 `<guid isPermaLink="true">` 텍스트. **http/https 스킴만 허용**, 그 밖(`javascript:`·`data:`·상대경로 등)·512자 초과·제어문자 포함은 버린다(None).
   - `guid`: `<guid>` 텍스트, 300자 초과·제어문자 포함은 None.
   - `feed_host`: 피드 URL 의 호스트명(`_feed_host` 재사용 — 쿼리·경로·사용자 정보 제외). `_fetch_feed` 가 넘긴다.
3. **KB payload 추가 메타**(가산): `source_url`(= 유효한 link), `guid`, `feed_host` — 값이 있을 때만 키를 둔다. **포인트 ID(본문 해시)는 그대로**라 기존 항목과의 중복 판정이 바뀌지 않는다.
4. **응답에 `items` 추가**(두 모드 공통): 병합 뒤 선택된 `articles` 에서 만든 목록, 길이 ≤ `limit`. 항목: `{guid, link, title(≤400자), published_at(= metadata.date, 없으면 null), pub_date_raw, feed_host}` — 값이 없으면 null. 같은 응답에 `mode` 도 넣는다. **링크·제목을 로그에 남기지 않는다**(기존 `_log_feed_health` 규칙 유지).
5. **`peek` 모드**: 피드 수신·파싱·병합·`fresh`·`sources`·`date_unparsed` 계산은 동일하게 하되 **KB 컬렉션 조회·생성·임베딩·upsert 를 하지 않는다.** 응답은 `upserted: 0, skipped: 0` + 위 필드 + `items`. 모든 피드 실패(502) 규칙은 그대로.
6. **빈 결과**(`articles` 없음)의 응답에도 `items: []`·`mode` 를 넣는다.
7. **금지**: 링크로 HTTP 요청을 보내지 않는다(SSRF 방지 — 링크는 저장·반환만). 요청 본문으로 URL 을 받지 않는다(현행 유지).
8. **담당 경계**: `app/routes/market_context.py` 는 Developer. `app/config.py`·README·`docs/local-llm.md` 는 Leader(필요 시 Leader 가 갱신). 테스트(`tests/*`)는 Tester 가 작성 — Developer 는 단위 시험 픽스처만 협의.

**호출자에게 주는 주의 (StockInvest 쪽 구현 사양에 반영)**: `peek` 응답은 `upserted: 0` 이다. StockInvest T-106(뉴스 0건 감시)의 수집 채널이 이 값을 그대로 읽으면 **거짓 경고**가 난다 → 호출자는 `peek` 응답을 `recordNewsOutcome({channel:'fetch'})` 에 넘기지 않는다.

**시험 사양(Tester)**: ① `peek` 가 `kb.upsert_items`·`kb.create_collection`·임베딩을 호출하지 않음 ② `items` 형식·길이(≤limit)·`mode` ③ 링크 스킴 필터(`javascript:`·`data:`·`ftp:`·상대경로 제거, 512자 초과 제거) ④ guid 길이·제어문자 ⑤ link/guid 없는 피드 → null, 오류 아님 ⑥ ingest 모드 기존 응답 키 불변·payload 에 `source_url`/`guid`/`feed_host` 추가 ⑦ 같은 본문 포인트 ID 불변 ⑧ 기존 `tests/test_news_*.py` 전부 통과 ⑨ 모든 피드 실패 시 두 모드 모두 502.

## 배포·승인

- push = 공유 운영 서버(맥 M4 :8000) 자동배포. 배포 로그 `~/.local/webhook-deploy/logs/project_home-m4-api.log` 의 `>>> OK sha=<이번 커밋> port=8000` + `/health`·`/health/deep` + 소비 프로젝트 확인.
- 2026-10-28 사용자 지시 원문: "D2에 대해서 푸시진행해주고 …" (위 목표 절). 배포 스크립트의 pip 단계는 10-28 13:59 수정·검증(exit=0)됐다 → 이번 push 에서 수동 재시작 불필요(예상, 실제 확인).
- 의존성·환경변수 변경 없음 → 공유 런타임 변경 승인 항목 해당 없음.

## 판단 기록 (judge)

- [2026-10-28 18:1x] intake engine=rules → task_type=- / risk=R1 / developer_model=opus / next=assign | overrides=MD-judge-failed-opus,DM-no-ui | fallback=budget_window_closed | tokens=0 | demo=none/-
- [18:1x] **Leader override: R1 → R2.** 사유: M4 judge.md "프로젝트 맞춤"이 "클라이언트가 소비하는 응답 JSON 계약"을 확장·변경하는 task 를 R2 로 다루라고 정했고, 이 게이트웨이는 5개 이상 프로젝트가 의존하는 공유 인프라다(응답 필드는 가산 전용이라 위험은 낮지만 규칙을 따른다). → C2 에서 Codex 필수 후보, 호출 여부는 C2 judge 결과를 따른다.
- [2026-10-28 18:4x] codex_gate/C2 engine=rules → codex_required=true / mode=review / focus=none / budget=CX-limit-unknown-r2 / codex_switch=on | overrides=CX-r2-post-review | fallback=budget_window_closed | tokens=0 | 한도값 null(stale)이라 R2 만 개입 가능 — 이 task 는 R2 이므로 해당 → codex 호출

## Developer 기록

- [18:23] 구현 완료(격리 worktree `/home/brownjeon/.node-local/m4api-t009`, base `70e7a93`, 미커밋). 변경 파일 1개: `app/routes/market_context.py` (+75/−6). 새 환경변수·의존성 없음. `main.py`·`config.py`·`tests/` 손대지 않음.
- [18:23] 사양별 위치(worktree 기준 라인): ① 요청 `mode` L189 ② 정제 상수 L194~198 · `_clean_text_field` L327(strip·빈 값·상한 초과·제어문자 `\x00-\x1f\x7f-\x9f` → None, 자르지 않음) · `_clean_link` L337(스킴 http/https + 호스트 필수, `urlsplit` ValueError → None) · `_parse_rss(..., feed_host=None)` L352, link/guid 추출 L388~399(`<link>` 가 없거나 무효면 `<guid isPermaLink="true">` 로 대체) · `_fetch_feed` 가 `feed_host=_feed_host(url)` 전달 L470 ③ payload 가산 `source_url`·`guid`·`feed_host`(값 있을 때만) L388~399, 포인트 ID 경로(`kb.make_point_id(text)`) 불변 ④ `_article_item` L405(title ≤400자, 없는 값 null) · 응답 `items`·`mode` L625·L638·L672 ⑤ peek: L629 에서 KB 조회·생성·임베딩·upsert 전에 반환, 502(모든 피드 실패) 판정은 그보다 앞이라 두 모드 동일 ⑥ 빈 결과도 같은 분기에서 `items: []`·`mode` 포함(`date_unparsed`·`fresh` 는 계산값 = 0) ⑦ 링크로 요청 없음·로그에 링크/제목/guid 없음(기존 `_log_feed_health` 그대로). 부수: `_parse_rss` 의 미사용 변수 `ns` 제거.
- [18:23] 실행한 시험: (a) `python -m pytest tests/test_news_fetch.py tests/test_news_multi_feed.py tests/test_market_context.py -q` → **186 통과·4 실패** (b) 전체 `python -m pytest -q` → **586 통과·1 skip·4 실패**, 변경 전 base(`git stash`) 전체는 590 통과·1 skip. 실패 4건은 전부 응답 dict 를 `==` 로 통째 비교하는 기존 시험이고, `-vv` 차이는 "Left contains 2 more items: items, mode" 뿐(기존 키 값 차이 없음): `test_news_fetch.py::test_fetch_news_upserts_normalized_dates`[domestic·overseas], `test_news_fetch.py::test_fetch_news_empty_feed_has_date_unparsed_zero`, `test_news_multi_feed.py::test_empty_plus_failed_feed_is_200_with_keys`. → 사양 4(응답에 items·mode 추가)와 시험 사양 ⑧(기존 시험 전부 통과)이 문자 그대로는 양립 불가 — Leader 판단 필요(Tester 가 해당 단언을 `OLD_KEYS` 부분 비교 또는 새 키 포함으로 갱신하는 안 권고). (c) 임시 확인 스크립트 `/tmp/claude-1000/-home-brownjeon-NFS-homes-brownjeon-project/b8b8f031-34f7-4edc-8621-4a61edd4f906/scratchpad/m4-t009-dev-check.py`(+ 같은 폴더 `conftest.py` 가 `tests.conftest` 재사용) → **32 통과**: peek 이 kb meta/create/upsert/임베딩 0회·in-memory Qdrant 에 컬렉션 미생성(대조로 ingest 는 생성), peek/ingest items 동일, items 키 6개·≤limit·title 400자 절단(KB title 은 원문), link 필터 19케이스+512자 경계, guid 300/301자·탭 포함, permalink 대체 규칙, 기존 3인자 호출 호환, in-memory Qdrant payload 에 source_url·guid·feed_host·기존 키 보존, 링크 없는 같은 본문 재수집 시 포인트 ID 동일·건수 1, 두 모드 모두 502, 로그에 링크·제목·guid 없음, 링크 주소로 요청 없음(respx assert_all_mocked). (d) `py_compile` 통과. ruff/pyflakes 는 venv 에 없어 미실행.
- [18:23] 실행하지 못한 것: 운영 M4·실 피드·실 Qdrant/Ollama 시험(지시대로 안 함), 린터·타입체커. 남은 위험·질문: ① 위 기존 시험 4건 충돌(사양 모순) ② `isPermaLink` 속성이 **없는** guid 는 RSS 2.0 규격상 기본값이 permalink 이지만 사양 문구("`isPermaLink="true"`")대로 링크 대체에 쓰지 않음 — 넓힐지 Leader 결정 ③ `<link>` 가 있으나 무효(javascript: 등)일 때도 permalink guid 로 대체함(사양 "없으면"의 해석) ④ 링크 안의 공백은 제어문자가 아니라 허용됨(사양에 없음) ⑤ 기존과 별개 관찰: httpx 자체 INFO 로그가 피드 URL 전체(쿼리 포함)를 남긴다 — 이번 변경과 무관, 운영 로그 레벨에 따라 노출 여부 다름 [추측] ⑥ 재수집 시 payload 전체 교체 구조는 그대로라 `ingested_at`·출처 메타는 여전히 마지막 수집 값으로 덮인다 — 최초 관측 보존은 호출자 DB 가 맡는 설계(목표 절)와 일치.
- [18:25] Leader 결정 반영(같은 worktree, 미커밋, 누적 diff +78/−6 · 파일 1개). 결정 2: guid 링크 대체 조건을 `isPermaLink` 가 "false" 가 아니면(속성 없음·"true", 대소문자·앞뒤 공백 무시)으로 넓힘 — L392~395, 대체값은 여전히 `_clean_link` 통과 필수라 `tag:` 형은 탈락. 결정 3: 무효 `<link>` 일 때 guid 대체 유지(코드 변경 없음). 결정 4: `_WHITESPACE_RE = \s` L199, `_clean_link` L341 — strip 뒤 내부에 공백(스페이스·탭·NBSP·전각 공백 등 `\s`)이 있으면 None. 결정 1·5 는 코드 변경 없음(시험은 Tester, httpx INFO 로그는 관찰만).
- [18:25] 재실행: 임시 확인 스크립트 → **38 통과**(추가: isPermaLink 없는 http guid → 링크로 쓰임 / `tag:` guid → 탈락·guid 키는 유지 / `isPermaLink="false"` http guid → 대체 안 함 / 공백·탭·NBSP·전각 공백 포함 링크 → None / 앞뒤 공백은 strip / 공백 링크 + permalink guid → guid 대체 / 유효 link 가 guid 보다 우선 / `" TRUE "` 속성 / 공백 포함 guid 는 guid 로는 남되 링크 대체 불가). 뉴스 시험 3개 파일 → 186 통과·4 실패, 전체 → 586 통과·1 skip·4 실패. 실패 4건은 지난번과 같은 시험이고 `-vv` 상 4건 모두 "Left contains 2 more items"(items·mode)뿐, Differing/Right contains 0건 — 새 실패 없음. `py_compile` 통과.

## Reviewer 기록

- [18:33] 감사 범위·방법: worktree `/home/brownjeon/.node-local/m4api-t009`(base `70e7a93`, 미커밋) `git diff -- app/routes/market_context.py` +78/−6, 변경 파일은 이 1개뿐(`git diff --name-only` 확인 — `kb.py`·`auth.py`·`main.py`·`config.py`·`requirements*`·`tests/` diff 0). 운영 M4·Redis·Ollama·Qdrant 접속 없음(fakeredis·in-memory Qdrant·respx 만). 독립 재현용 스크래치 `scratchpad/rev-t009/test_rev_t009.py`(55건 전부 통과 — 첫 실행의 1건 실패는 공백이 든 내 입력의 기대값 오류였고 고쳐 재실행) + 기준선 `git archive HEAD` 사본 `scratchpad/rev-t009-base`. 코드 수정 없음.
- [18:33] **기존 시험 4건 실패 원인 독립 확인 — Developer 보고 일치.** (1) 3개 시험 파일 `186 passed·4 failed`(기준선 사본은 `190 passed` → 190=186+4, 새 실패 없음). (2) 4건을 `-vv` 로 직접 실행: 4건 모두 pytest dict 비교가 "Common items(기존 7키 전부 동일) + Left contains 2 more items: items, mode" 뿐이고 "Differing items"·"Right contains" 가 **0건**(grep 확인) — 기존 키 값이 달라진 곳 없음. (3) 별도로 4건의 입력(MIXED_RSS·빈 피드·빈 피드+404 피드)을 그대로 재현해 응답에서 `items`·`mode` 를 제거하고 원래 기대 dict 와 `==` 비교 → 4건 모두 통과, 응답 키 집합 = 기존 7키 + {items, mode} 정확히 일치. 전체 시험 `4 failed·586 passed·1 skipped`(Developer 보고와 일치). 결론: 사양 4(키 추가)에 따른 기대값 갱신 필요일 뿐 회귀 아님. [확실]
- [18:33] **하위 호환** — ingest 모드의 기존 7키(`upserted, skipped, collection, source_url, date_unparsed, sources, fresh`) 의미 불변. 빈 `articles` 에서 예전 하드코딩 `date_unparsed: 0`·`fresh: 0` 은 이제 계산값인데, 두 계산(`sum(...)`·`_count_fresh`)이 이미 `if not articles` 앞에서 계산되던 값이고 빈 목록이면 둘 다 0 → 동일(코드 순서 확인 + 위 4건 중 2건이 빈 응답으로 실측). 인증 `Depends(require_admin)` 유지(헤더 없음 403·틀린 토큰 거부, 두 모드 모두), `mode` 값은 Literal 이라 `"PEEK"`·`null` → 422, 생략 → ingest, 모르는 추가 키는 기존대로 무시. 소비자 확인: StockInvest `src/app/api/cron/news-fetch/route.ts` 는 `upserted`·`fresh` 만 읽어 새 키에 영향 없음, TheAdmin 은 `api-catalog.ts` 라벨뿐. `_parse_rss` 호출자는 `_fetch_feed` 하나(새 인자는 선택, 기존 3인자 호출 호환 실측). [확실]
- [18:33] **peek 모드** — 코드 경로: `if not articles or req.mode == "peek": return` 이 `kb.get_collection_meta`·`create_collection`·`upsert_items` 보다 앞이고, 모든 피드 실패 502 판정(`if not urls or len(errors)==len(urls)`)은 그보다 더 앞이라 두 모드 동일. 실측(진짜 `kb` 코드 + in-memory Qdrant + 임베딩 respx, 호출 카운터 래핑): peek → meta 0·create 0·upsert 0·embed 0, Ollama 임베딩 요청 0, Redis 키 집합 전후 동일, Qdrant 컬렉션 0개 유지. 대조군 ingest → create 1·upsert 1·embed ≥2·컬렉션 생성 확인(대조군이 의미 있음). peek 과 ingest 의 `items` 동일. 전부 실패 피드(500·ConnectError)는 두 모드 모두 같은 502 본문. [확실]
- [18:33] **링크·GUID 정제** — `_clean_link`/`_clean_text_field` 를 41케이스로 직접 실행: `javascript:`(대소문자 변형 포함)·`data:`·`file:`·`ftp:`·`mailto:`·`//host`·스킴 없음·상대경로·`http://`·`https:///path`·`http:host`·`http:/host`·`https://@/`·`https://:80/`·공백/탭/개행/NUL/DEL/C1(U+0085)/NBSP/전각 공백 포함·`http://[::1`(urlsplit ValueError)·빈 값·None → 모두 None. 512자 정확히 통과·513자 None·10만자 None(길이 검사가 정규식보다 앞 — 2MB link+guid 입력도 7.7ms), guid 300 통과·301 None·탭/NUL/C1 None. RSS 형태 16종(CDATA·엔티티·`<link/>`·빈 link·link 안의 자식 요소·`<link>` 2개(첫 번째 사용)·`atom:link`(네임스페이스라 무시)·`isPermaLink` 없음/true/false·`tag:` guid·301자 guid)이 사양과 Leader 결정 2·3·4 대로 동작, 키는 값이 있을 때만 존재. **SSRF**: 링크로 HTTP 요청을 보내는 코드 없음(`market_context.py` 의 `http.get` 은 `_fetch_feed` 의 설정 URL 하나뿐 — grep) — respx `assert_all_mocked` 로 `169.254.169.254` 링크를 담은 피드를 받아도 요청 URL 이 피드 URL 1개뿐임을 실측. **로그**: 앱 전체 `logger.*` 호출 grep(app/ 전체) — 뉴스 관련은 `market_context.py:508-513` 의 host/market/code/exc 타입뿐, `app/errors.py:_log` 는 라우트 경로·예외 타입, `metering.py` 는 본문을 읽지 않음. 비밀 마커 제목·링크·guid 를 가진 피드를 peek·ingest 로 DEBUG 레벨 caplog 로 받아 마커가 0회 노출됨을 실측. [확실]
- [18:33] **응답 크기·성능** — 제목 600자·link 480자·guid 298자로 꽉 채운 150건 피드, limit 100 → `items` 정확히 100건·제목 ≤400자·키 6개 고정·응답 134,809바이트(상한 추정 약 150KB 안), limit 5 → 5건. 파싱 오버헤드: 200항목 `_parse_rss` 2.6ms/회(피드 4개 ≈10ms, 임베딩 평균 0.07초×20건 대비 무시 가능). 정제는 항목당 정규식 2개+urlsplit 1회. [확실]
- [18:33] **KB payload 가산** — 포인트 ID `kb.make_point_id(text)` 불변(경로 diff 0줄)이고 실측으로 확인: 저장된 포인트 ID = `make_point_id("제목1. 본문1")`, payload `metadata` 에 `source_url`·`guid`·`feed_host` + 기존 키(`source, title, market, date, pub_date_raw, ingested_at`) 보존. 임베딩 대상은 `text` 뿐이라 벡터 불변. 같은 본문을 링크·guid 만 바꿔 재수집 → 같은 ID·1건, payload 전체 교체(`ingested_at`·`source_url` 이 마지막 값으로 덮임 — 실측 `ingested_at` 변경 True). **알려진 한계 확인**: 이 task 설계상 호출자(StockInvest)가 peek 의 `items` 로 최초 관측을 자기 DB 에 보존하는 구조이므로 결함 아님. 검색: `date` 범위 필터(범위 안 1건·범위 밖 0건)·`feed_host` 정확 일치 필터 모두 정상. 새 키가 LLM 프롬프트에 들어가는지 확인: `get_market_context` 는 `title`·`text` 만, `chat.py` RAG 는 `text` 만 사용(둘 다 `metadata` 전체를 덤프하지 않음) → 프롬프트 토큰·주입면 증가 없음. `/v1/kb/search` 응답 `metadata` 에는 새 키가 그대로 노출(가산). [확실]
- [18:33] **M4 체크리스트** — `require_admin` 유지 ✓ / Ollama 직접 호출 없음(`ollama_client`·`kb` 경유만, 이번 diff 에 httpx→Ollama 없음) ✓ / Redis 키 규약 영향 없음(peek 는 Redis 접근 0, ingest 는 기존 `kbcoll:*` 경로) ✓ / 모델 파라미터 하드코딩 없음(모델명 `bge-m3` 문자열은 기존 줄 그대로) ✓ / API 키·헤더 로그 노출 없음 ✓ / 프롬프트 인라인 추가 없음 ✓. **배포 관점**: 새 의존성·환경변수·경로 가정·파일 쓰기 없음(`requirements*`·`config.py`·`.env.example` diff 0, import 는 기존 `re`·`urlsplit`·`Literal` 재사용), 헬스 엔드포인트 무관, 롤백 시 이미 저장된 payload 의 추가 키는 옛 코드가 무시(가산). 공유 게이트웨이 응답 계약은 **가산 전용**(위 하위 호환 소비자 확인). [확실]
- [18:33] **사양 밖 변경 `_parse_rss` 의 미사용 변수 `ns` 삭제** — 기준선 `git show HEAD:app/routes/market_context.py` 에서 `ns` 는 정의 1곳(`ns: dict[str,str] = {}`)뿐 읽는 곳 없음 → 삭제는 동작 무영향, 무해. [확실]
- [18:33] 발견 사항(전부 LOW, 차단 사유 아님): **LOW-1** 이름 겹침 — 응답 최상위 `source_url` 은 *첫 피드 URL*(task-007/008 계약, 불변), KB payload·`/v1/kb/search` 의 `metadata.source_url` 은 *기사 링크*(신규). 사양이 고정한 이름이라 코드 결함은 아니나 소비자가 둘을 혼동할 수 있음 → 문서(Leader 소유 `docs/local-llm.md`/README, 현재 둘 다 이 응답을 서술하지 않음)나 호출자 사양에 한 줄 명시 권고. **LOW-2** 유니코드 서식 문자 미차단 — `_CONTROL_CHAR_RE` 는 C0·DEL·C1 만이라 제로폭(U+200B)·bidi 덮어쓰기(U+202E) 가 link/guid 에, U+2028 이 guid 에 통과(실측; link 의 U+2028 은 `\s` 로 걸림). 적대적 피드가 호출자 UI·텔레그램 문구에서 표시를 속이는 데 쓸 수 있는 정도라 가능성 낮음 → 선택 보강(`[​-‏ -‮⁠-⁤﻿]` 추가) 또는 호출자 측 표시 정제. **LOW-3** 링크 내용 통과(저장·반환 전용이라 게이트웨이엔 영향 없음, 소비자 책임으로 명시 필요) — 내부 주소(`http://169.254.169.254/…`)·사용자 정보(`http://user:pw@host`)·범위 밖 포트(`:99999`)·`%0d%0a` 가 들어간 링크도 http/https+호스트만 있으면 통과(실측). 호출자가 링크를 열거나 요청하거나 텔레그램에 그대로 싣기 전 자체 검증해야 함. INFO(미집계) 두 가지: ① `items` 에는 KB 포인트 ID 와 맞출 수 있는 키가 없다 — guid·link 둘 다 없는 피드는 호출자가 제목+발행시각으로만 중복 판정해야 함(범위 밖 개선, 필요하면 후속). ② Developer 관찰대로 httpx 자체 INFO 로그가 피드 URL 전체(쿼리 포함)를 남기는 것은 이번 변경과 무관한 기존 동작(링크는 요청하지 않으므로 기사 링크는 해당 없음).
- [18:33] Tester 인계 전제: ① 기존 시험 4건(`test_news_fetch.py` 3건·`test_news_multi_feed.py` 1건)은 Leader 결정 1 대로 기대 dict 에 `items`·`mode` 를 **정확한 값으로** 넣어 고치기 — 지금 worktree 는 이 4건 때문에 시험이 빨갛다, 고치기 전엔 커밋·push 금지(push=운영 배포). ② 신규 시험 사양 ①~⑨ 은 아직 repo 에 없다(스크래치 55건은 참고용 — "관찰" 표시한 통과 케이스(`user:pw@`·`:99999`·U+200B/U+202E 통과)를 단언으로 굳히지 말 것). ③ `peek` 경로 시험은 `kb` 함수 호출 카운터 방식(스크래치 `test_peek_touches_nothing_with_real_kb`)이 가장 강한 증거다.
- [18:33] 검토하지 못한 범위: 운영 M4 에서의 실 피드(CNBC·MarketWatch·Bloomberg·Yahoo·YNA) 응답 형태 — 실제 `<link>`/`<guid>` 가 비어 있거나 `isPermaLink` 가 어떤 값인지 실측 못 함(시험은 합성 RSS) → 배포 후 peek 1회로 `items[].link`·`guid` null 비율 확인 권고(Deployer/Tester). M4 의 Python 버전별 `urlsplit` 차이(이 시험 환경 3.10.12). ruff/pyflakes 미설치로 린터 미실행(`py_compile`·전체 시험은 통과). 메인 트리·다른 파일·README·docs 는 감사 대상 아님.
- [18:33] **최종 판정: PASS (scope: app/routes/market_context.py)**

## Codex 검토

### [2026-10-28 18:37] C2 review focus=none — done
- judge 판정: judge-result@2 (C2, codex_required=true, rule CX-r2-post-review, budget CX-limit-unknown-r2, 호출 차수 1/4) / 호출 차수: 1/4
- 대상: repo=/home/brownjeon/.node-local/m4api-t009 base=70e7a93(HEAD_fallback) snapshot=ff6b932(base_ref 없음 — task 파일이 이 worktree 에 없어 HEAD 기준. 변경은 미커밋 작업 트리이므로 검토에서 빠진 커밋은 없음)
- 지적 0건 (Codex 요약: peek 는 KB 조회·생성·임베딩·upsert 이전에 반환, 모든 피드 실패 판정은 모드 분기 이전, link·guid 는 같은 정제 경로 통과, javascript 등 비 HTTP(S) link 는 link/source_url 로 나가지 않음, ingest 기존 필드 타입·계산 유지)
- 검토하지 못한 범위: (1) 인계에 명시된 task-009 파일이 스냅샷에 없어 원문 요구사항을 직접 대조하지 못함 (2) 읽기 전용 조건으로 pytest 미실행 — 정적 경로 분석만
- 상태: 래퍼 status=done, exit_code 0, duration 49s
- 원본: /home/brownjeon/NFS/homes/brownjeon/project/.claude/state/codex-review/runs/20261028T093709Z-task-009-C2/raw.txt

## Tester 기록

- [18:42] 작업 위치: worktree `/home/brownjeon/.node-local/m4api-t009`(base `70e7a93`, 미커밋). 코드(`app/`)는 손대지 않음. 메인 트리 코드·시험 무변경.
- [18:42] **A. 기존 시험 4건 기대값 갱신**(Leader 결정 1 — 부분 비교 아닌 `==` 유지): `test_news_fetch.py::test_fetch_news_upserts_normalized_dates`[domestic·overseas]에 `mode:"ingest"` 와 `items` 4건을 정확한 값으로 추가(link·guid 는 MIXED_RSS 에 없어 null, feed_host 는 domestic `www.yna.co.kr`·overseas `www.cnbc.com`), `::test_fetch_news_empty_feed_has_date_unparsed_zero` 와 `test_news_multi_feed.py::test_empty_plus_failed_feed_is_200_with_keys` 에 `mode:"ingest"`·`items:[]` 추가. 기존 키 값은 한 글자도 바꾸지 않음.
- [18:42] **B. 신규 `tests/test_news_items_peek.py` 41건**(parametrize 포함): ①(peek 호출 카운터 0 + ingest 대조군) ②(키 6개·limit·title 400자·peek=ingest items) ③(스킴 11종·512/513 경계·공백 4종·strip) ④(300/301 경계·제어문자 3종) ⑤(link·guid 없음 → null, 200) ⑥(기존 7키 불변·payload 가산 키 값 있을 때만) ⑦(포인트 ID = `make_point_id`, 링크만 바뀐 재수집 1포인트) ⑧(Leader 결정 2·3·4 여섯 케이스) ⑨(두 모드 502 동일 본문) + 추가(mode `PEEK`·null → 422, 토큰 없음 403 두 모드, 로그에 링크·제목·guid 미노출 — `news feed stale` 줄이 실제로 찍힌 것을 함께 확인, 링크 주소로 요청 없음). Reviewer '관찰' 입력(`user:pw@`·`:99999`·U+200B/U+202E)은 단언하지 않음. 임시 파일 없음.
- [18:42] **C. 실행 결과**(`/home/brownjeon/.node-local/m4api-venv/bin/python -m pytest`): 뉴스 3파일 `222 passed` · 전체 `631 passed · 1 skipped · 1 warning`(기준선 590+신규 41 = 631 — 실패 0). `py_compile` 3파일 통과. ruff·pyflakes 는 venv 에 없어 **린터 미실행**.
- [18:42] **신규 시험 비-공허 증거**: `test_news_items_peek.py:134` `assert kb_counters == {"meta": 0, "create": 0, "upsert": 0, "embed": 0}` 와 `:141` `assert kb_counters["create"] == 1 and kb_counters["upsert"] == 1`(같은 피드 ingest 대조군에서 카운터가 실제로 오름), `:289` `assert ids_seen == [[expected_id], [expected_id]]`(`expected_id = kb.make_point_id("제목A. 본문A")`), `:340` `assert details["ingest"] == details["peek"]`, `:387` `assert external == ["feed.test"]`(링크 주소 요청 없음). 구현을 바꿔 보는 변이 시험은 코드 수정 금지라 수행하지 않음.
- [18:42] **Tester 판정: PASS** (범위: 기존 4건 기대값 갱신 + 신규 41건, 실패 0). 단 아래 NOT_VERIFIED 는 미검증으로 남김.
- [18:42] NOT_VERIFIED: (1) ruff·pyflakes·mypy 미실행(venv 미설치) (2) 운영 M4·실 피드(CNBC·MarketWatch·Bloomberg·Yahoo·YNA) 응답 형태 — 합성 RSS 만 사용, 배포 후 peek 1회로 `items[].link`·`guid` null 비율 확인 필요 (3) 링크 내 `user:pw@`·`:99999`·U+200B/U+202E 통과는 문서화된 한계로 단언하지 않음(호출자 측 검증 책임) (4) Qdrant 실 서버·Ollama 실 임베딩 미사용(in-memory·respx) (5) Codex 검토 재실행 없음(C2 기록 그대로) (6) 로그 레벨별 httpx INFO 의 피드 URL 노출은 이번 변경과 무관해 시험 범위 밖.

## Deployer 기록

사용자 승인 원문 (2026-10-28 18:1x): "D2에 대해서 푸시진행해주고 나머지는 권고안대로 진행해줘." — 승인 범위는 아래 커밋 2개뿐.

| 시각 | 커밋 | 포함 작업 | webhook 결과 | /health | 결과 | 비고 |
|------|------|-----------|-------------|---------|------|------|
| 2026-10-28 09:46 (webhook 로그 기록 시각 `09:46:45`~`09:46:56`, 시간대 미확인) | `0e3b0d0` (push 범위 `3f3ae62..0e3b0d0`, 커밋 2개) | task-009 (`0e3b0d0`), task-008 문서 (`70e7a93`, 문서 전용) | `>>> OK sha=0e3b0d08b5736527b43039f4f4a118489697ce83 port=8000` (sha 일치) | 200 `{"status":"ok"}` | ✅ ok (`deploy_status=ok`) | 사용자 승인 후 push. `/health/deep` = `{"ollama":true,"redis":true,"qdrant":true}`. uvicorn 포트 8000 프로세스 1개(pid 62402). 소비 프로젝트 `peek` 실호출·기능 확인은 Leader 몫(미수행). |

- push 직전 webhook 마지막 OK: `>>> OK sha=3f3ae62db376abceb69e9dcd5d52eed6f75c3b36 port=8000` (04:59:41, 이전 배포 — 이번 판정에 쓰지 않음).
- 이번 push 로그 판정: `START sha=0e3b0d0` → `Install Python deps` → `OK sha=0e3b0d0…` → `END exit=0`. 실패 표식 없음.
- `git fetch` 시 Synology `@eaDir` ref 오류(`failed to store: -25308`)는 로그에 나왔으나 push 와 무관 — 건드리지 않음.
- NOT_VERIFIED: 소비 프로젝트 기능 확인, 운영 M4 의 `peek` 실호출, `/v1/chat`·KB 검색 실호출(이번 배포 범위는 뉴스 수집 응답 확장이라 Deployer 확인 항목 밖으로 두고 Leader 가 판단).

## Leader 기록

- [18:1x] 접수. 역할 문서(10-28 17:52~17:55 갱신분)·CLAUDE.md 재독 후 시작. 로컬 미푸시 커밋 `70e7a93`(task-008 문서)이 있고 작업 트리에 다른 세션의 `.claude/agents/*`·`.codex/agents/*` 수정이 있다 — 스테이징하지 않는다.
- [18:1x] 임베딩 속도 실측(읽기 전용 `/v1/embed`): 24회 평균 0.07초·최대 0.86초 → limit 100 이어도 순차 임베딩 약 7초(최악 86초). 호출자 요청 제한 60초 대비 평균 여유 충분, 최악은 재시도로 흡수 — 호출자 쪽 `NEWS_FETCH_LIMIT` 상향의 근거.
- [18:3x] **Developer 사양 질문 4건 결정 (Leader 결정 — 사용자 승인 사항 아님, 사용자 지시 "권고안대로" 범위의 구현 세부)**: ① 기존 시험 4건(`test_news_fetch.py` 3건·`test_news_multi_feed.py` 1건)이 응답 dict 전체를 `==` 로 비교해 `items`·`mode` 추가에 실패 — 사양 모순이 아니라 가산 변경에 따른 기대값 갱신이다. **Tester 가 기대 dict 에 새 키를 정확한 값으로 포함**하도록 고친다(부분 비교로 느슨하게 하지 않음). ② `isPermaLink` 없는 guid 는 RSS 2.0 규격대로 permalink 로 본다 — 단 대체값도 `_clean_link` 검사 통과 필수. ③ 무효한 `<link>` 일 때도 permalink guid 로 대체("유효한 링크가 없으면") 수용. ④ 링크 안 공백은 무효(None). ⑤ httpx INFO 로그의 피드 URL 전체 노출은 범위 밖 관찰사항(피드 URL 은 공개 설정값)으로만 기록.
- [18:3x] 근거 기록(4D Discernment): Developer 보고의 "기존 시험 4건 실패, 차이는 `items`·`mode` 추가뿐"은 Developer 가 `-vv` 로 직접 확인한 것이며 Leader 가 재실행해 확인하지는 않았다 — Reviewer·Tester 단계에서 독립 재확인한다.
- [18:4x] **Reviewer PASS(치명·높음·중간 0, 낮음 3) 후 Leader 처리 결정** (사용자 승인 사항 아님, "권고안대로" 범위의 구현 세부 판단): ① `source_url` 이름 이중 의미 → 코드 변경 없이 `docs/local-llm.md §9.8` 에 구분을 명시(문서화 완료). ② 유니코드 서식 문자(U+200B~200F·2028~202E·2060~2064·FEFF) 미필터 → **M4 코드는 바꾸지 않는다**(바꾸면 Reviewer 재순환이고 위험은 낮음: M4 는 링크를 요청하지 않고 표시는 소비자 몫). 대신 호출자(StockInvest T-116 검증기)에 같은 거부 규칙과 "링크는 신뢰할 수 없는 데이터"를 사양으로 넣었다. ③ 링크 내용(내부 주소·사용자 정보·범위 밖 포트) 비검증 → 같은 이유로 M4 변경 없음, 호출자 사양에 명시. 3건 모두 `docs/local-llm.md §9.8` 의 "호출자 주의" 로 문서화.
- [18:4x] `docs/local-llm.md` §9.8 신규(뉴스 수집 계약 — `mode`·`items`·`source_url` 이름 주의·호출자 주의)와 변경 이력 1행 추가(Leader 소유 문서, 메인 트리). README 에는 뉴스 수집 항목이 원래 없어 손대지 않았다.
- [18:5x] **Codex C2 결과(지적 0건, status=done, 호출 1/4) 처리**: 채택·오탐 판정할 지적이 없어 Developer 재수정·Reviewer 재순환은 없다. Reviewer 의 독립 PASS 는 Codex 결과와 무관하게 유지된다. 4D Discernment: Codex 가 밝힌 **검토하지 못한 범위**(task 파일이 스냅샷에 없어 원문 요구사항 대조 불가, pytest 미실행 — 정적 분석만)를 "전체 검증 통과"로 확대하지 않는다 — 요구사항 대조는 Reviewer(task 파일 직접 대조)가, 실행 검증은 Tester 가 맡는다. `base_source=HEAD_fallback` 은 worktree 에 task 파일이 없어서이며 변경이 미커밋 작업 트리라 빠진 커밋은 없다.
- [18:5x] Tester(Haiku) 배정: 기존 4건 기대값 갱신(엄격 `==` 유지) + `tests/test_news_items_peek.py` 신규. 실행 결과를 받으면 Leader 가 직접 시험 재실행과 간단한 변이 확인(peek 분기를 깨 보기)으로 독립 확인한다.
- [18:5x] **Tester PASS 독립 확인(Leader)**: worktree 전체 pytest 재실행 631 passed·1 skipped·실패 0(Tester 보고와 일치). 구현 변이 6종(peek 분기 제거·링크 스킴 검사 제거·링크 공백 검사 제거·`isPermaLink=false` 대체 허용·guid 상한 확대·제목 절단 제거)을 일회용 복사본에 각각 주입해 시험이 모두 실패함을 확인 — 시험이 빈 단언이 아니다. 메인 트리 반영 후 4개 파일 sha256 일치 확인, 커밋 `0e3b0d0`(명시 경로 7개).
- [18:5x] **배포 후 독립 확인(Leader, 18:4x~18:5x)**: webhook 로그 `>>> OK sha=0e3b0d08… port=8000`(이번 커밋과 일치)·`/health` ok·`/health/deep` ollama/redis/qdrant 모두 true. **운영 `peek` 실호출**(읽기 전용, 관리자 토큰 미출력): 국내 100건·해외 80건(CNBC 30·MarketWatch 10·Bloomberg 20·Yahoo 20) 모두 link/guid/published_at/title null 0건, `mode=peek`·`upserted=0`·기존 7키 유지, 0.1~0.5초. 소비 경로 확인: KB 검색(StockInvest 가 쓰는 `news.kr_market` 검색)이 배포 전과 같은 결과. 확인하지 못한 것: 실제 `ingest` 1회의 payload 에 새 메타가 저장되는지(운영 KB 쓰기라 일부러 하지 않음 — 내일 06:00 정기 수집 뒤 읽기로 확인), `/v1/chat` 등 다른 라우트.
- [2026-10-29 06:27] **운영 첫 06시 수집에서 새 메타 저장 확인(읽기 전용 search 호출만)** — 정상. M4 `news.kr_market` 에서 `date>=2026-10-27` 최신 20건 전부 `ingested_at=2026-10-28T21:01:31Z`(= 06:01:31 KST 정기 수집) 이고 `source_url`·`guid`·`feed_host` 3/3 · `news.us_market` 06:00 수집분(`ingested_at=2026-10-28T21:00:25Z`) 3/3, 반면 task-009 배포 전(10-28 13:28 KST 검증 수집, `ingested_at=…T04:28Z`) 항목은 0/3 — 새 메타는 수집 시점부터만 붙는다는 기대와 일치. 앱 쪽: 해외 `upserted=78 attempt=1`·국내 `upserted=100 attempt=1`, 같은 응답의 `items` 가 StockInvest `ci_raw_item` 에 175행 저장(T-116). **확인하지 못한 것**: 오래된 KB 항목에 메타를 소급 채우는 일은 하지 않음(설계상 없음) · KB 재적재 시 `ingested_at` 덮어쓰기 영향은 StockInvest 쪽 최초 관측 캡처가 보완.

## 최종 요약

### [task-009] M4 뉴스 수집 응답에 기사 메타(링크·GUID·발행시각·피드) 추가 + 저장 없는 조회(peek) 모드

- **상태**: 완료·운영 반영됨(2026-10-28 18:4x).
- **무엇이 바뀌었나**: `POST /v1/news/fetch` 가 기사별 `items`(링크·GUID·제목·발행시각·피드 호스트)와 `mode` 를 돌려주고, KB 에 저장하는 메타에 출처 링크·GUID·피드 호스트가 더해진다. `mode: "peek"` 은 KB 에 아무것도 쓰지 않고 피드만 읽어 같은 정보를 돌려준다. 기존 응답 키 7개와 포인트 ID 규칙은 그대로다(하위 호환). 목적은 StockInvest 가 "기사를 언제 처음 봤는가"를 자기 DB 에 영구 보존하게 하는 것이다(M4 는 같은 본문을 다시 적재하면 최초 관측 시각을 덮어쓰기 때문).
- **배포**: 커밋 `0e3b0d0` + 문서 `70e7a93`, 2026-10-28 18:46 KST(webhook 로그 09:46 UTC), 사용자 승인("D2에 대해서 푸시진행해주고 …") 후 push → 자동배포, 결과 `>>> OK … port=8000`. 같은 배포에 실린 다른 작업: task-008 문서 전용 커밋. 의존성·환경변수 변경 없음.
- **영향받는 소비 프로젝트**: 응답은 가산 전용이라 StockInvest·VoiceVault 등 기존 호출에 영향 없음. 확인함: StockInvest 가 쓰는 KB 검색이 배포 전과 같은 결과. **주의**: `peek` 응답의 `upserted: 0` 을 StockInvest T-106(뉴스 0건 감시)에 넘기면 거짓 경고가 나므로 StockInvest T-116 에서 막는다.
- **AI 가 검증한 것**: Reviewer PASS(낮음 3건, 모두 호출자 처리로 합의) · Codex C2 지적 0건(정적 검토 — task 파일 대조·pytest 실행은 못 함) · Tester 631 passed(기준 590 + 신규 41) 후 Leader 가 재실행·변이 6종으로 독립 확인 · 배포 후 운영 `peek` 실호출(국내 100건·해외 80건, link/guid 누락 0). **못 한 것**: 실제 `ingest` 의 payload 저장 확인(내일 06:00 이후 읽기로 확인 예정), 린터(ruff 미설치).
- **👉 사용자가 확인할 것**: 없음(사용자 화면 변화 없음). AI 가 내일 06:00 정기 수집 뒤 KB payload 에 `source_url`·`guid`·`feed_host` 가 붙었는지 읽기 전용으로 확인한다.
- **👉 사용자가 결정할 것**: 없음.
- **남은 일**: StockInvest T-115(국내 15:30 수집·건수 100)·T-116(앱 쪽 캡처)이 이 응답을 쓴다. 유니코드 서식 문자·링크 내부주소 거부는 M4 가 아니라 T-116 검증기가 맡는다(`docs/local-llm.md §9.8` 에 명시).
- **이슈·위험**: 같은 본문을 다시 수집하면 KB payload 전체(`ingested_at` 포함)가 교체되는 구조는 그대로다 — 최초 관측 증거는 StockInvest DB 가 보존한다. httpx 가 피드 URL 전체를 INFO 로그로 남기는 기존 동작(피드 URL 은 공개 설정값, 이번 범위 밖).
