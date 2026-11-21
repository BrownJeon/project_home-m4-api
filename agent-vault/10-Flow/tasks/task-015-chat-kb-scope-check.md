---
task_id: task-015
title: /v1/chat 의 kb_collections 에 키 allowed_collections 범위 검사 — analyze 와 같은 forbidden 표시
status: done
base_ref: ce7588f
risk_level: R2
roles_involved: [leader, developer, reviewer, tester, judge, deployer]
related_tasks: [task-014]
tags:
  - type/task
  - domain/api
  - domain/kb
  - domain/security
  - domain/deploy
aliases:
  - chat KB 범위 검사
  - kb_collections scope
execution_context:
  schema_version: 1
  origin_tool: claude
  current_tool: claude
  current_procedure: claude_standard
  current_scope: "task-015 전체 — Leader(메인 세션 claude, TheSecondBrain 세션이 띄운 하위 세션이 home-m4-api 에서 작업) 가 영향 조사 → judge intake·C1 → developer(메인 세션) → reviewer → tester → 사전 고지 뒤 push 배포 → 운영 확인"
  last_event_id: exec-001
roadmap: none
created: 2026-11-21
updated: 2026-11-21
---

# task-015 — /v1/chat 의 kb_collections 범위 검사

## 실행 도구·절차 이력

| 이벤트 ID | 시각(KST) | 사건 | 이전 → 현재 담당 / 절차 | 범위·남은 일 | 근거 |
|---|---|---|---|---|---|
| exec-001 | 2026-11-21 10:26 | 이력서 작성·착수(주 작업 인수) | 없음 → claude / claude_standard | Leader = TheSecondBrain 세션(`local_3be86c69…`)이 띄운 하위 세션(M2). 영향 조사 → 수정 → reviewer → tester → 배포. | TheSecondBrain 세션 위임(task-014 「발견한 기존 결함」 후속) + 지시문 「깨지는 소비처가 없으면 사전 고지 뒤 배포」 |

## 목표

`/v1/chat` 은 요청의 `kb_collections`(와 `CHAT_KB_AUTO_AUGMENT` 기본 컬렉션)를 호출 키의 `allowed_collections` 로 검사하지 않는다(`app/routes/chat.py` `chat()` → `_gather_kb_context_for_chat`). 그래서 범위가 좁은 키도 다른 프로젝트 KB 컬렉션의 **본문**을 채팅 문맥으로 끌어와 모델 답에 섞어 받을 수 있다. 같은 일을 하는 analyze(`app/routes/analyze.py` `_gather_kb_context`)는 검사하고 범위 밖은 `kb_used` 에 `error:"forbidden"` 으로 표시한다. 같은 규칙으로 맞춘다. 발견: [[task-014-kb-scoped-manage-store-text]] 「발견한 기존 결함」.

## 범위

- `/v1/chat` 의 명시 `kb_collections` 와 auto_augment 기본 컬렉션 모두 검색 전에 키 범위 검사. 범위 밖 → `kb_used` 에 `{"collection","hit_count":0,"error":"forbidden"}`, 검색·주입 안 함, 채팅은 계속(200).
- 회귀 시험, `docs/local-llm.md` §11 갱신.
- **범위 아님**: analyze 의 `allowed_scopes or ["*"]`(None 이면 전체 허용) 기본값 정리, 키별 라우트 범위, `/v1/kb/collections` 무키 4xx 반복(아래 관찰).

## 영향 조사 (2026-11-21 10:14~10:25, 읽기 전용)

방법과 한계를 먼저 적는다.

| 자료 | 무엇을 봤나 | 한계 |
|---|---|---|
| M4 Redis 키 목록 | M2→`home_ubuntu`→M4 SSH, 운영 클론(`fcebffb`) venv 로 `apikey:index` 의 키별 `key_id`(해시 12자)·project·`allowed_collections`·disabled·manage 만 출력. 키 원문·미리보기 출력 없음 | — |
| M4 Redis 계량 `metr:<날짜>` | 2026-10-10~2026-11-21(43일)의 키별·라우트별 호출 수 | 계량은 task-006(10-10) 이후만. 그 전 호출의 키는 알 수 없다. 요청 본문(`kb_collections` 값)은 기록하지 않는다 |
| M4 접근 로그 `~/ai-api-local-logs/stdout.log` | `POST /v1/chat` 445줄 | 출발 IP 가 전부 우분투 공인 IP(프록시 경유)이고 시각·키·본문이 없어 호출자 구분 불가 → 계량으로 대신함 |
| 운영 설정 | 앱 설정 객체로 `chat_kb_auto_augment` 불리언과 기본 컬렉션 **개수**만 출력(`.env` 파일은 열지 않음) | — |
| 소비 프로젝트 소스 | TheCareerMng·StockInvest·TheMeal·VoiceVault·TradingInvest·bjj-trainning(`backend`·`web/src`) 에서 `kb_collections`·`/v1/chat` 검색, HOME-SERVER_CONFIG 문서 | n8n 워크플로 정의는 저장소에 없다(n8n DB) — 계량으로 대신함 |

