# Ghidra And ABI Analysis

## 목적

정적 분석은 hook을 성급히 고르는 단계가 아니다. 텍스트 소유권, 호출 규약(ABI), 문자열 수명을 증명해 런타임 확인 대상을 1~3개로 좁히는 단계다. 정적 offset이 runtime proof가 아니라는 원칙과 `exact bytes are law`는 `evidence-and-safety-gates.md`를 따른다.

## 스캐너 시드(`ghidra_seed_hints`) 수신 및 역할 경계

- `game-engine-structure-scan` 리포트(`*_engine_structure_scan.json`)의 `ghidra_seed_hints`를 1차 정적 분석 입력으로 소비한다. 포함 필드는 `primary_binaries`, `packing_caveats`, `priority_containers`, `unknown_extension_groups`, `suggested_anchors`다.
- `oss_unpack_candidates`로 먼저 해제 가능한 형식은 외부 OSS 1차 trial을 우선한다.
- 이 문서는 Ghidra 정적 분석 스캐폴딩과 ABI/Growth 검증 불변식만 제공한다. 심층 역공학 전략, 커스텀 파서, 언패커, 훅 구현은 모델과 사용자의 선택 및 프로젝트 local tooling에 위임한다.

## 정적 참고본 분리와 Negative Xref 함정 차단

- `static_reference`(`*.unpacked.exe`, 대체 빌드 등)와 `runtime_target`(실제 프로세스 메인 모듈)의 크기, SHA-256, PE image base를 분리해 기록한다.
- packed -> unpacked 변환 동치성이 증명되지 않았으면 `[UNKNOWN]`으로 남긴다.
- **packed/encrypted 디스크 바이너리의 negative xref 함정**: 디스크 EXE/DLL이 패킹 또는 암호화돼 있을 때 정적 xref가 0건이라고 런타임 경로가 없다고 단정하지 않는다. 반드시 unpacked 참고본이나 런타임 메모리 증거와 대조한다.

## Ghidra Headless 반복 Export 계약

- `analyzeHeadless`와 재현 가능한 스크립트 exporter(`ExportAll`, `ExportFunctions`, `ExportStrings`, `ExportCalls`, `ExportSymbols`, `ExportDecompiled` 등)로 functions, strings, imports, xrefs, call graph, decompile 산출물을 같은 명령으로 재생성한다.
- **full-filename 라벨**: EXE와 DLL의 stem이 같아 출력이 덮어씌워지지 않도록 `binary_name.ext` 전체 파일명을 export 라벨에 포함한다.
- **Windows-native 실행**: 확장자 없는 POSIX `.sh` 래퍼를 Windows에서 직접 호출하지 않고 Python 래퍼나 네이티브 `.exe` 진입점을 사용한다.
- **Anchor 우선순위**: 폰트/렌더 -> 스크립트 브리지 -> 파일 및 정적 데이터 -> UI/텍스트 API 문자열 순으로 anchor를 수집한다. 일반 예시는 문자열 렌더러, 스크립트 커맨드 디스패처, 텍스트 로더/getter이며 실제 심볼명은 타깃에서 직접 확인한다.
  - 첫 런타임 탐침 후보는 render나 font가 아니라 로더/file-owner와 스크립트 브리지로 좁힌다.
- **긴 정적 탐색 시 컨텍스트 절약(권장)**: 거대 export와 디컴파일 전문은 `<artifact_dir>`에 둔다. 로컬 필터로 후보 함수 슬라이스(1-3개)만 컨텍스트에 올리고, 서브목표(로더, 디스패처, ABI 등) 1건이 닫힐 때마다 `evidence_packet`과 `session_boot.md`에 중간 플러시한다.
- **Phase 3A -> 3B / Phase 4 병행 경계**: 정적 분석(3A)으로 대사 추출이 완료되면 런타임 호출 구조 분석(3B, 모델과 사용자 판단 위임)과 병행할 수 있다. 캐논과 워크북 생성(Phase 4), 원본 바이트 제약(`original_span_no_grow`) 내 번역(Phase 5)에 조기 진입할 수 있다.

## Decompiler vs Disassembly ABI 교차 검증 프로토콜

분석 전에 PE 헤더와 런타임 정보로 아키텍처(`x86`, `x86-64`, 기타), 컴파일러, ABI 계열을 먼저 확정해 기록한다.

Ghidra 디컴파일러가 만든 C 시그니처는 숨은 객체 포인터, 스택 전달 output wrapper, 스택 정리 주체를 자주 누락하거나 오인한다. 훅, 래퍼, 호출 코드를 설계하기 전에 네이티브 역어셈블러(`.exe` 직접 호출, 예: `llvm-objdump.exe`)의 실제 기계어 명령어로 교차 확정한다.

아래 5항목 표는 `32-bit x86` 사례다.
- `x86`에서도 최적화 레지스터 재사용, 프레임 포인터 생략(FPO), 숨은 반환 구조체 포인터 때문에 단일 `ECX` 값 존재만으로 `thiscall`을 확정하지 않는다.
- `x86-64`(예: Windows x64 `RCX/RDX/R8/R9`와 shadow space)나 다른 아키텍처는 해당 ABI 기준의 별도 역어셈블리 검증이 끝날 때까지 `[UNKNOWN]`으로 유지한다.

