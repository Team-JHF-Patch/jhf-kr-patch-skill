# JHF Korean Patch Skill 개요

반복적인 실전 경험을 바탕으로 정리한 PC/레거시 게임 한국어 패치
**경로 비의존 아키텍처**, **16개 reference**, **일반화된 분석 원칙**으로
재구성한 **v0.3.0** Agent Skill 저장소입니다.

절차와 계약에 특정 타이틀의 오프셋·키·주소·경로·실측값과 개인·환경 종속 정보를 포함하지 않으며, 모든 규칙은 타이틀 독립적인 원칙과 검증 절차로
구성했습니다.

## 핵심 설계 원칙

- **경로 비의존**: 스킬 저장소와 대상 프로젝트 모두 드라이브 문자, 호스트
  절대경로, UNC, OS 환경변수 설치 경로, 레지스트리 루트 하이브를 하드코딩하지
  않습니다. 모든 루트는 인자·환경변수·비추적 설정으로 주입받고 저장 경로는
  `root_kind` + 검증된 루트 상대 POSIX `rel_path`만 기록합니다.
- **경량 라우터 & 스캐폴딩·위임 경계**: 중복 라우터를 걷어내고 8단계 파이프라인에 맞춰 **16개 reference**로 분류·통합했습니다. 단독 결정적 감지와 외부 OSS 1차 해제 trial, Ghidra·런타임 일반론 스캐폴딩까지만 제공하고 심층 역공학·커스텀 파서/훅 구현은 모델·사용자 선택 및 프로젝트 local tooling에 맡깁니다.
- **다작품 분석 경험 압축**: Data-Before-Code(L0 반영 전 우선),
  로드 모듈 메모리 기준, 알고리즘 vs 인스턴스 분리, 아키텍처별 ABI 교차검증,
  문자열 래퍼 오프셋·선행 상태/5단계 Growth 게이트(런타임 검증 필수),
  caller 소유권 및 UI callsite 역추적, 다단 컨테이너 좌표별 dedupe·부분 중첩
  차단·재디코드 내용 검증, 인코딩별 종단·슬롯 바이트 예산과 글리프 provenance,
  인라인 훅 최소 안전 조건(호출 규약·반환값 보존), 세이브 독립 패키지 공존,
  사람 검수 기반 `reviewed` 승격 및 단일/이중 저장소 분기 `A1~E5` 릴리즈 결속을
  절차에 내장했습니다.

## 포함된 스킬

| 스킬 | 용도 |
| --- | --- |
| `jhf-kr-patch` | 메인 진입점. 경로 비의존 규칙, 분석 7대 원칙, 16개 reference 라우팅, 필수 안전 열람 규칙을 안내합니다. |
| `game-engine-structure-scan` | 동봉 결정적 read-only 스캐너(`<skill_dir>/scripts/scan_game_structure.py`)로 `<game_root>`의 PE·Authenticode 분리·오버레이·엔트로피·DOS/Win32 패커·기성·레트로 엔진 30종/미들웨어 5종·확장자 없는 바이너리·임베디드 압축을 감지하고 `coverage`, `runtime_target_candidates`, `protector_signals`, `oss_unpack_candidates`, `unmapped_known_formats`, `ghidra_seed_hints`를 생성합니다. |
| `game-engine-deep-research` | 감지된 기성·레트로 엔진(`known_engine`) 또는 실행 가능 역할(`extract`/`repack`/`static_unpack_only`)의 알려진 압축·패커·미들웨어(`oss_unpack_candidates >= 1`, `protector_signals` 제외)에 대해 사전 감사·동의 하에 외부 OSS 1차 언팩/추출 trial을 수행하고, 미해결 구조는 Ghidra 흐름으로 넘깁니다. |

## 16개 Reference 구성 (8단계 E2E)

| 페이즈 | reference |
| --- | --- |
| 1. 환경·안전 | `workspace-and-path-contract.md`, `evidence-and-safety-gates.md` |
| 2. 리서치·트리아지 | `skill-and-tool-research.md`, `engine-triage-and-profile.md` |
| 3. 기술분석 | `ghidra-and-abi-analysis.md`, `container-and-repack-analysis.md`, `surface-and-runtime-ownership.md` |
| 3·6. 인코딩·폰트 | `encoding-and-font-analysis.md` |
| 4. 파이프라인 | `pipeline-architecture.md`, `report-contracts.md` |
| 5. 워크북·캐논 | `workbook-and-promotion.md`, `canon-and-translation-quality.md` |
| 6. 런처·훅 | `launcher-and-runtime-hook.md` |
| 7. 빌드·배포·안정화 | `build-deploy-and-verify.md`, `troubleshooting-and-repair.md` |
| 8. 릴리즈·인계 | `release-and-handoff.md` |

