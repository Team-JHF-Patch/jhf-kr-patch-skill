<div align="center">
  <h1>JHF KR Patch Skill</h1>
  <p>PC 게임 한국어 패치 스캐폴딩을 위한 Claude Code 및 Codex 호환 Skill</p>
</div>

<div align="center">

[![릴리스][release-shield]][release-url]
[![호환][compat-shield]][repo-url]
[![MIT 라이선스][license-shield]][license-url]

</div>

<div align="center">
  <a href="#설치">설치</a> &middot;
  <a href="#스킬-구성">스킬 구성</a> &middot;
  <a href="#작업-흐름">작업 흐름</a> &middot;
  <a href="#레퍼런스">레퍼런스</a> &middot;
  <a href="#유의사항">유의사항</a> &middot;
  <a href="#개발과-기여">개발과 기여</a> &middot;
  <a href="#문의-및-라이선스">문의 및 라이선스</a>
</div>

---

PC와 레거시 게임의 한국어 패치를 진행할 때 반복되는 엔진 판별, 구조 분석, 리소스 추출과 리팩, 번역 워크북 관리, 런처와 훅 검증, 릴리즈 절차를 정리한 Agent Skill입니다. Claude Code, Codex, 그리고 `.agents/skills/` 규약을 지원하는 에이전트 하네스에서 사용할 수 있습니다.

이 저장소는 작업 절차와 결정적 읽기 전용 구조 스캐너, 단계별 상태 점검기를 제공합니다. 기존 프로젝트의 추출 자료와 분석 결과, 번역 워크북을 재사용할 수 있으며 새 게임에서는 엔진과 데이터 구조에 맞춰 에이전트와 함께 스킬 및 프로젝트별 로컬 도구를 수정하거나 확장해 씁니다.

동봉 스크립트가 자동화하는 범위는 초기 구조 스캔과 기존 산출물 상태 점검입니다. 게임별 추출기, 리패커, 런타임 훅 구현과 심층 역공학은 각 게임 프로젝트 저장소와 사용자 판단에 맡깁니다.

## 설치

모든 프로젝트 전역 프롬프트에 상시 적재하지 않고, 새 한국어 패치 프로젝트를 시작할 때만 선택적으로 설치해 사용합니다.

### Claude Code

아래 명령으로 마켓플레이스에서 바로 설치합니다.

```text
/plugin install jhf-kr-patch --marketplace Team-JHF-Patch/jhf-kr-patch-skill
```

1단계 설치를 지원하지 않는 구버전에서는 `/plugin marketplace add Team-JHF-Patch/jhf-kr-patch-skill` 실행 뒤 `/plugin install jhf-kr-patch@jhf-kr-patch`로 설치합니다.

컨텍스트를 아끼려면 패치 작업 세션에서만 `enabledPlugins`의 `jhf-kr-patch@jhf-kr-patch`를 `true`로 켜고, 평소에는 `false`로 내려 둡니다.

### Codex 및 `.agents/skills/` 규약 하네스

1. `https://github.com/Team-JHF-Patch/jhf-kr-patch-skill` 저장소의 대상 커밋 SHA를 읽기 전용으로 사전 감사합니다.
2. 프로젝트 로컬 `.agents/skills/`에 고정하고 `skills-lock.json`에 출처와 커밋 SHA를 기록합니다.
3. 프로젝트의 자체 파이프라인 문서(`pipeline.md`, `suite_manifest.json`)와 `AGENTS.md` 라우팅이 자리 잡으면 온보딩용으로 둔 라우터 스킬은 제거해도 됩니다. 다만 다른 스킬들이 `skills/jhf-kr-patch/references/` 아래 문서를 상대 경로로 참조하므로 공통 레퍼런스를 먼저 옮기고 남은 스킬의 상대 링크를 다시 확인해야 합니다.

## 스킬 구성

