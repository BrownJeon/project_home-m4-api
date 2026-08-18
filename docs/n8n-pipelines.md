# n8n Pipelines — Notion → KB 자동 적재

> home-m4-api KB 인프라(Qdrant + bge-m3)에 외부 데이터를 공급하는 n8n 워크플로우 가이드.
> 본 문서는 데이터 적재 파이프라인 설계만 다룸. KB 자체 동작은 [docs/local-llm.md §9](local-llm.md) 참조.

---

## 1. 사전 준비 (M4, 1회)

### 1.1 컬렉션 생성

```bash
ADMIN=$(grep ^ADMIN_TOKEN ~/services/home-m4-api/.env | cut -d= -f2 | tr -d '[:space:]')

for COLL in news.macro news.us_market news.kr_market; do
  curl -sX POST http://localhost:8000/v1/kb/collections \
    -H "X-Admin-Token: $ADMIN" -H "Content-Type: application/json" \
    -d "{\"name\":\"$COLL\"}"
  echo
done
```

`model` 미지정 → `kb_default_embed_model` (현재 `bge-m3`) 자동 적용. dim=1024.

### 1.2 n8n 전용 API key 발급 (scope 제한)

B-7 Phase 1.5 (2026-04-27) 도입 — n8n 키는 **`news.*` 만 접근**으로 제한해 사고 시 다른 컬렉션 오염 방지:

```bash
curl -sX POST http://localhost:8000/admin/keys \
  -H "X-Admin-Token: $ADMIN" -H "Content-Type: application/json" \
  -d '{"project":"n8n","rpm":120,"rpd":50000,"allowed_collections":["news.*"]}'
```

응답의 `key` 를 n8n credential 에 `home-m4-api-kb` 라는 이름으로 저장. **이때만 평문 노출**.

scope 매칭 규칙:
- `"*"` → 전체 (default, 미지정 시 자동 부여)
- `"news.*"` → prefix 매치 (`news.macro`, `news.us_market`, `news.kr_market`)
- `"signals.tradinginvest"` → exact 매치
- 위반 시 라우트는 403, analyze 의 자동 주입은 `kb_used.error="forbidden"` 표시 후 skip

---

## 2. 워크플로우 설계

### 2.1 전체 흐름

```
[Notion Trigger: New/Updated Page in "Market News" DB]
        ↓
[Notion: Get Page Content (markdown)]
        ↓
[Code Node A: 섹션 단위 chunking (H2/H3 헤더로 split)]
        ↓
[Code Node B: 컬렉션 라우팅 (페이지 region 속성 → news.macro/us_market/kr_market)]
        ↓
[HTTP Request: POST /v1/kb/{collection}/upsert  (X-API-Key: n8n key)]
        ↓
[Notion: 페이지의 indexed_at 속성 업데이트]
```

### 2.2 노드별 상세

#### Notion Trigger
- 데이터베이스: `Market News` (사용자 별도 생성)
- 트리거 이벤트: `Page Updated` (신규 + 수정 모두 포함)
- 필수 속성: `region` (select: macro/us/kr), `date` (date), `source` (text)

#### Notion: Get Page Content
- Convert to: Markdown
- Include children blocks: true

#### Code Node A — 섹션 chunking

```javascript
const md = $input.first().json.content;  // markdown 본문
const pageId = $input.first().json.id;

// H2/H3 헤더로 split. ## 또는 ### 시작하는 줄 기준.
const sections = [];
let current = { title: null, lines: [] };

for (const line of md.split('\n')) {
  if (/^#{2,3}\s/.test(line)) {
    if (current.title || current.lines.length > 0) {
      sections.push(current);
    }
    current = { title: line.replace(/^#{2,3}\s/, ''), lines: [line] };
  } else {
    current.lines.push(line);
  }
}
if (current.title || current.lines.length > 0) sections.push(current);

// 각 섹션을 KB item 으로 변환
const items = sections
  .filter(s => s.title)  // 헤더 없는 prelude 제외
  .map(s => {
    const text = s.lines.join('\n').trim();
    // bge-m3 컨텍스트 한도 ~4000자 권장. 초과 시 절단 (또는 추가 split)
    return {
      text: text.slice(0, 4000),
      metadata: {
        notion_page_id: pageId,
        section_title: s.title,
      }
    };
  });

return items.map(it => ({ json: it }));
```

