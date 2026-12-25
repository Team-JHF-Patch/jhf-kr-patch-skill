---
name: jhf-kr-patch-guide
description: >-
  PC 및 레거시 게임 한국어 패치를 단계별로 진행할 때 사용한다. 현재 프로젝트
  산출물 상태를 먼저 읽기 전용으로 점검한 뒤, 결정 트리의 열린 질문만
  라운드별로 인터뷰해 결정 사항을 문서화하고 각 단계 스캐폴딩과 다음 행동을
  안내한다.
---

# JHF KR Patch Guide

공통 `Phase 1` -> 분석 트랙 `2~3B` (`jhf-kr-patch-analyze`) || 번역 트랙 `4~5` (`jhf-kr-patch-localize`) -> 합류 `6~8` 흐름을 대화형으로 안내하고 `dev:tooling/notes/<title>_guide_state.md`에 기록한다.

## 경계

- 디스크에서 확인 가능한 사실은 다시 묻지 않는다.
- 명시 동의 없이 `<game_root>` 변경, 도구 다운로드·설치·실행, 웹 리서치, 원격 태그·릴리즈를 수행하지 않는다.
- DRM 우회, crack, 수정 실행파일 전체 교체 배포를 금지한다.
- 심층 역공학, 3B 런타임 추적, 커스텀 파서·훅 구현은 모델·사용자 판단과 local tooling에 위임한다.

## 대화형 운영 원칙

1. **디스크 선판독**: 첫 질문 전 `inspect_patch_state.py`를 read-only 실행한다.
2. **의존성 프런티어 질문**: 독립된 열린 질문만 최대 4개(번호 + 추천안 1개 + 짧은 근거)로 묻는다. 종속 질문은 다음 라운드로 미루고, 0~1개면 바로 처리하거나 1건만 확인한다.
3. **사용자 가설 우선 검증과 재분석**: 초기 운용 사실은 요약 확인만 한다. 구조 추측은 `Hypotheses & Verification`(`H-xxx`, `user`, `unverified`)에 격리해 해당 Phase에서 먼저 검증한다. 재분석·`tooling_failure` 분리·2회 연속 실패 중단 규칙은 `../jhf-kr-patch/references/evidence-and-safety-gates.md` 정본을 따른다.
4. **기존 도구·명세 우선 조사**: 읽기 전용 웹 리서치(`approval_span: batch`, 비공개 데이터 검색 금지) 허용 여부를 0~1라운드에 확인해 `Consent Log`에 남긴다. 거절 시 오프라인 카탈로그와 로컬 정적 분석으로 진행한다(`../jhf-kr-patch/references/skill-and-tool-research.md`).
5. **가역성·동의 분리**: `two-way` 스캐폴딩과 `one-way` 고위험 작업을 나누고, 웹 검색과 도구 다운로드·설치·실행 승인을 별도 `Consent Log` 행으로 관리한다.

## 체크포인트 상태 보드

라운드 시작과 단계 전환마다 먼저 출력한다.

```text
[JHF KR Patch Guide] <title>
현재 단계: Phase N/8 (<단계명> | <Stage>) / 활성 트랙: <active_track> / 예산 모드: <translation_budget_mode>
진행 상태: 완료 [..] / 진행 [..] / 건너뜀 [..] / 병행 가능 [..]
최근 결정: D-001 <요약> (없으면 none)
미검증 가설: H-001 (user 우선) <요약> (없으면 none)
Exit Gate: <통과 조건>
대기 게이트/질문: <none 또는 항목>
상태 문서: dev:tooling/notes/<title>_guide_state.md
```

## 실행 절차 (0~6단계)

0. **초기 식별**: `<dev_root>`나 `<title>`이 없으면 `<dev_root>`, `<title>`, 선택 `<game_root>`/`<artifact_dir>`, 웹 리서치 허용(`batch` 추천), 선호 트랙(`analyze` | `localize` | `parallel`)만 1회 묻는다(`guide` 모드 진입 상태).
1. **상태 점검**: 기본 stdout, 파일 저장 시 `--out <artifact_dir>/reports/<title>_guide_inspection.json`(stdout 1줄 요약). 알려진 `--game-root`·별도 `--artifact-dir`은 반드시 함께 전달한다.
   ```text
   python -X utf8 <skill_dir>/scripts/inspect_patch_state.py --dev-root <dev_root> --title <title>
   ```
