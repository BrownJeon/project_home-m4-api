> **최종 상태(2026-11-18 07:06 KST): 이전·무GUI 재부팅 검증 완료.** [실제 재부팅 결과](../verification/task-010/headless-reboot-20261118.md)를 따른다. 아래 준비·대기·미실행·이전 PID는 당시 이력이며 완료한 설치/전환 도구를 다시 실행하지 않는다.

> **현재(2026-11-18 04:18 KST): Redis 단일 LaunchDaemon PID63710 기동·RDB 로드·기존 API 키 인증 확인 완료.** 아래 준비·중지·대기 문구는 당시 이력이다. [실제 전환 증거](../verification/task-010/redis-launchdaemon-20261118.md)를 따른다. 무GUI 재부팅은 남았다.

> **현재(2026-11-18 04:13 KST): 설치 검증·기존 Redis 정상 종료 완료, 사용자 sudo bootstrap 대기. Redis 중지 상태.** 아래 미실행 표현은 준비 당시 이력이며 현재 실행 증거는 task exec-013과 이 문서 마지막 기록을 따른다.

# task-010 Redis LaunchDaemon 이전 계획

정적 파일·전환 명령을 준비했고 00:20:57 KST BGSAVE 완료 및 보호된 로컬 백업을 확인했다. 운영 설치·중지·기동은 아직 미실행이며 기존 승인 범위에서 사전 고지 후 한 단계씩 진행한다. `sudo`는 사용자가 직접 입력한다. 저장소 push나 모델 호출은 필요하지 않다.

## 유지할 설정과 영향

메인이 전달한 2026-11-18 00:17:58 KST 실측 기준 Redis 8.6.2는 `gui/501/homebrew.mxcl.redis` PID 1577에서 실행 중이다. PID와 키 수는 실행 직전에 다시 확인한다.

- 새 system label: `com.miraclepenguin.redis`; 실행 사용자 `brownjeon`(uid 501). root는 plist를 설치하며 Redis 실행은 `UserName`으로 권한을 낮춘다.
- 기존 실행 인자 `/opt/homebrew/opt/redis/bin/redis-server /opt/homebrew/etc/redis.conf`, 작업 경로 `/opt/homebrew/var`, stdout/stderr `/opt/homebrew/var/log/redis.log`, RunAtLoad/KeepAlive를 유지한다. HOME만 `/Users/brownjeon`으로 명시한다.
- 설정은 `bind 127.0.0.1 ::1`, port 6379, protected-mode yes, daemonize no, dir `/opt/homebrew/var/db/redis`, dbfilename `dump.rdb`, AOF off를 유지한다. 설정 파일이나 데이터 파일을 새 경로로 옮기지 않는다.
- 중지부터 정상 기동까지 API 키 인증·rate limit·usage·KB 메타데이터를 사용하는 소비 요청이 일시 실패할 수 있다. 요청 중단 시간은 아직 측정하지 않았다. 서비스 전환은 Redis에만 적용한다.
- 사용자 쓰기 가능한 Homebrew 바이너리를 root로 실행하지 않는다. 타이머 helper나 예약된 후속 실행은 사용하지 않는다.

## 1. 승인 전 준비와 데이터 보존

메인이 기존 Redis에서 BGSAVE를 요청하고 완료를 확인한다. 요청 반환만으로 백업 완료라고 보지 않는다. 작업 중 `rdb_bgsave_in_progress:0`, `rdb_last_bgsave_status:ok` 및 새 저장 완료 시각을 대조하고 실패하면 전환하지 않는다. 키·값은 출력하지 않는다.

메인은 전용 0700 백업 디렉터리를 마련하고 최신 원본 `/opt/homebrew/var/db/redis/dump.rdb`, `/opt/homebrew/etc/redis.conf`, 기존 `~/Library/LaunchAgents/homebrew.mxcl.redis.plist`를 각각 0600 일반 파일로 보존한다. 파일 존재·소유자·권한·크기와 원본/사본 일치를 검증하되 config/RDB 내용은 출력하지 않는다. BGSAVE 이후의 쓰기는 snapshot에 포함되지 않을 수 있으므로 시각을 기록한다. 정상 서비스 전환은 기존 데이터 경로를 계속 사용하며 백업 RDB를 덮어쓰지 않는다.

전환 직전에 다음을 확인한다.

