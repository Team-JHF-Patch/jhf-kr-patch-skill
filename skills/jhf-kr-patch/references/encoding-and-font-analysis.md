# Encoding And Font Analysis

## 목적

인코딩 변환 계약, 고정 슬롯 종단 및 메타데이터 포함 바이트 예산, 가변 길이 포인터 전수 재계산, 커스텀 글리프 레지스트리 바이트 provenance 세대 결속, 글리프 레지스트리 시딩 절차, 비트맵 폰트 잔상 및 DPI 품질 게이트를 정의한다.

## 소스 -> 타깃 인코딩 변환 계약

| 계층 | 대표 인코딩 | 규칙 |
| --- | --- | --- |
| 소스 게임 | Shift-JIS(CP932), Big5/CP950, UTF-16LE, UTF-8 | 디코딩 실패(대체 문자 U+FFFD 발생) 행은 즉시 `blocked` 처리 |
| 워크북 CSV | UTF-8 with BOM | 빌드 입력 인코딩과 불일치 시 fail-closed 중단 |
| 타깃 출력 | CP949, 커스텀 글리프 레지스트리 바이트, 또는 UTF-8 no-BOM | per-title profile에서 확정 전 patch input 승격 금지 |

- 변환 불가 문자나 대체 문자(`?`, U+FFFD)를 조용히 payload에 내보내지 않는다.

## 고정 폭 슬롯 (인코딩별 종단·메타데이터 예산) & 가변 포인터 재계산

고정 폭 필드는 모든 인코딩에서 1바이트 NUL을 일률 가정하지 않는다. 중복 차감을 막기 위해 물리 총 슬롯 크기(`slot_total_bytes`)와 payload 전용 예산(`payload_budget_bytes`)을 구분한다.

```text
payload_budget_bytes = slot_total_bytes - required_terminator_bytes - required_in_slot_metadata_bytes
encoded_payload_bytes <= payload_budget_bytes
```

| 필드 유형 | 예산·처리 계약 |
| --- | --- |
| 고정 폭 필드 (fixed-width) | 구조 확정 전에는 보수적으로 고정 폭 취급한다. 종단 바이트는 인코딩별로 산정한다(`CP949`/`UTF-8` C 문자열 `1B`, `UTF-16LE` `2B`, 역어셈블리로 증명된 non-NUL 고정길이 및 길이 접두 필드는 해당 메타데이터 바이트 적용). 입력 값이 `slot_total_bytes`인지 종단 영역을 제외한 `payload_budget_bytes`인지 정규화해 경계값 테스트로 검증한다. |
| 예산 계층 분리 | **저장 슬롯 예산(`payload_budget_bytes`)**, **원문 바이트 길이(`source_span_bytes`)**, **런타임 exact-map span**, **L4 렌더 가시 폭**을 따로 관리한다. `original_span_no_grow` 모드에서는 확인된 `source_span_bytes`와 `payload_budget_bytes` 중 작은 쪽을 적용하며 글자수는 표시 폭 참고값으로 둔다. |
| 초과 분기 | `abbrev_candidate`가 예산 내이면 적용(노트 기록), 없거나 초과면 `needs_budget` 보류. **자동 절단 절대 금지.** |
| 가변 길이 필드 (variable-length) | 포인터 테이블 offset·구조(절대/상대/RVA/index)가 확정된 경우에만 모든 포인터를 전수 재계산 후 decode-back으로 각 entry 시작 위치를 확인한다. 미확정이면 가변 팽창 금지(`blocked`). |

## 커스텀 글리프 레지스트리 바이트 vs 순수 CP949 Provenance

커스텀 비트맵 슬롯에 한글을 매핑하는 레거시 엔진에서는 런타임에 전달되는 최종 바이트가 순수 CP949가 아닐 수 있다. 커스텀 글리프 레지스트리 인코딩 바이트인지 먼저 확인한다.

- **오인 방지**: 최종 소비자가 기대하는 바이트 공간을 확인하지 않고 CP949 바이트를 그대로 주입하면 화면이 깨진다. 순수 CP949 디코드 성공만으로 커스텀 글리프 매핑 정합성을 인정하지 않는다.
- **old-key family 구분**: 런타임 입력 키에는 원문 CP950, 혼합 잔재, full-CP949 canonical/legacy, 공백 패딩 변종(padded/unpadded)이 섞여 들어올 수 있다. 정확한 비교기(exact comparator)를 통과해야 하므로 공백, 콜론, 종단 경계를 정규화하지 않는다.
- **추측성 필드명 금지**: `new_cp949`처럼 특정 디코드 가설을 확정 사실처럼 보이게 하는 필드명은 금지한다.
- **바이트 Provenance 라벨과 세대 결속 필수**: 모든 바이트 증거는 아래 규칙을 따른다.
  - 함께 결속할 항목: `old_key`(패딩, 경계 포함), 실제 출력 바이트, 매핑/레지스트리 식별자와 SHA-256, 소비자 식별자와 실행 세대.
  - 인자 관측과 실제 글리프 표시는 따로 판정한다.
  - 출처 라벨(아래 중 하나를 부여):
    - `runtime_argument`: 실제 실행 시 호출 인자 관측
    - `installed_disk_pe`: 설치된 디스크 실행파일·DLL
    - `loaded_module_memory`: 실행 중 로드된 모듈 메모리
    - `candidate_pe`: 후보 빌드 모듈
    - `generated_include`: 자동 생성 C/헤더 테이블
    - `historical_fixture`: 과거 테스트 픽스처

