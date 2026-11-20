---
type: roadmap
project: home-m4-api
updated: 2026-11-20
phases:
  - { id: 1, name: "게이트웨이 골격·인증",       status: done }
  - { id: 2, name: "KB·RAG",                    status: done }
  - { id: 3, name: "도메인 분석·시장 컨텍스트",   status: done }
  - { id: 4, name: "파인튜닝 인프라",            status: done }
  - { id: 5, name: "운영 이전·배포 자동화",       status: done }
  - { id: 6, name: "안정화·장애 대응",           status: doing }
  - { id: 7, name: "운영 보강·클라이언트 연동",   status: doing }
tags: [type/roadmap]
---

# home-m4-api 로드맵

## API · api
### /health | 헬스체크
- [x] (1) 서버 생존 확인(/health, 인증 없음)
- [x] (1) 설치 모델 목록(/v1/models)
- [x] (2) 심층 점검(Ollama·Redis·Qdrant)
- [ ] (6) 실제 추론까지 확인하는 기능 프로브 [[task-004-llm-slow-model-thrash]]

### /v1/chat | 채팅·생성
- [x] (1) 다중 턴 채팅
- [x] (1) 단발 생성(/v1/generate)
- [x] (2) 채팅에 KB 자동 주입
- [x] (6) 연산별 타임아웃·요청별 예산 헤더 [[task-002-ollama-timeout-504]]
- [x] (6) 504·503·502 오류 구분 [[task-002-ollama-timeout-504]]
- [ ] (6) 모델 상주 정책으로 로드·언로드 반복 방지 [[task-004-llm-slow-model-thrash]]

### /v1/embed | 임베딩
- [x] (1) 텍스트 임베딩
- [x] (1) 응답 캐시(기본 꺼짐)

### /v1/analyze | 도메인 분석
- [x] (3) 매매 시그널 평가(JSON 강제)
- [x] (3) 뉴스 감성 분석
- [x] (3) 분석에 KB 자동 주입

### /v1/market-context | 시장 컨텍스트
- [x] (3) 국내 시장 컨텍스트 요약
- [x] (3) 미국 시장 컨텍스트 요약

### /v1/news | 뉴스 수집
- [x] (3) RSS 수집 후 KB 적재(/v1/news/fetch)
- [ ] (6) 연결 오류·파일 오류 누적 원인 조사
- [ ] (6) 고아 컬렉션 상태 409 회귀 테스트

### /v1/ocr | 이미지 OCR(별도 TLS 포트)
- [x] (7) Apple Vision 이미지 OCR·TheSecondBrain 전용 키·외부 차단 [[task-013-ocr-image-endpoint]]

### /v1/kb | 지식 베이스(RAG)
- [x] (2) 컬렉션 생성·목록·삭제(관리자)
- [x] (2) 항목 적재·검색·삭제·통계
- [x] (2) 키별 컬렉션 접근 범위 제한
- [x] (2) 검색 메타데이터 필터
- [x] (6) 검색 전면 무응답 장애 조사 [[task-003-kb-search-outage-20260902]]
- [x] (6) 삭제 정합성·강제 삭제·고아 감지 [[task-005-kb-collection-delete-orphan]]
- [ ] (7) 관리 키의 접두사 컬렉션 생성·삭제·본문 미저장·필터 삭제(TheSecondBrain 의미 검색) [[task-014-kb-scoped-manage-store-text]]
- [ ] (6) 기동 시 컬렉션 중복 생성 409 트레이스백 정리

### /v1/dataset | 학습 데이터·파인튜닝
- [x] (4) 데이터셋 업로드·목록·삭제
- [x] (4) 학습 작업 큐잉·조회
- [x] (4) 어댑터 목록·보관·복원·정리·다운로드
- [ ] (6) 학습 데이터 파일 위치 정리

### /v1/image | 이미지 생성
- [x] (1) 이미지 생성(txt2img·img2img)
- [x] (1) 단일 작업 직렬 처리

### /v1/video | 영상 생성
- [x] (1) 영상 생성
- [x] (1) 프레임 애니메이션(/v1/video/animate)
- [ ] (6) 장시간 요청이 다른 요청을 막는 구조 개선

### /admin | 관리
- [x] (1) API 키 발급(분당·일일 한도·컬렉션 범위)
- [x] (1) 키 목록·비활성화
- [x] (1) 키별 일일 사용량 조회
- [ ] (6) 프로젝트별 키 분리 정리

### /observe | 읽기 전용 관측
- [x] (7) X-Observer-Token 분리 인증·관측 요약/사용량/키 메타 조회와 키·라우트 계량(세부 운영 체크·추이 미확인 별도) [[task-006-observer-token-usage-metering]]

## 서비스 · service
### gateway | FastAPI 게이트웨이(:8000)
- [x] (1) X-API-Key 인증·분당·일일 호출 제한
- [x] (1) Ollama 단일 클라이언트 풀
- [x] (6) 전역 오류 핸들러 [[task-002-ollama-timeout-504]]
- [x] (6) 비동기 루프 블로킹 호출 제거 [[task-002-ollama-timeout-504]]
- [ ] (7) 구조화 로깅·/metrics
- [ ] (7) nginx·Authelia 앞단 구성

### ollama | 로컬 LLM 런타임
- [x] (1) 채팅·임베딩 모델 설치(bge-m3 등)
- [ ] (6) 동시 상주 모델 수·유지 시간 설정 [[task-004-llm-slow-model-thrash]]
- [ ] (6) 프로젝트별 모델 요청 통일 [[task-004-llm-slow-model-thrash]]

### qdrant | 벡터 DB 컨테이너
- [x] (2) 부팅 자동 복귀 컨테이너
- [ ] (6) 실기동 검증(B-7 §6)
- [ ] (6) 자동 스냅샷 백업 등록

### redis | 키·한도·KB 메타 저장소
- [x] (1) RDB 영속 저장
- [ ] (6) KB 메타를 Qdrant 실체 기준으로 복구(reconcile)

### n8n-news-pipeline | 뉴스 자동 적재
- [x] (3) 컬렉션 정의·시드·가이드 문서
- [ ] (7) n8n 워크플로우 활성화

### client-integration | 클라이언트 연동
- [x] (2) 주식·코인 앱의 KB 클라이언트 연동
- [ ] (7) 도메인 프롬프트 회귀 테스트

## 인프라 · infra
### home-m4-api-run | 운영 배포(독립 clone·push 자동배포)
- [x] (5) 독립 git clone·포트 8000 표준화 [[task-001-deploy-automation-port-8000]]
- [x] (5) git push 자동배포·실패 시 자동 롤백 [[task-001-deploy-automation-port-8000]]
- [x] (5) 배포 락 조율 [[task-001-deploy-automation-port-8000]]
- [x] (5) 죽은 launchd 정리 [[task-001-deploy-automation-port-8000]]

### ai-api-watchdog | cron 워치독
- [x] (5) 매분 /health 확인·재기동 [[task-001-deploy-automation-port-8000]]
- [ ] (6) 기능 프로브 기반 판정 [[task-004-llm-slow-model-thrash]]

### m4-host | M4 호스트 설정
- [ ] (6) 배경화면·화면보호기 CPU 회수 [[task-004-llm-slow-model-thrash]]
- [x] (6) NFS 세션 없는 프로세스 접근 제한 우회(로컬 사본 실행)