- system label과 `/Library/LaunchDaemons/com.miraclepenguin.redis.plist`가 여전히 없는지 확인한다. 새 충돌이 있으면 중단하고 계획을 재검토한다.
- 기존 agent의 실행 인자와 Redis listener가 위 기준과 같은지 확인한다.
- brownjeon이 실행 파일·설정을 읽고 데이터/로그 경로에 쓸 수 있는지 확인한다. 설정·데이터 디렉터리·로그 경로의 심볼릭 링크와 실제 소유권을 확인한다.
- Redis PING, persistence 상태, keyspace 요약과 기존 유효 API 키의 비모델 인증 요청을 기준값으로 확보한다. 요청 URL·키·응답 내용은 기록하지 않고 성공/실패와 시각만 남긴다.

## 2. plist 설치와 설치물 검증

검토한 plist를 M4 로컬의 아래 staging 경로에 준비하고 SHA·0600·일반파일을 확인한 뒤 사용자가 직접 실행한다. 대상 부재·root 관리 LaunchDaemons 디렉터리는 설치 직전 다시 확인한다. NFS 경로를 사용하지 않는다.

```sh
/bin/test ! -e /Library/LaunchDaemons/com.miraclepenguin.redis.plist && /bin/test ! -L /Library/LaunchDaemons/com.miraclepenguin.redis.plist && /usr/bin/sudo /usr/bin/install -o root -g wheel -m 0644 /Users/brownjeon/services/home-m4-api/migration-task-010/com.miraclepenguin.redis.plist /Library/LaunchDaemons/com.miraclepenguin.redis.plist
```

메인이 설치물의 `root:wheel`, 0644, 일반 파일 여부와 `plutil -lint` 성공을 확인한다. 검토된 파일과 설치물의 바이트 일치 및 Label/UserName/ProgramArguments/WorkingDirectory/HOME/로그 경로를 대조한다. 이 단계에서는 bootstrap하지 않는다. 설치 검증이 실패하면 다음 단계로 진행하지 않는다.

## 3. 사전 고지된 전환 — 중지 관찰과 사용자 sudo 기동 분리

자동 stop→bootstrap 연쇄와 PID 파싱 파이프라인은 사용하지 않는다. 사용자 설치 완료 응답 후 아래 순서로 실제 관찰한다. 메인은 중지 직전 “Redis를 중지·정상 저장 확인 후 sudo 기동 명령을 제공하며 API 인증 등이 수 분 중단될 수 있음”을 고지한다. 이미 승인한 한 서비스씩 전환 범위이며 별도 방식 선택을 다시 요구하지 않는다.

1. 메인은 root 설치물 검증 후 기존 GUI job PID와 Redis INFO의 process_id가 같고 UID501·실제 Redis 실행 파일·인자·기존 config 해시가 맞는지 확인한다. Redis-cli, launchctl, ps, lsof 각 종료코드를 따로 검사하며 파이프라인의 마지막 종료코드로 앞 명령의 실패를 가리지 않는다. 6379가 해당 서버만을 가리키는지도 확인한다.
2. save 규칙이 비어 있지 않고 BGSAVE가 진행 중이 아닌지, persistence 정상과 유효 API 인증을 확인한다. 기존 로그 `/opt/homebrew/var/log/redis.log`의 inode와 EOF byte offset, RDB mtime 및 관측 시각을 기록한다. 이 표적 확인이 오래되거나 상태가 바뀌면 다시 확인한다.
3. 메인은 brownjeon의 비권한 명령을 **한 번만** 실행한다. 사용자 쓰기 가능 실행 파일을 root로 실행하지 않는다.

```sh
/opt/homebrew/bin/brew services stop redis
```

4. 메인은 stop 종료코드와 함께 다음을 실제 확인한다. 하나라도 실패/불명확하면 기동 명령을 제시하지 않고 원인과 복구 상태를 보고한다.
   - GUI job이 정확한 서비스 부재 응답으로 미등록인지 확인한다. 조회 오류를 부재로 처리하지 않는다.
   - 직전 기존 PID가 사라졌는지 확인한다. ps 종료1·빈출력만 부재로 인정하며 PID 잔존/재사용·조회 오류는 중단한다.
   - lsof6379 조회의 종료1·빈출력만 빈 포트로 인정한다. 잔여 리스너와 경고/조회 오류는 중단한다.
   - 기존 로그 inode가 같고 기록한 offset 이후 해당 기존 PID의 **최종 DB 저장 성공과 정상 종료**가 확인되는지, RDB 최종 mtime이 종료 관측과 일치하는지 확인한다. 새 로그 부분의 승인된 상태 문구만 기록하며 전체 로그/키는 출력하지 않는다. 강제 종료·저장 실패·정상 종료 미확인은 최신 데이터 보존 성공으로 해석하지 않는다.
   - 기존 user agent 파일의 제거/보존과 비활성 상태를 확인해 GUI 재로그인 중복을 막는다. 백업은 유지한다.
