# Report Contracts

## 목적

도구와 에이전트가 리포트 형식을 매번 새로 해석하지 않도록 경로 비의존 기계 판독 JSON 리포트와 봉인 매니페스트의 공통 계약을 정의한다.

## 공통 JSON 스키마 및 경로 필드 불변식

모든 `inputs`와 `outputs` 항목은 호스트 절대경로 대신 `root_kind` + 검증된 루트 상대 POSIX `rel_path` + `sha256` 구조만 사용한다(`workspace-and-path-contract.md` `ERR_PATH_ESCAPE` 검증 적용).

```json
{
  "report_type": "repack_contract",
  "schema_version": "0.2",
  "status": "success",
  "failure_type": null,
  "target": {
    "title": "",
    "version": "",
    "runtime_target": ""
  },
  "inputs": [
    { "root_kind": "dev", "rel_path": "tooling/localization/workbooks/example.xlsx", "sha256": "" }
  ],
  "outputs": [
    { "root_kind": "artifact", "rel_path": "patch_build/example.bin", "sha256": "" }
  ],
  "counts": {},
  "warnings": [],
  "errors": [],
  "proof_layers": {
    "extraction": "pending",
    "build_apply": "pending",
    "package_release": "pending",
    "runtime_memory": "pending",
    "runtime_visible": "pending"
  },
  "stop_line": "extraction_pending",
  "next_gate": "extraction_review"
}
```

- 허용 `root_kind`: `dev` | `game` | `artifact` | `backup` | `deploy` | `save` | `temp`
- 허용 `status`: `success` | `blocked` | `failed` | `uncertain` | `skipped`. 전체 파이프라인 완료가 아니라 해당 명령의 실행 결과다.
- 허용 `proof_layers` 값: `success` | `blocked` | `failed` | `uncertain` | `skipped` | `pending`
- `stop_line` 표준 패턴: `<layer>_complete` | `<layer>_pending` | `human_gate_<layer>` (`<layer>` = `extraction`, `build_apply`, `package_release`, `runtime_memory`, `runtime_visible`)
- `failure_type`은 성공 시 `null`, 실패나 차단 시 `evidence-and-safety-gates.md` 정규 enum 키만 사용한다.

## 주요 리포트 및 봉인 산출물

> 아래 표는 대표 산출물이다. 표 이외의 프로젝트 JSON 리포트와 로그도 동일한 `(root_kind, rel_path, sha256)` 구조, 정규 `confidence` enum, `failure_type` enum 계약을 준용한다.

