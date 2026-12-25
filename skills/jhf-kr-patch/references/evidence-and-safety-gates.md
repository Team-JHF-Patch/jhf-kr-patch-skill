# Evidence And Safety Gates

## 목적

분석, 구현, 검증, 배포 전반에서 사용하는 아래 규칙의 단일 정본이다.

- 5계층 텍스트 진단 모델(`L0~L4`)과 증거 사다리
- 상태 라벨과 기계 enum 대응
- 정규 실패 분류(`Canonical Failure Classification`)
- `exact bytes are law` 불변식
- Steam/DRM 보존 경계 및 위험 작업 동의 기록

## 5계층 텍스트 진단 모델 (L0~L4)

누락·깨짐·미번역·동작 이상을 추측으로 묶지 않고 계층별로 잘라 판정한다.

```text
L0 Storage -> L1 Runtime source -> L2 Lookup -> L3 Visible cache -> L4 Render
```

| 계층 | 의미 | 주요 확인 대상 |
| --- | --- | --- |
| `L0 Storage` | 디스크 파일·아카이브 데이터 | 컨테이너·스크립트·고정 데이터 바이트, 인코딩, `source_lock` 해시 |
| `L1 Runtime source` | 실행 시 엔진이 적재한 원문·버퍼 | 로더 호출, 메모리 버퍼, 외부 테이블 로딩 |
| `L2 Lookup` | 키·인덱스·포인터로 문자열을 조회하는 경로 | 테이블 ID, getter/caller, 치환 키 매칭 |
| `L3 Visible cache` | UI·오브젝트에 이미 복사·저장된 문자열 | 캐시 갱신 시점, 세이브 잔류(save residue) |
| `L4 Render` | 화면에 글리프를 실제로 그리는 계층 | 폰트 슬롯, 폭·개행, DPI, 알파·잔상, 실제 화면 출력 |

## 세분화 증거 사다리 & 5-Layer Proof

하위 단계 성공으로 상위 단계 완료를 주장하지 않는다.

```text
workbook -> sealed artifact -> local apply -> launcher/package
  -> clean temp -> remote draft -> authenticated download
  -> requested public channel -> same-run L4 visible
```

| Proof layer | 인정되는 증거 | 승격 금지 |
| --- | --- | --- |
| `extraction` | 해시, 크기, imports/xrefs, Ghidra export, 추출 row count, no-op round-trip | 패치 작동, 런타임 사용 |
| `build_apply` | 빌드 exit 0, 산출물 해시, stage/live apply·restore 로그 및 복원 해시 일치 | 화면 표시 품질 |
| `package_release` | ZIP 구성, 해시, `verify-package`, 인증 재다운로드, API readback | 실제 런타임 동작 |
| `runtime_memory` | 로드 모듈 내 hook/probe hit, 메모리 바이트 관측 | 화면 표시·품질 완료 |
| `runtime_visible` | 같은 실행(same-run)의 스크린샷/영상/사용자 관측 + 날짜·타깃 | 미관측 다른 표면 완료 |

### 상태 라벨 <-> 기계용 `confidence` enum (단일 정본)

| 사람용 라벨 | 기계용 enum | 의미 |
| --- | --- | --- |
| `[CONFIRMED]` | `confirmed` | 파일, 해시, 명령 출력, 로그, 화면 관측으로 직접 확인 |
| `[REVISE]` | `revise` | 과거 노트나 기존 가정이 현재 구현·증거와 충돌해 수정 필요 |
| `[STRONG HYPOTHESIS]` | `strong_hypothesis` | 여러 정황·선례가 일치하나 해당 proof layer 미검증 |
| `[WEAK HYPOTHESIS]` | `weak_hypothesis` | 후보 단서 수준 |
| `[UNKNOWN]` | `unknown` | 이번 범위에서 미확인 |

- `trace script syntax OK`를 attach 성공으로, `workbook 생성`을 번역 적용 완료로 부르지 않는다.
- `placeholder 한글 표시`를 release-quality 완료로, `파일 적용 성공`을 L4 visible 완료로 부르지 않는다.

## 정적 Offset ≠ Runtime Proof & `exact bytes are law`

> 이 규칙의 단일 정본 섹션이다. 다른 문서는 여기를 포인터로 참조한다.

- 정적 분석(Ghidra export, strings, xref, VA/RVA, file offset)으로 얻은 주소는 힌트일 뿐 runtime proof가 아니다.
- hook 설치 대상과 주소는 디스크 참고 바이너리가 아니라, 훅 대상이 속한 실제 로드 모듈 메모리에서 바이트 단위로 검증한다.
  - 메인 EXE는 `GetModuleHandleA(NULL)`, DLL은 대상 DLL 핸들과 module image span을 기준으로 삼는다.
  - 대상 모듈을 확정하지 못하면 설치를 차단한다.