## 필요 시 프로젝트별로 설치하는 방법 (온디맨드 설치 가이드)

모든 프로젝트 전역 프롬프트에 상시 적재하지 않고, **새 한국어 패치 프로젝트를
시작할 때만 선택적으로 설치**합니다.

- **Claude Code 마켓플레이스 1단계 설치** (2.1.275 이상):

```text
/plugin install jhf-kr-patch --marketplace Team-JHF-Patch/jhf-kr-patch-skill
```

- **Codex 및 `.agents/skills/` 규약 하네스**: `https://github.com/Team-JHF-Patch/jhf-kr-patch-skill` 저장소를 사용하되, 외부 출처 커밋 SHA를 읽기 전용으로 사전 감사한 뒤 프로젝트 로컬에 고정합니다.

1. **프로젝트 로컬 스킬 배치**: Codex 등 `.agents/skills/` 규약을 지원하는 에이전트 하네스는 프로젝트 로컬 `.agents/skills/`에 고정하고(기타 하네스는 해당 하네스의 로컬 스킬 경로 규약을 따름), 외부 출처는
   커밋 SHA 읽기 전용 사전 감사 후 `skills-lock.json`에 기록합니다.
2. **Claude Code 로컬 마켓플레이스 토글**: 해당 프로젝트 작업 세션에서만
   `enabledPlugins`의 `jhf-kr-patch@jhf-kr-patch`를 `true`로 켜고, 평소에는
   `false`로 내려 컨텍스트 예산을 아낍니다.
3. **안착 후 경량화**: 프로젝트 정본 파이프라인(`pipeline.md`,
   `suite_manifest.json`)과 `AGENTS.md` 조건부 라우팅이 자리 잡으면 온보딩 기간에
   예외적으로 둔 라우터 스킬은 프로젝트에서 제거합니다.

## 구조 및 자체 검증

```text
.codex-plugin/
  plugin.json
.claude-plugin/
  plugin.json
  marketplace.json
scripts/
  check_commit_msg.py
  validate_skill_repo.py
skills/
  game-engine-structure-scan/
    scripts/
      scan_game_structure.py
  game-engine-deep-research/
  jhf-kr-patch/
    SKILL.md
    references/            # 16개 reference (고아 0건)
    templates/
      evidence-packet.md
```

```text
pre-commit install
python scripts/validate_skill_repo.py
```

`scripts/validate_skill_repo.py`는 Git 추적/비무시 파일(상위 저장소 내 ignore 폴더 등에서는 `rglob` 폴백, 0건 스캔 실패 처리)을 대상으로
루트 경계 선검사, 경로/시크릿/이메일 및 선택적 로컬 비추적 패턴 누수 검사(원문·이스케이프 축약본·디코드된 JSON 문자열·유니코드 드라이브/UNC·RFC 1918 IPv4·`gh[pousr]_`/`sk-…` 토큰),
내장 양성/음성 self-test, 격리·최적화 모드(`-I -B -O`) 동봉 스캐너 `--self-test` 실행(선택 `--strict-tracked`로 필수 스캐너 Git 추적 강제, `pre-commit` 기본 활성), EOF 개행, 필수 스킬 3종 `SKILL.md` 크기 상한(`<= 8,192B`) 및 엄격한 frontmatter/`openai.yaml` 파싱,
상대 링크/동반 스킬 `../` 경로·`scripts/*.py` 참조 실제 해석, `README.md` reference 목록 일치, 매니페스트 3종 정체성(`v0.3.0`)을
fail-closed로 검사합니다. `.pre-commit-config.yaml`에 `pre-commit`·`commit-msg`
두 훅이 등록되어 있습니다(외부 훅은 커밋 SHA 고정).

탐지 범위: 유니코드 포함 드라이브 경로, UNC(`\\`, `//`, `smb://`, `file://`, JSON 이중 이스케이프),
Unix/Git Bash 절대경로, OS 환경변수/홈 경로, 레지스트리 루트 하이브, 플랫폼
고정 설치 하위경로, 사설망(RFC 1918·CGNAT)/Tailnet 호스트,
시크릿/토큰(`gh[pousr]_`, `github_pat_`, `sk-…`, `AKIA…`, PEM, Bearer), 이메일 주소,
선택적 로컬 비추적 차단 패턴(`.jhf-kr-patch/extra_leak_patterns.txt`, 한 줄에 정규식 1개·`#` 주석 허용).

## 배포 메모

- Codex 플러그인 검증은 `.codex-plugin/plugin.json`, Claude 호환은
  `.claude-plugin/`을 사용합니다.
- 게임별 extractor/hook 실행 코드는 각 게임 저장소의 local tooling에 둡니다.
