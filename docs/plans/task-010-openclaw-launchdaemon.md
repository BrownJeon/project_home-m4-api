> **철회 — 2026-11-18 04:38 KST 사용자 결정.** OpenClaw는 삭제 예정이므로 이번 LaunchDaemon 이전에서 gateway·daily 모두 제외한다. 운영 삭제/중지 승인은 아니다. 아래는 미실행 제안 이력이며 실행하지 않는다. 스테이징 도구도 실행하지 않고 `docs/verification/task-010/retired-openclaw-staging.py.txt`로 보관했다.

# task-010 OpenClaw gateway LaunchDaemon 전환 계획

대상은 gateway만이다. daily는 RunAtLoad 시 초안 덮어쓰기 영향과 실행 시점에 대한 사용자 결정 대기이며 이번 실행에 포함하지 않는다. 아래 운영 단계는 미실행이며 대상·명령·중단·복구를 사전 고지한 뒤 진행한다. sudo는 사용자가 직접 입력한다.

## 준비와 보호

메인 2026-11-18 04:19 실측은 GUI `ai.openclaw.gateway` PID 1573, node 25.6.1, package 2026.3.13이며 기존 환경의 service version은 2026.2.15다. 버전 차이를 자동 수정하지 않는다. 기존 프로세스 시작 시각보다 파일 mtime이 앞이라는 관찰도 전환 직전에 재확인한다. loopback 18789(v4/v6), 18791, 18792를 유지한다. GUI 원본 plist는 토큰을 포함하므로 전체 출력·저장소 복사·토큰 placeholder 작성을 금지한다.

`stage-openclaw-gateway.py`는 M4 hostname `m4-api-server`, uid/euid 501에서만 실행 가능하다. 고정 원본 `~/Library/LaunchAgents/ai.openclaw.gateway.plist`를 읽고 기존 보호 부모 `/Users/brownjeon/services/home-m4-api/migration-task-010`(uid501,0700)을 검사한다. source는 uid501의 일반 파일, 0600 또는 0644여야 한다. 예상 Label·인자·환경 키·토큰 nonempty·HOME 등 불변 조건과 system plist/job 부재를 확인한다. 파일에 원본 전체 필드를 보존하고 `UserName=brownjeon`만 추가한다. WorkingDirectory를 추가하지 않는다. 토큰은 파일→RAM→M4 파일로만 복사하며 출력하지 않는다.

메인이 검토된 도구를 M4에 준비하고 실행한다. 도구 자체의 배치 방법·해시는 메인이 기록한다. 실행 경로는 실제 검토된 경로를 사용한다. 도구는 sudo/서비스 호출/종료/기동을 하지 않는다. `launchctl print`는 system job 부재 확인에만 사용한다.

산출물은 보호 부모 아래 staging `ai.openclaw.gateway.plist`(0600), 새 `gateway-backup-20261118`(0700) 안의 `original-agent.plist`와 private manifest(각0600)다. 기존 대상이 있으면 덮어쓰지 않고 실패한다. 일부 생성 후 실패 시 기존 서비스는 계속 유지되며 부분 산출물을 보존해 원인을 확인한다. 실패를 이유로 자동 삭제·재시도하지 않는다. 원본 chmod는 도구가 수행하지 않으며 필요하면 메인이 별도 고지 후 처리한다.

## root 설치와 검증

사용자가 실행한다.

```sh
/usr/bin/sudo /usr/bin/install -o root -g wheel -m 0600 /Users/brownjeon/services/home-m4-api/migration-task-010/ai.openclaw.gateway.plist /Library/LaunchDaemons/ai.openclaw.gateway.plist
```

메인은 설치물이 root:wheel/0600/일반 파일인지, plutil 구문·검토 산출물과 바이트 일치·UserName brownjeon·원본 환경 동일 여부를 확인한다. 토큰 값이나 plist 전체 대신 동일 여부 bool만 보고한다. sudo로 사용자 쓰기 가능한 node 바이너리를 직접 실행하지 않는다. 설치 검증 전에는 GUI 서비스를 중지하지 않는다.

