---
name: jhf-kr-patch
description: >-
  PC 및 레거시 게임 한국어 패치를 시작하거나 분석, 번역, 빌드, 배포, 릴리즈의
  다음 단계를 정할 때 사용한다.
---

# JHF Korean Patch

PC와 레거시 게임 한국어 패치를 위한 2-트랙 병행 워크플로의 진입점이다. 공통 Phase 1을 거쳐 분석 트랙(Phase 2-3B, `jhf-kr-patch-analyze`)과 번역 트랙(Phase 4-5, `jhf-kr-patch-localize`)을 병행한 뒤 Phase 6-8로 합류한다.

## 역할과 경계

1. **단계 가이드**: `jhf-kr-patch-guide`가 인터뷰, 결정과 동의 문서화, 스캐폴딩을 진행한다.
2. **분석 트랙 (`Phase 2-3B`)**: `jhf-kr-patch-analyze`가 `game-engine-structure-scan`, `game-engine-deep-research`, Ghidra 정적 분석과 컨테이너·인코딩 스캐폴딩, 커스텀 글리프 초기 시딩(Phase 3 예외), 번역 측 기술 쟁점 해소를 전담한다.
3. **번역 트랙 (`Phase 4-5`)**: `jhf-kr-patch-localize`가 캐논과 관계·말투 확정, 외부 추출본에서 워크북 부트스트랩, 번역 채우기·윤문·사람 검수 정책을 전담한다. Phase 4 CLI와 `suite_manifest.json` 골격은 `jhf-kr-patch`가 맡는다.
4. **런타임 위임과 합류**: `3B` 런타임 호출 구조와 커스텀 파서·훅 구현은 local tooling과 사용자 선택에 위임한다. 이 스킬이 `Phase 6-8` 표준 파이프라인을 연결한다.

## 경로 비의존 규칙

- 호스트 절대경로, 드라이브 문자, UNC, OS 설치 환경변수, 레지스트리 루트 하이브를 하드코딩하지 않는다.
- 루트(`dev_root`, `game_root`, `artifact_dir`, `backup_root`, `deploy_target`, 선택 `save_root`, `temp_root`)는 외부 주입하고 저장 경로는 `(root_kind, rel_path)`만 쓴다.
- `rel_path`는 `/` 구분 상대 경로만 허용한다(이탈 시 `ERR_PATH_ESCAPE`). 탐색 전용 junction·symlink는 스캔·Git·`cwd`·복사·삭제 소스로 쓰지 않는다.

## 분석 원칙 정본

- 분석 7대 실행 원칙(Data-Before-Code, Loaded-Module 기준, 알고리즘 vs 인스턴스, ABI 교차검증, 래퍼 분리와 5단계 Growth, Caller 소유권과 UI Callsite, 컨테이너 선행 검증) 정본은 `jhf-kr-patch-analyze`를 따른다.

## 8단계 라우팅 표 (16개 전수 연결)

| 페이즈 (Stage) | 핵심 범위 | 읽을 문서 |
| --- | --- | --- |
| 1. 환경·안전 (pre) | 루트 분리, `rel_path`, readiness, 순정 봉인, 셸, commit 금지, 재개 | `references/workspace-and-path-contract.md` |
| 1. 환경·안전 (pre) | L0~L4, enum, `exact bytes`, DRM·동의, 가설·재분석 정본 | `references/evidence-and-safety-gates.md` |
| 2. 리서치·트리아지 (pre) | 단계별 웹 리서치, 외부 도구 출처·SHA 감사, 로컬 고정 | `references/skill-and-tool-research.md` |
| 2. 리서치·트리아지 (pre) | 판별 트리(`unknown` 포함), Data-Before-Code, 선례 격리, 프로필 | `references/engine-triage-and-profile.md` |
| 3A. 정적분석·추출 (pre) | Ghidra Headless, ABI 교차검증, 래퍼/Growth, caller 소유권 | `references/ghidra-and-abi-analysis.md` |
| 3A. 정적분석·추출 (pre) | 다단 컨테이너, 100% decode/round-trip, dedupe, 중첩 차단 | `references/container-and-repack-analysis.md` |
| 3B. 런타임 위임 (pre) | 표면 분류, UI callsite, 세이브 잔류, 트레이서 충돌 회피, PoC | `references/surface-and-runtime-ownership.md` |
| 3·6. 인코딩·폰트 | 종단, 슬롯 예산, provenance, `glyph_registry`, 잔상·DPI | `references/encoding-and-font-analysis.md` |
| 4. 캐논·워크북·CLI (0~1) | 캐논 단일화, `approved` 3조건, 조기 착수·`no-grow` 병행 | `references/canon-and-translation-quality.md` |
| 4·5. 워크북·승격 (0~1) | 스키마, 제어코드, 원자적 IO, 0-diff, `review-contract` | `references/workbook-and-promotion.md` |
| 4·6. 파이프라인 (0~4) | 부트스트랩, 단일 CLI vs guard, Stage 0~7P, worktree | `references/pipeline-architecture.md` |
| 4. 리포트 (0) | 공통 JSON 스키마(Phase 1~8·2-트랙 점검 리포트), 매니페스트 | `references/report-contracts.md` |
| 6. 적용·런처·훅 (2~4) | Roslyn `/deterministic`, `/pathmap`, 탐지·`restore`, 훅 최소 조건 | `references/launcher-and-runtime-hook.md` |
| 6. 빌드·배포 (2~4) | Stage 2 봉인 빌드, `artifact_id`/채널, 격리 배포, 회귀 8축 | `references/build-deploy-and-verify.md` |
| 7. 안정화 (3~4) | 단일 변수 보수 루프, 6단 복구 proof 기준표, 함정 사전 | `references/troubleshooting-and-repair.md` |
| 8. 릴리즈·인계 (5T~7P) | 단일/이중 저장소 `A1~E5`, Gate 1·2, claim, 핸드오프 | `references/release-and-handoff.md` |

