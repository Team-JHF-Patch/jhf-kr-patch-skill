# Release And Handoff

## 목적

원격 공개 릴리즈(`Stage 5T->7P source-tag-first`), `A1~E5` 결속 체크리스트, `Human Gate 1·2`, 엔드유저 설치 및 법적 고지, 게임 업데이트 후 유지보수, `session_boot.md` 기반 repo-local 핸드오프를 정의한다.

## 저장소 토폴로지 (`single-repo` 기본, `dual-repo` 선택)

- **기존 계약 우선**: 프로젝트에 명시적인 저장소 분리 계약이 있으면 그 계약이 최우선한다. 예시는 별도 릴리즈 계약 문서, 별도 공개 `release` remote, `candidate_stage`/`release_finalize`다.
- **기본값과 충돌 중단**: 위 흔적이 없고 소스 저장소와 GitHub Release 대상 `owner/repo`가 같으면 `single-repo`를 기본값으로 적용한다.
  - `pipeline.md`나 `<title>_profile.json`에 `release_topology`를 선언했다면 실제 대상과 일치해야 한다. 충돌하거나 불명확하면 `A2` 전에 중단한다.
  - 확정된 토폴로지와 대상 `owner/repo`는 같은 `vN` 안에서 바꾸지 않는다.
- **`single-repo` (기본)**: 개발 소스와 GitHub Release가 같은 저장소다. 로컬 clean trunk만 사용하며 `A -> B -> C -> E`로 진행한다(`D1~D4`는 `Not applicable`).
- **`dual-repo` (선택)**: 비공개 `source` 저장소와 별도 공개 `release` 저장소를 분리한다. `source`는 로컬 clean trunk를 유지한다. 공개 `release` 저장소의 모든 공개 릴리즈에서는 `B1/B3` `release/*` 커밋, `C3` `candidate_stage`, `D1-D4` PR rebase merge, `release_finalize`를 수행한다.

## Stage 5T -> 7P `source-tag-first` 상태 머신과 `A1~E5` 체크리스트

- 원격 변이(`A3`, `dual-repo D1~D3`, `E2`, `E4`)는 `evidence-and-safety-gates.md`의 분리 동의 행과 `approval_span`을 따른다.
- **실행 도구 원칙**: 기존 프로젝트에 canonical guard(`publication_guard` 등)가 있으면 그 정본 명령만 사용한다. 전용 guard가 없는 일반 `single-repo` 프로젝트는 표준 `git tag`와 `gh release` CLI(API)로 같은 불변식을 검증하며 수행한다.
- **원격 인증 원칙**: 지정 계정 CLI 토큰 조회(`gh auth token --hostname <host> --user <account>`)를 우선 사용하고, 실패 시 credential helper로 폴백한다.
  - `/user` login 일치 검증을 통과하기 전에는 fail-closed 중단한다.
  - 토큰 값은 로그, 리포트, 문서에 출력하지 않는다.

### A. 시작 및 태그 (`Stage 5T`, 공통)

- `A1`: `git fetch origin`(또는 원격 직접 조회) 직후 `main`(`dual-repo`는 `source` `main`) clean과 `HEAD == origin/main`을 확인한다. 조회 실패나 remote 불일치 시 중단한다.
- `A2`: 요청 버전, 채널, 토폴로지, 대상 `owner/repo`를 검증한다. 실패한 버전 태그도 재사용하지 않는다.
- `A3`: annotated tag를 push(`dual-repo`는 `source` 저장소)하고 원격 peeled commit을 readback한다.

### B. `Human Gate 1`: 릴리즈 노트(narrative) 검토

- `B1`:
  - `single-repo`: `<artifact_dir>/release_plans/<version>/`(`git check-ignore -q` 확인)에 릴리즈 노트, 변경 요약, `baseline_state`(`present` | `verified_absent` | `lookup_failed`)를 기록한다.
    - 태그 commit은 변경하지 않으며, `CHANGELOG` 불일치 시 아래 반려 규칙을 적용한다.
  - `dual-repo`: 공개 `release` 저장소 clean `release/*` 브랜치에서 `prepare-plan`으로 같은 `baseline_state`와 `A3` source tag/commit을 봉인한다.
  - `baseline_state` 판정(공통): `present`는 live latest stable(`release_id`, `tag`, `target_commit`)을 봉인한다. `verified_absent`(신규 저장소 또는 pre-release 전용)는 대상 저장소와 조회 성공을 증명하고 최초 변경 범위를 적는다. `lookup_failed`는 즉시 중단한다.
