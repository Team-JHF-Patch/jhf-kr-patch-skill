---
name: jhf-kr-patch-guide
description: >-
  PC 및 레거시 게임 한국어 패치를 단계별로 진행할 때 사용한다. 현재 프로젝트
  산출물 상태를 먼저 읽기 전용으로 점검한 뒤, 결정 트리의 열린 질문만
  라운드별로 인터뷰해 결정 사항을 문서화하고 각 단계 스캐폴딩과 다음 행동을
  안내한다.
---

# JHF KR Patch Guide

8단계(`Phase 1~8`, `Stage 0~7P`)를 대화형으로 안내하고 결정·동의·가설·스캐폴딩을 `dev:tooling/notes/<title>_guide_state.md`에 기록한다.

## 경계

- 디스크에서 확인 가능한 사실은 다시 묻지 않는다.
- 명시 동의 없이 `<game_root>` 변경, 도구 다운로드·설치·실행, 웹 리서치, 원격 태그·릴리즈를 수행하지 않는다.
- DRM 우회, crack, 수정 실행파일 전체 교체 배포를 금지한다.
- 심층 역공학, 커스텀 파서, 훅 구현은 local tooling과 동반 스킬로 인계한다.

## 대화형 운영 원칙

1. **디스크 선판독**: 첫 질문 전 `inspect_patch_state.py`를 read-only로 실행한다.
2. **의존성 프런티어 질문**: 선행 결정이 끝난 독립 질문만 최대 4개(번호 + 추천안 1개 + 짧은 근거)로 묻는다. 종속 질문은 다음 라운드로 미루고, 열린 질문이 0~1개면 바로 처리하거나 1건만 확인한다.
3. **사용자 가설 우선 검증과 재분석**: 초기 운용 사실은 요약 확인만 한다. 구조 추측은 `Hypotheses & Verification`(`H-xxx`, `user`, `unverified`)에 격리해 해당 Phase에서 가장 먼저 검증한다. 기각·실패 처리, `tooling_failure` 분리, 2회 연속 실패 중단 규칙은 `../jhf-kr-patch/references/evidence-and-safety-gates.md` 정본을 따른다.
4. **기존 도구·명세 우선 조사**: 읽기 전용 웹 리서치(`approval_span: batch`, 비공개 데이터 검색 금지) 허용 여부를 0~1라운드에 확인해 `Consent Log`에 기록한다. 허용 시 커스텀 구현 전에 공개 명세·OSS를 먼저 찾고, 거절 시 오프라인 카탈로그와 로컬 정적 분석으로 진행한다(`../jhf-kr-patch/references/skill-and-tool-research.md`).
5. **가역성·동의 분리**: `two-way` 스캐폴딩과 `one-way` 고위험 작업을 구분한다. 웹 검색 허용과 도구 다운로드·설치·실행 승인은 별도 `Consent Log` 행으로 관리한다.

## 체크포인트 상태 보드

라운드 시작과 단계 전환마다 먼저 출력한다.

```text
[JHF KR Patch Guide] <title>
현재 단계: Phase N/8 (<단계명> | <Stage>)
진행 상태: 완료 [..] / 진행 [..] / 건너뜀 [..] / 다음 [..]
최근 결정: D-001 <요약> (없으면 none)
미검증 가설: H-001 (user 우선) <요약> (없으면 none)
Exit Gate: <통과 조건>
대기 게이트/질문: <none 또는 항목>
상태 문서: dev:tooling/notes/<title>_guide_state.md
```

## 실행 절차 (0~6단계)

0. **초기 식별**: `<dev_root>`나 `<title>`이 없으면 실행 전 `<dev_root>`, `<title>`, 선택 `<game_root>`/`<artifact_dir>`, 웹 리서치 허용(`batch` 추천)만 1회 묻는다.
1. **상태 점검**: 기본은 stdout으로 실행한다. 파일 저장 시 검증된 `--out <artifact_dir>/reports/<title>_guide_inspection.json`을 지정하면 stdout에 1줄 요약만 나온다. 알려진 `--game-root`와 별도 `--artifact-dir`은 반드시 함께 전달한다.
   ```text
   python -X utf8 <skill_dir>/scripts/inspect_patch_state.py --dev-root <dev_root> --title <title>
   ```