| 스킬 | 역할 |
| --- | --- |
| `jhf-kr-patch` | 메인 진입점입니다. 경로 비의존 규칙, 분석 원칙, 안전 게이트, 16개 레퍼런스 라우팅과 2-트랙 병행 전환을 안내합니다. |
| `jhf-kr-patch-guide` | 대화형 단계별 가이드입니다. 동봉 상태 점검기(`skills/jhf-kr-patch-guide/scripts/inspect_patch_state.py`)로 산출물과 2-트랙 상태를 읽기 전용 점검합니다. 분석 먼저 또는 번역 먼저 선택과 열린 결정만 라운드별로 인터뷰해 상태 문서와 스캐폴딩을 갱신합니다. |
| `jhf-kr-patch-analyze` | 분석 트랙 전용 스킬입니다. 번역 캐논과 윤문 문맥을 분리한 채 구조 스캔과 OSS 1차 해제 조율, Ghidra 정적 분석과 컨테이너·인코딩 스캐폴딩을 진행합니다. 런타임 대사 호출 구조 위임과 번역 트랙의 기술 쟁점 해소도 맡습니다. |
| `jhf-kr-patch-localize` | 번역 트랙 전용 정책 스킬입니다. Ghidra와 런처 문맥을 분리한 채 고유명사와 인물 관계를 수집해 캐논을 만들고, 인물 관계와 말투를 대화형으로 다듬습니다. 용어 정책, 제어코드 무결성, 원본 바이트 제약(`no-grow`)과 사람 검수 권위 규칙도 적용합니다. |
| `game-engine-structure-scan` | 동봉 스캐너(`skills/game-engine-structure-scan/scripts/scan_game_structure.py`)로 게임 폴더를 읽기 전용으로 점검합니다. PE, 패커와 프로텍터, 엔진 30종 및 미들웨어 5종 시그니처, 컨테이너와 압축 형식을 감지해 JSON 리포트를 만듭니다. |
| `game-engine-deep-research` | 감지된 기성·레트로 엔진이나 실행 가능한 압축, 패커, 미들웨어 형식을 다룹니다. 사전 감사와 사용자 동의 아래 외부 OSS 도구로 1차 추출과 해제를 시도합니다. |

## 작업 흐름

1. 처음 착수하거나 현재 위치를 확인할 때는 `jhf-kr-patch-guide`로 산출물 상태를 점검합니다. **진행 모드**(`guide` | `direct`)와 **우선 트랙**(`analyze` | `localize` | `parallel`)을 나눠 확인한 뒤 라우팅합니다. 공통 진입은 Phase 1, 분석 트랙은 Phase 2-3B, 번역 트랙은 Phase 4-5, 합류는 Phase 6-8입니다.
2. 분석 트랙(`jhf-kr-patch-analyze`)은 `game-engine-structure-scan`으로 게임 폴더를 읽기 전용 스캔해 실행 파일, 패킹 여부, 엔진 후보, 컨테이너 구조를 정리합니다. `oss_unpack_candidates`가 잡히면 `game-engine-deep-research`로 외부 OSS 도구를 사전 감사하고 별도 동의 아래 1차 추출을 시도합니다.
3. 자체 엔진이나 미해결 구조가 남으면 Ghidra 정적 분석과 추출(Phase 3A)까지 스캐폴딩합니다. 프로젝트마다 차이가 큰 런타임 대사 호출 구조 분석(Phase 3B)은 모델과 사용자 판단에 위임합니다.
4. 추출본이나 워크북이 준비되면(또는 `3A` 완료 직후) `jhf-kr-patch-localize`로 넘어갑니다. Phase 4에서는 캐논, 관계와 말투, 워크북을 만들고 CLI와 `suite_manifest`는 `jhf-kr-patch`가 맡습니다. Phase 5에서는 번역 채우기와 윤문, 검수를 진행하며 호출 구조 미해명 표면은 `no-grow` 제약을 적용합니다. 바이트 예산, 화자 ID 기술 출처, 제어코드, 글리프 같은 기술 쟁점이 생기면 `jhf-kr-patch-analyze`로 되돌리는 양방향 전환을 지원합니다.
5. 분석과 번역(사람 검수와 정본 승격 포함)이 끝나면 인게임 적용 및 빌드(런처 포함, Phase 6) -> 안정화(Phase 7) -> 릴리즈(Phase 8)로 합류합니다.

## 레퍼런스

`skills/jhf-kr-patch/references/` 아래 16개 문서를 8단계 2-트랙 흐름에 맞춰 배치했습니다.

