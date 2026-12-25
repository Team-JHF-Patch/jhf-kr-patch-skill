# Canon And Translation Quality

## 목적

번역 용어, 고유명사, 화자 말투, 관계성의 불일치를 막는다. 사람 검수와 문맥, 구두점, 구조 토큰, 인코딩, 레이아웃 게이트를 통과한 번역만 정본 승격 후보(`reviewed`)로 올리는 기준을 정의한다.

## 캐논 산출물 체계 & 단일 정본 우선순위

| 산출물 | 위치 (논리 `dev` 루트 상대) | 역할 / 정본 여부 |
| --- | --- | --- |
| `<title>_world_bible.md` | `tooling/localization/context/<title>/` | 세계관·인물·세력·배경 설정 기준 |
| `<title>_canon_decision_log.md` | `tooling/localization/context/<title>/` | 확정·변경 이유 및 영향 범위 이력 |
| `<title>_proper_noun_style_guide.xlsx` | `tooling/localization/glossary/` | 사람 편집 고유명사·표기 정본(기본안) |
| `<title>_unified_canonical_glossary.json` | `tooling/localization/glossary/` | 기계 소비용 통합 용어집 projection |
| `<title>_speaker_voice_guide.md` | `tooling/localization/context/<title>/` | 화자별 말투·호칭·관계성 기준 |

- **정본 단일화 규칙**: 프로젝트당 편집 가능한 캐논 정본을 하나로 지정해 `term_priority_policy.md`에 위치를 선언한다. 예시는 `glossary/`의 `_proper_noun_style_guide.xlsx` 단일, 또는 `canon/`의 통합 `canon.xlsx` 단일이다.
  - 두 파일을 병행할 때는 도메인별 단일 owner와 충돌 우선순위를 `term_priority_policy.md`에 명시한다.
  - `context/` 문서는 세계관·말투·결정 근거 및 이력이며, 모든 JSON/CSV projection은 선언된 `.xlsx` 정본에서 파생한다.

### 캐논 상태 및 `approved` 승격 조건

- **캐논 상태**: `candidate` -> `needs_context` / `needs_decision` -> `approved`. 폐기는 `deprecated`, 참고 전용은 `reference_only`다.
- `approved` 승격 조건(**아래 3조건 + 사용자 합의 모두 필수**):
  1. 실제 인게임 문맥 근거가 1건 이상 확보됐다. 단, 말투(`style`)와 관계성(`relationship`)은 최소 2건 이상의 mapped dialogue 근거와 종결어미, 인칭, 호칭, 존대 기준 기록이 필요하며 단일 근거면 `needs_context`로 둔다.
  2. 다른 표면 및 기존 확정 캐논과 충돌하지 않는다.
  3. UI와 고정폭 노출 용어는 `encoding-and-font-analysis.md`의 바이트(`source_span_bytes`/`payload_budget_bytes`)와 표시 폭 예산 확인을 마쳤다.
  4. 사용자 합의(결정 로그 또는 대화 확인)를 거쳤다. 근거가 부족한 합의안은 `needs_context`/`needs_decision`에 둔다.

## 고유명사 번역 우선순위 정책 (단일 Owner)

공통 표기·띄어쓰기·구두점 규칙의 **단일 owner**는 타이틀 저장소의 `tooling/localization/term_priority_policy.md`다. `AGENTS.md`나 스킬에 타이틀별 규칙을 중복 복제하지 않는다.

고유명사 우선순위 (프로젝트 `term_priority_policy.md`가 없을 때의 기본안):
1. **전작·시리즈 확립 표기**: 연속성을 위해 최우선으로 차용한다. 단, 뉘앙스가 정반대이거나 문법 오류로 의미가 달라지는 명백한 오역만 제외한다.
2. **인게임 공식 표기**: 전작 표기가 없을 때 음차보다 우선한다.
3. **음차**: 원문 발음을 한글로 옮긴다.
4. **완역**: 원문의 의미를 번역한다.

## Exact-Compound 원문 매칭 vs 전역 Substring 스캔 분리

번역 검수에서 빈발하는 오탐을 막기 위해 두 검사를 반드시 분리한다.

- **Exact-Compound 게이트**: 원문에 복합 고유명사(예: `성+지명+군`)가 그대로 붙어 있을 때만 붙여쓴 확정 복합 표기를 강제한다.
- **전역 Substring 스캔**: 원문에 exact compound가 없고 개별 고유명사가 문맥상 합성된 경우에는 띄어쓴 형태도 정상 번역일 수 있으므로 자동 오류 처리하거나 일괄 치환하지 않는다.
- 일반 명사 표현을 유사한 캐논 고유명사처럼 과잉 발명해 바꾸지 않는다.

## 화자 매핑·분기 정합 & 번역 지침 체크리스트

