---
name: jhf-kr-patch-localize
description: >-
  게임 한글화 번역 단계에서 추출 텍스트로부터 고유명사·인물 관계 근거를 수집해 캐논을
  생성하고, 인물 간 관계·호칭·말투를 대화형으로 다듬은 뒤 워크북 번역 채우기, 윤문,
  사람 검수 준비, 정본 승격을 진행할 때 사용한다. Ghidra·런처 문맥을 분리한 채 원본
  바이트 제약(no-grow)과 사람 검수 권위 규칙을 적용한다.
---

# JHF KR Patch Localize

번역 트랙(`Phase 4-5`)을 전담하는 정책 스킬이다. 대화형 캐논 생성과 관계·말투 다듬기, 워크북 번역 채우기, 윤문, 사람 검수 준비, 정본 승격을 다룬다.

## 목적과 컨텍스트 격리 경계

- Ghidra, ABI, 런처, 릴리즈 문서를 로드하지 않고 번역 정본, 캐논, 바이트 제약에만 집중해 컨텍스트를 격리한다.
- 하지 않는 것:
  - 사람 검토자와 검토 시점 없이 모델 산출물을 `reviewed`로 자동 승격하지 않는다.
  - 타이틀별 고유명사·띄어쓰기·구두점 규칙을 임의로 발명하거나 전역 규칙으로 복제하지 않는다.
  - 바이트·글자수 초과 문장을 자동으로 자르거나 제어코드를 조용히 삭제하지 않는다.
  - 후보 워크북 루트를 Stage 2 `build`에 직접 연결하거나 비공란 기존 번역을 빈 값으로 덮어쓰지 않는다.

## 착수 입력 (신규 부트스트랩 vs 재개)

- **신규 부트스트랩**: 외부 추출본이나 `3A` 산출물이 있으면 `dev:tooling/localization/term_priority_policy.md` 초안, 워크북(`.xlsx`/CSV) 생성과 shape 확인부터 시작한다. CLI 골격과 `suite_manifest.json`은 `jhf-kr-patch`가 맡는다.
- **재개 입력**: (1) `term_priority_policy.md`(편집 정본 위치와 표기 단일 owner), (2) 단일 캐논 정본(정책 파일 지정 `.xlsx` 우선, `context/`는 근거와 이력), (3) 워크북 정본(`.xlsx` <-> CSV `0-diff`), (4) `translation_budget_mode`, (5) 커스텀 비트맵 타이틀의 `glyph_registry.json`.

## 병행 번역 바이트·글자수 제약 (`no-grow` 안전선)

- **`original_span_no_grow`**: `3B`·`growth_supported` 미해명 표면은 확인된 `source_span_bytes`(원문 바이트 길이)와 `payload_budget_bytes`(슬롯 용량) 중 **작은 쪽**을 적용한다(글자수는 표시 폭 참고).
- **초과 처리**: 개행·줄 분리를 우선 검토하고, 넘으면 `abbrev_candidate` 병기 또는 `needs_budget` 보류(자동 절단 금지).
- **재평가**: `3B`와 프로필 근거가 검증된 표면만 `profile_verified_budget`으로 재평가한다.

## 대화형 캐논 생성 및 관계·말투 다듬기 (Phase 4)

정적 추출(`Phase 3A`)에서 대사와 `stable_id`가 확보되면, 번역 본작업(`Phase 5`) 전에 아래 4단계로 캐논과 인물 관계·말투를 대화형으로 확정한다.