**결과**

- 운영 `CHAT_KB_AUTO_AUGMENT` = **false**, 기본 컬렉션 0개 → 자동 주입 경로는 운영에서 영향 0.
- 범위가 좁은 활성 키 6개: n8n ×2(`news.*`) · thecareer(`kb.thecareer`) · thesecondbrain-kb-dev(`secondbrain.dev.*`) · thesecondbrain-kb-prod(`secondbrain.prod.*`) · thesecondbrain-ocr(`ocr-only-no-kb`). 나머지 활성 키(bjj·kb-test×2·stockinvest·themeal·tradinginvest×2·voicevault)는 `*` 라 이번 검사로 **바뀌는 것이 없다**.
- 43일 `/v1/chat` 호출: stockinvest(`*`) 2xx 99·5xx 9 · tradinginvest(`*`) 3 · themeal(`*`) 2 · **thecareer(`kb.thecareer`) 1(2026-10-19)** · 무키 4xx 1. 범위가 좁은 키 중 chat 을 부른 것은 thecareer 1건뿐이고 n8n·thesecondbrain 키는 0건.
- thecareer: `TheCareerMng/src/lib/m4-client.ts` 가 `KB_COLLECTION = process.env.M4_KB_COLLECTION ?? 'kb.thecareer'` 하나를 chat(`refine-summary`·`tailor-cover` 의 `kb_collections: [KB_COLLECTION]`)과 `/v1/kb/{c}/upsert`·`/search` 에 같이 쓴다. upsert·search 라우트는 이미 범위를 검사(`assert_collection_scope`, 밖이면 403)하는데 같은 키의 upsert·search 가 2xx 였다 → 그 상수는 범위 안 → chat 도 그대로 통과한다(추론, 확신 높음).
- VoiceVault 는 이 결함을 알고 일부러 `kb_collections` 를 쓰지 않는다(`VoiceVault/src/lib/ai/kbClient.ts`·`llmClient.ts` 주석). TheMeal 도 쓰지 않는다(`llmClient.ts` 주석). StockInvest·TradingInvest 의 chat 클라이언트는 `kb_collections` 를 넣지 않는다(검색 0건). bjj 소스에 `/v1/chat` 사용 없음.
- **결론: 범위 검사를 넣어도 깨지는 호출은 확인되지 않았다.** 지시문에 따라 사전 고지 뒤 배포한다.
- 관찰(범위 밖, 후속 후보): 계량에 무키 `POST /v1/kb/collections` 4xx 가 532건(10-12~11-21, 매일). 관리자 토큰 없이 컬렉션 생성을 반복하는 호출자가 있다 — 이번 수정과 무관, 원인 미조사.

## judge

- intake(2026-11-21 10:23, `dev-rules@0.5.0`, engine jev): `local_fix` · 복잡도 1.54 · **R2** · developer **opus** · roles developer·reviewer·qa · demo `none`(DM-no-ui) · next `assign`.
- C1 codex_gate: `codex_required=false`(`CX-limit-unknown-r2`, 호출 0/4, 스위치 on).

## 설계 (Leader 확정)

| 항목 | 결정 | 이유 |
|---|---|---|
| 검사 위치 | `_gather_kb_context_for_chat` 안, 컬렉션마다 검색 **전에** `store.collection_in_scope` | analyze 와 같은 함수·같은 순서. 범위 밖 컬렉션은 Qdrant·Ollama 호출 자체를 하지 않는다 |
| 범위 밖 표시 | `{"collection": c, "hit_count": 0, "error": "forbidden"}`, 채팅은 200 으로 계속 | analyze 와 같은 응답 계약. 403 으로 막으면 기존 클라이언트 전체가 실패한다 |
| 자동 주입 기본 컬렉션 | 같은 검사·같은 표시 | 같은 누출 경로(운영 설정이 켜지면 범위가 좁은 키도 다른 프로젝트 본문을 받는다). 운영은 꺼져 있어 지금 영향 0 |
| 범위 인자 | 헬퍼의 `allowed_scopes` 를 **필수 키워드 인자**로, 빈 목록·None 은 전부 거부 | analyze 의 `or ["*"]` 같은 실수형 전체 허용을 chat 에 들이지 않는다. 키 정보는 `get_api_key` 가 항상 정규화된 목록을 준다(빈 값 → `["*"]`) |
| 로그 | 범위 밖 시도는 WARNING 한 줄 `chat.kb_forbidden key_id=<해시12> collection=<repr, 120자 자름>` — 키 원문·질의·본문 없음 | 배포 뒤 범위 밖 호출자가 조용히 문맥을 잃는 것을 운영 stderr 에서 찾을 수 있게. WARNING 은 앱 로거 설정 없이도 stderr 에 남는다(Python lastResort) |

