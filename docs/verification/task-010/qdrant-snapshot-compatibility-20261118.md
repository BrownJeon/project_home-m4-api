# task-010 — Qdrant Linux/macOS 스냅샷 호환성 실검증

2026-11-18 KST, Codex 메인 직접 실행. production Qdrant/Colima를 계속 유지한 A 사전 격리 시험이다. 운영 전환·root plist 설치·기존 컨테이너 중지는 아직 없다.

## 입력과 격리

- [공식 v1.12.4 배포본](https://github.com/qdrant/qdrant/releases/tag/v1.12.4)의 macOS arm64 archive22943654bytes. local archive SHA `0ef254473a46500f1d49eb1a212575d820b331d9afcfda1bd9ad20b5e030a3c7`, Mach-Oarm64 binary SHA `9c35aa93e2bc44260e991e1b220cd59e3eed82e7ac12133ae33dabfdd6a8f9b9`, --version1.12.4. 공식digest미제공이므로서명검증이라고주장하지않는다.
- onlinefullsnapshot250267136bytes, SHA `8bc0795b9bb6160a0b3fca9892770a220af53b28f38716936f2b4ccce3d201ba`. M4 `~/services/home-m4-api/migration-task-010/qdrant-online-backup-20261118`0700에snapshot/manifest/inventory0600 보존.
- 같은snapshot을기존imageID `sha256:241edb9d7778327516ef218f8c74e1bd61b5ea42cd4f193cb8d0896199705636`의새network-none/reference와native127.0.0.1:16333/16334에복원. 원본storage는열지않았다. reference로그는none드라이버+privateattach파일, native로그도0600. telemetryoff.

## 실패와 보완

첫실행(05:09~05:11, codeSHA c4d85977704092b936c749da9daeb729b1133f3c1fad471b4b42c0e52aef6c1f)은native복원뒤shard로드에서Too many open files(errno24)·exit101로실패했다. reference도exit101이었으나당시private로그수집이없어원인은확정하지않았다. verifier는실패로보고하고자기임시프로세스/container를정리했다. failed workspace는 `isolated-verification-20261118-failed-fd-limit`로보존했다.

직접측정한MacSSH process limit는soft256/hard∞, kernelmaxperproc92160이었다. 기존productionDocker는명시nofile65536/65536였다. 이를근거로 **테스트native자식·reference컨테이너만65536/65536**로설정하고private reference로그/빠른실패진단을보완했다. 전역sysctl/기존VM/기존container설정은변경하지않았다.

## 재시험 결과

05:17:13~05:18:14, 검토·격리QA후codeSHA `91215b1eb9d04635060af581cb9f061823734f9feee68dc82d1db4ca7dea8939`를M4준비폴더에0600배치후실행했다.

| 항목 | 실제 결과 |
|---|---|
| 컬렉션/포인트 | 13개, 합계13983. 양쪽exactcount·collectionconfig·payloadschema일치/green |
| 논리 데이터 | 모든point의ID·payload·모든vector canonical해시를유니크ID/count검사와순서독립집계로대조, 전collection일치 |
| aliases | 양쪽일치(0개) |
| 검색 | 저장vector의exact=true요청, 점수1e-5·동률경계기준의검색동등성전collection통과, boundary tie-count모두0 |
| 종료 | native/reference/attachclient exit0, forced=false, normal_termination=true |
| 정리 | cleanup_ok=true, cleanup_unresolved=false, 임시16333/4해제 |
| 전송 | APIbody합계396939847bytes. 이름/점수/point/vector/payload원문stdout없음 |

검색의exact=true는알고리즘설정이다. 엄격한ID순서/부동소수점비트동일성bool은미기록이라완전히같다고단정하지않는다. 데이터보존의주근거는모든논리point해시다. 이검증은같은snapshot의두복원본을대조하며그뒤계속변하는live원본과무조건동일하다고보지않는다.

실제상태/private결과는M4onlinebackup/isolated-verification-20261118/status.json·private-result.json·events.jsonl에0600보존했다. 실패증거도삭제하지않았다.

## 다음 단계와 한계

운영plist/config는정적검토후05:20:43 M4에staging했다. system설치·old정상종료/coldcopy/finalsnapshot·productionrestore·6333공개·무GUI재부팅은미실행이다. 실제전환전원본에추가된쓰기는최종frozen단계에서새로확보한다. 기존VM/container/data는최종전환시각부터14일이상보존하며삭제별도승인이다.
