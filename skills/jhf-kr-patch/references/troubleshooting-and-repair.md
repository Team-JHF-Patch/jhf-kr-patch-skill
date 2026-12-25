# Troubleshooting And Repair

## 목적

리팩, 포인터 수정, 프록시 훅, 패치 적용 뒤에 기동 실패, 크래시, 깨짐, 원본 fallback이 발생했을 때 추가 수정으로 덮지 않고 원인을 좁혀 보수하는 절차다. 6단 복구 Proof 통과 기준과 한글화 실전 함정 사전을 함께 제공한다.

## 첫 대응 & 단일 변수 보수 루프

1. 즉시 추가 수정을 멈추고 마지막 성공 proof layer와 마지막 정상 아티팩트를 확인한다.
2. `evidence-and-safety-gates.md`의 정규 실패 분류(`failure_type`) 키로 라벨링한다.
3. 최소 재현 패킷을 작성한다. 경로는 `root_kind`+`rel_path`만 적고 원본 자산이나 private log는 복사하지 않는다.
   - 필드: `symptom`, `last_successful_layer`, `failing_artifact`, `original_artifact`, `no_op_repack_artifact`, `trigger_step`, `crash_or_error_text`, `rollback_path`.
4. 실패 계층을 아래 매트릭스로 1차 분리한 뒤 단일 변수 보수 variant 하나만 실행한다.

| 계층 | 대표 원인 | 핵심 확인 |
| --- | --- | --- |
| `storage` | 잘못된 payload·인코딩·종단 바이트 누락 | 원본/수정 payload byte diff, 인코딩 |
| `container` | header/count/offset/alignment·부분 중첩 오류 | no-op vs modified contract report 비교 |
| `decompressor` | compression flag/checksum/chunk 불일치 | 재추출 후 청크별 해시·크기 대조 |
| `loader` | 엔진이 수정 파일을 안 읽음 | file open trace, load order, `source_lock` |
| `lookup` | 포인터/인덱스/UI callsite 불일치 | 테이블 범위, caller xref, runtime ID |
| `renderer` | 글리프·제어코드·줄폭·잔상 문제 | 글리프 레지스트리, render sink, DPI |
| `installer` | apply/restore 경로 불일치 | stage vs `<game_root>` 경로 비교 |
| `runtime-cache` | 세이브 잔류·캐시 잔존 | fresh 세이브 vs 구 세이브 비교 |

**단일 변수 보수 variant**: `restore_baseline` | `no_op_first` | `smallest_change` | `payload_only` | `pointer_only` | `container_only` | `path_only` | `cache_only`.

### 6단 복구 Proof 통과 기준 & Attempt 기록

수정 완료 주장 전 아래 6단을 분리 확인한다(`evidence-and-safety-gates.md` `failure_type` 매핑 참조).

| 복구 proof gate | 통과 기준 | 대응 `proof_layers` |
| --- | --- | --- |
| `structure_proof` | 컨테이너 재디코드 내용·스키마·인코딩·종단/슬롯 예산·스팬 비중첩 통과 | `extraction` |
| `loader_proof` | 대상 프로세스가 의도한 파일·모듈(`source_lock`·로드 모듈 스팬 일치)을 실제 적재 | `build_apply` / `runtime_memory` |
| `lookup_proof` | 런타임 ID·포인터·caller/UI callsite가 의도한 `stable_id` 행으로 정확히 라우팅 | `runtime_memory` |
| `affected_surface_proof` | 수정 대상 화면에서 깨짐·크래시·원본 폴백 없이 정상 표시(same-run L4) | `runtime_visible` |
| `adjacent_regression_proof` | 인접 행·동일 아카이브 청크·fresh/구 세이브 전환 회귀 0건 | `runtime_visible` |
| `restore_proof` | 소유권 확인 `restore` 후 `restore_mismatch=0` 및 봉인 원본 해시 일치 복귀 | `build_apply` |