5. 위 조건을 모두 확인한 뒤 메인은 즉시 사용자에게 아래 **단순한 기동 명령**을 제공한다. `sudo`는 사용자가 직접 입력하며, 메인은 기동 직후 §4를 검증한다. 입력을 기다리는 동안 Redis가 중지되어 있으므로 정상 사용 상태라고 보고하지 않는다. 사용자 응답/입력이 지연되면 명령 전달 직전 6379와 기존 PID 부재를 새로 확인한다. 조회와 사용자 입력은 원자적이지 않으므로 기동 직후에도 새 job/PID·단일 listener를 반드시 대조한다.

```sh
/usr/bin/sudo /bin/launchctl bootstrap system /Library/LaunchDaemons/com.miraclepenguin.redis.plist
```

기동 실패 뒤 같은 명령을 반복하거나 다른 Redis를 무조건 실행하지 않는다. 실제 system job/listener/데이터 상태로 §5 복구를 선택한다. 이 분리형 절차는 사용자 응답 시간 동안 수 분 중단이 생길 수 있다. 키·값 변경이나 백업 자동 복원은 하지 않는다.

## 4. 전환 검증

메인이 읽기 전용 관찰과 비모델 요청으로 다음을 확인한다.

1. `system/com.miraclepenguin.redis`가 실행 중이고 Redis 프로세스 사용자가 brownjeon인지, 실행 인자·데이터 경로가 유지되는지 확인한다. 구 gui agent가 미등록이고 기존 `~/Library/LaunchAgents/homebrew.mxcl.redis.plist`가 제거됐는지 확인한다. plist가 남았다면 해당 label disabled 상태를 확인하거나 보존 이동하여 다음 GUI 로그인 시 중복 기동을 막는다. 현재 미등록과 재로그인 자동 기동 방지는 별도로 기록한다. 기존 plist 백업은 유지한다. 6379 서버가 하나인지 확인한다.
2. IPv4/IPv6 loopback listener를 확인하고 `redis-cli -h 127.0.0.1 -p 6379 PING`과 `redis-cli -h ::1 -p 6379 PING`의 PONG을 확인한다. 인증 요구가 있으면 기존 비밀 주입 방식을 사용하고 토큰을 argv·로그·출력에 넣지 않는다.
3. 기존 save 정책(`3600 1 300 100 60 10000`)·RDB 활성 상태를 전환 직전에 다시 확인한다. stop 뒤 기존 PID의 로그에서 최종 DB 저장 성공과 정상 종료를, 새 PID에서는 로드/기동 성공을 제한된 필드로 대조한다. RDB 최종 mtime과 새 persistence 상태도 확인한다. 저장 실패·강제 종료·정상 종료 미확인이 발견되면 백업을 최신 데이터로 간주하지 않고 가능한 손실·복구 선택을 보고한다. 백업을 자동 덮어쓰지 않는다. persistence의 로드/저장 오류가 없고 AOF off가 유지되는지 확인한다. keyspace는 만료/동시 쓰기로 변하므로 기존 193 keys/165 expires와의 숫자 일치를 강제하지 않는다. 비밀 값을 읽거나 열거하지 않는다.
4. 기존 유효 키로 gateway의 인증이 필요한 비모델 endpoint를 한 번 호출하고 성공 여부만 확인한다. 배정된 키의 권한에 맞는 endpoint를 메인이 선택하며 키를 새로 발급하거나 설정을 변경하지 않는다. PING만으로 API 인증 보존을 통과 처리하지 않는다.
5. 단기 재관찰로 PID 반복 교체·로그 권한 오류·RDB 로드 실패가 없는지 확인한다. 무GUI 재부팅 시험은 이 단계에 포함하지 않으며 후속 승인과 전체 이전 검증이 필요하다.

## 5. 실패 시 복구