2. **경고 구분 처리**: 차단 경고(`in_place_game_root_overlap`, `artifact_in_game_root`, `incomplete_scan_report`, `malformed_report_json`, `malformed_guide_state`)는 다음 단계 전에 먼저 해소한다. 지속 주의(`protector_signals_present`)는 DRM 보존 범위를 확인해 기록하고 진행한다.
3. **필수 문서 온디맨드 열람**: `recommended_references` 중 현재 질문에 필요한 1~2개 섹션만 읽는다(전체 16개 목록 정본: `../jhf-kr-patch/SKILL.md`).
4. **인터뷰·우선 검증**: `pending_priority_user_hypotheses`가 있으면 우선 검증 계획을 먼저 잡고 열린 독립 질문만 묻는다.
5. **스캐폴딩·리서치·위임**: `<dev_root>` 문서를 갱신한다(부재 시 `../jhf-kr-patch/templates/guide-state.md` 복사). 필요 시 동반 스킬을 호출한다.
6. **Exit Gate·동기화**: 실측 결과로만 `done`을 기록한다(`runtime_visible` 자동 승격 금지). 합의된 `skipped`는 하드 경고를 우회하거나 proof 완료로 간주하지 않는다. 세 문서를 플러시하고 다음 Phase 진입을 묻는다(자동 진입 금지).

## 단계별 핵심 질문 및 위임

| Phase (Stage) | 핵심 질문 | 위임 스킬 | Exit Gate |
| --- | --- | --- | --- |
| 1. 환경·안전 (pre) | 루트 분리, 백업처, 순정 확인, 비추적·DRM 범위 | `jhf-kr-patch-guide` | 비중첩, `source_lock`, readiness |
| 2. 리서치·트리아지 (pre) | 스캔 실행, 웹 허용, OSS 동의, `runtime_target` | `game-engine-structure-scan`, `game-engine-deep-research` | 완전 스캔, OSS 평가, 프로필 |
| 3. 분석·표면 (pre) | static-first 범위, no-op 대상, growth 필요 여부, 첫 PoC | `jhf-kr-patch` | 100% decode/no-op, ABI/표면 분리 |
| 4. CLI·리포트 (0) | 패키지명, 테스트 3축 구성, `artifact_id` 봉인 경계 | `jhf-kr-patch-guide` | CLI 골격, 스위트, 절대경로 0건 |
| 5. 워크북·캐논 (1) | 고유명사 우선순위, 구두점, 사람 검수, 글리프 시딩 | `jhf-kr-patch` | 0-diff/shape, preflight |
| 6. 폰트·런처·훅 (2~3) | 폰트 전략, 런처 탐지/복원, 훅 필요성 | `jhf-kr-patch` | font coverage, 런처/훅 계약 |
| 7. 빌드·배포 (2~4) | 채널, 격리 배포 대상, 회귀 8축 범위 | `jhf-kr-patch` | 봉인 빌드, 회귀/복원 검증 |
| 8. 릴리즈·L4 (5T~7P) | 토폴로지, 채널/버전, Gate 1/2, 공개 승인 | `jhf-kr-patch` | `A1~E5` audit, same-run L4 |

## 모드 전환과 세션 재개

- **가이드 -> 직행 이탈**: 사용자가 인터뷰 중단을 원하면 `guide_state` -> `master_status` -> `session_boot` 순으로 저장한 뒤 `jhf-kr-patch` 직행으로 넘긴다. 동의·안전 경계는 그대로 유지한다.
- **직행 -> 가이드 복귀**: `inspect_patch_state.py`를 재실행해 디스크와 문서의 차이를 먼저 보고하고, 이미 답한 질문은 다시 묻지 않는다.
- **컨텍스트 비대화 대응**: 원시 출력은 `<artifact_dir>/reports/`에 두고 대화에는 경로·해시·결론만 남긴다. 단계 전환, 연속 실패, 장기 작업 시 세 문서를 플러시하고 지원 하네스에서 `/compact` 또는 새 세션 재개를 권고한다(실행은 사용자 선택). 정본: `../jhf-kr-patch/references/workspace-and-path-contract.md`.