#### Code Node B — 컬렉션 라우팅

```javascript
const item = $input.first().json;
const pageProps = $('Notion').first().json.properties;

// Notion 속성에서 region 추출
const region = pageProps.region?.select?.name || 'macro';

const collectionMap = {
  macro: 'news.macro',
  us:    'news.us_market',
  kr:    'news.kr_market',
};
const collection = collectionMap[region] || 'news.macro';

// metadata 보강
item.metadata.region = region;
item.metadata.date = pageProps.date?.date?.start;
item.metadata.source = pageProps.source?.rich_text?.[0]?.plain_text;
item.metadata.topic = pageProps.topic?.select?.name;

return [{ json: { collection, item } }];
```

#### HTTP Request — Upsert

- Method: POST
- URL: `http://192.168.219.100:8000/v1/kb/{{$json.collection}}/upsert`
- Headers:
  - `X-API-Key`: n8n credential
  - `Content-Type`: application/json
- Body (JSON):
```json
{
  "items": [
    {
      "text": "{{$json.item.text}}",
      "metadata": {{$json.item.metadata}}
    }
  ]
}
```

> n8n의 `Split In Batches` 노드로 모든 섹션을 한 번에 묶어 보내면 1 페이지 = 1 HTTP 호출 (효율적). 위 예는 섹션별 호출.

#### `ingested_at` (서버 자동 주입)

`metadata.ingested_at` (UTC ISO8601) 은 home-m4-api 서버가 upsert 호출 시 자동으로 주입합니다. **n8n 측에서 별도 설정 불필요**.

- 신규 적재: 서버의 현재 UTC 시각이 들어감 → "오늘 21시에 미국시장 데이터 유입됐는지" 같은 시간대별 추적 가능.
- 재upsert: 동일 text는 같은 point ID(sha256)로 갱신되므로 `ingested_at`도 갱신됨 → "최근 갱신 시각" 의미.
- 백필 시나리오 (과거 데이터 일괄 적재): 클라이언트가 `metadata.ingested_at`을 명시하면 서버가 그 값을 존중합니다.
  ```json
  { "items": [{"text": "...", "metadata": {"ingested_at": "2026-01-15T09:00:00+00:00", "date": "2026-01-15"}}] }
  ```

#### Notion: 페이지 indexed_at 업데이트

- `indexed_at` 속성 (date type) 을 현재 시각으로 set
- 다음 트리거 시 동일 페이지 재처리 방지 ([Filter] 노드로 `indexed_at IS NULL OR < updated_at` 조건)

---

## 3. 페이지 삭제 처리 (별도 워크플로우)

Notion 에서 페이지 archive 시 KB도 정리:

```
[Notion Trigger: Page Archived]
    ↓
[HTTP Request: GET /v1/kb/{collection}/stats]  (해당 컬렉션의 모든 ID 조회)
    ↓
[Filter: metadata.notion_page_id == archived_page_id]
    ↓
[HTTP Request: DELETE /v1/kb/{collection}/items/{id}] (각 섹션 ID)
```

> 현재 라우트는 collection 내 전체 list 가 없음 (search top_k 만). 페이지 삭제 정리는 향후 `GET /v1/kb/{coll}/items?filter=metadata.notion_page_id=X` 도입 후 진행. 임시로 stats + 수동 삭제 또는 Notion 에 `home_m4_kb_id` 속성 자체 보관.

---

## 4. 검증

### 4.1 적재 후 sanity