새 root plist가 설치된 실패 복구에서는 먼저 사용자가 system label을 disable한다. bootout만 하고 파일을 남기면 다음 부팅에 재등록될 수 있으므로 이 override를 실제 확인한다. 관찰한 system job이 존재할 때만 bootout을 이어 실행한다. job이 없으면 bootout을 불필요하게 반복하지 않는다.

```sh
/usr/bin/sudo /bin/launchctl disable system/com.miraclepenguin.redis
# 메인이 실제 job 존재를 확인한 경우에만:
/usr/bin/sudo /bin/launchctl bootout system/com.miraclepenguin.redis
```

메인이 system Redis 종료와 6379 listener 해제를 확인한 뒤, 사용자가 기존 사용자 세션에서 아래를 실행한다. system job이 계속 살아 있거나 bootout에 실패하면 brew start를 이어 실행하지 않는다.

```sh
/opt/homebrew/bin/brew services start redis
```

메인이 gui agent와 PING·비모델 API 인증을 다시 확인한다. 재기동에는 원래 데이터 경로를 사용한다. RDB/config 백업 복원은 데이터 손실 가능성이 있으므로 자동 실행하지 않고 원인·복원 시점·영향을 제시해 별도 승인받는다. plist가 디스크에 남아 있어도 system override=disabled·job미등록이어야 하며 재부팅 중복을 막는 이 상태를 별도로 기록한다. 재시도는 disable 원복(enable) 필요 여부를 포함해 다시 검토하고 승인 범위에서 진행한다.

## 정적 검증과 한계

작성자는 로컬 plist 구문·필드·실행 인자 정합성만 검사한다. 이 검사는 M4의 경로 접근성, launchctl bootstrap, Redis 기동, 데이터 보존, API 인증 또는 무GUI 동작을 증명하지 않는다. 위 실측값은 메인 전달이며 작성자가 운영 장비에서 재측정하지 않았다.

## 메인 직접 준비 증거 (2026-11-18)

- 00:20:57 BGSAVE 완료(status ok), PING PONG. 백업 폴더 `/Users/brownjeon/services/home-m4-api/migration-task-010/redis-backup-20261118T0022` mode0700, RDB/config/기존agent와 manifest는0600. 원본/사본 바이트 일치를 확인했다. 스냅샷은37649bytes, 이후 쓰기·만료는 계속 발생한다.
- RDB SHA256 `5bc8f7618f30095a84688f2d332fa61f52c43e20af68aae6ac78f1c6075c5c3f`, config SHA256 `48e6ccd1fa958b318de21c8a6de870a7d0750b50e2921bf8a3dd82c7680b23fe`, 기존agent SHA256 `a27e93b495bf6038f2f24c276d615db9f0a469dfd6985ea6b45d77b6218be177`. 비밀 내용은 출력/기록하지 않았다.
- 새plist SHA256 `b91ced861f7b23cb97537934bd497cbd439b1573e6dd2fff0a3908960bb75d59`. config/runtime의 선택 설정과 경로 읽기/쓰기 권한을 대조했다. 새 system label override와 설치물은 아직 없다.

- 00:27:10 새plist를 위 staging 경로에 uid501/0600 일반파일로 신규 생성했고 원본 SHA 일치·M4 plutil OK·기존 Redis PONG을 확인했다. system 설치·stop·bootstrap은 아직 없다.

- 내부 Reviewer 최종 정적 검토 PASS와 Tester 정적 QA PASS를 수신했다. 실제 Redis 설치·전환/영속 데이터/인증/무GUI 시험 PASS를 뜻하지 않는다. 현재 사용자 동작은 §2 root 설치 한 건이며 서비스는 계속 실행 중이다.

## 실제 중지 결과 — 2026-11-18 04:13 KST

사용자 설치물은 검토본SHA·root:wheel0644·UserNamebrownjeon으로 확인했다. 기존GUI/INFO PID1577·UID501·바이너리·설정·단일리스너와 기존API키 인증HTTP200을 재확인한 뒤 메인이 비권한 brew stop을 한 번 실행했다. exit0, 최종 DB saved04:13:09.609·clean exit04:13:09.611. 기존 job/PID/agent파일 부재와 6379 빈 상태를 확인했다. 최종RDB37846bytes/SHA a8326b0f1d6e31dc35dbc6fde8a4e068fee1d8777da1ac7f599a069f75618581를 별도0600으로 보존했다. 현재 Redis 중지·사용자 직접 sudo bootstrap 대기이며 새 daemon 성공은 아직 미검증이다.
