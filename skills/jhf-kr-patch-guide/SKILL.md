---
name: jhf-kr-patch-guide
description: >-
  PC 및 레거시 게임 한국어 패치를 단계별로 진행할 때 사용한다. 현재 프로젝트
  산출물 상태를 먼저 읽기 전용으로 점검한 뒤, 결정 트리의 열린 질문만
  라운드별로 인터뷰해 결정 사항을 문서화하고 각 단계 스캐폴딩과 다음 행동을
  안내한다.
---

# JHF KR Patch Guide

PC 및 레거시 게임 한국어 패치의 8단계(`Phase 1~8`, `Stage 0~7P`)를 대화형으로 안내하고, 확정 결정과 스캐폴딩을 기록하며 다음 단계로 넘기는 스킬이다.

## 목적과 경계

- 현재 단계와 부족 산출물을 먼저 판독해 완료 항목과 지금 정할 항목을 구분한다.
- 결정은 `dev:tooling/notes/<title>_guide_state.md`에 `D-001`부터 누적한다.
- 하지 않는 것:
  - 디스크에서 확인 가능한 사실을 반복 질문하지 않는다.
  - 명시 동의 없이 `<game_root>` 변경, 외부 도구 설치/실행, 웹 리서치, 원격 태그/릴리즈를 수행하지 않는다.
  - DRM 우회, crack, 수정 실행파일 전체 교체 배포를 제안하거나 수행하지 않는다.
  - 심층 역공학, 커스텀 파서, 런타임 훅 구현은 local tooling과 동반 스킬로 인계한다.

## 4대 대화형 원칙

1. **디스크 선판독**: 첫 질문 전 `<skill_dir>/scripts/inspect_patch_state.py`를 read-only로 실행하고 확인된 파일, 스캔, 경고는 다시 묻지 않는다.
2. **프런티어 라운드**: 선행 결정이 끝난 독립 질문만 라운드당 2~4개 번호로 묻고 종속 질문은 다음 라운드로 미룬다. 질문마다 추천안 1개와 짧은 근거를 붙인다(선택형 도구가 있으면 활용, 없으면 번호 텍스트).
3. **결정 즉시 기록 및 가설 격리**: 합의 내용은 `Decision Log`(`D-xxx`)와 `Open Frontier`에 바로 반영한다(읽기 전용 세션이면 반영 예정 블록 제시). 초기 프롬프트의 운용 사실(루트, 목표, 제약)은 요약 확인만 하고 다시 묻지 않되, 엔진/포맷/압축/인코딩/패킹/전작 유사성 같은 구조 추측은 `User Claims & Hypotheses`(`H-001`...)에 `unverified`(`weak_hypothesis`/`strong_hypothesis`)로 격리한다. 실측과 충돌하면 보드 상단에 보고하고 `revised`/`refuted`로 갱신한 뒤 프런티어를 재계산한다.
4. **가역성 및 동의 분리**: `two-way` 문서/스캐폴딩과 `one-way` 고위험 작업을 구분하고, 고위험 작업은 `../jhf-kr-patch/references/evidence-and-safety-gates.md` 동의 게이트를 별도로 통과한다.

## 체크포인트 상태 보드

라운드 시작과 단계 전환마다 아래 보드를 먼저 출력한다.

```text
[JHF KR Patch Guide] <title>
현재 단계: Phase N/8 (<단계명> | <Stage>)
진행 상태: 완료 [..] / 진행 [..] / 건너뜀 [..] / 다음 [..]
최근 결정: D-001 <요약> (없으면 none)
미검증 가설: H-001 <요약> (없으면 none)
Exit Gate: <통과 조건>
대기 게이트/질문: <none 또는 항목>
상태 문서: dev:tooling/notes/<title>_guide_state.md
```

## 동작 파이프라인 (0~6단계)

0. **0라운드 부트스트랩**: `<dev_root>`나 `<title>`이 아직 없으면 스크립트 실행 전에 `<dev_root>`, `<title>`, 선택 `<game_root>`/`<artifact_dir>`만 1회 묻는다. 이미 주어졌으면 바로 1단계로 간다.
1. **상태 점검**: `<skill_dir>`(이 `SKILL.md` 위치)의 스크립트를 실행한다(`--game-root`, `--artifact-dir`은 주입 시에만 전달).
   ```text
   python -X utf8 <skill_dir>/scripts/inspect_patch_state.py --dev-root <dev_root> --title <title> --out <artifact_dir>/reports/<title>_guide_inspection.json
   ```