- `B2` (공통): `present`이면 직전 pre-release 유무와 관계없이 live latest stable 대비 전체 변경과 preview를 사람이 검토한다. `verified_absent`이면 최초 변경 범위와 preview를 검토한다. 검토 결과는 `evidence-and-safety-gates.md` 동의 템플릿으로 기록한다.
  - preview, 최종 `RELEASE_NOTES.md`, 패키지 내부 노트는 단일 공통 렌더러로 생성한다.
  - 선택적 GFM Markdown 표를 쓸 때는 열 수 불일치, 파이프 이스케이프, 금지어(내부 경로, 민감정보)를 fail-closed 검증한다.
- `B3`: `single-repo`는 승인본을 `<artifact_dir>/release_plans/<version>/`에 보관하고 릴리즈 완료 전 삭제하거나 덮어쓰지 않는다. `dual-repo`는 `release/*` 브랜치에 커밋한다. 양쪽 모두 Gate 1 승인 전에는 `package`를 실행하지 않는다.

### C. 단일 빌드 및 `Human Gate 2`: 아티팩트와 호환성 검토 (`Stage 5` + `Stage 6`)

- `C1`: `source_provenance.json`의 `HEAD == A3 peeled commit`이고 `dirty=false`인 sealed artifact를 선택한다.
- `C2`: 승인된 release plan으로 `package`를 1회 실행하고, 같은 트랜잭션의 dir과 ZIP에 대해 Stage 6 `verify-package`를 통과한다.
- `C3`:
  - `single-repo`: `<artifact_dir>/release_candidates/<version>/manifest.json`(`git check-ignore -q` 확인, 릴리즈 완료 전 삭제 금지)에 핵심 5축을 결속한다.
    - 핵심 5축: (1) 버전, 채널, 대상 `owner/repo`, (2) `A3` 태그와 peeled commit, (3) `artifact_id`와 `source_provenance`, (4) 승인 노트와 plan 해시, (5) Stage 6 proof와 ZIP 이름/SHA-256.
  - `dual-repo`: `candidate_stage stage`로 Gate 1 plan/changes와 Stage 6 proof를 공개 `release` 브랜치 후보에 결속한다.
- `C4`: 사람이 최종 노트, ZIP 내부 노트, 런처 버전, ZIP 이름, 크기, SHA-256, 실행 가능 런처를 검토한다. 순환 해시 모순을 막기 위해 ZIP 내부 노트에는 ZIP 자기 자신의 SHA-256을 넣지 않는다.
- `C5`: updater나 검증 로직을 바꿨다면 직전 지원 버전의 실제 metadata와 layout을 기준으로 candidate 조회 및 handoff 호환성을 판정한다.
  - 허용 enum: `passed` | `not_applicable` | `manual_only_approved` | `failed`.
  - `E1` 진입은 `passed`, `not_applicable`, `manual_only_approved`만 허용한다. `failed` 후보는 수동 설치 안내 문구만으로 통과할 수 없다.

### 통합 반려 및 실패 복귀 규칙

| 상황 | 필수 복귀·처리 |
| --- | --- |
| `Gate 1` 반려 (외부 `plan / changes / preview`만 변경) | 같은 `vN`·`A3` 태그 유지, 새 revision으로 재생성(이전 승인본 덮어쓰기 금지)하고 `B2`부터 재승인 |
| `Gate 1` 반려 (태그된 `CHANGELOG`·소스·버전 표기 변경 필요) | 태그 이동 금지, **새 `vN`으로 `A1`부터 재시작** |
| `Gate 2` 반려 (공개 노트 narrative만 변경) | `C3` manifest 및 `Gate 1`과 `Gate 2` 승인을 무효화하고 `B1`부터 다시 진행한다. 새 plan으로도 패키지 입력과 ZIP SHA-256 불변임을 증명할 때만 기존 ZIP에 재결속하고, 불가하면 새 `vN`으로 진행한다. |
| `Gate 2` 반려 (패키지 바이트·버전·ZIP 내부 노트 변경 필요) | 기존 `vN` 재사용 금지, **새 `vN`으로 `A1`부터 재시작** |
| `C2` / `C5` / `E1` / `E3` 실패 | 바이트나 결속 결함 수정이 필요하면 새 `vN`으로 `A1`부터 다시 시작한다. 단순 네트워크와 전송 오류는 동일 바이트로 재검증하고 실패 draft는 private으로 보존한다. |

