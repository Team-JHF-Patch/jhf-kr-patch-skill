# Workbook And Promotion

## 목적

구조가 규명된 텍스트를 불변 `stable_id` 기반 편집 정본으로 추출해 Stage 2 빌드에 안전하게 넘긴다. 핵심 절차는 단일 파일 원자적 병합 IO, 제어코드 round-trip, 정본<->파생 미러 0-diff parity, 외부 검수용 `review-contract`, 후보/정본 분리 승격(예: `preflight -> prepare-promotion -> promote`)이다.

> 공통 불변식은 승인된 단일 편집 정본, 파생물 parity, 후보와 정본의 분리 승격이다. 아래 `.xlsx`/CSV mirror, `review-contract`, 3단계 명령 이름은 대표 구현 예시이며 프로젝트마다 동등 계약을 local tooling에 맞게 구현한다.

## 기본 스키마 & 컬럼 가변성

| 계층 | 의미 | 대표 컬럼 |
| --- | --- | --- |
| `core` | 행 식별 및 패치 입력 필수 | `stable_id`, `source_text`, `translation`, `confidence` |
| `conditional` | 구조가 존재할 때만 사용 | `surface_type`, `source_kind`, `container_path`, `file_path`, `record_id`, `line_no`, `runtime_index`, `field_name`, `speaker` |
| `extension` | 분석·검수 보조(삭제 금지) | `abbrev_candidate`, `legacy_ko`, `scene_id`, `event_id`, `byte_budget`, `review_status`, `review_notes`, `reviewed_by`, `reviewed_at`, `canon_refs`, `context_refs`, `reviewed_ko`, `draft_ko_prior` |
| `report_only` | 리포트/`refs_json`에 보존 | xref, raw offset, decoder diagnostics |

- `core` 컬럼이 누락되면 patch input 승격을 금지한다. patch input 컬럼에는 **수식(formula)을 금지한다**.
- `review_status`가 `reviewed`인 행은 `reviewed_by`(역할명·별칭 허용)와 `reviewed_at` 공란을 `preflight`에서 차단한다.
- 알 수 없는 컬럼은 삭제하지 않고 `workbook_shape_report.json`의 `unknown_columns`로 보존한다.
- 물리 `line_no`와 `runtime_index`가 다르면 둘 다 둔다. 재정렬에도 `stable_id`가 깨지지 않아야 한다.
- `translation`/`abbrev_candidate`가 빈 공식 draft는 patch builder에서 `0 candidates / 0 errors` no-op contract를 먼저 통과해야 한다.

## 제어코드 표현 & Round-Trip 계약

- 제어코드는 사람이 읽을 수 있는 플레이스홀더(`{COLOR:RED}`, `{NEWLINE}`, `{WAIT}`, `{CHOICE_END}` 등)로 표현하고 대응 바이너리 값은 `control_code_manifest`에 기록한다.
- patch builder가 복원 불가 플레이스홀더를 만나면 조용히 지우지 않고 **오류로 중단**한다.
- 수동 개행 제어코드는 한글 어절 경계에서만 삽입하고 표면별 자동 wrap과 충돌하지 않는지 확인한다.
- `confidence`가 `weak_hypothesis`인 제어코드는 런타임 확인 전에 승격하지 않는다.

## 단일 파일 원자적 워크북 IO 계약 (Atomic Writer)

워크북을 생성·병합하는 공통 writer는 다음 4가지를 보장한다.

1. **파일 단위 원자적 교체**: 동일 디렉터리 임시 파일에 완전히 기록한 뒤 `Path.replace`로 교체해 중단 시 개별 정본 파일 절단을 막는다.
2. **비공란 보존**: 기존 정본에 채워진 `translation`, `abbrev_candidate`/`translation_compact`, `review_status`, `review_notes`, `reviewed_ko` 등을 생성기의 빈 값으로 덮어쓰지 않는다.
3. **중복 merge key 즉시 실패**: 동일한 `stable_id`/merge key가 중복되면 조용히 마지막 행으로 덮어쓰지 않고 오류로 보고한다.
4. **대사·스키마 변경 분리**: 추출 스키마 변경과 번역 문구 수정을 같은 작업에서 섞지 않는다.

## 정본 <-> 파생 미러 0-Diff Parity 계약 (예시: `.xlsx` <-> CSV)

- 현재 `.xlsx`의 `translation` 계열 필드가 유일한 빌드 정본이다.
- UTF-8 with BOM CSV는 Git diff, 검색, 검수 연동용 mirror 및 검증면이다.
- 커밋, 승격, Stage 2 `build` 전에 `.xlsx`와 CSV mirror 간 `translation` **0-diff parity**를 자동 검증하고 불일치 시 fail-closed 중단한다.