## 완료 기준

- [x] 영향 조사 기록(위) — 깨지는 소비처 없음
- [x] 수정 + 신규 시험 + 기존 전체 pytest 통과(798 passed · 1 skipped)
- [x] Reviewer PASS(-with-Minor) · Tester PASS · Codex C2 2차 done 지적 0건(1차는 timeout)
- [x] 운영 반영: push → webhook `>>> OK sha=` 이번 커밋 일치 · `/health` · `/health/deep` · uvicorn 1개 · 8001 없음 · 운영 범위 검사 실측

## 작업 로그

- [10:26][claude/leader] 영향 조사(위), judge intake R2·C1 Codex 불필요, 설계 확정. → developer(메인 세션).
- [10:34][developer/claude Opus — 메인 세션이 developer 역할 수행] **구현 완료 — Reviewer 대기.** 작업 기기 M2. 운영 변경·commit·push·`.env` 열람 없음.
  - 변경: `app/routes/chat.py` — `_gather_kb_context_for_chat` 에 필수 키워드 인자 `allowed_scopes`(None·빈 목록 = 전부 거부)·`key_id`, 컬렉션마다 검색 전 `collection_in_scope` → 범위 밖은 `{"collection","hit_count":0,"error":"forbidden"}` + WARNING `chat.kb_forbidden key_id=… collection=%r`(이름 120자 자름). `chat()` 은 `require_api_key` 결과의 `allowed_collections`·`key_id_of(key)` 를 넘긴다(명시·자동 augment 공통 경로). `docs/local-llm.md` §11.3·§9.9 알려진 한계 ②·변경 이력.
  - 시험: `tests/test_kb_scope.py` +8(범위 밖 forbidden·검색 미호출·본문 미주입 / 전부 범위 밖이어도 200·참고 컨텍스트 없음 / 정확 이름 키(thecareer 형) 자기 컬렉션 유지·`kb.thecareer2` 거부 / 전체 허용 키 불변 / auto_augment 기본 컬렉션 검사 / 로그에 key_id 해시만·키 원문·질의 없음·개행 이스케이프·길이 제한 / 범위 None·[] 전부 거부 / 인자 빠뜨리면 TypeError). 기존 헬퍼 직접 호출 3곳(`test_chat.py` 2·`test_kb_manage.py` 1)에 `allowed_scopes=["*"]` 추가 — 필수 인자화의 의도된 영향.
  - 실행한 검사(실제 결과): HEAD 코드(`git archive`, 스크래치) + 새 시험 → 신규 8 중 **7 실패**(전체 허용 불변 1건은 원래 통과가 맞음) → 수정 코드에서 `test_kb_scope.py`·`test_chat.py` **42 passed** → 전체 **798 passed · 1 skipped**(기준 790 + 8). lint 도구(ruff·pyflakes) 환경에 없음 — 미실행.
  - 동일 계열 전수 점검(`kb.search` 호출부): `routes/kb.py` 검색·upsert·stats·삭제는 `assert_collection_scope`, analyze 는 `collection_in_scope`. **`/v1/market-context`(`app/routes/market_context.py`)는 키 범위와 무관하게 서버 고정 `news.kr_market`·`news.us_market`·`news.macro` 를 검색해 LLM 요약을 돌려준다** — 클라이언트가 컬렉션을 고르지 않고 원문이 아닌 요약을 주는 공용 뉴스 기능이라 이번 범위에서 고치지 않음(관찰, 사용자 판단 후보).