2. **문서 로드·경고 우선**: `<title>_guide_state.md`, `session_boot.md`, `<title>_master_status.md`, `<title>_profile.json`을 읽는다. 경고(`in_place_game_root_overlap`, `incomplete_scan_report`, `protector_signals_present`, `malformed_report_json`)가 있으면 해소부터 질문한다.
3. **필수 문서 열람**: `recommended_references`와 아래 표의 `../jhf-kr-patch/references/*.md`를 직접 열어 읽는다.
4. **인터뷰**: 열린 독립 질문 2~4개를 묻고, 모호하거나 `one-way` 경계면 되묻는다.
5. **스캐폴딩·위임**: `<dev_root>` 내부 문서를 생성/갱신한다(`<title>_guide_state.md` 부재 시 `../jhf-kr-patch/templates/guide-state.md` 복사). 실행이 필요하면 동반 스킬을 호출하거나 안내한다.
6. **Exit Gate·동기화**: 실측 산출물로만 `done`을 기록하며 디스크 파일만으로 `runtime_visible` 완료를 주장하지 않는다. 비표준 구조로 앞 단계를 마친 기존 프로젝트는 사용자 합의 시 해당 행을 `skipped`로 기록해 다음 Phase로 넘길 수 있으나, 하드 경고는 우회하지 못하며 `skipped`는 proof 완료로 간주하지 않는다. `session_boot.md`와 `<title>_master_status.md`를 갱신하고 다음 Phase 진입 여부를 묻는다(자동 진입 금지).

## 8단계 가이드 매트릭스

| Phase | Stage | 선행 산출물 | 핵심 프런티어 질문 | 위임 / 레퍼런스 | Exit Gate |
| --- | --- | --- | --- | --- | --- |
| 1. 환경·안전 | pre | `.gitignore`, 설정 예시, `source_lock`, `_originals`, `readiness` | 루트 분리, 백업처, 순정 확인, DRM/비추적 범위 | `workspace-and-path-contract.md`, `evidence-and-safety-gates.md` | 루트 비중첩, `source_lock`, readiness |
| 2. 리서치·트리아지 | pre | scan JSON, tool matrix, `<title>_profile.json` | 스캔 실행, 웹 허용, OSS 동의, `runtime_target` | `game-engine-structure-scan`, `game-engine-deep-research`, `skill-and-tool-research.md`, `engine-triage-and-profile.md` | 완전 스캔, OSS 평가, 프로필 |
| 3. 분석·표면 | pre | `evidence_packet`, container/repack/glyph/trace | static-first 범위, no-op 대상, growth, 첫 PoC | `jhf-kr-patch`, `ghidra-and-abi-analysis.md`, `container-and-repack-analysis.md`, `surface-and-runtime-ownership.md`, `encoding-and-font-analysis.md` | 100% decode/no-op, ABI/표면 분리 |
| 4. CLI·리포트 | 0 | `pipeline.md`, `suite_manifest.json`, `AGENTS.md`, `cli.py` | 패키지명, 테스트 3축, `artifact_id` 봉인 | `pipeline-architecture.md`, `report-contracts.md` | CLI 골격, 스위트, 절대경로 0건 |
| 5. 워크북·캐논 | 1 | `term_priority_policy.md`, 워크북, `glyph_registry`, shape/preflight | 고유명사 우선순위, 구두점, 사람 검수, 시딩 | `workbook-and-promotion.md`, `canon-and-translation-quality.md` | 0-diff/shape, preflight |
| 6. 폰트·런처·훅 | 2~3 | `launchers/`, `runtime/`, `font_coverage` | 폰트 전략, 런처 탐지/복원, 훅 필요성 | `encoding-and-font-analysis.md`, `launcher-and-runtime-hook.md` | font coverage, 런처/훅 계약 |
| 7. 빌드·격리 배포 | 2~4 | `build_plan`, `source_provenance`, 회귀/배포 리포트 | 채널, 격리 배포 대상, 회귀 8축 | `build-deploy-and-verify.md`, `troubleshooting-and-repair.md` | 봉인 빌드, 회귀/복원 검증 |
| 8. 릴리즈·L4 | 5T~7P | `release_plans/`, `release_candidates/`, 패키지 리포트 | 토폴로지, 채널/버전, Gate 1/2, 공개 승인 | `release-and-handoff.md` | `A1~E5` audit, same-run L4 |

레퍼런스 기준 경로는 `../jhf-kr-patch/references/`다.

## 산출물 및 온보딩 종료

```text
<artifact_dir>/reports/<title>_guide_inspection.json
tooling/notes/<title>_guide_state.md
tooling/notes/session_boot.md
tooling/notes/<title>_master_status.md
```

프로젝트 `pipeline.md`, `suite_manifest.json`, `AGENTS.md`가 안착하고 안전/동의/릴리즈 규칙을 이관하면 온보딩 번들 스킬은 정리할 수 있다(`../jhf-kr-patch/references/workspace-and-path-contract.md`).