```bash
N8N_KEY=<n8n credential 의 키>

# 컬렉션 점수 (적재량 확인)
for COLL in news.macro news.us_market news.kr_market; do
  echo "=== $COLL ==="
  curl -s http://localhost:8000/v1/kb/$COLL/stats \
    -H "X-API-Key: $N8N_KEY" | python3 -m json.tool | grep points_count
done

# 검색 품질 — 각 컬렉션별 의미 query
echo "=== news.macro: 유가 급등 ==="
curl -sX POST http://localhost:8000/v1/kb/news.macro/search \
  -H "X-API-Key: $N8N_KEY" -H "Content-Type: application/json" \
  -d '{"query":"유가 100달러 돌파","top_k":2}' | python3 -m json.tool

echo "=== news.us_market: AI 반도체 ==="
curl -sX POST http://localhost:8000/v1/kb/news.us_market/search \
  -H "X-API-Key: $N8N_KEY" -H "Content-Type: application/json" \
  -d '{"query":"NVIDIA AI 반도체 어닝","top_k":2}' | python3 -m json.tool

echo "=== news.kr_market: 삼성전자 HBM ==="
curl -sX POST http://localhost:8000/v1/kb/news.kr_market/search \
  -H "X-API-Key: $N8N_KEY" -H "Content-Type: application/json" \
  -d '{"query":"삼성전자 HBM 실적","top_k":2}' | python3 -m json.tool
```

### 4.2 분석 라우트 통합

```bash
KEY=<클라이언트 키 — tradinginvest 등>

# news.macro + news.us_market 자동 주입
curl -sX POST http://localhost:8000/v1/analyze/trading-signal \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{
    "symbol":"NVDA","side":"buy","strategy":"momentum","price":"900","indicators":"RSI=65",
    "kb_collections":["news.us_market","news.macro"],"kb_top_k":2
  }' | python3 -m json.tool
```

기대: `kb_used` 에 두 컬렉션 hits + reasoning에 거시 컨텍스트(유가·CPI·AI 수요) 반영.

---

## 5. 시드 데이터 적재 (개발/검증용)

`docs/kb-seeds/news.macro.json`, `news.us_market.json`, `news.kr_market.json` 가 sample. 각 5건씩.

```bash
N8N_KEY=<n8n key>
SEEDS=~/services/home-m4-api/docs/kb-seeds   # NFS 경로면 ~/NFS/.../docs/kb-seeds

for COLL in news.macro news.us_market news.kr_market; do
  python3 -c "
import json, urllib.request
seed = json.load(open('$SEEDS/$COLL.json'))
req = urllib.request.Request(
    'http://localhost:8000/v1/kb/$COLL/upsert',
    data=json.dumps({'items': seed['items']}).encode(),
    headers={'X-API-Key': '$N8N_KEY', 'Content-Type': 'application/json'},
    method='POST',
)
print('$COLL:', urllib.request.urlopen(req).read().decode())
"
done
```

---

## 6. 운영·트러블슈팅

| 증상 | 원인 | 대응 |
|---|---|---|
| HTTP 404 "collection not found" | 컬렉션 사전 생성 안 됨 | §1.1 명령으로 admin 생성 |
| HTTP 401 "missing X-API-Key" | n8n credential 누락 또는 만료 | 새 키 발급, n8n credential 갱신 |
| HTTP 502 "embedding model returned empty vector" | bge-m3 미설치 | `ollama pull bge-m3` |
| HTTP 429 rate limit | rpm 초과 | n8n batch 크기 축소 또는 rpm 상향 (admin 키 재발급) |
| 검색 hits[0] 의미 불일치 | chunking 너무 큼 또는 H2 누락 | 마크다운 헤더 정리, Code Node A 의 4000자 제한 점검 |
| Notion 페이지 수정 시 이전 섹션 잔존 | upsert 는 갱신만, 삭제 X | §3 별도 워크플로우 또는 페이지별 ID 보관 |
| 데이터 신선도 — 며칠 지난 뉴스가 1순위 | metadata.date 필터링 미지원 (현 라우트) | analyze 호출 시 `kb_top_k`를 1-2로 줄여 최신성 압박 또는 향후 search filter 도입 (Phase 1.6)

---

## 7. 향후 개선 항목

- **검색 filter** (`/v1/kb/{coll}/search` 에 `filter: {date: {gte: ...}}` 추가) → 분석 시점 ±N일 범위 뉴스만 사용
- **자동 삭제** (페이지 archive → KB 정리)
- **권한 분리** (Phase 1.5) — n8n 키는 `news.*` write 만, 다른 컬렉션은 read-only
- **자동 평가** — 시드 query 30개 + 정답 hits 셋 → MRR/recall@k 측정 → 모델·chunking 변경 시 회귀 감지
