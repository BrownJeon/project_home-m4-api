> **최종 상태(2026-11-18 07:06 KST): 무GUI 재부팅 뒤 실제 기능 확인 완료.** [재부팅 결과](headless-reboot-20261118.md)를 따른다. 아래 PID·남은 단계 표기는 재부팅 전 당시 관측 이력이다.

# task-010 — Redis LaunchDaemon 전환 확인

2026-11-18 KST. 사용자 직접 sudo 설치·bootstrap, Codex 메인의 기존 사용자 서비스 중지·실측. 실행파일·config·데이터경로·포트·기존API키를 유지했다.

## 종료·기동

- 04:13:08 직전 GUI/INFO PID1577·UID501·실제8.6.2바이너리·원본config SHA·단일6379·정상persistence/save정책·기존키HTTP200을 확인했다. 메인은 비권한 brew services stop redis를1회 실행(exit0).
- 기존PID1577은04:13:09.609 DB saved on disk, 04:13:09.611 clean exit. 기존job/PID/리스너/agent파일부재 확인. 최종RDB를기존보호백업폴더에별도0600 보존했다.
- 사용자직접sudo bootstrap 뒤04:18:21 조회에서system/com.miraclepenguin.redis running PID63710·UID501 brownjeon·PPID1·runs1/never exited. lstart04:17:28. 정상ready까지약4분19초 중단.
- root plist regular root:wheel0644, SHA b91ced861f7b23cb97537934bd497cbd439b1573e6dd2fff0a3908960bb75d59. UserNamebrownjeon, 기존server/config 인자·WorkingDirectory/log유지.

## 데이터·인증·의존 서비스

| 검증 | 결과 |
|---|---|
| loopback6379 | IPv4/IPv6 모두새PID63710 하나, 양쪽PING PONG |
| Redis/config | 8.6.2, /opt/homebrew/etc/redis.conf, AOFoff·loading0·BGSAVE진행0/statusok |
| 기존RDB 로드 | 새PID로그191 keys loaded/1expired·0.001초·ready |
| 현재RDB | 37846bytes, SHA a8326b0f1d6e31dc35dbc6fde8a4e068fee1d8777da1ac7f599a069f75618581, 정상종료백업과동일 |
| 기존API키 비모델 인증 | /v1/kb/collections 무키401·기존StockInvest키200; 키·본문출력없음 |
| gateway deep | HTTP200, ollama/redis/qdrant=true |
| 이전GUI기동 경로 | 기존PID1577/job/LaunchAgents plist부재, GUIoverride는enabled |

키 수는TTL·동시쓰기로변한다. RDB 바이트 일치는 정상종료저장물의보존근거이며 모든과거쓰기/만료상태의수치일치를의미하지않는다. 기존키인증은메인직접검증이고새발급없음.

Tester는04:19:57~04:20:50 별도읽기전용으로job/UID·단일소켓·양PONG·선택INFO·설치물/인자·옛job/PID/파일부재·deep·최종RDB해시일치를PASS로확인했다. 키값열람·LLM·sudo·서비스변경없음.

**현세션Redis전환은완료, 무GUI재부팅·전체이전은미완료.** OpenClaw/Qdrant전환을계속하며gitcommit/push없음.
