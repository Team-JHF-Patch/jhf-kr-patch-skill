# Workspace And Path Contract

## 목적

한글 패치 및 역공학 프로젝트의 작업 루트, 경로 비의존 규칙, `rel_path` 안전 검증, 착수 readiness와 순정 봉인 순서, 하네스 컨텍스트 예산, Windows-native 셸과 코드 규약, 산출물 및 커밋 경계를 고정한다.

## Zero Hardcoded Path 계약

코드, 스크립트, 매니페스트, 리포트, 테스트, 문서, 핸드오프 어디에도 호스트 절대경로, 드라이브 문자, UNC 네트워크 경로, OS 환경변수 설치 경로, 레지스트리 루트 하이브, 플랫폼 고정 설치 하위경로를 하드코딩하지 않는다.

- 모든 루트는 실행 시점에 CLI 인자, 환경변수, 비추적 로컬 설정 파일로만 주입받는다.
  - 논리 루트와 `root_kind` 표준 매핑: `dev_root`(`dev`), `game_root`(`game`), `artifact_dir`(`artifact`), `backup_root`(`backup`), `deploy_target`(`deploy`), 선택 `save_root`(`save`), `temp_root`(`temp`).
  - 외부 도구 실행 정보는 호스트 설치 경로 대신 도구 이름, 버전, 바이너리 해시만 기록한다.