- [10:36][claude/leader] **운영 기준선(배포 전, 결함 재현)**: M2→M4 `:8000`, `thesecondbrain-kb-dev` 키(범위 `secondbrain.dev.*`, 값은 파일에서 curl 헤더 파일로만 — 화면·argv 없음)로 `/v1/chat` `kb_collections=["news.macro","secondbrain.dev.task015-probe"]`, `num_predict:1` → **200, `kb_used=[{"news.macro","hit_count":1},{"secondbrain.dev.task015-probe","hit_count":0,"error":"not_found"}]`**(model `llama3.1:8b`). 범위 밖 `news.macro` 의 hit 1건이 채팅 문맥에 들어갔다 — 결함이 운영에서 실제로 동작함을 확인. 모델 응답 본문은 출력하지 않았다.
- [10:38][reviewer/claude Sonnet] **REV-015-1 — 판정 PASS-with-Minor (Critical 0 · High 0 · Medium 0 · Low 3).**
  - **범위**: `app/routes/chat.py` 변경, `tests/test_kb_scope.py` 신규 절(8), `tests/test_chat.py`·`tests/test_kb_manage.py` 헬퍼 호출 보정, `docs/local-llm.md`(§11.3·§9.9 ②·변경 이력). 비교 기준 `analyze._gather_kb_context`·`store.collection_in_scope`·`get_api_key`·`key_id_of`·`auth.require_api_key`·`kb.search`·`kb.get_collection_meta`. 코드·시험 수정 없음, M4/Ubuntu 접속·`.env` 열람·commit 없음.
  - **실행한 것**: (1) 전체 pytest `798 passed · 1 skipped`(56초) 직접 실행. (2) HEAD(`git archive HEAD app tests pytest.ini`, 스크래치 `scratchpad/rev015`) + 새 `test_kb_scope.py` → **7 failed · 9 passed** — developer 보고(신규 8 중 7 실패)와 일치, 통과 1건은 전체 허용 키 불변 시험(원래 통과가 맞음). (3) 맨 인터프리터에서 `logging.getLogger(...).warning` 이 핸들러 없이 stderr 로 나가는 것(lastResort)과 `%r` 개행 이스케이프 확인.
  - **확인한 것(우회 경로 없음)**: ① 명시 `kb_collections`·auto_augment 기본 컬렉션이 `chat()` 의 같은 `collections` 변수 → 같은 헬퍼 한 곳을 지나고, `collection_in_scope` 는 `kb.search` 앞(chat.py:94~101, `continue`)이라 범위 밖은 Ollama 임베딩·Qdrant 호출이 없다(시험이 `kb.search` 스파이로 `called` 를 검증). 헬퍼 호출부는 `chat()` 하나뿐(`grep`). ② 이름 변형: 대소문자·앞뒤 공백·빈 문자열은 `startswith`/`==` 가 모두 불일치 → 범위가 좁은 키는 forbidden, `*` 키는 어차피 전체 허용이며 `kb.search` 가 Redis `kbcoll:<이름>` 정확 조회(`get_collection_meta`)라 변형 이름은 `not_found` 다. 이름 정규화·와일드카드 해석이 검사와 검색 사이에 없어 검사 이름 = 검색 이름. `news.*` 범위에서 `"news."`(접미사 빈 값)는 범위 안으로 통과하나 컬렉션이 없어 `not_found` — 누출 아님. 접두사 유사 `kb.thecareer2` 는 정확 이름 범위에서 거부(시험 있음). 아주 긴 이름은 요청 본문 한도 안에서 forbidden 으로 응답에 되돌려질 뿐(요청자 본인 값). 검사 함수가 analyze·kb 라우트와 같은 `store.collection_in_scope` 라 동작 동일. ③ 5개 한도(`max_length=5`)로 요청당 WARNING 최대 5줄.
  - **기존 호출 불변**: `get_api_key` 가 빈 값·JSON 오류·`[]` 를 모두 `["*"]` 로 정규화하고 `require_api_key` 는 항상 `{"key":…, **info}` 를 돌려주므로 실제 키에서 `allowed_collections` 가 None·[] 로 오는 경로는 없다(그래서 "None·[] 거부"가 정상 키를 거부하지 않는다). 거부가 일어나는 곳은 의존성 오버라이드로 `allowed_collections` 를 빼먹은 스텁뿐 — fail-closed 로 의도와 맞다(`dependency_overrides` 쓰는 시험 없음). 전체 허용 키는 `used` 형태·주입 텍스트 모두 이전 코드와 같은 분기(시험 `test_chat_wildcard_key_unchanged` + 기존 `test_chat.py` 통과).
  - **로그**: 키 원문·질의·본문이 포맷 인자에 없다(`key_id` 는 sha256 12자리, `request.state.key_id` 와 같은 함수). 컬렉션 이름은 `[:120]` 뒤 `%r` 이라 `\n`·제어 문자·유니코드 줄바꿈(비출력 문자는 repr 이 이스케이프)이 한 줄을 깨지 못한다. 개행 시험·500자 시험이 이를 확인.
  - **영향 조사 결론 반례**: 코드상 반례 없음. `kb_collections` 를 보내는 곳은 TheCareerMng `m4-client.ts`(`KB_COLLECTION`, 같은 상수로 upsert·search 도 호출)뿐이고 `app/` 안에 다른 호출부는 없다. 다만 `M4_KB_COLLECTION` 의 **운영 값**과 StockInvest 등 외부 클라이언트의 실제 요청 본문은 이 감사에서 볼 수 없다(미확인) — Leader 의 사용 계량 근거(43일, thecareer 1건)를 그대로 신뢰한 것이다.
  - **지적**
    - L-1 (Low) `docs/local-llm.md` 변경 이력 표: 새 `2026-11-21` 행이 `2026-11-20 §12` 행 **앞**에 끼어 날짜 순서가 11-20 → 11-21 → 11-20 이 됨(1067~1069행). 표 맨 아래로 옮기면 해결. 동작 영향 없음.
    - L-2 (Low) 시험 공백: ① 이름 변형(빈 문자열·`"news."`·대소문자)을 라우트 시험으로 고정한 것이 없다 — 현재 동작은 안전하나 `collection_in_scope` 가 나중에 바뀔 때의 회귀 방어가 약함. ② `allowed_scopes=None/[]` 거부는 헬퍼 직접 호출로만 검증, `chat()` 이 `key_info` 에서 값을 못 받는 경로(스텁)는 시험 없음. 필수는 아님.
    - L-3 (Low, 운영성) WARNING 은 범위 밖 시도마다 컬렉션당 1줄이고 요청 단위 합산·샘플링이 없다. 유효 키 + rpm 한도 안(요청당 최대 5줄)이라 폭주 위험은 낮으나, 잘못 설정된 클라이언트가 매 요청마다 forbidden 을 내면 stderr 가 요청 수만큼 늘어난다. 지금은 수용 가능.
  - **확인 못 한 것**: ① 운영(:8000) 프로세스에서 이 WARNING 이 실제 stderr(또는 pm2/launchd 로그 파일)로 나가는지 — 맨 인터프리터에서 lastResort 동작만 확인했고, uvicorn 은 `uvicorn*` 로거만 구성하며 `app/` 안에 `basicConfig`·`dictConfig` 가 없어 **가능성은 높으나**(기존 `KB search failed` 경고도 같은 가정) 운영 로그 파일 위치·수집 여부는 미확인. 배포 뒤 QA 가 범위 밖 호출로 한 줄을 실제 확인하길 권한다. ② 운영 Redis 의 실제 키 범위 데이터(Leader 조사 인용). ③ 린트(ruff·pyflakes 환경에 없음, 미실행). ④ `/v1/market-context`(키 범위와 무관하게 고정 `news.*` 검색 + 요약)는 `require_api_key` 만 거치는 것만 확인 — developer 의 "범위 밖·사용자 판단 후보" 분류에 이견 없음, 깊이 감사하지 않음.
  - **QA 에 넘길 high_risk_areas**: `app/routes/chat.py:94-101`(검사 위치와 `continue` — 범위 밖에서 `kb.search` 가 불리지 않는지), `app/routes/chat.py:236-243`(`key_info` 인자 전달, 명시·auto_augment 공통), 운영 실측: ① `thesecondbrain-kb-dev` 키(`secondbrain.dev.*`)로 `news.macro` 요청 → 200 + `error:"forbidden"` + 본문 미주입(배포 전 기준선과 대조) ② thecareer 키(`kb.thecareer`)로 자기 컬렉션 → hit 유지 ③ `*` 키(예: stockinvest 형) 응답 형태 불변 ④ 서버 stderr/pm2 로그에 `chat.kb_forbidden key_id=… collection='…'` 한 줄 확인(키 원문·질의 부재 포함).