## 외부 검수 연동 (`review-contract`) & 3단계 정본 승격

별도 웹/GUI 리뷰 도구는 정본 워크북을 직접 쓰지 않고 단일 CLI의 versioned `review-contract` JSON으로 경계를 고정한다.

```text
python -m tooling.<pipeline_pkg>.cli review-contract
```

후보(candidate) 번역이나 외부 검수 결과를 정본에 반영할 때는 3단계(구현 예시)를 거친다.

| 단계 | 명령 (예시) | 동작·통과 기준 |
| --- | --- | --- |
| 1. `preflight` | `cli preflight ...` | read-only 사전 검사다. 스키마, 충돌(`conflicts=0`), CSV <-> XLSX 0-diff, 인코딩, placeholder/control code, 글리프 레지스트리 커버리지(적용 타이틀 한정, 미시딩 시 `human_gate_extraction` 정지)를 확인한다. |
| 2. `prepare-promotion` | `cli prepare-promotion ...` | 승인 승격 단위를 루트 상대 `prepared-promotion-plan.json`(`target.title`, `human_reviewed`, 해시·엔트리)으로 봉인 |
| 3. `promote` | `cli promote ...` | 봉인된 plan을 정본 워크북·mirror·레지스트리에 반영하고 완료 시 `promoted: true`/`status: "promoted"` 기록 |

### 파일 단위 교체 vs 다중 파일 승격 단위 일관성

`Path.replace`는 개별 파일 1개만 원자적으로 교체한다. 여러 `.xlsx`, CSV mirror, `glyph_registry.json`을 함께 갱신할 때 중간 실패로 세대가 혼합되지 않도록 아래 4단계를 보장한다.

1. 교체 직전 기존 정본 파일 전체의 SHA-256을 봉인된 plan의 기대 해시와 재대조한다.
2. 모든 대상 후보 파일을 사전 검증하고 직전 정본 백업을 먼저 확보한 뒤에만 교체를 시작한다.
3. 중간 교체 실패 시 백업된 직전 정본으로 일괄 롤백해 부분 반영 상태를 남기지 않는다.
4. 반영 완료 후 전 파일의 해시와 정본 <-> mirror 0-diff parity를 재조회해 승격 완료를 확정한다.

- **불변식**: Stage 2 `build`는 승격된 정본 레지스트리만 소비하고 후보 루트를 직접 읽지 않는다.
- **책임 분리**: 상태 점검기(`inspect_patch_state.py`)는 `prepared-promotion-plan.json`의 JSON 형식(64-hex 해시, 엔트리 스키마, `human_reviewed: true`, `target.title` 일치)만 검증한다. 실제 파일 동일 세대 SHA-256 재대조와 정본 <-> mirror 0-diff 확인은 로컬 CLI 책임이다.
- 승격 후 프로젝트 게이트 스위트(예: `workbook_gate`)를 실행해 회귀를 검증한다.

## 선택적 Frozen Context Pack & 검색 캐시

- **Context Pack** (`tooling/localization/context_packs/<title>_<scope>_<yyyymmdd>/`): 외부나 로컬 모델에 넘길 때 입력 워크북과 캐논의 해시, 필터 조건을 `manifest.json`에 동결한다. 민감정보, 원본 자산, 절대경로는 제외하고 최소 context만 넣으며, 모델 출력은 `review_queue.csv` 후보로만 받는다.
- **검색 캐시 (SQLite/FTS, 선택)**: 대규모 워크북의 반복 탐색 비용이 클 때만 사용자 동의를 받아 파생 캐시로 생성한다. `.xlsx` 해시와 다르면 stale로 간주하며 `.xlsx` 정본보다 우선하지 않는다. 캐시가 없으면 XLSX/CSV 직접 탐색으로 fallback한다.

## 금지

- 후보 루트를 Stage 2 `build`에 직접 연결하지 않는다.
- CSV·context pack·SQLite 캐시를 편집 정본(`.xlsx`)보다 우선하지 않는다.
- 중복 merge key를 조용히 덮어쓰거나, 다중 파일 승격의 중간 실패를 롤백 없이 방치하지 않는다.
- 외부 모델·에이전트 결과를 사람 검토·승격 절차 없이 정본에 직접 병합하지 않는다.

## 다음 단계

- **캐논 정본 단일화, Exact-Compound 게이트, 번역 품질** -> `canon-and-translation-quality.md`
- **Stage 2 봉인 빌드, 비공개 격리 테스트 배포** -> `build-deploy-and-verify.md`
