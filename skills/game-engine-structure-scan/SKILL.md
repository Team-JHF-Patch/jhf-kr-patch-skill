---
name: game-engine-structure-scan
description: >-
  게임 한글화·역공학 착수 시 주입된 게임 루트를 read-only로 얕게 스캔해
  엔진, 패킹, 컨테이너, 인코딩, 폰트 후보와 L0~L4 초기 가설을 수집하고 루트 상대
  per-title profile 초안을 만든다. 웹 리서치와 외부 도구 실행은 하지 않는다.
---

# Game Engine Structure Scan

## 목적

새 게임이 기성 엔진인지, 커스텀 엔진인지, 기존 시리즈와 알고리즘 가족이 유사한지 초기 비용을 낮춰 판별하는 read-only 로컬 스캔 스킬이다.

## 하지 않는 것

- 절대경로 하드코딩 및 탐색 전용 junction/symlink 스캔 진입.
- 웹 리서치 및 외부 unpacker 설치·실행.
- 직접 심층 리버싱 및 커스텀 언패커/리패커 구현.
- `<game_root>` 수정 및 DRM/실행파일 패치 판단.

## 동작 파이프라인

1. **루트 분리 확인**: 주입받은 `<dev_root>`와 `<game_root>`가 분리돼 있는지 확인한다. 탐색 전용 junction과 symlink는 스캔 대상에서 제외한다.
2. **동봉 결정적 스캐너 실행**: `<skill_dir>`(이 `SKILL.md`가 놓인 디렉터리)의 `scripts/scan_game_structure.py`를 기본 1차 도구로 실행한다. 이 스크립트는 Python 표준 라이브러리 전용 read-only 도구이며, 심볼릭 링크/junction 차단과 원자적 출력 교체를 지원한다.
   - **정적·엔진 신호 수집**: PE 헤더, Authenticode 분리, 오버레이, 섹션 엔트로피, 패커/프로텍터 마커, 임포트, 기성·레트로 엔진 30종과 미들웨어 5종 시그니처.
   - **컨테이너·레거시 신호 수집**: 확장자 없는 바이너리 리소스, 헤더/본문 엔트로피, 임베디드 zlib/gzip/압축 스트림, 1990년대 DOS MZ/LE/NE 패커와 익스텐더, 고전 압축(SZDD/KWAJ/LHA/CAB).
   - **출력 구조화**: 1차 OSS 후보(`oss_unpack_candidates`), 분리된 `protector_signals`, 미매핑 형식(`unmapped_known_formats`), `runtime_target_candidates`, `ghidra_seed_hints`.
   ```text
   python -X utf8 <skill_dir>/scripts/scan_game_structure.py --game-root <game_root> --title <title_id> --out <artifact_dir>/reports/<title_id>_engine_structure_scan.json
   ```
   (`title_id`는 파일명 안전 토큰 `[A-Za-z0-9._-]+`, 최대 64자, 선두 `.`/`-` 및 `..` 금지.)
3. **결과 해석 및 타깃 identity 분리**: 스캐너 결과를 `../jhf-kr-patch/references/engine-triage-and-profile.md` 시그니처 및 엔트로피 정량 기준표와 대조한다.
   - `coverage.complete == false`, `coverage.signature_peek_complete == false`, 또는 `status == "uncertain"`이면 부재 결론(`negative_evidence`)을 보류하고 스캔 범위와 오류를 먼저 점검한다. 리포트 `rel_path`의 `_xHH_`/`_uHHHH_` 치환은 표시용 표기다.
   - `target.runtime_target`은 자동 확정하지 않는다. `runtime_target_candidates`를 근거와 함께 검증해 확정하고, 언팩본이나 대체 실행파일은 `static_reference`로 분리한다.
   - DRM과 프로텍터는 `protector_signals`로 분리 취급한다.
   - 미식별 컨테이너는 `container_candidates`, `unknown_extension_groups`, `unmapped_known_formats`, `extension_summary`, `ghidra_seed_hints`로 확인한다.
4. **`L0~L4` 가설과 Data-Before-Code 기록**:
   - `L0 Storage -> L1 Runtime source -> L2 Lookup -> L3 Visible cache -> L4 Render` 초기 가설과 출시 시기·지역 기준 소스 인코딩 후보를 적는다.
   - 고정 데이터, 세이브 잔류, 기존 패치 잔여물 여부를 함께 표시한다.
5. **시리즈 선례 격리**: 인접 타이틀과 비슷해도 알고리즘 가족만 `strong_hypothesis` 또는 `weak_hypothesis`로 표기한다. 키 VA, 청크 변종, 함수 주소는 미확인(`unknown`)으로 남긴다.
6. **프로필 초안 생성**: 모든 경로를 `root_kind`와 루트 상대 POSIX 경로로만 기록해 `tooling/notes/<title>_profile.md` 및 `.json`에 남긴다.
   - 필수 기록 필드: `engine_class`(`known_engine` | `custom_engine` | `unknown`), `confidence`, `oss_unpack_candidates`, `ghidra_seed_hints`, `recommended_next_step`.
   - 기계용 `confidence` enum(`confirmed` | `strong_hypothesis` | `weak_hypothesis` | `unknown`)은 `../jhf-kr-patch/references/evidence-and-safety-gates.md` 정본을 따른다.

## 산출물 (논리 `<dev_root>` 및 `<artifact_dir>` 상대)

```text
<artifact_dir>/reports/<title>_engine_structure_scan.json   # 기본 <dev_root>/analysis_out/
tooling/notes/<title>_profile.md
tooling/notes/<title>_profile.json
```

## 다음 분기 (스캐너 `recommended_next_step` 4갈래)

- `oss_first_unpack_known_engine` (완전 스캔, `engine_class == "known_engine"`): Skill 도구(`game-engine-deep-research`)로 1차 외부 OSS 언팩/추출 trial에 진입한다. 도구 설치와 실행 전 감사 및 명시 동의가 필요하며, 추가 웹 리서치는 네트워크 사전 동의를 받아야 한다.
- `oss_first_unpack_known_format_then_ghidra` (커스텀 엔진이나 실행 가능한 `extract`, `repack`, `static_unpack_only` 역할의 `oss_unpack_candidates` 존재; `protector_signals` 제외): `game-engine-deep-research`로 해당 포맷 1차 OSS 해제 trial을 진행하고, 미해결 영역만 `ghidra_seed_hints` 기반 Ghidra 분석으로 인계한다.
- `static_first_ghidra_abi` (`engine_class == "custom_engine"`, 실행 가능한 OSS 언팩 후보 없음): `ghidra_seed_hints`를 들고 `jhf-kr-patch-analyze`(`../jhf-kr-patch/references/ghidra-and-abi-analysis.md`) static-first 흐름으로 진행한다.
- `narrow_rescan_once_then_static_first` (불완전·0건 스캔 최우선, 또는 혼합·증거 부족 `unknown`): 범위를 좁혀 read-only inventory를 1회 추가한다. 여전히 `unknown`이면 `ghidra_seed_hints` 기반 `jhf-kr-patch-analyze`(`../jhf-kr-patch/references/ghidra-and-abi-analysis.md`)나 사용자 판단으로 전환한다.