- [10:38][claude/leader] REV-015-1 수용. **L-1 채택**: `docs/local-llm.md` 변경 이력의 11-21 행을 표 맨 아래로 옮김(문서만, 코드 무변경). **L-2·L-3 수용**(동작 영향 없음 — 이름 변형은 기존 `collection_in_scope` 와 같은 판정이고 키당 rpm 한도로 경고 줄 수가 묶인다). QA 운영 실측 4건 중 ②(thecareer 키)·③(`*` 키 직접 호출)은 다른 프로젝트 키를 써야 해 **하지 않는다** — 시험(`test_chat_exact_scope_key_keeps_own_collection`·`test_chat_wildcard_key_unchanged`)과 배포 뒤 계량의 해당 키 2xx 지속 관찰로 대신한다. judge C2 codex_gate: `codex_required=true`·`adversarial-review`·focus `security`(`CX-limit-unknown-r2`, 호출 0/4) → Codex C2 실행(래퍼, 읽기 전용, 메인 세션이 codex 역할 절차 수행).
- [10:54][tester/claude Haiku] **QA-015-1 — 판정 PASS (항목 6개 중 PASS 6 · FAIL 0 · NOT_VERIFIED 0 · 결함 0건).** 저장소 소스·시험 파일 미수정, commit·push·M4/Ubuntu 접속·`.env` 열람·운영 :8000 호출 없음. 탐침은 저장소 밖 `/private/tmp/claude-501/-Volumes-homes-brownjeon-project-TheSecondBrain/cf2c8e40-1e94-46a1-bacf-aee9c5d4c3fe/scratchpad/qa-015/test_probe_015.py` (결과 JSON `…/qa-015/probe_015_results.json`).
  - 1. 전체 회귀 — `cd home-m4-api && ~/.node-local/m4api-venv/bin/python -m pytest -p no:cacheprovider -W ignore -q` → **798 passed · 1 skipped** (61.3초). PASS.
  - 2. KB 사용처 회귀 — `tests/test_kb.py test_kb_filter.py test_kb_scope.py test_kb_manage.py test_chat.py test_analyze.py test_admin.py test_qa_task006.py test_cache.py` → **179 passed** (4.3초). PASS.
  - 3. 이름 변형 탐침 (라우트 수준, 범위 `["news.*"]` 키, 컬렉션 `news.macro`=`NEWS_PUBLIC…`·`signals.tradinginvest`=`SECRET_X…`) — 10건 전부 HTTP 200, 모델 messages 에 `SECRET_X` 없음. PASS.
    - `""` → forbidden, 검색 없음, WARN 1줄
    - `"news."` → not_found (범위 안이라 검색 호출, 본문 없음 — 예상대로 누출 아님)
    - `"NEWS.macro"`(대문자) → forbidden, WARN 1줄
    - `" news.macro"`(앞 공백) → forbidden, WARN 1줄
    - `"news.*"`(문자 그대로) → not_found (범위 안이라 검색 호출, 본문 없음)
    - `signals.tradinginvest` 2번 중복 → forbidden 2건, WARN 2줄
    - `signals` + `news` 순서 바꿈 → signals forbidden, news hit 1 주입, `SECRET_X` 없음
    - 500자 `signals.`+b… → forbidden, WARN 1줄(이름 잘려 기록됨)
    - 500자 `news.`+a… → not_found (검색 호출, 누출 없음)
    - `news.macro` 정확 → hit 1 (정상 주입)
  - 4. auto_augment (`CHAT_KB_AUTO_AUGMENT=true`, 기본 `news.macro,signals.tradinginvest`, `kb_collections` 미지정, `news.*` 키) → 200, `news.macro` hit 1, `signals.tradinginvest` forbidden, 검색은 `news.macro` 만, `SECRET_X` 미주입, WARN 1줄. PASS.
  - 5. 전체 허용 키 불변 (`allowed_collections` 미지정 → `["*"]`) → `kb_used` 가 `[{"collection":"news.macro","hit_count":1},{"collection":"signals.tradinginvest","hit_count":1}]` 정확 일치(`error` 키 없음). PASS.
  - 6. 로그 출력 경로 — 로깅 설정 없는 새 인터프리터(`PYTHONPATH=. python -c …`)에서 `_gather_kb_context_for_chat(collections=["x.y"], …, allowed_scopes=["news.*"], key_id="abc123abc123")` → 표준 오류 `chat.kb_forbidden key_id=abc123abc123 collection='x.y'` 한 줄, 반환 `('', [{'collection':'x.y','hit_count':0,'error':'forbidden'}])`. PASS (로컬). 미확인 범위: 운영 uvicorn 프로세스의 stderr·pm2 로그 수집 여부는 운영 호출 금지로 보지 못함 — REV-015-1 "확인 못 한 것 ①"과 같은 항목으로 남긴다. 배포 뒤 QA 가 범위 밖 호출로 확인해야 한다.
  - 참고: 새 시험·탐침 실패 0, 기존 시험과 충돌 없음. ruff 등 lint 는 이번 항목에 없어 미실행(환경에 도구 없음).