### D. `release` PR 수렴 (`dual-repo` 전용)

- `single-repo`: `D1~D4`를 `Not applicable (single-repo)`로 기록한다. `C4`/`C5` 승인 완료, `main` clean, `A3` 태그와 현재 ZIP/노트 해시 일치를 확인한 뒤 `E1`로 진입한다.
- `dual-repo`: `D1` candidate 커밋과 push -> `D2` `main` 대상 PR 생성 -> `D3` 체크와 diff 확인 후 **rebase merge** -> `D4` canonical `release` checkout에서 `release_finalize`.
  - `release_finalize`는 병합된 전용 `release/*` worktree와 로컬 브랜치만 정리한다.
  - `git fetch origin` 직후 `main == origin/main` clean과 readback을 확인한다.
  - release tag, ignored receipt, untracked 증거는 보존한다.
  - `D4` 전에는 `E1`을 금지하며, Stage 7 재조회도 canonical checkout을 사용한다.

### E. 비공개 draft 업로드 및 채널 공개 (`Stage 7D` -> `Stage 7P`)

- `E1`:
  - 공통: 대상 `owner/repo`, 디스크 실제 ZIP 재해시 일치, `baseline_state` 재조회 일치, `C4`/`C5` 승인을 확인한다. `verified_absent` 상태에서 stable이 새로 생겼으면 `B1`로 복귀한다.
  - `single-repo`: 승인된 `A3` 태그와 peeled commit이 package, candidate, GitHub tag와 일치하는지 확인한다.
  - `dual-repo`: `source` `A3` 태그/peeled commit과 공개 `release` `D4` commit, 공개 태그 미생성/충돌 여부를 분리 검증한다. 이어 `publication_guard validate-candidate`로 author/merger, PR provenance, immutable-release를 확인한다.
- `E2`: 항상 `draft=true`, `make_latest=false`, API/CLI 전용으로 생성한다(`draft=false` 직행 금지).
  - `single-repo`: `A3` annotated tag 기준.
  - `dual-repo`: `target_commitish`를 `D4` commit SHA로 고정한다. 다른 commit을 가리키는 동일 이름 충돌 태그가 있으면 중단한다.
  - 생성 직후 API로 원격 상태를 봉인하며 불일치 시 공개하지 않는다. 봉인 항목은 `owner/repo`, `release_id`, 태그/peeled commit, `draft`, `prerelease`, 본문 해시, 전체 asset ID/이름/크기/digest, `baseline_state`다.
- `E3`: 같은 자격증명으로 private asset을 인증 재다운로드해 SHA-256, `packaged backend`, restore closure를 재검증한다.
- `E4`: 별도 명시 공개 요청(`approval_span: batch` 제외)을 확인한다.
  - publish 직전에 `E2`에서 봉인한 동일 스키마를 재대조해 일치할 때만 기존 exact draft를 `publish`한다. 대조 항목은 `owner/repo`, `release_id`, 태그/peeled commit, `draft`, `prerelease`, 본문 해시, 전체 asset ID/이름/크기/digest, `baseline_state`다.
  - `stable`: `draft=false, prerelease=false, make_latest=true`.
  - `pre-release`: `draft=false, prerelease=true, make_latest=false`.
  - pre asset 재사용과 2차 빌드는 금지한다.
- `E5`: 최종 API audit readback을 수행한다. 불일치 시 `public channel proof`를 인정하지 않는다.

| 검증 항목 | `single-repo` | `dual-repo` |
| --- | --- | --- |
| `A3` 태그(`dual-repo` 시 `source` 태그) peeled commit | 필수 | 필수 |
| 공개 대상 태그·commit | 승인된 `A3` commit과 일치 | `D4` release commit 및 `release` 태그 peeled commit과 일치 |
| Release PR provenance | 해당 없음 | 필수 |
| Actor·release ID·asset ID·본문 해시·asset digest | 필수 | 필수 |
| `pre-release` / `stable` latest 조건 | pre는 불변 / stable은 exact latest | 동일 |

### 표준 릴리즈 완료 보고 블록

```text
Release topology: <single-repo|dual-repo>
Requested channel/version: <channel> <version>
Highest proven stage: <Stage/substage>
Human Gate 1: <approved|not approved> (<plan hash>)
Human Gate 2: <approved|not approved> (<manifest hash>)
Remote state: <not created|draft|pre-release|stable/latest>
Executed checklist: <A1..E5 IDs>
Not applicable: <none|D1..D4 (single-repo)>
Not executed: <remaining IDs>
Hard blockers: <none|items>
Evidence: <A3 tag/commit|plan hash|ZIP sha|release/asset id>
```

