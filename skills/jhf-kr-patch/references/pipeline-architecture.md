# Pipeline Architecture

## 목적

프로토타입을 넘어 반복 가능한 빌드, 검증, 적용, 배포로 들어간 프로젝트의 아래 계약을 정의한다.

- Stage 0 진입 부트스트랩과 단일 패치 CLI/전용 guard 분리
- 논리 루트 주입 및 절대경로 유입 차단 게이트
- Stage 0~7P 상태 머신과 선언적 테스트 스위트
- clean-trunk/worktree 통합 계약(`single-repo` 기본, `dual-repo` 선택)

## Stage 0 진입 전 부트스트랩 조건

- Phase 3A 정적 추출 완료 또는 기존 워크북 보유로 Phase 4+ 반복 운영에 들어가는 타이틀은 먼저 **단일 패치 패키지 CLI(`tooling.<pipeline_pkg>.cli`)** 와 최소 **`suite_manifest.json`** 골격을 구축한다(담당: `jhf-kr-patch`).
- CLI가 아직 구축되지 않은 상태에서는 Stage 1~7P 완료를 주장하지 않고, `evidence-and-safety-gates.md`의 수동 동의 기록 템플릿과 `surface-and-runtime-ownership.md`의 단일 변수 PoC 사다리만 사용한다.

## 단일 패치 CLI와 전용 Guard 진입점 분리

단일 CLI 원칙은 기본 패치 파이프라인(워크북·빌드·적용·export·패키징)에 적용한다. 원격 릴리즈 거버넌스와 병렬 worktree 통합은 프로젝트가 지정한 전용 guard 진입점을 사용한다.

| 역할 | 대표 진입점 |
| --- | --- |
| 워크북·빌드·적용·export·package·Stage 6 | `python -m tooling.<pipeline_pkg>.cli <command> <options>` |
| 태그·릴리즈 계획·후보 검증·draft·publish·audit | 전용 `publication_guard` (기존 canonical guard 임의 대체 금지; guard 미도입 `single-repo`는 표준 `git tag` + `gh release` CLI로 동일 불변식 수행) |
| 승인된 plan/changes와 Stage 6 proof 결속 후보 생성 (`dual-repo` 선택) | 전용 `candidate_stage stage` |
| 병합 후 공개 `release` 저장소 checkout 수렴·정리 (`dual-repo` 선택) | 전용 `release_finalize` |
| 병렬 worktree 통합 감사 | 전용 `worktree_integration_guard` |

- 과거의 개별 실행 스크립트(`apply_*.py`, `build_*.py`, `verify_*.py` 등)는 호환 wrapper로만 유지하거나 `_archive/`로 격리한다. 새 자동화·개발 명령은 정본 진입점만 사용한다.
- live 파일은 바꾸지 않지만 `<artifact_dir>`에 산출물을 생성하는 `diagnostics`류 명령은 "완전 무변경"으로 과장하지 않는다.

## 논리 루트 주입 & 절대경로 유입 `0`건 게이트

| CLI 옵션 | 논리 `root_kind` | 역할 및 필수 여부 |
| --- | --- | --- |
| `--root <dev_root>` | `dev` | 개발 Git 저장소, `tooling/`, 정본 워크북 |
| `--game-root <game_root>` | `game` | 실제 게임 설치·실행 경로(`apply`, live `status` 등 실게임 참조 명령 필수; 프로젝트 CLI가 허용하는 명시적 단일 루트 모드 예외) |
| `--artifact-dir <artifact_dir>` | `artifact` | 봉인 아티팩트·리포트·캐시(기본 `<dev_root>/analysis_out/`, 전용 캐시는 하위 `<pipeline_pkg>/` 분리 가능) |
| `--backup-root <backup_root>` | `backup` | 순정 이중 보관·격리 백업 루트 |
| `--deploy-target <deploy_target>` | `deploy` | 비공개 소유자 전용 격리 테스트 배포 타깃 루트 |

- `status`, `save-check`, `apply`, `export`, `package`처럼 대상을 고정하는 명령은 64자리 해시 `artifact_id`를 요구한다. 첫 봉인 `artifact_id` 생성 전 Stage 0 초기 점검에는 `diagnostics`를 사용한다.
- **절대경로 유입 `0`건 자동 게이트**: 빌드, 스테이징, 패키징 산출물과 매니페스트(`build_plan.json`, `prepared-promotion-plan.json`, `_originals/manifest.json`, 리포트 JSON)에 호스트 절대경로, 드라이브 문자, 사용자 디렉터리, UNC 경로가 유입되면 fail-closed 중단한다(`workspace-and-path-contract.md` `rel_path` 규격 준수).

## Stage 0~7P 상태 머신 (단일 정본)