- [10:55][claude/leader] QA-015-1 PASS 수신(6/6, 결함 0). Codex C2 는 실패(timeout_600s, 아래 「Codex 검토」) — 절차상 작업을 막지 않음. 영향 조사상 깨지는 소비처 없음 → 지시문대로 **사전 고지 뒤 push = 운영 배포**. 커밋 범위: `app/routes/chat.py`·`tests/test_chat.py`·`tests/test_kb_manage.py`·`tests/test_kb_scope.py`·`docs/local-llm.md`·이 이력서·`board.md`·`20-Log/2026-11-21.md`(다른 세션의 `.codex/agents/*`·`roadmap.md`·`.agents/skills/*` 미커밋 변경은 건드리지 않음). 함께 나가는 커밋: `ce7588f`(task-014 기록, 문서만).
- [10:56][claude/leader] **운영 반영** — push `fcebffb..8d2fbd6`(10:55:45, 함께 나간 커밋 `ce7588f` task-014 기록). webhook `>>> OK sha=8d2fbd6b8b1f… port=8000` · `>>> OCR OK … port=8300` · `END … exit=0`(01:56:04Z=10:56:04). `/health` `{"status":"ok"}` · `/health/deep` ollama·redis·qdrant true · M4 클론 `8d2fbd6` · uvicorn(8000) 1개 · 8001 리슨 0.
  - **운영 범위 검사 실측(배포 전 기준선과 같은 요청)**: dev 키(`secondbrain.dev.*`)로 `kb_collections=["news.macro","secondbrain.dev.task015-probe"]` → **200, `news.macro` = `hit_count 0, error "forbidden"`**(배포 전 `hit_count 1`), 범위 안 `secondbrain.dev.task015-probe` = `not_found`(이전과 같음). M4 `~/ai-api-local-logs/stderr.log` 에 `chat.kb_forbidden key_id=965f589ac651 collection='news.macro'` 1줄(dev 키 식별자와 일치), 해당 줄들에 키 원문 접두사 `mk_` 0건 — REV-015-1·QA-015-1 의 "운영 stderr 출력 미확인" 해소.
  - 배포 직후 1분간 다른 프로젝트 호출 없음(접근 로그 마지막 `/v1/chat` 2줄은 M2 실측 호출). 소비 프로젝트 실호출 2xx 지속은 아래 추가 관찰 항목으로.