### Release Claim 조건 (단일 정본)

- `package proof`: 패키지 내용, 체크섬, 금지 자산과 절대경로 `0`건, clean/temp `verify-package`(dir/ZIP), 복원 closure 확인.
- `apply proof`: 스테이징 또는 승인된 `<game_root>`에서 apply와 restore 확인.
- `draft download proof`: 비공개 draft 인증 재다운로드의 SHA-256, `packaged backend`, restore closure 일치 확인.
- `public channel proof`: 요청 채널 공개와 `E5` API audit readback(채널별 latest 조건 포함) 완료.
- `runtime-visible proof`: 같은 실행의 화면과 관측(`RUNTIME_SMOKE` / same-run L4) 확보.

## 엔드유저 설치·제거 가이드와 법적 고지

배포 README에는 아래 항목을 필수로 적는다(OS 고정 절대경로와 레지스트리 루트 하드코딩 금지).

- **대상 경로 탐색**: 사용자 직접 지정, 런처 상대 탐색, 플랫폼 클라이언트 라이브러리 매니페스트 동적 파싱(`launcher-and-runtime-hook.md`).
- **백업과 소유권 보호 복원**: `apply` 시 `_originals/manifest.json`과 외부 백업을 봉인한다. 기본 `restore`는 사전 전수 검증 후 하나라도 불일치하면 무변경 중단하고 플랫폼 무결성 검사를 안내한다(`launcher-and-runtime-hook.md`).
- **제거와 다국어 공존**: 병존 경로를 우선하고, 불가하면 완전 복원을 보장한다.
- **법적 고지(`LICENSE_NOTICE.txt` 등)**: 팬 제작 패치 고지, 원본 파일/실행파일/사유 자산 미포함, 상업 배포와 일괄 재배포 금지, 면책, 저작권 귀속, 번역 재사용 조건을 명시한다.

## 게임 업데이트 및 저장소 이전 후 유지보수

1. 원본 해시와 업데이트 후 해시를 비교해 `<artifact_dir>/reports/<title>_post_update_diff.json`을 생성한다.
2. 변경 결과별로 분기한다.
   - 무변경: 기존 apply와 restore를 유지한다.
   - 변경 + 재추출 가능: 재추출, `stable_id` 재매핑(변경 행 `needs_context` 회귀), 재빌드를 수행한다.
   - 재추출 불가 또는 구조 변경: 적용 불가를 안내한다. 부분 복원은 별도 명시 모드와 사용자 동의가 있을 때만 `patched_sha256` 일치 파일에 한해 수행한다. 업데이트가 덮어쓴 파일은 플랫폼 무결성 검사를 안내한다.
3. 해시가 달라진 파일에 구버전 패치를 그대로 적용하지 않는다.
4. **저장소 또는 조직 이전(Transfer)**: 단일 정책 파일, 런처 업데이터, 가드의 `owner/repo`를 일괄 갱신한다. 구 소유자 계정 보유와 구 슬러그 비움(`301` 리다이렉트 유지 및 선점 방지)을 확인한다. 업데이터는 다운로드 SHA-256 대조를 필수로 수행하며 가능하면 저장소 ID와 서명 검증을 권장한다.

## 핸드오프 (Repo-Local)

- repo-local 기록: `tooling/notes/session_boot.md`, `<title>_master_status.md`, `<title>_guide_state.md`(사용 시), 필요 시 `templates/evidence-packet.md`, `<artifact_dir>/reports/*.json`.
- 충돌이나 상태 불일치가 발견되면 최신 repo-local 실측 증거와 `evidence-packet.md` 기록을 우선한다.

```markdown
## Handoff

- phase_completed:
- stop_line:
- repo_packet:
- repo_reports:
- next_command:
- human_gate:
- do_not_claim:
- invalidation_conditions:
```

## 금지

- 브라우저 UI, Computer Use, 파일 선택창 자동화로 Stage 7 원격 변경을 수행하지 않는다.
- 실패한 draft를 무단 삭제하거나 태그와 공개 릴리즈를 이동하거나 재사용하지 않는다.
- 실행하거나 관측하지 않은 단계를 핸드오프에서 완료 상태로 적지 않는다.
