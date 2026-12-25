---
name: game-engine-deep-research
description: >-
  엔진·포맷 스캔에서 기성·레트로 엔진(`known_engine`)이나 알려진 압축, 패커, 미들웨어
  신호(`oss_unpack_candidates` 1건 이상)가 감지됐을 때 사용한다. 외부 OSS 도구의
  출처, SHA, round-trip 지원 여부를 조사하고 동의 gate 기반 1차 언팩/추출 trial을 수행한다.
---

# Game Engine Deep Research

## 목적

감지된 기성·레트로 엔진이나 알려진 압축, 패커, 미들웨어 포맷을 Ghidra로 처음부터 직접 뜯기 전에 외부 OSS 도구로 1차 해제와 추출 trial을 시도한다. 심층 구조 분석과 커스텀 리팩 구현은 맡지 않고 `ghidra_seed_hints`와 함께 모델 및 사용자 선택으로 넘긴다.

## 발동 조건

아래 신호 조건 중 1개 이상을 만족할 때 발동한다.

- `game-engine-structure-scan` 결과가 완전 스캔(`status == "success"`) 기준 `known_engine`이다. 불완전하거나 0건인 스캔은 `narrow_rescan_once_then_static_first` 재스캔을 우선한다.
- 파일 magic, import, string, config 등 독립 detection evidence 2건 이상의 `strong_hypothesis`다.
- 커스텀 엔진이라도 `oss_unpack_candidates`에 실행 가능 역할(`extract`, `repack`, `static_unpack_only`) 후보가 1건 이상 있다. 단, `protector_signals` 단독 감지는 발동 대상에서 제외한다.
  - 대상 예시: 알려진 압축(`SZDD`, `KWAJ`, `LHA`, `CAB`, `ISc(`, 임베디드 `zlib` 등), 정적 분석용 패커(`UPX`, `LZEXE`), 미들웨어 아카이브(`CRIWARE` `.cpk`, `.acb`, `.awb`).

### 동의 경계 구분

- **오프라인 내장 카탈로그 매칭** (`oss_unpack_candidates` 검토 및 매트릭스 작성): 추가 네트워크 호출 없이 수행할 수 있다.
- **추가 웹 및 문서 리서치**: 사용자 네트워크 리서치 사전 허용이 필수다(`../jhf-kr-patch/references/evidence-and-safety-gates.md`).
- **도구 다운로드, 설치, 실행 trial**: 읽기 전용 사전 감사와 사용자 명시 동의가 필수다. GitHub 배포는 공식 출처와 커밋 SHA를 확인한다. 비-GitHub 공식 배포는 공식 URL, 버전, 파일 SHA-256, 라이선스를 확인한다.

## 동작 파이프라인

1. 로컬 스캔 결과(`<artifact_dir>/reports/<title>_engine_structure_scan.json`, 기본 `<dev_root>/analysis_out/`)와 `tooling/notes/<title>_profile.md`를 읽는다. 주요 확인 항목은 `engine_candidates`, `oss_unpack_candidates`, `ghidra_seed_hints`다.
2. 엔진과 포맷 후보별 detection evidence 및 negative evidence를 정리한다.
3. candidate tool matrix를 작성한다.
   - 1차 출발점은 오프라인 `oss_unpack_candidates`와 `../jhf-kr-patch/references/skill-and-tool-research.md`의 공개 OSS 카탈로그다.
   - 추가 웹 리서치는 사용자 네트워크 허용을 확인한 뒤에만 수행한다.
   - 설치와 실행 전에는 공식 출처 및 커밋 SHA(비-GitHub는 공식 URL, 버전, SHA-256), 라이선스, round-trip 지원 여부를 읽기 전용으로 재감사한다.
4. 도구별로 아래 기준을 평가한다.
   - 공식 출처(소유자, 저장소, 생성일, 대상 커밋 SHA), 라이선스, 신뢰도
   - 경로 비의존 CLI 호출 가능성(하드코딩 절대경로 및 Windows extensionless shebang 요구 여부)
   - 원본 read-only 보장 여부, 100% decode 가능성, round-trip/repack 계약 지원 여부
5. 도구 설치와 실행 전에 별도 사용자 동의 gate를 제시한다. 설치 및 실행 명령에 무인 처리나 감사 우회 플래그를 붙이지 않는다.
6. 승인된 범위에서만 `<artifact_dir>/tool_trials/<tool>/<timestamp>/`에 read-only trial을 수행한다.
7. 성공과 실패 결과를 negative evidence와 함께 profile에 기록한다.

## 사용자 동의 Gate

에이전트 스킬 및 오픈소스 보조 도구 감사 기준은 `../jhf-kr-patch/references/skill-and-tool-research.md`를 함께 따른다.

- 도구명과 공식 출처(소유자, 저장소, 생성일, 대상 커밋 SHA; 비-GitHub 공식 배포는 공식 URL, 버전, 파일 SHA-256)
- 라이선스와 읽기 전용 사전 감사 결과(스크립트, 의존성, 네트워크 위험)
- 입력 파일 범위(논리 `root_kind` 상대)와 원본 read-only 보장
- 산출물 경로(논리 `artifact_dir` 상대)
- 네트워크 및 외부 업로드 없음 여부
- repack/round-trip 지원 여부, 위험, 제거 방법

## 산출물 (논리 `<dev_root>` 및 `<artifact_dir>` 상대)

```text
<artifact_dir>/reports/<title>_known_engine_tool_matrix.md
<artifact_dir>/tool_trials/<tool>/<timestamp>/
tooling/notes/<title>_profile.md
tooling/notes/<title>_profile.json
```

## 다음 분기

- **도구 trial 성공 및 read-only 추출 확인**: 결과를 기록하고 `jhf-kr-patch-analyze`(`../jhf-kr-patch/references/container-and-repack-analysis.md`) 흐름으로 진입한다. 리팩 미지원이나 부분 해제 영역은 `ghidra_seed_hints`와 함께 모델 및 사용자 선택으로 분기한다.
- **도구 trial이 실패했거나, 알려진 도구가 없거나, 커스텀 구조가 남은 경우**: negative evidence와 `ghidra_seed_hints`를 profile에 기록한다. 이후 `jhf-kr-patch-analyze`(`../jhf-kr-patch/references/ghidra-and-abi-analysis.md`) static-first 흐름과 모델 및 사용자 판단으로 전환한다.
- **사용자 동의 거부**: 오프라인 candidate matrix를 profile에 남기고, 로컬 정적 분석(`../jhf-kr-patch/references/ghidra-and-abi-analysis.md`)으로 진행하거나 사용자 지시를 기다린다.