- **화자와 분기 정합**: 같은 원문 문자열이라도 화자, 상대, 스토리/엔딩 분기가 다르면 자동 일괄 치환하지 않는다. 화자 매핑 이식은 원문 일치 블록 단위로 검증하고, 인접 행 번역이 훼손되지 않았는지 diff로 확인한다.
- **구두점 정책**: 타깃 폰트와 렌더러의 런타임 검증 결과에 따라 구두점 정책을 프로젝트별로 확정하고 `term_priority_policy.md`에 고정한다. 예를 들어 일반 표시 구두점은 printable ASCII를 기본으로 두고, 인용 부호와 풀네임 구분자의 허용·금지 목록은 글리프 레지스트리와 함께 정할 수 있다.
- **구조 토큰 보존**: placeholder, control code, path, ID, tag, 고정폭 구분자, 파서 bracket/LHS 키는 어떤 정규화에서도 변환하지 않는다.
- **영창, 주문, 강조 대사 보존**: 원문의 반복 및 강조 수사 구조, 1인칭 강조, 느낌표와 물음표 반복 강도를 임의로 축약하지 않는다. 바이트 초과 시 개행과 줄 분리를 우선하고 삭제는 최후 수단으로 둔다.
- **사람 교차검수 권위**: 사용자가 확정한 교차검수 결과(wording, 구두점, 고유명사, voice)는 근거와 명시 합의 없이 되돌리지 않는다.

## 조기 착수·분석 병행 번역 및 검수 흐름

- **조기 착수**: 정적 분석(Phase 3A)에서 대사 추출과 `stable_id` 식별이 완료되면, 런타임 호출 구조 해명(Phase 3B) 완료를 기다리지 않고 캐논과 워크북을 먼저 생성해 번역 채우기·검수를 병행할 수 있다.
- **미해명 표면의 원본 제약 (`no-grow`)**: 호출 구조나 `growth_supported`가 완전히 해명되지 않은 표면은 `encoding-and-font-analysis.md` 기준으로 보수적으로 번역한다. 확인된 `source_span_bytes`(원문 바이트 길이)와 `payload_budget_bytes`(슬롯 용량) 중 작은 쪽(`translation_budget_mode: original_span_no_grow`)을 적용하며, 글자수는 표시 폭 참고값으로 둔다. 초과 시 자동 절단하지 않고 `abbrev_candidate`를 병기하거나 `needs_budget`으로 보류하며, `3B`와 프로필 근거가 검증된 표면만 `profile_verified_budget` 기준으로 재평가한다.
- **번역, 윤문, 검수 실행**: 전용 정책 스킬 `jhf-kr-patch-localize`가 추출 대사에서 고유명사와 인물 쌍 근거를 수집해 캐논 초안을 만든다. 인물 관계, 호칭, 말투를 대화형으로 다듬어 `approved`로 확정한 뒤 초벌(`draft`) -> 기계 점검 -> 사람 교차검수(`reviewed`) -> 정본 승격(`preflight -> prepare-promotion -> promote`) 순으로 진행한다.

## 번역 Row 상태 및 품질 Gate

행 상태: `untranslated` | `draft` | `needs_context` | `needs_canon` | `needs_budget` | `reviewed` | `blocked` | `reference_only`. 커스텀 글리프 레지스트리가 필요한 타이틀은 최초 시딩 전 `blocked`와 `review_notes: needs_glyph_registry`로 둔다.

`reviewed` 승격 조건(patch/promotion 소비 가능):
0. **사람 검토 필수**: 사람 검토자와 검토 시점을 기록해야 한다. 모델이나 에이전트 단독 산출물은 기계 검증을 통과해도 `draft`까지만 허용하며 스스로 `reviewed`로 승격하지 않는다.
1. 원문, 화자, 상대, 장면, UI 표면이 mapped context와 일치하고 placeholder Korean이나 smoke 문구가 남아 있지 않다.
2. 확정 캐논과 충돌하지 않는다. 캐논이 바뀌면 영향 row는 `needs_canon`으로 회귀한다.
3. legacy Korean은 `keep`, `revise`, `reject`, `reference_only` 중 하나로 판정 완료한다.
4. 행 단위 기계 검증을 통과한다.
   - 검사 항목: 타깃 인코딩, `encoding-and-font-analysis.md`의 인코딩별 종단/메타데이터 포함 바이트 예산, 글리프 레지스트리 커버리지(적용 타이틀 한정), 대사 개행/줄폭 레이아웃, 제어코드 무결성.
   - 후보 전체와 정본<->mirror 0-diff parity는 `preflight`에서, 승격 후 회귀는 `workbook_gate`에서 검증한다.

Batch 운영 시 기계 초벌 batch와 사람 확정 review batch를 같은 파일에서 덮어쓰지 않고, 대량 치환 전 작은 sample batch로 drift를 먼저 확인한다.

## 금지

- 모델·에이전트가 자체 번역을 사람 검토 없이 `reviewed`로 승격하지 않는다.
- glossary row만 보거나 모델이 일관됐다는 이유만으로 캐논을 `approved`로 확정하지 않는다.
- 전역 substring 스캔으로 정상 문맥 합성어를 일괄 덮어쓰지 않는다.
- 바이트 예산 통과만으로 문장 품질을 완료 처리하지 않는다.

## 다음 단계

- **정본 승격 (`preflight -> prepare-promotion -> promote`)** -> `workbook-and-promotion.md`
- **글리프 레지스트리 시딩 및 폰트 품질 게이트** -> `encoding-and-font-analysis.md`
