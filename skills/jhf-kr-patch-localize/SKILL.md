---
name: jhf-kr-patch-localize
description: >-
  게임 한글화 번역 단계에서 추출 텍스트로부터 고유명사·인물 관계 근거를 수집해 캐논을
  생성하고, 인물 간 관계·호칭·말투를 대화형으로 다듬은 뒤 워크북 번역 채우기, 윤문,
  사람 검수 준비, 정본 승격을 진행할 때 사용한다. Ghidra·런처 문맥을 분리한 채 원본
  바이트 제약(no-grow)과 사람 검수 권위 규칙을 적용한다.
---

# JHF KR Patch Localize

번역 트랙(`Phase 4~5`)의 대화형 캐논 생성과 관계·말투 다듬기, 워크북 번역 채우기, 윤문, 사람 검수 준비, 정본 승격을 전담하는 정책 스킬이다.

## 목적과 컨텍스트 격리 경계

- Ghidra, ABI, 런처, 릴리즈 문서를 로드하지 않고 번역 정본, 캐논, 바이트 제약에만 집중해 컨텍스트를 격리한다.
- 하지 않는 것:
  - 사람 검토자와 검토 시점 없이 모델 산출물을 `reviewed`로 자동 승격하지 않는다.
  - 타이틀별 고유명사·띄어쓰기·구두점 규칙을 임의로 발명하거나 전역 규칙으로 복제하지 않는다.
  - 바이트·글자수 초과 문장을 자동으로 자르거나 제어코드를 조용히 삭제하지 않는다.
  - 후보 워크북 루트를 Stage 2 `build`에 직접 연결하거나 비공란 기존 번역을 빈 값으로 덮어쓰지 않는다.

## 착수 전 필수 입력 확인

1. **용어·표기 단일 owner**: `dev:tooling/localization/term_priority_policy.md`
2. **캐논 정본**: `dev:tooling/localization/glossary/`의 통합 `.xlsx` 또는 `dev:tooling/localization/context/` 문서(하나의 편집 정본을 기준으로 파생 JSON/CSV 사용)
3. **워크북 정본**: `dev:tooling/localization/workbooks/` (`.xlsx`와 파생 CSV `0-diff` parity)
4. **현재 예산 모드**: `translation_budget_mode` (`original_span_no_grow` | `profile_verified_budget`)
5. **글리프 레지스트리(해당 시)**: 커스텀 비트맵 슬롯 타이틀의 `dev:tooling/localization/registry/glyph_registry.json`

## 병행 번역 바이트·글자수 제약 (`no-grow` 안전선)

- **미해명 표면(`original_span_no_grow`)**: 정적 추출(Phase 3A)만 끝나고 런타임 호출 구조·`growth_supported` 해명(Phase 3B)이 끝나지 않은 동안은 원본 글자수 및 바이트 제약(`payload_budget_bytes`) 안에서 보수적으로 번역한다.
- **초과 처리**: 개행·줄 분리를 먼저 검토하고, 그래도 넘으면 `abbrev_candidate`를 병기하거나 `needs_budget`으로 보류한다(자동 절단 금지).
- **제약 재평가**: Phase 3B에서 호출 구조와 growth 안전성이 증명된 확장 가능 표면만 `profile_verified_budget` 기준으로 재평가한다.

## 대화형 캐논 생성 및 관계·말투 다듬기 (Phase 4)

정적 추출(`Phase 3A`)에서 대사와 `stable_id`가 확보되면, 번역 본작업(`Phase 5`) 전에 아래 4단계로 캐논과 인물 관계·말투를 대화형으로 확정한다.

1. **추출 근거 선스캔**: 고유명사 후보(인물, 지명, 세력, 스킬, 아이템, 칭호)와 인물 쌍별 대사 근거(화자->청자, mapped dialogue 2건 이상 및 `stable_id`)를 모은다. 기존 캐논이나 전작 표기와 대조해 신규·충돌 항목만 추린다.
2. **캐논 초안 생성**: `dev:tooling/localization/context/<title>/` 아래 `<title>_world_bible.md`, `<title>_speaker_voice_guide.md`, `<title>_canon_decision_log.md`와 단일 편집 정본(`.xlsx`) 초안을 생성한다. 근거가 1건뿐인 말투·관계성 항목은 임의 확정하지 않고 `needs_context`로 보류한다.
3. **대화형 다듬기 라운드**: 미확정(`needs_decision`) 항목만 골라 라운드당 2~4개씩 원문 근거(`stable_id`), 추천안 1개, 대안(음차 vs 완역, 존대 vs 반말, 호칭·종결어미, 분기 변화)으로 제시한다.
   - `[고유명사 확인]` 원문, 유형, 출현 표면·바이트/폭 제약, 추천안(우선순위 근거), 대안
   - `[관계/말투 확인]` 화자->청자, 원문 대사 근거 2건 이상(`stable_id`), 쟁점(존대/반말·1/2인칭·호칭·종결어미·분기 변화), 추천안, 대안
