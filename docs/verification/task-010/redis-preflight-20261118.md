# task-010 — Redis 전환 전 직접 확인

2026-11-18 00:17~00:24 KST, Codex 메인. Ollama 전환 뒤 Redis 한 서비스만 준비한다. Redis 중지·기동·system 설치는 아직 실행하지 않았다. sudo는 사용자 직접이다.

## 현재 서비스·설정

- GUI job `gui/501/homebrew.mxcl.redis`, running PID1577, Redis8.6.2. 새 system job/파일/override 없음.
- 기존 agent는 brownjeon:staff0644 일반파일, 인자는 `/opt/homebrew/opt/redis/bin/redis-server /opt/homebrew/etc/redis.conf`, WorkingDirectory `/opt/homebrew/var`, stdout/stderr `/opt/homebrew/var/log/redis.log`, RunAtLoad/KeepAlive=true, 환경키없음.
- loopback IPv4/IPv6의6379만 리슨. `PING=PONG`.
- runtime CONFIG의 dir `/opt/homebrew/var/db/redis`, dump.rdb, appendonly=no, daemonize=no, protected-mode=yes, save `3600 1 300 100 60 10000`. config 파일의 선택 지시문과 대조했다. save는 파일의 별도 override가 없는 기본값이다. 비밀 지시문·키·값은 출력하지 않았다.
- 바이너리 실제 경로 `/opt/homebrew/Cellar/redis/8.6.2/bin/redis-server`, uid501/gid80, 0555. config 일반파일 uid501/gid80/0644. 데이터 dir0755와 로그 dir0755/로그파일0644에 brownjeon 쓰기 가능. `/Library/LaunchDaemons`는 root:wheel0755 실제 디렉터리다.

## 데이터 보존·인증 기준

- 사전 고지 뒤 BGSAVE를 요청하고 in_progress0/statusok·최종 저장시각 `2026-11-18T00:20:57`을 확인했다. 기존 서비스는 계속 실행 중이다.
- 로컬 백업 `/Users/brownjeon/services/home-m4-api/migration-task-010/redis-backup-20261118T0022`는0700. RDB/config/원래agent/manifest 사본은0600이고 원본과 바이트 일치를 확인했다. 비밀 원문은 기록하지 않았다.
- RDB37649bytes, SHA256 `5bc8f7618f30095a84688f2d332fa61f52c43e20af68aae6ac78f1c6075c5c3f`.
- config SHA256 `48e6ccd1fa958b318de21c8a6de870a7d0750b50e2921bf8a3dd82c7680b23fe`, 원래agent SHA256 `a27e93b495bf6038f2f24c276d615db9f0a469dfd6985ea6b45d77b6218be177`.
- keyspace는처음193 keys/165expires, 백업 뒤191/163으로 변했다. 만료·동시쓰기 때문에 단순 숫자 일치를 데이터 보존의 조건으로 삼지 않는다.
- 00:23:41 gateway의 인증 필요 비모델 GET `/v1/kb/collections`는 키 없음401/기존StockInvest 키200이었다. 키·컬렉션명·본문은 출력하지 않았다. 재기동 뒤 같은 기존 키로 다시 확인한다.

BGSAVE 이후 쓰기는 백업에 없을 수 있다. 정상 전환은 원래 RDB 경로를 계속 사용하며, 종료 시 최종 저장·로그·새 로드 상태를 별도로 확인한다. 백업 복원은 별도 판단 대상이며 자동 덮어쓰기하지 않는다. 이 증거는 전환 성공·무GUI 검증 PASS가 아니다.
