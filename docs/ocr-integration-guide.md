# M4 OCR API 공통 연동 가이드

프로젝트의 서버나 워커에서 `POST https://<M4 주소>:8300/v1/ocr/image`를 호출한다. M4의 Apple Vision이 이미지 한 장을 읽고 줄별 글자·신뢰도·좌표를 돌려준다. 이미 허용된 Ubuntu 서버에서 호출한다면 기존 M4 서비스를 그대로 쓴다. 새 프로젝트는 자체 API 키, OCR 서버의 공개 인증서와 호출 코드만 준비하면 된다. [서비스와 응답 규격](local-llm.md#12-ocr-전용-엔드포인트-task-013-apple-vision)

## 1. 호출 서버와 출발 IP 확인

- OCR은 M4의 **내부 HTTPS 포트 `8300`**으로 접근한다. `8000`은 기존 게이트웨이 및 키 관리 포트다.
- 기존 Ubuntu 앱 서버와 M4의 루프백 주소는 운영 기동 설정에 포함돼 있다. 다른 서버는 **M4가 연결에서 실제로 보는 출발 IP**를 확인한다. NAT를 거치면 서버 내부 IP와 다를 수 있다.
- 새 IP가 필요하면 M4의 `OCR_ALLOWED_CLIENT_IPS`에 기존 항목을 유지한 채 추가한다. 배포와 워치독 모두 같은 값을 읽는 기동 환경에 반영한다. 값을 한 번만 넘겨 재기동하면 이후 자동 기동 시 기본값으로 돌아갈 수 있다. [운영 기동 스크립트](../scripts/ocr-service.sh) · [배포·워치독 설정](ocr-ops-patches.md)

## 2. 프로젝트별 키 발급

M4 관리자가 M4 터미널에서 루프백의 `POST http://127.0.0.1:8000/admin/keys`를 호출한다. 기존 관리자 토큰은 입력할 때 화면에 표시되지 않는다. `project`는 `<프로젝트명>-ocr`로 지정하고, 필요하면 JSON에 `rpm`과 `rpd`를 추가해 분당·일별 상한을 지정한다.

아래 코드를 `issue-ocr-key.py`로 저장한다. 대상 파일의 부모는 운영자만 접근하는 디렉터리를 쓰고, 파일 이름은 비어 있는 경로를 지정한다. 키는 파일에만 기록하며 기존 파일이 있으면 발급 요청 전에 중단한다.

```python
import getpass
import http.client
import json
import os
from pathlib import Path
import sys

project, key_path = sys.argv[1:]
if not project.endswith("-ocr") or not 5 <= len(project) <= 64:
    raise SystemExit("프로젝트 이름은 <프로젝트명>-ocr 형식으로 지정하세요.")
if not sys.stdin.isatty():
    raise SystemExit("M4의 대화형 터미널에서 실행하세요.")
token = getpass.getpass("M4 관리자 토큰: ").strip()
if not token:
    raise SystemExit("관리자 토큰이 비어 있습니다.")

path = Path(key_path)
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=10)
try:
    body = {
        "project": project,
        "allowed_collections": ["ocr-only-no-kb"],
        "manage_collections": False,
    }
    with os.fdopen(fd, "w", encoding="ascii") as key_file:
        connection.request("POST", "/admin/keys", json.dumps(body), {
            "Content-Type": "application/json",
            "X-Admin-Token": token,
        })
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        key = json.loads(response.read(64 * 1024)).get("key")
        if not isinstance(key, str) or not key.startswith("mk_") or not key.isascii():
            raise ValueError("발급 응답 형식 오류")
        key_file.write(key + "\n")
except (OSError, http.client.HTTPException, ValueError, AttributeError) as error:
    path.unlink(missing_ok=True)
    if isinstance(error, ValueError) and str(error).startswith("HTTP "):
        raise SystemExit(f"키 발급 실패 ({error})") from None
    raise SystemExit("발급 결과를 저장하지 못했습니다. 재시도 전에 관리자 키 목록을 확인하세요.") from None
finally:
    connection.close()

print(f"키 파일 저장 완료 ({path})")
```

```bash
mkdir -p -m 700 "$HOME/.config/m4-ocr-keys"
python3 issue-ocr-key.py example-ocr "$HOME/.config/m4-ocr-keys/example-ocr.key"
```

발급 파일은 승인된 비밀 전달 경로로 호출 서버에 옮긴다. 서비스 계정만 읽을 수 있게 소유자와 `0600` 권한을 확인한다. 발급 응답을 다시 받을 수 없으므로 검증을 마친 뒤 임시 전달본을 정리한다. 교체할 때는 새 키로 호출이 성공한 뒤 M4 관리자가 기존 키를 비활성화한다. 관리 API의 `DELETE /admin/keys/{key}`는 URL에 키가 들어가므로 회수 전에 관리 요청의 접근 로그 처리 방식을 확인한다.

`ocr-only-no-kb`는 실제로 사용하지 않는 KB 컬렉션 이름을 넣어 기존 KB 접근 범위를 좁히는 값이다. 운영에서 이 이름이 비어 있는지 확인한다. 현재 키 체계에는 라우트별 제한이 없다. `-ocr` 키는 별도 집계와 회수에 쓰이며, 같은 키로 기존 게이트웨이의 다른 라우트가 인증될 수 있다. [관리 API](../app/routes/admin.py) · [키와 출발 주소의 적용 범위](local-llm.md#121-구조--8000-과-분리된-ocr-전용-진입점)

## 3. 공개 인증서와 서비스 설정

M4의 `~/.config/home-m4-api-ocr-tls/ocr-server.crt`를 호출 서버로 전달한다. 두 장비에서 아래 명령으로 SHA-256 지문을 대조한다. URL의 호스트나 IP는 인증서의 SAN에 포함된 값을 사용한다. 서명에 쓰는 개인키 `ocr-server.key`는 M4에 보관한다.

```bash
openssl x509 -in /absolute/path/ocr-server.crt -noout -fingerprint -sha256 -ext subjectAltName
```

다음은 아래 Node.js 예제에서 읽는 환경변수다.

| 이름 | 값 |
|---|---|
| `OCR_API_BASE` | `https://<M4 인증서에 포함된 주소>:8300` |
| `OCR_TLS_PIN` | 전달받은 OCR 공개 인증서 PEM 파일의 절대 경로 |
| `OCR_API_KEY_FILE` | 프로젝트 키를 한 줄로 저장한 파일의 절대 경로 |

인증서 교체 시 호출하는 프로젝트의 인증서도 교체 일정에 포함한다. [인증서 운영 절차](local-llm.md#126-운영-반영사용자-승인-뒤-운영-변경-16)

## 4. 서버 호출 예제

아래 코드를 `ocr-client.mjs`로 저장한다. Node.js 내장 모듈만 사용한다. HTTPS 인증서와 호스트를 검증하고, 상대 인증서의 지문을 전달받은 PEM과 비교한다.

```javascript
import { randomUUID, X509Certificate } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { request } from 'node:https';
import { checkServerIdentity } from 'node:tls';

const maxImageBytes = 20 * 1024 * 1024;
const maxResponseBytes = 8 * 1024 * 1024;

function setting(name) {
  const value = process.env[name]?.trim();
  if (!value) throw new Error(`${name} 설정이 필요합니다.`);
  return value;
}

export async function recognizeImage(image) {
  if (!Buffer.isBuffer(image) || image.length === 0 || image.length > maxImageBytes) {
    throw new Error('20 MiB 이하의 비어 있지 않은 이미지 Buffer가 필요합니다.');
  }
  const base = new URL(setting('OCR_API_BASE'));
  if (base.protocol !== 'https:' || base.username || base.password ||
      base.pathname !== '/' || base.search || base.hash) {
    throw new Error('OCR_API_BASE에 HTTPS 서버 주소만 지정하세요.');
  }
  const [pem, storedKey] = await Promise.all([
    readFile(setting('OCR_TLS_PIN')),
    readFile(setting('OCR_API_KEY_FILE'), 'utf8'),
  ]);
  const apiKey = storedKey.trim();
  if (!apiKey || /\s/u.test(apiKey)) throw new Error('OCR 키 파일을 확인하세요.');
  const fingerprint = new X509Certificate(pem).fingerprint256;
  const requestId = randomUUID();

  return new Promise((resolve, reject) => {
    const req = request(new URL('/v1/ocr/image', base), {
      method: 'POST',
      ca: pem,
      rejectUnauthorized: true,
      minVersion: 'TLSv1.2',
      checkServerIdentity(host, peer) {
        return checkServerIdentity(host, peer) ??
          (peer.fingerprint256 === fingerprint ? undefined : new Error('OCR 인증서 불일치'));
      },
      signal: AbortSignal.timeout(45_000),
      headers: {
        'X-API-Key': apiKey,
        'X-Request-Id': requestId,
        'Content-Type': 'application/octet-stream',
        'Content-Length': image.length,
      },
    }, async (res) => {
      try {
        const chunks = [];
        let size = 0;
        for await (const chunk of res) {
          size += chunk.length;
          if (size > maxResponseBytes) throw new Error('OCR 응답 크기 초과');
          chunks.push(chunk);
        }
        let result;
        try {
          result = JSON.parse(Buffer.concat(chunks).toString('utf8'));
        } catch {
          if (res.statusCode === 200) throw new Error('OCR 응답 JSON 오류');
        }
        if (res.statusCode !== 200) {
          const detail = result?.detail?.error;
          const code = typeof detail === 'string' && /^ocr_[a-z_]+$/u.test(detail)
            ? detail : 'http_error';
          reject(Object.assign(new Error(`OCR HTTP ${res.statusCode} (${code})`), {
            status: res.statusCode,
            code,
            retryAfter: res.headers['retry-after'],
          }));
          return;
        }
        if (result?.schema_version !== 1 || result.request_id !== requestId ||
            !Array.isArray(result.lines) || result.line_count !== result.lines.length ||
            !Array.isArray(result.notices)) {
          throw new Error('OCR 응답 계약 불일치');
        }
        resolve(result);
      } catch (error) {
        reject(error);
      }
    });
    req.on('error', reject);
    req.end(image);
  });
}
```

호출 함수에는 이미 읽은 이미지 `Buffer`를 넘긴다. JPEG·PNG·HEIC/HEIF·WebP·TIFF를 지원한다. PDF나 영상은 호출 프로젝트가 페이지나 프레임을 이미지로 만든다. 결과의 `lines[*].box` 값은 왼쪽 위 기준 `0~1`이고, 글자가 없으면 `200`과 `NO_TEXT`가 온다. OCR 서비스의 기본 동시 처리 슬롯은 전체 프로젝트가 공유하는 2개다. [요청 형식과 상한](local-llm.md#123-처리-순서와-상한)

## 5. 실제 호출 서버에서 검증

1. `curl --fail --cacert "$OCR_TLS_PIN" "$OCR_API_BASE/health/deep"`로 인증서와 출발 IP를 확인한다. `redis`, `ocr.helper_present`, `ocr.helper_sha256_ok`가 모두 `true`여야 한다. 이 요청에서는 Vision이 실행되지 않는다.
2. 흰 배경에 큰 글씨로 **`OCR TEST 47`**만 적은 PNG를 준비한다. 서비스 계정과 같은 실행 환경에서 아래 명령을 실행한다. 결과에 기대 문구가 있고, 좌표와 신뢰도 필드가 유효한지 확인한다. 결과 원문은 출력하지 않는다.
3. 흰색 빈 PNG도 검증한다. 아래 명령의 이미지 경로를 빈 PNG로 바꾸고 경로 뒤에 `--blank`를 붙인다. 앱에서도 이 응답을 빈 결과로 표시하는지 확인한다. 연결 실패 시 아래 표로 발생 지점을 좁힌다.

```bash
node --input-type=module - /absolute/path/ocr-test.png <<'JS'
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { recognizeImage } from './ocr-client.mjs';

const result = await recognizeImage(await readFile(process.argv[2]));
if (process.argv[3] === '--blank') {
  assert.ok(result.line_count === 0 && result.notices.includes('NO_TEXT'), '빈 결과 형식 오류');
  console.log('OCR 빈 결과 확인 완료');
} else {
  const text = result.lines.map((line) => line.text).join(' ').toUpperCase();
  assert.ok(text.includes('OCR TEST 47'), '합성 이미지의 기대 문구가 없습니다.');
  const isUnit = (value) => Number.isFinite(value) && value >= 0 && value <= 1;
  assert.ok(result.lines.every(({ text, confidence, box }) =>
    typeof text === 'string' && isUnit(confidence) && box &&
    [box.x, box.y, box.w, box.h].every(isUnit)
  ), '좌표 또는 신뢰도 형식 오류');
  console.log(`OCR 연결 확인 완료 (${result.line_count}줄)`);
}
JS
```

| 증상 | 확인할 항목 |
|---|---|
| TLS 오류 또는 연결 실패 | M4 주소·`8300` 도달 여부, 인증서 SAN·지문·만료 |
| `403 ocr_forbidden_origin` | M4가 관측한 호출 서버 IP와 허용 목록 |
| `401` | 프로젝트 키 누락·오입력·비활성화 여부 |
| `400`, `413`, `415`, `422` | 요청 ID, 본문 길이, 형식과 이미지 크기 |
| `429`, `503 ocr_busy` | 키의 호출 상한 또는 공유 슬롯 포화. `Retry-After`를 적용한다. |
| `503 ocr_unavailable`, `504` | 도우미 상태 또는 처리 시간 초과. `/health/deep`과 서버 기록을 확인한다. |

여러 프로젝트가 사용할 때는 **프로젝트별 키 ID, 요청 ID, HTTP 상태, 처리 시간**으로 호출을 추적한다. 키·이미지·인식 원문은 앱 로그에도 기록하지 않는다. [상태 확인과 로그 규격](local-llm.md#124-저장로그)
