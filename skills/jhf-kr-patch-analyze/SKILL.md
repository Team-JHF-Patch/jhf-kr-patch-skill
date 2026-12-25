---
name: jhf-kr-patch-analyze
description: >-
  게임 한글화 분석 트랙에서 구조 스캔과 외부 OSS 1차 해제 조율, Ghidra 정적
  분석과 컨테이너·인코딩 스캐폴딩, 런타임 대사 호출 구조 위임, 번역 트랙에서
  올라온 바이트 예산·제어코드·화자 ID·글리프 기술 쟁점 해소를 진행할 때
  사용한다. 번역 캐논·윤문 문맥을 분리한 채 분석 7대 원칙과 가설 검증·재분석
  규칙을 적용한다.
---

# JHF KR Patch Analyze

분석 트랙(`Phase 2-3B`)을 전담하는 스킬이다. 엔진과 컨테이너 구조 판별, OSS 1차 해제 조율, Ghidra 정적 분석과 추출 스캐폴딩, 런타임 대사 호출 구조 위임, 번역 측 기술 쟁점 해소를 다룬다.

## 목적과 컨텍스트 격리 경계

- 번역 캐논, 인물 말투, 윤문, 릴리즈 문맥을 로드하지 않고 구조 분석, ABI, 컨테이너, 인코딩, 바이트 제약에만 집중해 컨텍스트를 격리한다.
- 하지 않는 것:
  - DRM 우회, crack, 수정 실행파일 전체 교체 배포를 시도하거나 안내하지 않는다.
  - 명시 동의 없이 `<game_root>` 변경, 외부 도구 다운로드·설치·실행, 웹 리서치를 수행하지 않는다.
  - 정적 참고용 언팩본을 런타임·배포 타깃으로 전환하거나 `runtime_visible`을 자동 승격하지 않는다.
  - 심층 역공학 전 과정을 이 스킬 안에 강제하지 않고, `3B` 런타임 추적과 커스텀 파서·훅 구현은 모델·사용자 판단과 local tooling에 위임한다.

## 진입 모드 2종

1. **신규 및 정기 분석 (`Phase 2 -> 3A -> 3B`)**
   - `Phase 2`: `game-engine-structure-scan`으로 read-only 구조 스캔을 실행한다. `oss_unpack_candidates`가 있으면 `game-engine-deep-research`로 사전 감사와 별도 동의 아래 1차 해제 trial을 시도한다.
   - `Phase 3A`: 자체 엔진이나 미해결 구조가 남으면 Ghidra Headless 시드, ABI 교차검증, 컨테이너 100% read-only 디코드 및 no-op round-trip을 진행한다. 인코딩과 폰트 슬롯 스캐폴딩(커스텀 글리프 최초 시딩 포함, Phase 3 예외)으로 대사와 `stable_id` 추출을 확보한다.
   - `Phase 3B`: 프로젝트마다 차이가 큰 런타임 대사 호출 구조, UI callsite, `growth_supported` 해명은 모델과 사용자 판단 및 local tooling에 위임한다.
2. **번역 -> 분석 핸드오프 수신 (`jhf-kr-patch-localize`에서 전환)**
   - `<title>_guide_state.md`(사용 시) 또는 `session_boot.md`와 `<title>_master_status.md`에 기록된 기술 쟁점과 요청 ID, 대표 `stable_id`를 읽고 단일 변수씩 해명한다. 대상 쟁점은 `needs_budget`(growth, 호출 구조), 화자·청자·분기 ID 기술 출처, 미확인이나 복원 불가 제어코드, `needs_glyph_registry`(폰트 슬롯, 폭)다. 인물 관계나 장면 근거 부족은 번역 측으로 되돌린다.
   - 해명하지 못한 요청은 `Handoff Queue`(사용 시)에 `unresolved`와 이유를 남겨 새 근거 없이 재전송되는 핑퐁을 막는다.