4. **즉시 반영 및 회귀 표시**: 사용자와 합의된 항목만 `approved`로 승격해 캐논 정본, `<title>_speaker_voice_guide.md`, `<title>_canon_decision_log.md`, `term_priority_policy.md`에 반영한다. 기존 확정 캐논을 바꾼 경우 영향 받는 번역 행은 `needs_canon`으로 회귀 표시한다.

## 번역·윤문 6대 품질 정책

1. **고유명사 우선순위와 Exact-Compound 분리**: 프로젝트 `term_priority_policy.md`를 최우선으로 따르되(부재 시 전작·시리즈 확립 표기 -> 인게임 공식 표기 -> 음차 -> 완역), 원문에 복합 고유명사가 붙어 있을 때만 붙여쓴 표기를 강제하고 문맥 합성어는 전역 substring으로 일괄 치환하지 않는다.
2. **화자·상대·분기 문맥 정합**: 같은 원문이라도 화자·상대·분기가 다르면 자동 치환하지 않는다. 말투(`style`)와 관계성(`relationship`)은 mapped dialogue 2건 이상 근거와 종결어미·인칭·호칭·존대 기록이 필요하며 단일 근거면 `needs_context`로 둔다.
3. **영창·주문·강조 대사 보존**: 원문의 반복 및 강조 수사 구조, 1인칭 강조, 느낌표·물음표 반복 강도를 임의로 축약하지 않는다.
4. **구조 토큰·제어코드·파서 키 무변환**: `{NEWLINE}` 등 제어코드 플레이스홀더(`control_code_manifest` 기준), placeholder, 경로, ID, tag, 파서 bracket/LHS 키는 어떤 정규화에서도 바꾸지 않는다. 복원 불가 토큰이 보이면 중단한다.
5. **구두점·글리프 커버리지 일치**: 타깃 폰트·렌더러 검증으로 확정된 구두점 정책과 글리프 범위를 지킨다. 커스텀 글리프 레지스트리 미시딩 타이틀은 최초 시딩 전 `blocked` + `review_notes: needs_glyph_registry`로 관리한다.
6. **자연스러운 한국어 윤문**: 번역투·직역투를 다듬되 원문 의미, 정보량, 화자 성격을 왜곡하거나 없는 설명을 보태지 않는다.

## 배치 운영·사람 검수 권위·정본 승격

- **상태 분리**: 모델·에이전트 단독 산출물은 기계 검증을 통과해도 `draft`까지만 허용한다. `reviewed` 승격에는 사람 검토자와 검토 시점 기록이 필수다.
- **배치 안전**: 대량 치환 전에 소규모 sample batch로 drift를 먼저 확인한다. 기계 초벌 batch와 사람 확정 review batch를 같은 파일에서 덮어쓰지 않고, 이미 확정된 사람 교차검수 결과는 근거와 명시 합의 없이 되돌리지 않는다.
- **기존 번역 판정**: legacy Korean은 `keep` | `revise` | `reject` | `reference_only` 중 하나로 판정한다.
- **정본 승격**: 정본↔CSV `0-diff` parity를 확인하고 단일 CLI 3단계(`preflight -> prepare-promotion -> promote`)로 반영한다. 외부 리뷰 도구는 `review-contract` JSON 경계를 통해서만 연동한다.

## 분석 전환 핸드오프 및 세션 플러시

- **분석 전환(`-> jhf-kr-patch-analyze`)**: `needs_budget`(growth·호출 구조), `needs_context`(화자·분기 ID 출처), 미확인·복원 불가 제어코드, `needs_glyph_registry`(폰트 슬롯·폭)가 쌓이면 아래 플러시 후 `jhf-kr-patch-analyze`로 넘긴다. 분석 완료 후 `<title>_profile.json`과 `translation_budget_mode`를 다시 읽어 해당 행만 재평가한다.
- **플러시**: 배치 종료·전환·중단 전 열린 `needs_context`/`needs_canon`/`needs_budget` 건수, 대표 `stable_id`, `translation_budget_mode`, 다음 batch 범위를 `<title>_guide_state.md`(사용 시), `<title>_master_status.md`, `session_boot.md`에 기록한다.
- **레퍼런스**: `../jhf-kr-patch/references/canon-and-translation-quality.md`, `../jhf-kr-patch/references/workbook-and-promotion.md`, `../jhf-kr-patch/references/encoding-and-font-analysis.md`.