| 파일명 패턴 | 역할 |
| --- | --- |
| `*_engine_structure_scan.json` | Phase 2 read-only 엔진·패킹·컨테이너·인코딩 초기 스캔 결과(`report_type`: `engine_structure_scan`) |
| `*_guide_inspection.json` | 대화형 가이드용 Phase 1~8 read-only 산출물 상태 점검 결과(`report_type`: `guide_state_inspection`) |
| `*_skill_tool_research.md` | Phase 2 외부 스킬·보조 도구 출처·커밋 SHA·사전 감사 결과 |
| `*_known_engine_tool_matrix.md` | Phase 2 기성 엔진 및 감지된 압축·패커·미들웨어 1차 OSS unpacker/repacker 후보·trial 평가표 |
| `<title>_profile.json` | Phase 2~3 per-title 분석 프로필 기계 판독 정본(공통 스키마 준용) |
| `*_attempts.jsonl` | Phase 3/7 단일 변수 시도·실패·`negative_evidence` 기록 |
| `*_readiness_report.json` | 착수 전 readiness 준비도·차단 사유(`report_type`: `readiness_report`/`readiness`) |
| `*_container_contract_report.json` | 컨테이너 100% read-only 디코드·no-op round-trip 검증(`report_type`: `container_contract_report`/`container_contract`) |
| `*_repack_contract_report.json` | 헤더·엔트리·좌표별 dedupe/중첩 차단·재디코드 내용 검증(`report_type`: `repack_contract_report`/`repack_contract`) |
| `*_workbook_shape_report.json` | 컬럼 분류(`core`/`conditional`/`extension`/`unknown`/`missing`), `control_code_manifest`(`report_type`: `workbook_shape_report`/`workbook_shape`) |
| `*_font_glyph_scope.json` / `*_font_coverage_report.json` | 글리프 범위(`report_type`: `font_glyph_scope`/`font_glyph_scope_report`), coverage·잔상·`renderer_width_mode`(`font_coverage_report`/`font_coverage`) |
| `*_text_output_trace_report.json` | 로더·lookup·render sink hit 결과(`report_type`: `text_output_trace_report`/`text_output_trace`) |
| `*_preflight_report.json` | Stage 1 정본 승격 사전 검사(`report_type`: `preflight_report`/`preflight`, `counts.reviewed` 포함 가능) |
| `prepared-promotion-plan.json` | Stage 1 `prepare-promotion` 봉인 승격 단위·해시(`target.title`, `human_reviewed: true`, 유효 64-hex `sha256`/`plan_sha256` 또는 구조 엔트리 `root_kind`/`rel_path`/`sha256`, `promote` 완료 시 `promoted: true`/`status: "promoted"`) |
| `build_plan.json` | Stage 2 봉인 빌드 입력(`root_kind`, `rel_path`, `sha256`) 고정 manifest |
| `source_provenance.json` | Stage 2 빌드 당시 Git `HEAD`·dirty 상태 sidecar |
| `*_deployment_verification_report.json` | 비공개 격리 테스트 배포 readback 4종 및 절대경로 유입 `0`건 결과(`report_type`: `deployment_verification_report`/`deployment_verification`) |
| `*_regression_matrix.json` | 회귀 8축·restore proof 상태(`report_type`: `regression_matrix_report`/`regression_matrix`) |
| `*_release_package_report.json` | 패키지 구성, 해시, 금지 자산·절대경로 `0`건 검사(`report_type`: `release_package_report`/`release_package`) |
| `<artifact_dir>/release_plans/<version>/` | Stage 5T `B1/B3` 승인 release plan·변경 요약(live latest stable baseline·토폴로지·대상 `owner/repo` 결속) |
| `<artifact_dir>/release_candidates/<version>/manifest.json` | `single-repo` `C3` 핵심 5축 결속 매니페스트(공통 JSON 스키마 준용: 버전/채널/대상, `A3` 태그·commit, `artifact_id`·`source_provenance`, 승인 노트/plan 해시, Stage 6 proof·ZIP 이름/SHA-256) |
| `*_post_update_diff.json` | 게임 업데이트 후 원본 해시 변경 내역 |

## `*_engine_structure_scan.json` 스키마 계약

동봉 스캐너(`<skill_dir>/scripts/scan_game_structure.py`, `<skill_dir>`=`game-engine-structure-scan`)가 생성하는 초기 스캔 리포트는 공통 스키마 위에 아래 전용 필드를 추가한다.

### 자동 생성 필드