시도는 단일 `<artifact_dir>/reports/<title>_attempts.jsonl`(또는 짧은 Markdown 요약)에 남긴다. 기록 필드는 `attempt_id`, 가설, 단일 변경 변수, 실제 결과, 정규 `failure_type`, `negative_evidence`다. 같은 조건으로 재시도하지 않는다.

## 실전 함정 사전 (Field Traps)

| 증상·상황 | 실제 원인 (일반 실전 사례) | 즉시 취할 조치 |
| --- | --- | --- |
| 특정 적·스킬·조건에서만 0데미지나 예외 판정이 나오는 국소 이상 | 실행/훅 버그가 아니라 **L0 고정 데이터**(예: 내재 저항·면역·조건 플래그) 설계 | 코드 추적 중단, L0 데이터 테이블부터 디코드 (`Data-Before-Code`) |
| 스토리 문자열 확장·교체 직후 메모리 손상/크래시 | **outer wrapper vs inner string** 오프셋 밀림 또는 교차 CRT `free`·COW/view 침범 | 역어셈블리로 `this` 오프셋·단위·소유권·allocator/delete 쌍 교차 확인 |
| 훅 설치 직후 첫 이벤트에서 불법 명령어 크래시 | 트램펄린 `copy_len` 명령어 중간 절단 또는 `rel32` 상대 분기 미재배치 | 완전 명령어 경계·상대 분기 재배치·`FlushInstructionCache` 검증 + 테스트 고정 |
| 전투 진입·씬 전환 한 번 뒤 한글 렌더링이 세션 내내 풀림 | 단발 일시적 슬롯 충돌에 **영구 fail-closed latch**가 걸림 | 해당 드로우만 원본 폴백, 연속 프레임 burst 초과 시에만 latch |
| 슬롯 크기에 딱 맞는 번역이 깨지거나 뒤 필드 오염 | 고정폭 슬롯 **인코딩별 종단 바이트(`1B`/`2B`)·메타데이터 자리 부족** | 일반화 예산식 검사 및 축약/별도 확장 분기(`encoding-and-font-analysis.md`) |
| 인게임 문자열 바이트는 맞는데 화면이 깨져 나옴 | 커스텀 글리프 레지스트리 엔진에 **raw CP949** 주입 또는 공백 패딩 변종 키 누락 | provenance 세대 결속(`runtime_argument`/`loaded_module_memory`)·exact old-key family 확인 |
| 스크립트 수정 후 대규모 크래시·예기치 않은 회귀 | 광역 `Script` 아카이브 통짜 교체 또는 상시 startup watcher 기본 활성화 | 광역 교체·상시 watcher 금지, 검증된 좁은 owner 경로로 축소 |
| Windows CLI/도구 오탐·오류 | PowerShell 한글 깨짐(`python -X utf8` 미사용); UTF-8 모드 Python의 비-UTF-8 로케일(예: CP949/OEM) `tasklist` 출력 디코딩 오류; `rg` exit 1을 오류로 오인(no-match); 확장자 없는 POSIX shebang 직접 실행; Ghidra EXE/DLL stem 충돌 | 파일 기반/UTF-8 Python, `tasklist` OEM/MBCS 폴백(디코딩 실패 시 `STOPPED` 오판 금지, fail-closed), `rg` exit 1 해석, 네이티브 `.exe` 사용, full-filename export 라벨 |

## 금지

- 실패한 접근을 동일 조건으로 재시도하거나, trace 훅·payload·포인터 테이블·폰트를 동시에 바꿔 원인을 잃지 않는다.
- 사용자 직접 관측을 하위 가설보다 낮게 취급하지 않는다.

## 다음 단계

- **빌드, 배포, 회귀 매트릭스 재검증** -> `build-deploy-and-verify.md`
- **릴리즈, 유지보수, 핸드오프 기록** -> `release-and-handoff.md`
