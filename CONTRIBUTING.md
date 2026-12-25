# Contributing

이 레포는 PC/레거시 게임 한국어 패치 작업 방식을 정리한 Agent Skill입니다.
실제 게임 원본, 추출 asset, live binary, save data, private log, 민감정보,
개인정보, 내부 전용 정책은 추가하지 않습니다.

## 경로 비의존 및 민감정보 차단 규칙 (필수)

- 저장소 안의 모든 문서·스크립트·매니페스트·테스트에는 호스트 절대경로,
  드라이브 문자, UNC 경로, OS 환경변수 설치 경로, 레지스트리 루트 하이브,
  사설망 도메인, 개인 계정·이메일·시크릿/토큰, 내부 전용 저장소·정책 정보를
  하드코딩하지 않습니다.
- 경로 예시는 논리 루트(`dev_root`, `game_root`, `artifact_dir`,
  `backup_root`, `deploy_target`, 선택 `save_root`/`temp_root`)와
  검증된 루트 상대 POSIX `rel_path`만 사용합니다.
- 특정 타이틀 실측값·바이너리명·포맷 식별자·오프셋은 저장소 절차에 넣지
  않고 범용 원칙으로 일반화합니다.
- 스크립트 코드 주석·예외·오류 코드는 영문(English, `why` 중심 주석 및
  `ERR_<DOMAIN>_<REASON>` 표준 코드)으로 작성합니다.

## 문서 추가·변경 기준

- 새 문서는 타이틀을 넘어 반복 검증된 절차일 때만 추가합니다(`engine-triage-and-profile.md` 승격 기준).
- 타이틀별 수치, offset, hash, key table은 해당 게임 저장소 notes에 둡니다.
- `SKILL.md`(3개 스킬 모두)는 경량 진입점(`<= 8,192B`)으로 유지하고, 상세 절차는
  `skills/jhf-kr-patch/references/`의 16개 reference에 둡니다.
- reference 목록이 바뀌면 `SKILL.md`, `README.md`, 매니페스트 3종, `scripts/validate_skill_repo.py`(`EXPECTED_REF_COUNT`), `CHANGELOG.md`를 함께
  갱신합니다(자동 검사는 3스킬 크기·링크·`README.md` 목록, 수동 동기화는 `CHANGELOG.md`·버전 표기).

## 검증 및 훅 설치

```text
pre-commit install
python scripts/validate_skill_repo.py
```

`pre-commit install`은 `.pre-commit-config.yaml`의 `default_install_hook_types`에
따라 `pre-commit`(`validate_skill_repo.py` 포함)과 `commit-msg`(`check_commit_msg.py`)
훅을 함께 설치합니다. 검증기는 경로 누수·시크릿/토큰·이메일·로컬 비추적 커스텀 차단 패턴(선택)
(원문·이스케이프·디코드 JSON)과 내장 self-test, EOF 개행, 필수 스킬 3종 및
frontmatter/`openai.yaml` 구조, `SKILL.md` 크기 상한, 상대 링크·고아·`README.md`
목록 일치, 매니페스트 3종 정체성을 fail-closed로 확인합니다.