## 분석 7대 실행 원칙 및 가설·재분석 루프

1. **Data-Before-Code**: 코드보다 L0 고정 데이터, 세이브 잔류, `source_lock` 해시를 먼저 확인한다.
2. **Loaded-Module 기준**: 언팩본은 정적 참고 전용이다. 패킹본 negative xref로 부재를 단정하지 않으며 훅 검증은 로드 모듈 메모리 기준으로 수행한다.
3. **알고리즘 vs 인스턴스**: 알고리즘 가족만 가설로 참고하고 키 VA·청크 변종·함수 주소는 로컬 재증명한다.
4. **ABI 교차검증**: 아키텍처·컴파일러·ABI 확정 후 역어셈블리로 호출 규약을 검증한다.
5. **래퍼 분리와 5단계 Growth**: wrapper와 inner 오프셋을 분리한다. 소유권·SSO·할당/해제 쌍·self-alias·실패 원자성·수명·런타임 검증 전에는 growth를 금지한다.
6. **Caller 소유권과 UI Callsite**: 공유 getter·sink 직결 훅을 피하고 caller xref·UI callsite를 역추적한다.
7. **컨테이너 선행 검증**: 100% read-only 디코드, no-op round-trip, 물리 구간 중첩 차단을 먼저 통과한다.

- **사용자 가설 우선 검증**: `<title>_guide_state.md`(사용 시)에 기록된 사용자 가설(`H-xxx`, `user`, `unverified`)은 안전 게이트 안에서 우선 검증한다.
- **기각과 실패 시 재분석 루프**: 실측과 다르거나 시도가 실패하면 `negative_evidence`를 기록해 동일 조건 반복을 막는다. 허용 범위 안에서 공개 웹 리서치로 유사 사례, 포맷 명세, OSS를 먼저 확인한 뒤 새 가설을 세워 재분석한다. 무근거로 2회 연속 실패하면 중단하고 보고한다.

## 번역 전환 핸드오프 및 세션 플러시

- **`3A` 완료 분기**: `active_track`이 이미 `localize`로 확정돼 있으면 재질문 없이 `jhf-kr-patch-localize`로 복귀한다. 미확정일 때만 **분석**(`3B` 계속), **번역**(`jhf-kr-patch-localize`, `original_span_no_grow`) 전환, **병행** 중 하나를 물어 라우팅한다.
- **핸드오프와 복귀 플러시**: 번역 전환이나 기술 쟁점 해소 후 복귀할 때는 아래 항목을 상태 문서에 플러시하고 `jhf-kr-patch-localize`로 넘긴다. 대상 문서는 `<title>_profile.json`(기술 정본 소유자), `<title>_guide_state.md`(사용 시 `active_track`, `translation_budget_mode`, `Handoff Queue`), `<title>_master_status.md`, `session_boot.md`다.
  - 현재 `translation_budget_mode`(`original_span_no_grow` | `profile_verified_budget`)
  - 추출 산출물 논리 경로(`root_kind:rel_path`)와 해시
  - 확인된 인코딩·제어코드·바이트/폭 제약 및 검증된 폰트 슬롯
  - 아직 미해명인 `3B` 항목과 다음 검증 1건

## 정본 레퍼런스

- 엔진·프로필 트리아지: `../jhf-kr-patch/references/engine-triage-and-profile.md`
- Ghidra·ABI·래퍼 분석: `../jhf-kr-patch/references/ghidra-and-abi-analysis.md`
- 컨테이너·리팩 검증: `../jhf-kr-patch/references/container-and-repack-analysis.md`
- 런타임 소유권·트레이싱: `../jhf-kr-patch/references/surface-and-runtime-ownership.md`
- 인코딩·바이트 예산·폰트: `../jhf-kr-patch/references/encoding-and-font-analysis.md`
- 안전·동의·가설·재분석 정본: `../jhf-kr-patch/references/evidence-and-safety-gates.md`