- [14:34][claude/leader] **사용자 결정 — `/v1/market-context` 는 그대로 둔다**(발화 원문 "market-context 는 그대로 둬", 2026-11-21 14:3x). 키 범위와 무관하게 서버 고정 `news.kr_market`·`news.us_market`·`news.macro` 를 검색해 요약을 주는 현재 동작을 의도된 동작으로 확정한다. 코드 변경 없음. 권고안(그대로 — 클라이언트가 컬렉션을 고르지 않고 원문 대신 요약을 주는 공용 뉴스 기능)과 같다.

## Codex 검토

### [2026-11-21 10:40(01:39Z 시작, 600초)] C2 adversarial-review focus=security — 실패(timeout_600s)
- judge 판정: 작업 로그 [10:38] 항목(codex_required=true, CX-limit-unknown-r2) / 호출 차수: 1/4
- 대상: repo=/Volumes/homes/brownjeon/project/home-m4-api base=ce7588f(task_file) snapshot=01ba7f5 (files_modified_in_snapshot 없음)
- 래퍼 결과: `status: incomplete`·`reason: timeout_600s`·`parsed: false` — **공식 결과 없음, 검토 완료로 보지 않는다.**
- 중단 원인(실행 기록 확인): `raw.txt` 0바이트, `stderr.txt` 에 Codex 결과 블록 40회·`hook: Stop Blocked` 40회. Codex 는 결과를 냈지만 Codex 쪽 Stop 훅이 "오늘(2026-11-21) 일일 로그 기록"을 요구하며 종료를 막았고(스냅샷은 읽기 전용이라 기록 불가, 당시 `20-Log/2026-11-21.md` 없음) 같은 결과를 반복하다 시간 상한에 걸렸다. 도구 문제(훅이 읽기 전용 Codex 실행에도 적용됨).
- 참고(래퍼가 해석하지 않은 원문 요약, 채택 판정 아님): 결과 블록은 매번 `findings: []` — "검토 범위에서 구체적인 보안 결함을 발견하지 못했다", 첫 블록은 "메모리 격리 검증 204개 단언과 거부 로그 197건 검사가 통과" 를 언급.
- 검토하지 못한 범위(원문): 운영 서비스·로그·지속 부하 / 전체 pytest·FastAPI 통합 실행 / 지정 범위 밖 구현과 변경
- 원본: /Volumes/homes/brownjeon/project/.claude/state/codex-review/runs/20261121T013923Z-task-015-C2/ (raw.txt 비어 있음, stderr.txt)
- 재실행: 하지 않음(절차상 사용자 결정). 일일 로그를 만든 뒤라 다시 돌리면 같은 훅에 걸리지 않을 가능성이 높다(추정).

### [2026-11-21 11:20(02:20Z 시작, 332초)] C2 adversarial-review focus=security — done
- judge 판정: 작업 로그 [10:38] 항목(codex_required=true, CX-limit-unknown-r2) / 호출 차수: 2/4 — 1차 시간 초과 뒤 **사용자 재실행 지시**("다시 실행", 2026-11-21 11:2x)
- 대상: repo=/Volumes/homes/brownjeon/project/home-m4-api base=ce7588f(task_file) snapshot=f14a13b (files_modified_in_snapshot 없음). 인계 묶음은 1차와 같고 "이미 운영 배포됨·배포 뒤 forbidden 실측·Tester PASS·읽기 전용이니 일일 로그 쓰지 말 것" 2줄만 더했다
- 지적 0건 — 요약(원문): "지정 범위에서 구체적인 보안 결함을 발견하지 못했습니다. 명시·자동 컬렉션 모두 검색 전에 범위를 검사하며, 범위 밖 이름은 존재 여부와 무관하게 forbidden으로 처리됩니다. 허용 함수의 메모리 격리 검증 167개 단언이 통과했고, 중복·순서·이름 변형·예외·None/빈 범위·전체 허용·로그 이스케이프를 확인했습니다."
- 검토하지 못한 범위: 허용 범위 밖의 `kb.search` 내부 구현·캐시·Qdrant 이름 해석 및 다른 작업의 변경분 / 전체 pytest 재실행, 실제 운영 서비스·stderr·로그 회전·부하 검증
- 원본: /Volumes/homes/brownjeon/project/.claude/state/codex-review/runs/20261121T022053Z-task-015-C2/raw.txt
- Leader: 지적 0건이라 Reviewer 채택 판정 대상 없음. 이번에는 Stop 훅 차단 없이 끝났다(오늘 일일 로그가 있었음 — 1차 원인 추정과 맞음).

