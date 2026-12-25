---
type: guide-state
status: active
target: "<title>"
current_phase: 1
current_stage: "pre-Stage"
updated: YYYY-MM-DD
---

# Guide State: <title>

> 모든 경로는 호스트 절대경로 없이 `root_kind` (`dev|game|artifact|backup|deploy|save|temp`)와 루트 상대 POSIX `rel_path`로만 적는다.

## Current Position

- `current_phase`: `1` (1~8)
- `current_stage`: `pre-Stage` (`pre-Stage|Stage 0|Stage 1|Stage 2~3|Stage 2~4|Stage 5T~7P`)
- `stop_line`: `extraction_pending`
- `next_phase`: `2`
- `next_human_gate`: `<none|gate 설명>`
- `recommended_skill`: `jhf-kr-patch-guide`
- `last_inspection_report`: `artifact:reports/<title>_guide_inspection.json`

## Phase Progress (1~8)

| Phase | 이름 | 대응 Stage | 상태 | 근거 산출물 (`root_kind:rel_path`) | Exit Gate |
| --- | --- | --- | --- | --- | --- |
| 1 | 환경·경로·안전 | pre-Stage | pending | | 루트 분리, `source_lock`, 순정 봉인 또는 미확인 명시, readiness 확인 |
| 2 | 리서치·트리아지 | pre-Stage | pending | | 스캔 완료(`coverage.complete=true`), OSS 1차 평가, `<title>_profile.json` |
| 3 | Ghidra/ABI·컨테이너·표면 | pre-Stage | pending | | evidence packet, 100% decode/no-op, ABI/표면 가설 분리 |
| 4 | CLI·리포트 | Stage 0 | pending | | 단일 패치 CLI 골격, `pipeline.md`, `suite_manifest.json` |
| 5 | 워크북·캐논·승격 | Stage 1 | pending | | `term_priority_policy.md`, 워크북 shape, `glyph_registry`(해당 시), preflight |
| 6 | 폰트·런처·훅 | Stage 2~3 | pending | | font coverage, 런처/런타임 계약 검증 |
| 7 | 봉인 빌드·격리 배포·안정화 | Stage 2~4 | pending | | `build_plan.json`, `source_provenance.json`, 회귀 매트릭스, 격리 배포 검증 |
| 8 | 릴리즈·L4 proof·핸드오프 | Stage 5T~7P | pending | | Gate 1/2 승인, 패키지 검증, `A1~E5` audit, same-run L4 기록 |

허용 상태: `pending` | `in_progress` | `needs_review` | `done` | `skipped` (`skipped`는 중도 도입 등 합의된 건너뜀이며 proof 완료로 간주하지 않는다).

## Decision Log

| ID | Phase | 쟁점 | 확정 결정 | 근거 및 기각 대안 | 가역성 | 상태 |
| --- | --- | --- | --- | --- | --- | --- |
| D-001 | 1 | `<쟁점 요약>` | `<결정 내용>` | `<근거 / 기각 대안>` | `two-way` | `confirmed` |

허용 가역성: `two-way` | `one-way`. 허용 상태: `confirmed` | `revisit` | `superseded`.

## Consent Log

| ID | 범위 | approval_span | 승인 주체/시각 | 대상·만료·철회 조건 | 상태 |
| --- | --- | --- | --- | --- | --- |
| C-001 | `<web_research\|download\|install_exec\|game_root\|remote>` | `<once\|batch>` | `<approved_by / YYYY-MM-DD HH:MM>` | `<대상 범위·만료·철회 조건>` | `active` |

허용 범위: `web_research` | `download` | `install_exec` | `game_root` | `remote`. 허용 상태: `active` | `expired` | `revoked`.

## Hypotheses & Verification

| ID | Phase | 출처 | 가설 | 신뢰도 | 검증 방법 / 결과 | 상태 |
| --- | --- | --- | --- | --- | --- | --- |
| H-001 | 2 | user | `<예상 엔진·포맷·인코딩·패킹 추측>` | `weak_hypothesis` | `game-engine-structure-scan` 우선 검증 | `unverified` |

허용 출처: `user` | `reanalysis`. 허용 신뢰도: `weak_hypothesis` | `strong_hypothesis`. 허용 상태: `unverified` | `confirmed` | `revised` | `refuted`.

### Negative Evidence & Web Research Log

- `<Phase / 대상>`: `<실패·기각 조건(동일 조건 반복 금지) 또는 웹 리서치 결과(유사 사례·포맷 명세·OSS 유무 및 미발견 negative_evidence)>`

## Open Frontier

- Q1: `<현재 단계의 독립된 열린 질문>` (선행 의존: `none` | 추천안: `<기본 추천>`)

## Scaffold Artifacts

| Phase | 논리 경로 (`root_kind:rel_path`) | 용도 | 상태 |
| --- | --- | --- | --- |
| 1 | `dev:tooling/notes/<title>_guide_state.md` | 대화형 진행 위치 및 결정 로그 정본 | created |
| 1 | `dev:tooling/notes/session_boot.md` | 현재 1-task 부트 계약 | pending |
| 1 | `dev:tooling/notes/<title>_master_status.md` | 타이틀 1차 상태 문서 | pending |

허용 상태: `pending` | `created` | `synced`.

## Next Action & Invalidation

- 다음 1개 행동 또는 질문: `<구체적 행동 1건>`
- 동기화 대상: `dev:tooling/notes/session_boot.md`, `dev:tooling/notes/<title>_master_status.md`
- 결정 무효화 조건: `<원본 해시 변경, 게임 업데이트, 스캐너 불완전 재실행, 전제 반증 등>`