- `scan_root`: `{"root_kind": "game", "scope": "root"}`. 루트 자체를 `.` 경로로 적지 않으므로 `inputs`는 `[]`다.
- `coverage`: `complete`, `signature_peek_complete`, `truncated_by_max_files`, `read_errors`, `dir_errors`, `pe_skipped_by_limit`, `managed_dlls_skipped_by_limit`, `legacy_skipped_by_limit`, `small_unknown_peek_skipped`, `malformed_pe_count`, `containers_total`, `containers_truncated`, `probed_containers`.
  - `signature_peek_complete`는 기본 검사 범위에서 상한이나 오류로 건너뛴 파일이 없을 때만 `true`다(기본 제외 확장자 본문까지 검사했다는 뜻은 아님).
  - `managed_dlls_skipped_by_limit`는 `.exe`, 네이티브 DLL, `Assembly-CSharp` 우선 파싱 후 상한에 밀린 Unity Mono `Managed/` 프레임워크 DLL 수다. 이 값 단독으로는 `complete`를 깨지 않는다.
  - 부재 근거 억제 조건은 아래와 같다.
    - `small_unknown_peek_skipped > 0`: `WARN_SCAN_PARTIAL_PEEK`와 함께 부재 근거 3종(`no_known_engine_signature_matched`, `no_pe_packing_signal_detected`, `no_known_middleware_signature_matched`)을 모두 억제한다.
    - `managed_dlls_skipped_by_limit > 0` 또는 `malformed_pe_count > 0`: 엔진 및 패킹 부재 근거를 억제한다.
    - `PE32+` 예외 테이블(`.pdata`/`.xpdata`)과 Unity 플러그인 경로(`_data/plugins/`) `lib_burst_generated.dll` 휴리스틱 예외 발동 시: `no_pe_packing_signal_detected`를 억제한다.
  - `small_unknown_peek_skipped`는 소형 미지 확장자 헤더 상한으로 건너뛴 개수를 투명하게 기록한다.
  - 그 외 불완전(`complete == false`)이거나 `files_scanned == 0`이면 `status = "uncertain"`, `proof_layers.extraction = "uncertain"`, `stop_line = "extraction_pending"`, `negative_evidence = []`로 전환한다.
  - 스캐너 출력 `rel_path`와 확장자 키는 POSIX 금지 문자(`\`, `:`, 제어문자) 및 surrogate를 `_xHH_`/`_uHHHH_` 형태로 결정적 치환한 표시용 표기다(원본 물리 경로로 역해석하지 않음, 경고 `ERR_SCAN_ESCAPED_NAME`/`ERR_SCAN_NON_UTF8_NAME`).
- 핵심 분류 및 자산 필드: `engine_class`, `confidence`, `engine_candidates`, `middleware_signals`, `pe_binaries`, `legacy_executables`, `packing_signals`, `container_candidates`, `unknown_extension_groups`, `font_candidates`, `script_candidates`, `extension_summary`, `negative_evidence`.
- `runtime_target_candidates`: 점수 상위 5건(`root_kind`, `rel_path`, `kind`, `score`, `reasons`). 스캐너는 `target.runtime_target`을 항상 `""`로 두며 자동 확정하지 않는다.
- `protector_signals`: DRM과 프로텍터 감지 결과(`protector`, `target_rel_paths`, `analysis_tool`, `drm_bypass_forbidden: true`). `oss_unpack_candidates`와 완전히 분리된다.
- `oss_unpack_candidates`: 40개 표시 절단 전 전체 컨테이너, 엔진, 미들웨어 아카이브, 단독 정적 패커 기준의 후보 목록. `candidate_tools[].role` enum은 `extract` | `repack` | `static_unpack_only` | `runtime_hook` | `analyze`다.
- `unmapped_known_formats`: 내장 엔진 언패커가 없는 표준 아카이브(`zip`, `7z`, `rar`, `gzip`, `zstd`, `arj`, `sqlite`)와 정적 언패커 미매핑 패커 목록.
- `container_candidates[].source` 5종: `known_extension` | `unknown_ext_known_magic` | `extensionless_binary` | `large_unknown_binary` | `unknown_ext_family`.
- `ghidra_seed_hints`: `handoff_boundary`, `primary_binaries`(점수 상위 5건), `packing_caveats`, `priority_containers`, `unknown_extension_groups`, `suggested_anchors`.
- `recommended_next_step`: `oss_first_unpack_known_engine` | `oss_first_unpack_known_format_then_ghidra` | `static_first_ghidra_abi` | `narrow_rescan_once_then_static_first`.

### 에이전트·사람 작성 필드 (`<title>_profile.json` 승격 시)

- 검증 후 확정된 `target.runtime_target`, `static_reference`, `L0~L4` 가설, `next_test`, 시리즈 선례 격리 근거, stale 무효화 조건.

## `*_guide_inspection.json` 스키마 계약

동봉 상태 점검기(`<guide_skill_dir>/scripts/inspect_patch_state.py`, `<guide_skill_dir>`=`jhf-kr-patch-guide`)는 호스트 절대경로 없이 공통 스키마 위에 아래 전용 필드를 출력한다.

- `inspection_roots`: `dev`, `artifact`, `game`의 주입 여부(`provided` | `default_dev_analysis_out` | `not_provided`). 루트 자체는 `inputs: []`로 둔다.
- `recommended_phase`, `recommended_stage_band`, `recommended_skill`, `recommended_references`: 가장 이른 미완료 Phase 기준 권장 다음 행동.
- `phase_states`: Phase 1~8별 `status`(`pending` | `in_progress` | `needs_review` | `done` | `skipped`), `present_artifacts`, `missing_artifacts`, `notes`(`verify_user_hypothesis_first:<id>`, `runtime_analysis_delegated_to_model_and_user`, `early_canon_workbook_and_no_grow_translation_available` 포함 가능).
- `tracks`: 2-트랙 병행+합류 상태(`tech_track`: `status`/`static_extraction_ready`/`runtime_analysis_delegated`/`recommended_skill`(`jhf-kr-patch-analyze`)/`phases`(`[2, 3]`), `localization_track`: `status`/`early_entry_allowed`/`budget_mode`/`recommended_skill`(`jhf-kr-patch-localize`)/`phases`(`[4, 5]`), `convergence`: `ready`/`phases`(`[6, 7, 8]`)).
- `saved_state`, `recommended_action`: `<title>_guide_state.md` `Current Position`에서 읽은 `active_track`/`translation_budget_mode`/`current_phase`와, 전역 차단·사용자 선택·실측 상태를 반영한 권장 단일 행동(`track`, `phase`, `skill`, `reason`).
- `parallel_tracks`, `translation_budget_mode`(`not_ready` | `original_span_no_grow` | `profile_verified_budget`):
  - **조기 진입 조건**: Phase 3A 정적 추출(`proof_layers.extraction` 비실패) 또는 유효 워크북 파일(`.xlsx`, `.xlsm`, `.csv`, `.tsv`, `.json`, `.jsonl`, `.po`; `README`와 `~$` 임시 파일 제외)을 보유하고 전역 차단 및 해당 트랙 `needs_review`가 없을 때만 `early_entry_allowed`와 `parallel_tracks`를 연다.
  - **기본 예산**: `original_span_no_grow`다.
  - **`profile_verified_budget` 승격 조건**: Phase 3 완료와 `<title>_profile.json`의 명시적 검증 근거(`growth_supported`/`budget_verified`)가 필요하다. 근거는 trace `proof_layers.runtime_memory == "success"`이거나, trace 부재 시 주입된 `dev`/`artifact`/`game`의 실재 파일 선언적 근거(JSON이면 비공란, 오류 없음, 타이틀 일치 확인)여야 한다.
  - trace가 존재하면 `pending`이나 누락 시에도 독립 근거로 우회할 수 없다. 승격은 검증된 표면에 한정한 재평가 권한이다.
- `skipped_phases`, `recorded_decision_ids`, `open_decision_ids`, `unverified_hypothesis_ids`, `priority_user_hypotheses`, `pending_priority_user_hypotheses`, `missing_scaffolds`, `scan_summary`: `<title>_guide_state.md`의 실제 적용된 건너뜀, `D-xxx` 결정, `Hypotheses & Verification`(`H-xxx` 미검증 및 사용자 우선 검증 가설; `3A`/`3B`는 Phase `3` 집계, 구 6열 표 하위 호환)과 enum 화이트리스트 기반 스캔 요약이다.
- `advisory_warnings`: `protector_signals_present`, `report_title_missing:*`처럼 즉시 차단(`uncertain`)이 아닌 지속 주의 경고다.
- **결과 및 증명 판정 불변식**:
  - **공통 리포트 검증**: JSON 결과 리포트는 중복 키와 비표준 JSON 상수(`NaN` 등)를 거부한다. `report_type` 기대 집합, `status == "success"`, `errors` 공란, `target` 객체 및 `target.title` 타입/일치(승격 시 plan과 preflight 양쪽 일치 필수), `proof_layers` 객체와 허용 enum을 만족할 때만 유효하다.
  - **`--title` 규칙**: `scan_game_structure.py`와 동일한 파일명 안전 `title_id`(`^[A-Za-z0-9._-]+$`, 1-64자, 선두 `.`/`-` 및 `..` 금지)를 사용한다.
  - **Phase 3 `done`**: 두 추출 리포트의 `proof_layers.extraction == "success"`를 모두 요구한다. `3A`/`3B` 분리 행은 두 행이 모두 존재하고 둘 다 `skipped`일 때만 Phase 3을 건너뛴다.
  - **Phase 5 `done` (번역 트랙 완료)**: Phase 1과 4 완료, 경로 중첩 및 공통 단계 차단 없음, preflight 통과(`target.title` 일치), 그리고 `prepared-promotion-plan.json`의 `plan_valid` AND `human_review_verified` AND `promotion_completed`가 모두 충족돼야 성립한다.
    - plan 세부 조건: `target.title` 일치, 비어 있지 않은 유효 64-hex `sha256`/`plan_sha256` 또는 구조 엔트리 목록 1개 이상과 존재하는 모든 봉인 필드 유효, `human_reviewed: true`, `promoted: true`/`status: "promoted"`. 부정값, 비-bool, 모순 상태, `errors`는 차단한다. 실제 파일 해시 재대조는 로컬 CLI 책임이다.
  - **`convergence.ready` (합류 가능)**: Phase 5 완료 조건에 더해 Phase 3까지 포함해 Phase 1, 3, 4, 5가 모두 완료되고 전역 비차단일 때만 true다.
  - **Phase 6과 Phase 8**: Phase 6은 자체 배포 리포트(`build_apply == "success"`)로 완료 판정한다. Phase 8은 패키지 증명 후에도 L4 가시 증명 전에는 `in_progress`(`package_release_verified_l4_pending`)로 두며, 전역 차단 중에는 합류 완료와 L4 대기 표기를 억제한다. `runtime_memory`와 `runtime_visible`은 항상 `"pending"`을 유지한다.
- **Phase 1 검증 경계**:
  - 상태 점검기는 `<title>_source_lock.json`의 `entries` 스키마와 형식(`root_kind`, 안전 `rel_path`, 64-hex `sha256`, 0 이상 정수 `size`, 비공란 `baseline`, `(root_kind, rel_path)` 중복 금지)을 검사한다. 빈 `entries`는 `in_progress`, 구조 위반은 `needs_review`, `baseline="unverified"`는 `source_lock_baseline_unverified` 주의 경고로 처리한다.
  - `_originals/manifest.json`은 비공란 JSON 존재만 확인한다. 실제 디스크 원본 해시 재대조는 프로젝트 로컬 CLI 책임이다.
- **안전 및 출력 불변식**:
  - `game_root` 또는 `artifact_dir` 중첩 시 `status="blocked"`(`failure_type="path_mismatch"`)를 반환한다.
  - 깨진 스캔이나 불완전 스캔, 중복 키 또는 비표준 JSON, 깨진 `guide_state` 시 `status="uncertain"`과 전역 차단(모든 허용 필드 false)을 반환한다.
  - 모든 Phase가 `done`이나 `skipped`인데 `phases_done < 8`이면 `next_gate="scope_reassessment_required"`를 반환한다(선행 `skipped` 후 입력 미확보 Phase 4는 `input_acquisition_required`).
  - `--out` 저장 시 상위 경로 symlink/junction과 다른 `report_type`이나 다른 `target.title` 파일 덮어쓰기를 거부한다(`ERR_GUIDE_OUT_REFUSE_OVERWRITE`).

## 금지

- 사람이 읽는 로그만 남기고 기계 리포트를 생략하지 않는다.
- `errors`가 비어 있지 않은데 `status: "success"`로 기록하지 않는다.
- 다음 단계가 남아 있는데 `next_gate`를 비워 두지 않는다.
- private raw 데이터를 리포트에 복제하지 않는다. 상대 경로, 해시, count, 요약만 기록한다.

## 다음 단계

- **워크북 스키마, 원자적 IO, 다중 승격 일관성** -> `workbook-and-promotion.md`
- **Stage 2 봉인 빌드 및 비공개 격리 테스트 배포** -> `build-deploy-and-verify.md`