## 분리된 중지·기동

수분 중단과 WebSocket 재접속 가능성을 고지한다. 메인은 fresh GUI label/PID·시작시각·실행 바이너리·인자와 포트의 단일 소유를 다시 확인한다. 예상과 다르면 중단한다. root job이 아직 없는지도 확인한다.

승인된 중지 단계에서 메인이 brownjeon GUI domain을 disable하고 bootout한다. 기존 agent는 새 0700 disabled 폴더로 보존 이동하고 파일0600을 확인한다. 원본 삭제·내용 변경은 하지 않으며 이동 경로를 기록한다.

```sh
/bin/launchctl disable gui/501/ai.openclaw.gateway
/bin/launchctl bootout gui/501/ai.openclaw.gateway
```

명령 실패 시 연속 실행하지 않고 실제 job/PID/포트를 확인한다. 메인이 구 job·PID 부재와 18789/18791/18792 listener 해제를 확인한 뒤 사용자에게 단순 기동 명령을 안내한다.

```sh
/usr/bin/sudo /bin/launchctl bootstrap system /Library/LaunchDaemons/ai.openclaw.gateway.plist
```

자동 예약·타이머·stop/start 연쇄는 사용하지 않는다. bootstrap 실패 시 반복 실행하지 않고 실제 system job 존재와 포트를 먼저 확인한다.

## 기동 확인

메인은 system 단일 job/PID, UID501, 원래 인자, loopback listener와 GUI job 부재를 확인한다. 로컬 `/healthz` HTTP200의 ok/status, `/readyz` HTTP200의 ready/failing/uptimeMs를 필요한 상태 bool로만 확인한다. 인증된 다음 RPC probe는 전체 JSON을 출력하지 않고 종료 코드와 ok/targets 연결 성공 bool만 추출한다. probe가 토큰을 필요로 할 경우 기존 private 주입 경로를 사용하며 argv·로그에 토큰을 넣지 않는다.

```sh
/opt/homebrew/bin/node /opt/homebrew/lib/node_modules/openclaw/dist/index.js gateway probe --json
```

위 probe 명령의 stdout/stderr는 반드시 메인의 보호된 파서로 캡처하며 터미널로 그대로 흘리지 않는다. 실패 stderr에도 비밀이 있을 수 있어 원문 출력하지 않는다. LLM 호출이나 daily 실행은 검증에 포함하지 않는다. 단기 재관찰에서 재시작 반복·로그 권한 오류도 확인한다. HTTP200만으로 인증된 RPC 정상 또는 무GUI 재기동 PASS를 주장하지 않는다.

## 실패 복구

사용자가 새 system job을 disable하고, 실제 job이 존재하면 bootout한다. 두 명령은 상태를 확인하며 별도로 실행한다.

```sh
/usr/bin/sudo /bin/launchctl disable system/ai.openclaw.gateway
/usr/bin/sudo /bin/launchctl bootout system/ai.openclaw.gateway
```

메인이 새 PID 종료·모든 대상 포트 해제를 확인한 후 보존한 원래 GUI agent를 원위치로 복귀시키고 owner501/0600 및 원본 해시를 확인한다. brownjeon에서 GUI enable 후 bootstrap하며 각 단계 실패 시 상태를 확인하고 멈춘다.

```sh
/bin/launchctl enable gui/501/ai.openclaw.gateway
/bin/launchctl bootstrap gui/501 /Users/brownjeon/Library/LaunchAgents/ai.openclaw.gateway.plist
```

복구도 동일한 HTTP·RPC·단일 job 검증을 수행한다. system 설치물 보존/제거와 disabled 상태를 구분해 기록한다. system disable override가 남으면 후속 재시도 전에 사용자 sudo enable이 필요하므로 자동 재시도하지 않는다. 토큰·기존 환경 변경이나 backup 삭제는 하지 않는다. 본 계획은 GUI 로그인 없는 재부팅 시험과 전체 task 완료를 대신하지 않는다.