복합 proof는 `templates/evidence-packet.md`, 단계·결정·가설 로그는 `templates/guide-state.md`를 복사해 `tooling/notes/`에 둔다.

## 호출 시 동작 방식

- **진행 모드와 우선 트랙 분리 질문**: 디스크 상태(`inspect_patch_state.py` 또는 `session_boot.md`와 `guide_state`)를 먼저 확인한다. 차단 경고가 없고 미확정이면 **진행 모드**(`guide` | `direct`)와 **우선 트랙**(`analyze` | `localize` | `parallel`)을 분리해 묻고, 이미 확정된 `active_track`은 재질문하지 않는다. 추출본과 워크북 없이 `localize`를 고르면 외부 추출본 제공 시 즉시 `jhf-kr-patch-localize`(`original_span_no_grow`)로, 없으면 최소 `Phase 1-3A` 선행 후 재질문 없이 `jhf-kr-patch-localize`로 복귀한다.
- **양방향 전환**: 분석과 번역 사이를 전환할 때 상태 문서 3종(`guide_state` 사용 시, `master_status`, `session_boot.md`)을 플러시한다. `<title>_profile.json`은 `jhf-kr-patch-analyze`가 갱신하고, `jhf-kr-patch-localize`는 요청과 재평가 결과만 기록한다. 가이드 이탈은 플러시 후 직행하고, 복귀 시 점검기를 재실행해 디스크 차이를 먼저 보고한다.
- **공통 규칙**:
  - 사용자 구조 가설은 안전 게이트 안에서 우선 검증하고, 기각되거나 실패하면 `negative_evidence`를 기록한 뒤 새 가설로 재분석한다. 무근거로 2회 연속 실패하면 중단한다(`references/evidence-and-safety-gates.md`).
  - 커스텀 구현 전에는 기존 도구와 명세를 먼저 조사한다(웹은 허용 범위 안에서, `references/skill-and-tool-research.md`).
  - Phase 전환, 장기 분석 서브목표, 가설 기각, 모드 전환, 압축이나 중단 전에는 디스크에 플러시한다(`references/workspace-and-path-contract.md`).
- **실행 순서**: 엔진 미식별 시 `game-engine-structure-scan`을 먼저 실행한다. (1) `session_boot.md`, `master_status`, `guide_state`, `source_lock`을 확인하고, (2) 해당 reference 1-2개를 직접 연다(고위험, 네트워크, 원격 작업은 `references/evidence-and-safety-gates.md` 필수). (3) 한 번에 변수와 artifact를 하나씩 처리하고 최고 proof layer와 미실행 단계를 분리 보고한다.

## 금지 및 주의

- `<game_root>` 변경은 명시 동의 후에만 수행한다. DRM 우회, crack, 수정 EXE 전체 교체 배포는 항상 거부한다.
- 정적 참고본을 런타임이나 배포 타깃으로 바꾸지 않는다.
- `exact bytes are law`와 정적 offset != runtime proof 규칙(`references/evidence-and-safety-gates.md`), 금지 자산(`references/workspace-and-path-contract.md`), release claim(`references/release-and-handoff.md`) 기준을 반드시 지킨다.