- 디스크에 저장하는 모든 경로(`build_plan.json`, `_originals/manifest.json`, `prepared-promotion-plan.json`, 리포트 JSON, 상태 노트)는 `root_kind`와 검증된 `rel_path`로만 기록한다.
- **`rel_path` 루트 이탈 차단 규격**: 구분자는 `/`만 허용한다. 빈 세그먼트, `.`, `..`, 선행 `/`, `:`, 역슬래시(`\`), NUL 문자를 거부한다.
  - 논리 루트와 결합해 심볼릭 링크를 해석한 실제 경로가 해당 루트 하위인지 확인하고, 위반 시 `ERR_PATH_ESCAPE`로 fail-closed 중단한다.
  - 구조 스캐너 리포트의 `rel_path`는 특수 파일명(`\`, `:`, 제어문자, 비정상 UTF-8 surrogate)을 세그먼트 단위로 `_xHH_`/`_uHHHH_` 치환한 표시용 결정적 표기(`ERR_SCAN_ESCAPED_NAME`/`ERR_SCAN_NON_UTF8_NAME`)이며, 실제 파일 경로로 재해석하지 않는다.
- **비추적 로컬 설정 보호**: `.jhf-kr-patch/config.json`이나 `patch.config.json`에 로컬 루트 값을 기록하기 전에 `git check-ignore -q` 통과를 확인한다. 저장소에는 값이 빈 `.example` 파일만 커밋한다.
- 빌드, 스테이징, 패키징 단계에서 산출물 내 호스트 절대경로 유입 `0`건 검사를 자동 게이트로 강제한다.
- **탐색 전용 junction/symlink 금지**: 편의용 junction/symlink(예: 여러 루트를 묶은 탐색용 링크 폴더)는 스캔 루트, Git 루트, 작업 `cwd`, 재귀 복사 및 삭제 소스, 증명 경로로 사용하지 않는다.

## 작업 루트와 게임 설치 루트 분리

플랫폼이 관리하는 게임 설치 폴더 내부에 in-place `.git`을 두지 않는다. 업데이트나 무결성 검사 때 작업물, 도구, 이력이 통째로 삭제될 위험을 막는다.

- `<artifact_dir>`의 기본값은 `<dev_root>/analysis_out/`다. 모든 분석 리포트와 스테이지 경로는 `<artifact_dir>/...`로 통일한다. 단, 단일 CLI 전용 봉인 캐시는 `<artifact_dir>/<pipeline_pkg>/` 하위로 분리할 수 있다.

```text
<dev_root>/                         # 개발 Git 저장소 (live 게임 폴더와 완전 분리)
  AGENTS.md
  CLAUDE.md                         # 선택 (하네스 델타, 권장 합계 7,000B 이하)
  README.md
  .agents/skills/                   # 필요한 capability 스킬만 로컬 고정 (아래 예외 참고)
  skills-lock.json                  # 선택 (고정 외부 스킬 출처·커밋 SHA)
  docs/
    README.md
    <title>_structure_analysis.md
    <title>_runtime_trace_plan.md
    <title>_human_runtime_gate.md
  tooling/
    agent_context/                  # pipeline.md, context_contract.json
    launchers/                      # Roslyn deterministic 런처·설정 도구 소스
    scripts/
    runtime/
    fixtures/
    config/                         # <title>_source_lock.json 등
    tests/
      suite_manifest.json           # workbook_gate / refactor_gate / release_guard
    notes/
      session_boot.md               # 1-task 현재 작업 부트 계약
      <title>_master_status.md      # 1차 상태 문서 (필수)
      <title>_guide_state.md        # 대화형 단계 가이드 및 결정 로그 (선택)
      <title>_profile.md            # 타이틀별 분석 프로필
      <title>_profile.json          # 프로필 기계 판독 정본
      <title>_evidence_packet.md    # 복합 표면·런타임 proof 상세 근거 (선택)
    localization/
      term_priority_policy.md       # 프로젝트별 표기·띄어쓰기·구두점 단일 owner
      workbooks/                    # 편집 정본(.xlsx) + 파생 mirror(CSV 0-diff)
      worksets/
      canon/                        # 통합 canon.xlsx 등 캐논 정본 사용 시 위치
      context/                      # world_bible / canon_decision_log / speaker_voice_guide
      glossary/                     # proper_noun_style_guide.xlsx / 통합 JSON projection
      registry/                     # glyph_registry.json (시딩 후 정본)
      context_packs/
      translation_kb/               # 선택 SQLite/FTS 파생 캐시
  analysis_out/                     # <artifact_dir> 기본값, 기본 no-load, 커밋·런타임 의존 금지
    reports/
    extracted/
    generated/
    stage/
    patch_build/
    tool_trials/
    release_plans/                  # single-repo 릴리즈 승인 plan (릴리즈 완료 전 삭제 금지)
    release_candidates/             # single-repo 릴리즈 candidate manifest (릴리즈 완료 전 삭제 금지)

<game_root>/                        # 실제 게임 설치·실행 폴더 (in-place .git 금지)
  _originals/manifest.json          # 순정 확인 후 SHA-256 봉인 백업 (root-relative 경로)

<backup_root>/<title>/              # 외부 원본 이중 보관·과거 잔여 패치 격리 (MANIFEST.json)
```

### 착수 Readiness, 순정 봉인 순서, `source_lock`

- **착수 전 Readiness 점검 (`*_readiness_report.json`)**: Stage 1 워크북 `preflight` 명령과 구분되는 초기 착수 게이트다. 타깃 바이너리 식별, `<dev_root>`와 `<game_root>` 분리, 순정 판정 계획, `<backup_root>` 확보, no-op 계획, human gate 확인 중 하나라도 비면 `blocked_preflight`로 정지한다.
- **순정 봉인 순서 (오염 원본 봉인 방지)**:
  1. `<game_root>` 대상 실행파일, DLL, 아카이브, 폰트, 세이브 후보의 크기, SHA-256, 타임스탬프를 read-only로 수집한다.
  2. 알려진 순정 해시 또는 플랫폼 무결성 매니페스트와 비교해 순정 여부를 판정한다. 확인할 수 없으면 `baseline=unverified`로 기록하고, 패치 오염 가능성이 있는 파일은 순정으로 봉인하지 않는다.
  3. 과거 패치 잔여 파일이 발견되면 덮어쓰거나 삭제하지 않는다. `evidence-and-safety-gates.md` 명시 동의 후 `<backup_root>/<title>/`로 무손실 격리하고 `MANIFEST.json`을 남긴다.
  4. 순정 판정이 끝난 뒤에만 `<game_root>/_originals/manifest.json`과 게임 폴더 통째 삭제에 대비한 외부 `<backup_root>/<title>/originals/`에 봉인 백업을 저장한다.
- **`source_lock` 최소 계약**: `tooling/config/<title>_source_lock.json`은 `{"entries": [{"root_kind", "rel_path", "sha256", "size", "baseline"}]}` 구조를 사용한다. `sha256`은 64-hex, `size`는 0 이상의 정수, `(root_kind, rel_path)`는 중복 금지다. 과거 팬 패치나 legacy 오버레이 스테이징 파일이 빌드 입력에 섞이는 것을 막으며 게임 공식 업데이트나 순정 재검증 시에만 갱신한다.
  - 상태 점검기(`inspect_patch_state.py`)는 구조와 형식만 검증한다. `entries` 누락, 비정상 필드, 중복은 `needs_review`로 처리한다. 빈 `entries: []`는 `in_progress`(합의 `skipped` 허용), `baseline="unverified"` 포함은 조건 충족 시 `done`과 `source_lock_baseline_unverified` 주의 경고로 분리한다.
  - 실제 디스크 원본 해시 재대조와 `_originals/manifest.json` 스키마 검증은 프로젝트 로컬 CLI 책임이다.
- **초기 read-only 탐색 예외**: `<game_root>` 쓰기 동의 없이 구조 스캔과 분석부터 시작할 때도 `tooling/config/<title>_source_lock.json`의 최소 계약 필드(`root_kind`, `rel_path`, `sha256`, `size`, `baseline`)를 유지하고 순정 미확인 입력은 `baseline=unverified`로 기록한다. 알려진 `--game-root`를 상태 점검기에 전달하며 `<title>_guide_state.md`에 Phase 1 합의 `skipped`와 순정 봉인 미완료를 남긴다. `*_readiness_report.json` 작성과 순정 봉인, Phase 1 재검증은 Phase 5 완료 및 Phase 6 합류 전에 마친다.

## 하네스 컨텍스트 예산 및 스킬 배치

- 기본 시작 시 로드되는 `AGENTS.md`(선택적 `CLAUDE.md` 포함) 합계는 `7,000B` 이하를 권장한다. 프로젝트 특성에 따라 조정할 수 있다.
- `session_boot.md`, `pipeline.md`, 현지화 지침, Ghidra/RE, 릴리즈 문서는 작업 트리거가 걸릴 때만 여는 조건부 라우팅으로 연결한다.
- `analysis_out/`, `dist/`, `_archive/`, 완료된 과거 계획 디렉터리는 기본 no-load 경계다.
- 프로젝트 로컬 `.agents/skills/`에는 실제 실행 역량을 주는 capability 스킬만 고정하고 pure-router 스킬은 두지 않는다.
  - 예외: 신규 타이틀 온보딩 기간에는 `jhf-kr-patch` 번들을 로컬에 둘 수 있다.
  - 제거 조건: 프로젝트 정본 파이프라인(`pipeline.md`, `suite_manifest.json`)과 `AGENTS.md` 라우팅이 안착하고, 필요한 안전, 동의, 릴리즈 규칙을 프로젝트 정본으로 이관해 링크를 확인한 뒤 제거한다.

### 장기 작업 디스크 플러시 및 세션 재개 계약

- **원시 출력 외부화**: 스캔 JSON, Ghidra export, 웹 리서치 원문은 `<artifact_dir>/reports/`에 저장한다. 상태 문서와 대화에는 `(root_kind, rel_path)`, 해시, 핵심 결론만 남긴다.
- **플러시 시점과 순서**: Phase 전환, 장기 정적 및 런타임 분석 서브목표 완료, 가설 기각과 재분석 전, 가이드<->직행 전환 전, 동의 대기나 중단 전, 컨텍스트 압축과 새 세션 전에는 디스크에 플러시한다. `<title>_guide_state.md`(사용 시) -> `<title>_master_status.md` -> `session_boot.md` 순서로 갱신하고 세 문서의 현재 작업과 중단점이 일치하는지 확인한다.
- **`session_boot.md` 최소 필드**: 현재 1-task, 작업 모드(`guide` | `direct`), 활성 트랙(`active_track`), 예산 모드(`translation_budget_mode`), 다음 단일 행동, 대기 게이트, 필수 근거 파일 링크.
- **재개 순서**: `session_boot.md` -> 활성 D/H/Q(사용 시) -> 상태 점검기(사용 시) -> 현재 작업에 필요한 레퍼런스 1~2개 섹션만 온디맨드 로드한다. 지원하는 하네스에서는 `/compact` 또는 새 세션 전환을 권고할 수 있으나 실행은 사용자 선택이다.

## Windows-native 셸 및 도구 코드 규약

- **확장자 없는 POSIX shebang 파일 직접 실행 금지**: Windows에서 확장자 없는 스크립트는 실행 파일로 취급되지 않는다. 네이티브 `.exe`, 고정된 Python 진입점(`python -m ...`), 또는 명시적으로 지정된 POSIX 셸 실행 파일(예: `bash.exe`)로만 실행한다.
- **고정 Python 툴체인**: 프로젝트 전용 Python 버전을 명시하고 내장 또는 최소 런타임과 혼동하지 않는다.
- **이중 프로세스 `STOPPED` 가드**: 파일 변이(적용, 복원, 교체) 직전에는 대상 게임의 프로세스 상태를 이중 확인하고, 두 체크 모두 `STOPPED`일 때만 진행한다.
  - Windows는 `Get-Process`와 `tasklist` 두 체크 모두, 다른 OS는 대응하는 이중 프로세스 테이블 확인을 통과해야 한다.
  - 비-UTF-8 로케일(예: 한국어 Windows CP949/OEM) `tasklist` 출력은 UTF-8 모드 Python에서 디코딩 오류를 일으킬 수 있다. 시스템 OEM/MBCS 폴백이나 바이트 안전 파싱을 적용한다.
  - 디코딩에 실패하면 `STOPPED`로 오판하지 않고 fail-closed 중단한다.
- **코드 주석, 예외, 로그 규약**: 신규 도구 코드는 영문 주석으로 의도, 제약, 우회 이유(`why`)만 짧게 남긴다. 도메인 고유 오류는 안정적인 에러 코드(`ERR_<DOMAIN>_<REASON>`)와 경로 비노출 영문 메시지를 쓰고, 사용자 노출 안내는 표현 계층에서 로케일에 맞게 변환한다.

## 산출물 역할 및 Commit 경계 (단일 정본)

> 아래 표의 `commit 금지` 목록이 저장소, 공유 기록, 배포 패키지 제외 자산의 단일 정본이다. 다른 문서는 목록을 복제하지 않고 이 섹션을 가리킨다.

| 경로 (논리 루트 상대) | 역할 / 정본 여부 | 재생성 | commit 기본값 |
| --- | --- | --- | --- |
| `<game_root>` | 원본 runtime identity | 아니오 | 금지 |
| `tooling/agent_context/`, `tooling/launchers/`, `tooling/scripts/`, `tooling/config/` | 파이프라인·런처·도구·설정 원본 | 아니오 | 허용 |
| `tooling/tests/suite_manifest.json` | 로컬/CI 공통 테스트 스위트 원본 | 아니오 | 허용 |
| `tooling/fixtures/` | 작은 합성 fixture | 예 | 허용 |
| `tooling/notes/` | 상태·프로필·증거·핸드오프 원본 | 아니오 | 허용 |
| `tooling/localization/workbooks/`, `canon/`, `glossary/` | `.xlsx` 번역·캐논 정본(CSV는 mirror) | 아니오 | 프로젝트별 허용 |
| `tooling/localization/context/`, `registry/` | 세계관·말투·`glyph_registry.json` 정본 | 아니오 | 허용 |
| `tooling/localization/worksets/`, `context_packs/` | 작업 단위·frozen snapshot(정본 아님) | 예 | 선택 |
| `tooling/localization/translation_kb/` | 선택 SQLite/FTS 파생 캐시(정본 아님) | 예 | 기본 금지 |
| `<artifact_dir>/reports/` | 기계 검증 JSON 리포트(경로는 루트 상대만) | 예 | 선택 |
| `<artifact_dir>/extracted/`, `generated/`, `stage/`, `patch_build/`, `tool_trials/` | 추출물·중간물·실험·빌드 산출물 | 예 | 금지 |
| `<artifact_dir>/release_plans/`, `<artifact_dir>/release_candidates/` | `single-repo` 릴리즈 승인 plan·candidate(릴리즈 완료 전 삭제 금지) | 아니오 | 금지 (`git check-ignore -q` 확인) |
| `dist/` 또는 `release/` | 배포 패키지(런타임 증명 아님) | 예 | 기본 금지 |

**기본적으로 commit, 공유, 배포하지 않는 것**:
- 원본 게임 EXE, DLL, archive, font, image, audio, script, save
- unpacked/decrypted 정적 참고 바이너리
- DRM 우회 파일, crack, bypass patch
- 추출된 raw asset dump, private raw log, SQLite DB 원본
- stage/apply/repack 중간물, 외부 도구 trial 산출물
- `.env`, API 키/토큰/자격 증명, 브라우저/세션 상태, 외부 반출 금지 private context pack
- 대용량 배포 ZIP 산출물 및 호스트 절대경로가 포함된 파일

## 선택 도구·설정 탐지 순서 및 Fallback

외부 보조 도구는 필수가 아니다. 다음 순서로 read-only 탐지하고, 둘 이상이면 사용자에게 선택을 요청한다.

1. 사용자가 명시한 논리 루트 또는 CLI 인자
2. 비추적 프로젝트 설정(`.jhf-kr-patch/config.json`, `patch.config.json`)
3. 프로젝트 전용 환경변수(예: `GHIDRA_PROJECT` 등 도구별 주입 변수)
4. 미감지 시 repo-local `tooling/notes/` 단독으로 정상 진행한다.

## 다음 단계

- **증거 계층, 실패 분류, 동의/DRM 경계** -> `evidence-and-safety-gates.md`
- **스킬과 외부 도구 리서치 및 SHA 감사** -> `skill-and-tool-research.md`
- **단일 CLI와 Stage 0~7P 파이프라인 설계** -> `pipeline-architecture.md`