| 검증 항목 (`32-bit x86` 사례) | 역어셈블리에서 확인할 증거 |
| --- | --- |
| 호출 규약·`this` 전달 | 호출 직전 `mov ecx, ...` / `lea ecx, [...]` 및 callee 사용 패턴(`thiscall` vs `cdecl`/`stdcall`/`fastcall`) |
| 인자 순서·개수 | `push` 순서 및 `[ESP+4]`, `[ESP+8]`, `[EBP+0x08/+0x0C]` 실제 접근 오프셋(숨은 반환 버퍼 포함) |
| 스택 정리 주체 | callee `ret N`(callee cleanup) vs caller `add esp, N`(caller cleanup) |
| 반환값·output 매개변수 | 반환 레지스터(`EAX`)인지 caller가 스택으로 넘긴 output wrapper 포인터인지 |
| 주소 기준 | VA - image base = RVA 계산 기준 명시(file offset과 혼동 금지) |

명령어 경계(`expected_hex`)로 고정된 정보만 게이트 입력으로 삼는다. 사람이 읽는 설명 주석은 게이트 판정에서 제외한다.

## C++ 문자열 래퍼 레이아웃과 길이 확장(Growth) 증명 게이트

기존 버퍼 길이를 넘는 한국어 번역을 주입(growth)하려면 할당자를 찾았다는 이유만으로 허용하지 않는다. 아래 래퍼 분리와 선행 조건, 5단계 정적 증명을 모두 확인한다. 하나라도 미증명이면 `growth_supported=false`로 닫는다.

> 아래 래퍼 구조와 임계값 예시는 특정 C++ 런타임 계열의 개념 설명이다. 모든 오프셋, 크기, SSO 임계값은 대상 바이너리에서 역어셈블리로 직접 재확인한다.

### Outer Wrapper vs Inner String 오프셋 분리

C++ 엔진은 `vptr` 뒤에 실제 문자열 객체를 내장한 외부 래퍼를 쓰는 경우가 많다.

- inner 기준 오프셋을 outer 포인터에 그대로 적용하면 `vptr` 직후 메모리를 덮어써 early-access 메모리 오염이나 크래시가 발생한다.
- 생성자, 소멸자, `assign` 호출 시 `lea ecx, [output+<offset>]` 같은 실제 오프셋 조정을 역어셈블리로 확인한다.

### 선행 조건과 Growth 허용 전 5단계 필수 증명

선행 확인:
- `length`와 `capacity`가 바이트 단위인지 코드 단위인지, 종단 문자를 포함하는지 확정한다.
- 객체가 초기화 완료 상태인지, 이동이나 파괴 도중이 아닌지 확인한다.
- 참조 카운트, copy-on-write(COW), 공유 버퍼, 비소유 view 가능성을 배제한다.

5단계 증명:
1. **SSO 임계값과 분기**: 인라인 버퍼와 힙 포인터 전환 경계(예: 특정 STL 구현의 `capacity < 0x10`)와 shrink 허용 여부를 확인한다. 도달 불가 경로는 분리한다.
2. **엔진 전용 allocator / delete 소유권 계열 일치**: 외부 DLL의 `malloc`/`free`로 엔진 힙 객체를 해제하지 않는다. 동일 CRT 모듈 여부에 더해 실제 동일 allocator와 `operator delete` 소유권 쌍인지 확인한다.
3. **Self-alias 방어**: 원본 포인터가 현재 destination 활성 바이트 범위 안에 있을 때(`raw assign` 호출 등) 안전하게 우회하는지 확인한다.
4. **할당 실패 시 예외 원자성**: 재할당 실패(재시도 포함) 시 기존 destination을 유지하는지(`atomic_preserve_original`), empty/SSO로 파괴적 reset 후 재throw하는지(`destructive_reset_then_rethrow`) 판정한다. 후자는 안전 우회 없이 growth를 금지한다.
5. **하위 소비자 수명(Lifetime)과 무효화**: 모든 소비자가 래퍼 파괴 전에 동기 복사나 토큰화를 마치는지 확인한다. `assign` 이후 기존 내부 포인터, 캐시, 뷰가 무효화되지 않는지도 전수 확인한다. `DLL_PROCESS_DETACH` 시 in-flight quiescence가 증명되지 않았다면 동적 언로드도 `unsafe`다.

정적 증명은 필요조건일 뿐 충분조건이 아니다. 기본 활성화 전에 경계 길이와 할당 실패 경로의 런타임 검증을 통과해야 한다.

## 공유 Getter/Sink 직결 훅 금지와 Caller Xref 소유권 매핑

- 같은 함수 시그니처나 공용 `Explain`/UI getter 모양만 보고 단일 도메인 전용으로 가정해 훅을 걸지 않는다.
- 전체 caller xref 매핑(`this` 필드 오프셋, vtable 슬롯, 카테고리 셀렉터 인자)으로 각 caller의 실제 도메인 소유자를 분리한다.
- 특정 도메인만 바꿀 수 있는 가장 좁은 caller/owner를 선택한다. blast radius가 큰 공유 render/font sink는 최후 수단으로 미룬다.

## 다음 단계

- **다단 컨테이너 분해, 좌표별 Dedupe, 무결성 리팩** -> `container-and-repack-analysis.md`
- **텍스트 표면 분류, UI Callsite 역추적, 런타임 탐침** -> `surface-and-runtime-ownership.md`
- **인라인 훅 최소 안전 조건** -> `launcher-and-runtime-hook.md`