2. **경고 구분 처리**: 차단 경고(`in_place_game_root_overlap`, `artifact_in_game_root`, `incomplete_scan_report`, `malformed_report_json`, `malformed_guide_state`)는 먼저 해소한다. 지속 주의(`protector_signals_present`)는 DRM 보존 범위 확인·기록 후 진행한다.
3. **온디맨드 열람**: `recommended_references` 중 현재 질문에 필요한 1~2개 섹션만 읽는다(16개 목록 정본: `../jhf-kr-patch/SKILL.md`).
4. **인터뷰·우선 검증**: `pending_priority_user_hypotheses`를 우선 검증하고 열린 독립 질문만 묻는다. `saved_state.active_track`이 미확정이면 **진행 모드(`guide`/`direct`)**와 **우선 트랙(`analyze`/`localize`/`parallel`)**을 분리해 물어 `Decision Log`와 `active_track`에 기록하며, 기확정이면 재질문하지 않는다.
5. **스캐폴딩·위임**: `<dev_root>` 문서를 갱신한다(부재 시 `../jhf-kr-patch/templates/guide-state.md` 복사). 추출본·워크북 없이 `localize`를 고르면 외부 추출본 제공 또는 최소 `Phase 1~3A` 선행 후 재질문 없이 `jhf-kr-patch-localize`로 복귀시킨다. `recommended_action`을 따르며 `3A` 완료 시 미확정일 때만 `3B` 계속 vs 번역 전환 vs 병행을 묻는다.
6. **Exit Gate·동기화**: 실측으로만 `done` 기록(`runtime_visible` 자동 승격 금지). 합의된 `skipped`는 하드 경고 우회·proof 완료가 아니다. 세 문서 플러시 후 다음 Phase 진입을 묻는다(자동 진입 금지).

## 실전 8단계 및 2-트랙 매트릭스

| Phase (Stage) | 핵심 질문 | 위임 스킬 | Exit Gate |
| --- | --- | --- | --- |
| 1. 환경·안전 (pre) | 루트 분리, 백업처, 순정, 비추적·DRM | `jhf-kr-patch-guide` | 비중첩, `source_lock`, readiness |
| 2. 스캔·리서치 (pre) | 스캔, 웹 허용, OSS 동의, `runtime_target` | `game-engine-structure-scan`, `game-engine-deep-research` | 완전 스캔, OSS 평가, 프로필 |
| 3. 3A 정적 / 3B 런타임 (pre) | static-first 범위, no-op, 3B 위임 여부 | `jhf-kr-patch-analyze` (3A 스캐폴딩 후 3B 위임) | 3A 추출 확인(트랙 B 해금), 3B 리팩/추적 |
| 4. 캐논·워크북·CLI (0~1) | 정본 단일화, 용어 정책, CLI 골격 | `jhf-kr-patch-localize` (캐논·워크북) + `jhf-kr-patch` (CLI·`suite_manifest`) | 정책, 워크북, shape, `suite_manifest`, CLI |
| 5. 번역·윤문·승격 (1) | 예산 모드(`no-grow`), 배치, 사람 검수 | `jhf-kr-patch-localize` (병행 가능) | `draft`->사람 `reviewed`, `preflight` |
| 6. 적용·빌드·런처 (2~4) | 폰트, 런처/복원, 훅 필요성, 채널 | `jhf-kr-patch` (합류) | `font_coverage`, 런처, 봉인 빌드·배포 |
| 7. 안정화 (3~4) | 회귀 8축, 보수 대상, 복구 proof | `jhf-kr-patch` | 회귀 매트릭스, 6단 복구 proof |
| 8. 릴리즈·L4 (5T~7P) | 토폴로지, 채널/버전, Gate 1/2, 공개 | `jhf-kr-patch` | `A1~E5` audit, same-run L4 |

## 위임·조기 착수·모드 전환·재개

- **양방향 전환 (`jhf-kr-patch-analyze` <-> `jhf-kr-patch-localize`)**: `3A` 정적 스캐폴딩 후 `3B` 런타임 분석은 인터뷰를 쉬고 위임하거나 번역으로 전환한다. 번역 중 기술 쟁점이 쌓이면 `jhf-kr-patch-analyze`로 전환하고, 어느 방향이든 세 문서 플러시 후 복귀 시 `inspect_patch_state.py` 재실행으로 차이를 먼저 확인한다.
- **가이드 -> 직행 이탈**: 중단 요청 시 `guide_state` -> `master_status` -> `session_boot` 저장 후 `jhf-kr-patch`로 넘긴다. 동의·안전 경계는 유지된다.
- **직행 -> 가이드 복귀**: 점검기 재실행으로 디스크와 문서 차이를 먼저 보고하고, 기답 질문은 생략한다.
- **컨텍스트 관리**: 원시 출력은 `<artifact_dir>/reports/`에 두고 대화에는 경로·해시·결론만 남긴다. 단계 전환·장기 서브목표·연속 실패 시 세 문서를 플러시하고 지원 하네스에서 `/compact` 또는 새 세션을 권고한다(사용자 선택). 정본: `../jhf-kr-patch/references/workspace-and-path-contract.md`.