| Stage | 의미 | 진입점 / 대표 command | 필수 경계 |
| --- | --- | --- | --- |
| `0` | 상태·진단·외부 검수 계약 | 패치 CLI: `diagnostics`(초기), `status --artifact <id>`, `save-check --artifact <id>`, `review-contract` | `<game_root>` 무변경 |
| `1` | 정본 워크북·소스 변경 및 3단계 승격 | 패치 CLI: `preflight` -> `prepare-promotion` -> `promote` | CSV <-> XLSX 0-diff, 프로필 확정 타깃 인코딩·글리프·placeholder 게이트 |
| `2` | 봉인 아티팩트 빌드 | 패치 CLI: `build`(L0-L3 캐시, `--no-cache` 우회), `validate` | 루트 상대 `build_plan.json` + `source_provenance.json` |
| `3` | 로컬 게임 적용 | 패치 CLI: `apply --artifact <id>` 또는 `build-apply` | 프로세스 이중 `STOPPED`, 순정 봉인 백업, rollback |
| `4` | drop-in / 배포 번들 export | 패치 CLI: `export --artifact <id>`, `build-deployment-bundle`, `export-deployment-patches` | 채널(`candidate` vs `dev`)별 체크섬 계약 준수 |
| `5T` | 릴리즈 시작 (`source-tag-first`) & `Human Gate 1` | `publication_guard begin` (`A1-A3`) -> plan/노트 검토 (`B1-B3`) | 사용자 명시 요청, clean `main`, Gate 1 승인 전 `package` 금지 |
| `5` | 릴리즈 패키징 | 패치 CLI: `package --artifact <id> --release-plan <plan.json>` (`B3`에서 승인·봉인된 release plan 사용; `dual-repo` 시 `candidate_stage stage` 병행) (`C1~C3`) | tag/commit/dirty 검증 + 동일 트랜잭션 Stage 6 |
| `6` | clean/temp dir/ZIP 재검증 | 패치 CLI: `verify-package --artifact <id> --release-zip <zip>` | dir/ZIP 해시·복원 closure 검증 |
| `7D` | 비공개 draft 업로드·재검증 | `publication_guard create-draft` + 인증 재다운로드 (`E1~E3`; `dual-repo`는 `D4` 수렴 후 진입) | `draft=true`·`make_latest=false`, API/CLI 전용 |
| `7P` | 요청 채널 공개 | `publication_guard publish` + `audit` (`E4~E5`) | 명시 승인, 동일 `vN` 재사용 금지 |

- 요청보다 높은 Stage로 자동 승격하지 않는다.
- Stage 2 `build`는 승격된 정본 레지스트리만 입력으로 받고 후보 루트를 직접 소비하지 않는다.
- 완료 보고에는 최고 완료 Stage와 미실행 후속 Stage를 함께 적는다.

## Consumer Closure 추적 순서

문제가 생기면 테스트 기대값·개수·해시를 먼저 고치지 않고 실제 데이터 흐름을 따라 추적한다.

```text
authoritative truth / structural owner
  -> active producer
  -> actual runtime consumer
  -> same-generation sealed artifact bytes & seal
  -> test expectation
```

## 선언적 테스트 스위트 (공통 불변식 & 대표 예시)

공통 불변식은 워크북/리팩터/릴리즈 게이트를 선언적으로 묶어 로컬 검증과 CI가 같은 목록을 공유하는 것이다. 대표 구현 예시(`tooling/tests/suite_manifest.json` 3단 스위트):

| 스위트 (예시) | 목적 |
| --- | --- |
| `workbook_gate` | source coverage, 대사 레이아웃/개행, 글리프 레지스트리 정본, script census, consumer closure |
| `refactor_gate` | 신규 활성 모듈 등록 및 프로젝트/스크립트 인벤토리 동기화 |
| `release_guard` | 릴리즈 거버넌스, publication guard, 런처 계약, 런타임 정책 동기화, clean/temp 검증 |

## Clean-Trunk & Worktree 통합 계약 (단일 저장소 기본 · 이중 저장소 선택)

- **기본 계약 (모든 프로젝트 공통)**:
  - `main`에서는 한 번에 한 의미 단위만 작업한다.
  - 병렬 작업은 독립 범위별 전용 `worktree + branch`를 사용하고 dirty 공유·교차 staging을 금지한다.
  - worker 완료와 parent 통합 완료를 구분하며, 사용 중인 worktree나 branch는 완료라는 이유만으로 자동 삭제하지 않는다.
- **전용 가드 도입 프로젝트 선택 계약 (`worktree_integration_guard`)**:
  - `git status --porcelain`에 더해 추적된 `skip-worktree` 항목의 index/worktree raw byte SHA-256 편차를 감사한다.
  - 프로젝트 guard 계약에 따라 `main` 미전진 시 `--ff-only`, 전진 시 exact worker tip 보존 2-parent `--no-ff` merge를 사용한다.
  - 종료 시 `worktree_integration_guard audit-repository`로 4가지를 확인한다: (1) target ref, 전체 worktree, 관리 branch, (2) dirty, detached, 미등록 branch, (3) 미통합 항목의 ref/tip과 사유, (4) worker manifest와 실제 커밋, 경로, coverage.
- **선택 예외 (`dual-repo` 공개 `release` 저장소 PR 전용)**:
  - 비공개 `source` 저장소와 분리된 공개 `release` 저장소를 운영하는 프로젝트의 `release/* -> main` PR에만 적용한다.
  - `release-and-handoff.md`의 PR rebase merge 및 `release_finalize` 절차를 따른다. 병합된 전용 `release/*` worktree/branch만 정리하고, canonical release checkout의 `main == origin/main` clean/readback 수렴을 확인하며, release tag, ignored receipt, untracked 증거는 보존한다.

## 금지

- wrapper나 `_archive/` 스크립트를 새 정본 실행 경로로 승격하지 않는다.
- `build`에 후보 워크북 루트를 직접 연결하거나 `<artifact_dir>` 산출물을 사용자 설치 런타임 의존성으로 삼지 않는다.
- 단순 빌드 요청에서 Stage 5T~7P 패키지/공개 릴리즈를 자동 실행하지 않는다.

## 다음 단계

- **경로 비의존 JSON 리포트 및 봉인 매니페스트 계약** -> `report-contracts.md`
- **워크북, 원자적 IO, 0-diff, 3단계 정본 승격** -> `workbook-and-promotion.md`
- **Stage 2 봉인 빌드, 비공개 격리 테스트 배포** -> `build-deploy-and-verify.md`