1. **추출 근거 선스캔**: 인물, 지명, 세력, 스킬, 아이템, 칭호 후보와 인물 쌍별 대사 근거(화자->청자, mapped dialogue 2건 이상 및 `stable_id`)를 모은다. 기존 캐논이나 전작 표기와 대조해 신규 및 충돌 항목만 추린다.
2. **캐논 초안 생성**: `dev:tooling/localization/context/<title>/` 아래 `<title>_world_bible.md`, `<title>_speaker_voice_guide.md`, `<title>_canon_decision_log.md`와 단일 편집 정본(`.xlsx`) 초안을 만든다. 근거가 1건뿐인 말투와 관계성 항목은 임의로 확정하지 않고 `needs_context`로 보류한다.
3. **대화형 다듬기 라운드**: 미확정(`needs_decision`) 항목만 골라 라운드당 2-4개씩 제시한다. 원문 근거(`stable_id`), 추천안 1개, 대안(음차 vs 완역, 존대 vs 반말, 호칭과 종결어미, 분기 변화)을 함께 적는다.
   - `[고유명사 확인]` 원문, 유형, 출현 표면과 바이트/폭 제약, 추천안(우선순위 근거), 대안
   - `[관계/말투 확인]` 화자->청자, 원문 대사 근거 2건 이상(`stable_id`), 쟁점(존대/반말, 1/2인칭, 호칭, 종결어미, 분기 변화), 추천안, 대안
4. **즉시 반영과 회귀 표시**: 사용자 합의와 `canon-and-translation-quality.md` 3조건(문맥 1건 및 말투 2건, 충돌 없음, 바이트/폭 확인)을 모두 충족한 항목만 `approved`로 승격한다. 근거 부족 합의안은 `needs_context` 또는 `needs_decision`에 둔다. 확정 캐논이 바뀌면 영향 행에 `needs_canon` 회귀 표시를 단다.

## 번역·윤문 6대 품질 정책

상세 기준은 `canon-and-translation-quality.md`를 정본으로 따른다.
1. **고유명사 우선순위와 Exact-Compound 분리**: `term_priority_policy.md`를 우선하며 전역 substring 일괄 치환을 금지한다.
2. **화자, 상대, 분기 정합**: mapped dialogue 2건 이상 근거가 없으면 `needs_context`로 둔다.
3. **영창과 강조 보존**: 반복 및 강조 수사, 1인칭, 느낌표와 물음표 강도를 임의로 축약하지 않는다.
4. **구조 토큰과 제어코드 무변환**: `{NEWLINE}`, placeholder, 경로, ID, 파서 키를 변형하지 않으며 복원 불가 시 중단한다.
5. **구두점과 글리프 일치**: 확정 정책을 준수한다. 미시딩 커스텀 타이틀은 `blocked`와 `needs_glyph_registry`로 남긴다.
6. **자연스러운 윤문**: 번역투를 다듬되 원문 의미와 화자 성격을 왜곡하거나 임의로 가필하지 않는다.

## 배치 운영, 사람 검수 권위, 정본 승격

- 모델 단독 산출물은 `draft`까지만 허용한다. `reviewed` 승격에는 `reviewed_by`와 `reviewed_at` 기록이 필수다.
- 대량 치환 전 소규모 sample batch를 확인한다. 초벌 batch와 확정 batch를 분리하고 확정 결과를 무단으로 되돌리지 않는다. legacy Korean은 `keep|revise|reject|reference_only`로 판정한다.
- 승격은 `0-diff` parity 확인 뒤 단일 CLI 3단계(`preflight -> prepare-promotion -> promote`)와 `review-contract` JSON 경계로 진행한다.

## 분석 전환 핸드오프 및 세션 플러시

- **기술 쟁점만 전환(`-> jhf-kr-patch-analyze`)**: 인물 관계나 장면 근거 부족은 여기서 해결한다. `needs_budget`(growth, 호출 구조), 화자·분기 ID 기술 출처, 미확인이나 복원 불가 제어코드, `needs_glyph_registry`만 요청 ID와 `stable_id`를 붙여 `jhf-kr-patch-analyze`로 넘긴다. `unresolved` 항목은 새 근거 없이 재전송하지 않는다.
- **플러시**: 전환이나 중단 전에 열린 `needs_context`, `needs_canon`, `needs_budget`, 제어코드, 글리프 건수를 아래 상태 문서에 기록한다. 대표 `stable_id`, `active_track`, `translation_budget_mode`, 다음 batch도 `<title>_guide_state.md`(사용 시), `<title>_master_status.md`, `session_boot.md`에 남긴다.
- **레퍼런스**: `../jhf-kr-patch/references/canon-and-translation-quality.md`, `../jhf-kr-patch/references/workbook-and-promotion.md`, `../jhf-kr-patch/references/encoding-and-font-analysis.md`.