## 최종 요약

### [task-015] 공용 AI 게이트웨이 채팅의 KB 컬렉션 범위 검사

- **상태**: 완료(운영 반영됨)
- **무엇이 바뀌었나**: `/v1/chat` 에 `kb_collections`(또는 서버 자동 주입 기본 컬렉션)를 넘기면, 호출 키의 허용 범위 밖 컬렉션은 이제 검색하지 않는다. 응답 `kb_used` 에는 `error:"forbidden"` 으로 표시하고 채팅은 그대로 답한다(analyze 와 같은 규칙). 전에는 범위가 좁은 키도 다른 프로젝트 KB 본문을 채팅 문맥으로 받을 수 있었다(운영에서 재현함). 범위 밖 시도는 서버 stderr 에 키 해시·컬렉션 이름만 한 줄로 남긴다.
- **배포**: `8d2fbd6` push 10:55:45 → webhook `>>> OK sha=8d2fbd6… port=8000`(10:56:04, exit=0, 롤백 없음). 방식 git push → M4 `:8000` 재기동(+OCR `:8300`). **같은 배포에 실린 다른 작업**: `ce7588f`(task-014 기록, 문서만). 이 최종 요약 커밋은 로컬에만 있다(기록만이라 push 안 함 — 다음 배포 때 함께 나간다).
- **AI 가 검증한 것**: 영향 조사(M4 키 범위·43일 계량·소비 프로젝트 소스 — 깨지는 호출 없음) · pytest 798 passed·1 skipped(신규 8, 수정 전 코드에서 7 실패 재현) · Reviewer PASS-with-Minor(Low 3, L-1 반영) · Tester PASS 6/6(이름 변형 10건 포함) · Codex C2 적대적 보안 검토 2차 지적 0건(1차는 Stop 훅 반복 차단으로 시간 초과, 사용자 지시로 재실행) · 운영 실측: 같은 dev 키·같은 요청이 배포 전 `news.macro hit 1` → 배포 뒤 `forbidden`, 운영 stderr 경고 1줄(키 원문 없음) · `/health`·`/health/deep` 정상 · uvicorn 1개·8001 없음.
- **AI 가 못 한 것**: 배포 뒤 다른 프로젝트(StockInvest 등) 실제 호출 관측(배포 뒤 2분간 호출 없음) · thecareer·전체 허용 키로 직접 호출(다른 프로젝트 키라 쓰지 않음 — 시험으로 대신) · lint(도구 없음).
- **👉 사용자가 확인할 것**: 없음(필수). 선택: TheCareerMng 의 AI 이력 요약 다듬기·자기소개서 맞춤 기능을 한 번 써서 정상 동작하는지(정상 기준: 이전처럼 결과가 나온다 — 자기 컬렉션 `kb.thecareer` 는 범위 안이라 바뀌는 것이 없어야 한다).
- **👉 사용자가 결정할 것**: 없음. `/v1/market-context` 는 사용자 결정으로 그대로 둔다(2026-11-21 14:3x, 키 범위와 무관한 공용 뉴스 요약을 의도된 동작으로 확정, 코드 변경 없음).
- **남은 일**: 무키 `POST /v1/kb/collections` 4xx 누적 532건 원인 조사(별건). Codex Stop 훅이 읽기 전용 Codex 실행을 막던 도구 문제는 별도 세션이 고쳤다(cc-sync-codex `310a0c4`, 이 저장소 훅 생성본 `52c12bd` — 둘 다 push 전).
- **이슈·위험**: 범위 밖 컬렉션을 넘기던 클라이언트는 오류 없이 문맥만 잃는다 — 운영 stderr 의 `chat.kb_forbidden` 줄로 찾는다(조사 시점엔 그런 호출자 없음). 계량은 2026-10-10 이후만 있어 그 전 호출 패턴은 모른다.