- VA, RVA, file offset, module base를 항상 구분해 기록한다.
- `exact bytes are law`: 런타임 검증을 마친 표면의 `site_id`, RVA/callsite, exact old bytes, exact new bytes, padding, 공백, 콜론, NUL 경계는 의미상 동등해 보여도 축약하거나 정규화, 재구성하지 않는다.

## Canonical Failure Classification

리포트 JSON(`failure_type`)과 보수 노트는 아래 정규 키만 사용한다.

| canonical key | 정의 | 대응 proof gate (stabilization) |
| --- | --- | --- |
| `tooling_failure` | 스크립트·인코딩·경로·환경 문제 | `structure_proof` |
| `target_mismatch` | 정적 분석 바이너리와 실제 런타임 타깃 불일치 | `loader_proof` |
| `format_mismatch` | 컨테이너·헤더·청크·스키마 가정 오류 | `structure_proof` |
| `surface_mismatch` | 파일에 존재하나 의도한 UI/런타임 표면과 불일치 | `lookup_proof` / `affected_surface_proof` |
| `budget_failure` | 인코딩 불가, 고정 슬롯/종단 예산 초과, 글리프 누락 | `structure_proof` |
| `runtime_not_observed` | trace 준비됐으나 live hit 미관측 | `loader_proof` |
| `visible_failure` | 메모리 hit 확인됐으나 화면 표시·품질 실패 | `affected_surface_proof` |
| `load_or_startup_failure` | 기동 직후 또는 특정 로딩 단계 실패 | `loader_proof` |
| `crash_on_surface` | 특정 화면·대사·메뉴 진입 시 크래시 | `affected_surface_proof` |
| `pointer_error` | 포인터/인덱스/오프셋 밀림으로 엉뚱한 행 참조 | `lookup_proof` |
| `text_corruption` | 글자 깨짐, 제어코드 노출, 줄바꿈·종단 오류 | `affected_surface_proof` |
| `fallback_to_original` | 수정 파일 무시·씬 충돌 latch·세이브 잔류로 원본 출력 | `loader_proof` / `adjacent_regression_proof` |
| `path_mismatch` | 런처·플랫폼 설치 루트와 패치 적용 경로 불일치 | `restore_proof` |

## Steam/DRM 보존 경계

- 플랫폼 로그인·DRM 검증을 포함한 원본 실행 경로를 보존한다. DRM 우회, crack, 수정된 실행파일 전체의 교체·재배포는 동의 여부와 무관하게 거부한다.
- 일반 압축 패커(`UPX`, `LZEXE` 등)는 정적 분석 참고본 추출만 허용한다.
  - 단, 같은 파일에 DRM이나 프로텍터가 공존하면 언팩 후보 생성을 보류하고 식별과 정상 실행 관찰만 수행한다.
  - 공존 프로텍터 예시: `SteamStub`, `SecuROM`, `SafeDisc`, `StarForce`, `VMProtect`, `Themida`, `Enigma`, `ASProtect`.
- unpacked/decrypted 실행파일은 정적 분석 참고용일 뿐 런타임, 배포, 지원 타깃으로 승격하지 않는다.
- 개입 우선순위:
  1. 데이터/아카이브 패치
  2. 프록시 DLL/런타임 훅
  3. 런처 apply/restore
  4. 최후 수단으로 원본 해시가 일치하는 사용자 로컬 파일에 델타 바이트를 적용한다(별도 명시 승인과 법적 경계, 복구 경계 확인 필수).

## 동의 게이트 (Consent Gates)

동의 없이 가능한 기본 작업:
- repo-local 문서, 설정, 리포트 읽기
- `<game_root>` read-only inventory(크기, 해시, magic, strings)
- 워크북 읽기와 shape 검사, Ghidra read-only import/export
- `<artifact_dir>/stage/` 내 no-op 산출물 생성, 상태 및 핸드오프 문서 갱신

**명시 동의가 필요한 작업**:

| 작업 | 사전 제시 필수 항목 |
| --- | --- |
| `<game_root>` 변경 / 잔여 패치 격리 / 리팩 산출물 적용 | 논리 대상 경로, 원본 SHA-256, 이중 `STOPPED`, stage 결과, rollback, abort 조건 |
| 외부 도구 설치 · known unpacker 실행 | 공식 출처·커밋 SHA(비-GitHub 공식 배포는 공식 URL+버전+SHA-256), 라이선스, 입력 범위, 원본 read-only 보장, 산출물 경로, 제거 방법 |
| 외부 에이전트 스킬·플러그인 설치/갱신 | 공식 GitHub 소유자·저장소·생성일·커밋 SHA, 읽기 전용 사전 감사(`skill-and-tool-research.md`) |
| 읽기 전용 공개 웹 리서치 | 목적, 공개 키워드 한정(비공개 바이너리·추출 텍스트·개인 경로 검색 금지), `approval_span: once \| batch` 허용 가능 |
| 외부 도구·파일 다운로드 | 공식 출처·버전 확인 후 격리 저장 위치 승인(다운로드 후 SHA-256·내용 감사를 거쳐 설치·실행 별도 승인) |
| DLL 프록시·런타임 훅·인젝션·실행파일 직접 패치 | 대상 프로세스/모듈, hook 표면, exact byte 범위, 언로드/복구 방법 |
| Steam/DRM 인접 런타임 실험 | 대상 프로세스·호출 경로, 원본 실행 경로 무훼손 보장, 중단·복원 조건 |
| 영구 SQLite/FTS KB 생성 | 입력 워크북, 저장 위치, 재생성·삭제 방법 |
| 외부 모델/API context pack 전송 | 포함/제외 데이터(필요 최소 context만 포함), 대상 모델/서비스, 결과 수신 경로 |
| 격리 테스트 배포 경로 쓰기 | `<deploy_target>/<title>/<version>`, 비공개 소유자 전용 여부, 스테이징 해시, 기존 버전 보존, readback 계획 |
| Stage 5T 릴리즈 태그 push (`dual-repo`는 `source` 저장소 태그) | 요청 채널·버전, `release_topology` 및 대상 `owner/repo` 확정, clean `main` commit(`HEAD == origin/main`), 태그 재사용 불가 고지 |
| `dual-repo` `D1~D3` 공개 `release` 저장소 push·PR·merge | `Human Gate 2` 승인, 대상 `owner/repo`·branch, 공개될 파일 목록·해시, 필수 체크, publish 전 공개 노출 고지 |
| Stage 7D private draft 업로드 | `Human Gate 1·2` 통과, `single-repo` 핵심 결속(또는 `dual-repo` `D4` 수렴), live latest baseline 일치, `draft=true`·`make_latest=false`, API/CLI 전용 확인 |
| Stage 7P 요청 채널 publish | `draft download proof` 통과, publish 직전 태그·draft·asset·baseline 재대조, 요청 채널(`pre-release` / `stable`) 재확인 |

### 동의 운영 4원칙 및 기록 템플릿

1. 승인 범위를 넘는 추가 파일, 명령, 단계가 필요하거나 `Human Gate 1·2` 내용 승인 뒤 원격 변이를 실행할 때는 별도 동의를 구한다.
   - 예외: `approval_span: batch`에 명시적으로 포함된 범위는 추가 동의를 생략할 수 있다.
   - **단, `Stage 7P`(`E4` 요청 채널 공개)는 `batch`에서 제외하며, 검증된 exact draft를 특정한 별도 명시 승인이 필수다.**
2. 모든 동의는 1회성인지 작업 묶음 전체인지 `approval_span: once | batch`로 명시한다.
3. 동의가 없거나 사용자가 부재하면 read-only 점검, `<artifact_dir>/stage/` 산출물, 문서화까지만 진행하고 정지한다.
4. 외부 모델/API에는 판정과 번역에 필요한 최소 context만 전송한다.

동의 기록 템플릿(`release-and-handoff.md`의 `Human Gate 1·2` 승인 기록도 이 계약을 재사용한다):
- `scope`, `approval_span` (`once | batch`), `approved_by`, `approved_at`
- `target_logical_paths`, `command_or_action`, `rollback`, `abort_conditions`, `result`

**번역 산출물 라이선스 경계**: 번역 텍스트는 원저작자의 권리가 미치는 2차적저작물일 수 있으며, 원본 게임 자산과 분리해 관리·배포한다. 배포 고지 정본은 `release-and-handoff.md`를 따른다.

## 공통 가설 우선 검증·재분석 및 중단 규칙

가이드 모드와 직행 모드 모두 아래 규칙을 동일하게 적용한다.

- **사용자 가설 우선 검증**: 사용자가 제시한 엔진, 포맷, 압축, 인코딩, 패킹 추측은 `confirmed`로 자동 승격하지 않는다. 안전 및 경로 게이트를 통과한 뒤 해당 범위에서 가장 먼저 검증 가능한 대상으로 삼아 확인하거나 반증한다.
- **실패와 기각 시 재분석 루프**: 가설이 기각(`refuted`/`revised`)되거나 탐침이 실패하면 실패 조건을 `negative_evidence`로 남기고 동일 조건 재시도를 막는다. 시도 상세는 `<title>_attempts.jsonl`, 요약과 ID는 상태 문서에 기록한다. 새 실측 근거와 허용 범위 내 공개 리서치로 새 가설(`reanalysis`)을 세워 재분석한다.
- **도구 오류 분리**: `tooling_failure`는 가설 기각이 아니므로 가설을 `unverified`로 유지하고 환경 및 도구 오류부터 수정한다.
- **중단 조건**: 같은 질문에서 새 관측 근거 없이 2회 연속 실패하면 재분석을 멈추고 근거, 기각 조건, 다음 후보와 함께 사용자 판단을 구한다.

## 다음 단계

- **외부 스킬, 도구 리서치 및 SHA 감사** -> `skill-and-tool-research.md`
- **초기 엔진 판별, Data-Before-Code** -> `engine-triage-and-profile.md`
- **실패 안정화 및 보수 루프** -> `troubleshooting-and-repair.md`