## 단일 글리프 계약 및 신규 타이틀 시딩 절차

> 이 계약은 커스텀 비트맵 슬롯이나 제한된 문자집합 매핑이 필요한 타이틀에만 적용한다. 표준 UTF-8이나 완성형 TTF 등으로 글리프 제한이 없는 게임은 해당하지 않는다.

- **공통 불변식**: 워크북 사전 검사, 게이트 테스트, 폰트 빌더가 서로 다른 문자 집합을 쓰지 않도록 단일 글리프 레지스트리 정본을 공유한다(예시: `tooling/localization/registry/glyph_registry.json`).
- 구두점, 기호, 특수문자를 번역 정책에 추가할 때는 폰트 글리프 승격과 레지스트리 갱신을 같은 변경 단위로 묶는다.

### 신규 타이틀 최초 생성(시딩) 3단계: Chicken-and-Egg 해소

1. **미생성 시 fail-closed 정지**: 레지스트리가 없는 상태에서 Stage 1 `preflight`는 자동 시드하지 않고 `human_gate_extraction`으로 정지한다.
2. **최초 시딩 단위**: `<title>_font_glyph_scope.json` 확정과 폰트 생성 도구 동의 게이트 통과 뒤에 `jhf-kr-patch-analyze`(Phase 3 예외 작업)가 초기 폰트 빌드와 레지스트리 최초 생성을 같은 변경 단위로 수행한다.
3. **시딩 전 워크북 행 상태**: 시딩 전에는 바이트 초과(`needs_budget`)와 구분해 `blocked` 상태와 `review_notes: needs_glyph_registry`로 관리한다.

## 폰트 및 그래픽(Baked Text) 파이프라인

1. **범위 결정**: `KS X 1001 2350자`, `유니코드 11172자`, 워크북 등장 코드포인트 최소 집합 중 슬롯 예산과 렌더러 구조를 기준으로 선택해 `<artifact_dir>/reports/<title>_font_glyph_scope.json`에 확정한다.
2. **생성 도구 동의 게이트**: FontForge, BMFont, Pillow, 전용 font tool 등 외부 도구 설치와 실행은 `evidence-and-safety-gates.md` 동의 절차를 거친다.
3. **비트맵 슬롯 계약 확인** (타이틀별 수치는 repo-local 기록):
   - `slot_count`, `glyph_width_px`, `glyph_height_px`, `stride_bytes`, `bit_depth`, `palette_contract`, `code_mapping`, `endianness`
   - 고정폭 vs 가변폭: 렌더러가 `advance width`를 읽는지 확인해 `renderer_width_mode`(`fixed`, `variable`, `unknown`)를 기록한다. 고정폭 엔진이면 강제 모노스페이스나 비트맵 슬롯 방식을 사용한다.
4. **TTF/OTF 교체 시**: loader anchor 확인 -> stage 검증 -> 한글 미지원 폰트가 fallback chain 앞에 오지 않는지 확인한다.
5. **비트맵 폰트 렌더링 품질 게이트**:
   - 세로획과 인접 픽셀 잔상 정규화: 부호 전용 행뿐 아니라 비-부호전용 행의 세로획 치우침과 인접 픽셀 잔상을 자동 검사한다. 비-부호전용 결함 `0`건 기준을 기록한다.
   - DPI 및 비기본 해상도 회귀 확인: 기본 해상도 외 비기본 해상도와 DPI 스케일링에서 글리프 경계 잔상이나 잘림이 재발하지 않는지 `launcher-and-runtime-hook.md`의 DPI 훅과 함께 검증한다.
6. **Coverage 리포트**: `<artifact_dir>/reports/<title>_font_coverage_report.json`에 `workbook_coverage_pct`, `missing_glyphs`, `renderer_width_mode`, `tool_used`, `stage_verified`를 기록한다. `100%` 미달이면 누락 글리프를 release gate 판단 항목으로 남기며, 번역 축약으로 숨기지 않는다.
7. **Baked Graphics 분리**: 이미지나 텍스처에 구워진 텍스트는 extract-only와 patch-quality를 분리한다. 원본 배경 복원, 한글 조판, 알파/팔레트 보존, 품질 리뷰를 별도 gate로 둔다.
   - 팔레트 크로마키 보존: 팔레트 기반 이미지는 투명키(크로마키) 인덱스를 무손실로 보존한다. 비슷한 RGB 값으로 치환하지 않는다.
   - 델타 승격 및 비변경 보존: 변경 바이트와 엔트리로 한정한 델타 패치로 승격하고, 같은 아카이브 안의 비변경 텍스처 해시가 변하지 않았음을 검증한다.
   - 미사용 레거시 자산(dead asset) 구분: 정적 아카이브에 있지만 실행파일, 스크립트, 데이터 전수 검색에서 런타임 참조가 0건인 자산은 미사용 레거시로 분류한다. 정적 디코드 검증 대상과 인게임 L4 검증 대상을 분리해 보고한다.

## 다음 단계

- **단일 패치 CLI, Stage 0-7P 파이프라인** -> `pipeline-architecture.md`
- **Roslyn 결정적 런처, 프록시 DLL 훅** -> `launcher-and-runtime-hook.md`
- **워크북 스키마, 0-diff, 3단계 승격** -> `workbook-and-promotion.md`