| 단계 | 문서 |
| --- | --- |
| 1. 환경·안전 | [`workspace-and-path-contract.md`](skills/jhf-kr-patch/references/workspace-and-path-contract.md), [`evidence-and-safety-gates.md`](skills/jhf-kr-patch/references/evidence-and-safety-gates.md) |
| 2. 스캔·리서치·트리아지 | [`skill-and-tool-research.md`](skills/jhf-kr-patch/references/skill-and-tool-research.md), [`engine-triage-and-profile.md`](skills/jhf-kr-patch/references/engine-triage-and-profile.md) |
| 3A. 정적 분석·추출 | [`ghidra-and-abi-analysis.md`](skills/jhf-kr-patch/references/ghidra-and-abi-analysis.md), [`container-and-repack-analysis.md`](skills/jhf-kr-patch/references/container-and-repack-analysis.md) |
| 3B. 런타임 분석(위임) | [`surface-and-runtime-ownership.md`](skills/jhf-kr-patch/references/surface-and-runtime-ownership.md) |
| 3·6. 인코딩·폰트 | [`encoding-and-font-analysis.md`](skills/jhf-kr-patch/references/encoding-and-font-analysis.md) |
| 4·5. 캐논·워크북·번역·CLI | [`canon-and-translation-quality.md`](skills/jhf-kr-patch/references/canon-and-translation-quality.md), [`workbook-and-promotion.md`](skills/jhf-kr-patch/references/workbook-and-promotion.md), [`pipeline-architecture.md`](skills/jhf-kr-patch/references/pipeline-architecture.md), [`report-contracts.md`](skills/jhf-kr-patch/references/report-contracts.md) |
| 6. 적용·빌드·런처·훅 | [`launcher-and-runtime-hook.md`](skills/jhf-kr-patch/references/launcher-and-runtime-hook.md), [`build-deploy-and-verify.md`](skills/jhf-kr-patch/references/build-deploy-and-verify.md) |
| 7. 안정화 | [`troubleshooting-and-repair.md`](skills/jhf-kr-patch/references/troubleshooting-and-repair.md) |
| 8. 릴리즈·인계 | [`release-and-handoff.md`](skills/jhf-kr-patch/references/release-and-handoff.md) |

## 유의사항

- 이 저장소는 게임 실행 파일, 원본 게임 리소스, 세이브 데이터, 특정 타이틀의 오프셋이나 키를 포함하지 않습니다.
- DRM 우회나 수정 실행 파일 전체 교체 배포를 다루지 않습니다.
- 저장소 문서와 스크립트, 생성되는 JSON 리포트에는 호스트 절대경로, 사용자 경로, 개인정보, 자격 증명을 기록하지 않습니다. 모든 경로는 논리 루트(`dev`, `game`, `artifact`, `backup`, `deploy` 등)와 루트 상대 POSIX 경로로 관리합니다.
- 스캐너가 출력하는 `runtime_target_candidates`는 참고 후보이며 실행 대상을 자동 확정하지 않습니다.

## 개발과 기여

저장소 구조, 경로 누수 차단 규칙, 훅과 검증기 상세 기준은 [기여 안내](CONTRIBUTING.md)에서 확인할 수 있습니다. 버전별 변경 사항은 [변경 이력](CHANGELOG.md)에 기록합니다.

커밋 전 로컬 무결성 검사는 아래 명령으로 실행합니다.

```text
pre-commit install
python -X utf8 scripts/validate_skill_repo.py --strict-tracked
```

Codex 플러그인 메타데이터는 `.codex-plugin/plugin.json`을, Claude Code 호환 메타데이터는 `.claude-plugin/`을 사용합니다.

## 문의 및 라이선스

버그 제보와 개선 제안은 [GitHub Issues](https://github.com/Team-JHF-Patch/jhf-kr-patch-skill/issues)로 받습니다.

이 저장소는 [MIT 라이선스](LICENSE)를 따릅니다. 외부 도구 라이선스, 상표, 저작물 및 DRM 경계에 관한 고지는 [NOTICE](NOTICE)에서 확인할 수 있습니다.

[release-shield]: https://img.shields.io/github/v/release/Team-JHF-Patch/jhf-kr-patch-skill?style=flat-square&color=5B5BD6
[release-url]: https://github.com/Team-JHF-Patch/jhf-kr-patch-skill/releases
[compat-shield]: https://img.shields.io/badge/Claude_Code_%C2%B7_Codex-Agent_Skill-1F2937?style=flat-square
[repo-url]: https://github.com/Team-JHF-Patch/jhf-kr-patch-skill
[license-shield]: https://img.shields.io/badge/license-MIT-blue?style=flat-square
[license-url]: LICENSE
