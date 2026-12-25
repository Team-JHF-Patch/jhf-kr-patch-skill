# 기여 안내

JHF KR Patch Skill의 버그 수정, 문서 개선, 시그니처 보강, 기능 제안은 이슈와 PR로 진행합니다. 처음 참여한다면 아래 순서로 환경을 준비하고 변경을 제안합니다.

## 변경할 내용을 먼저 정합니다

버그 이슈에는 재현 방법, 기대한 동작, 실제 동작을 적습니다. 기능 제안이나 시그니처 추가에는 대상 범위와 검증 가능한 근거를 설명합니다. 구조 변경이나 새 레퍼런스 추가는 작업하기 전에 이슈에서 범위를 먼저 합의합니다.

하나의 PR은 하나의 결함이나 개선만 다룹니다. 관련 없는 정리는 별도 PR로 나눕니다. 이슈, 댓글, 스크린샷에는 게임 원본 파일, 개인 경로, 이메일 주소, 토큰이나 인증 정보를 포함하지 않습니다.

## 저장소와 작업 브랜치를 준비합니다

저장소를 자신의 계정으로 fork한 뒤 로컬에 복제하고 원본 저장소를 `upstream`으로 연결합니다. `<your-account>`는 자신의 GitHub 계정으로 바꿉니다.

```sh
git clone https://github.com/<your-account>/jhf-kr-patch-skill.git
cd jhf-kr-patch-skill
git remote add upstream https://github.com/Team-JHF-Patch/jhf-kr-patch-skill.git
git fetch upstream
```

작업마다 별도 브랜치를 만듭니다. `<type>`은 커밋 타입(`feat`, `fix`, `docs`, `refactor`, `test`, `chore` 등)을 쓰고 `<short-slug>`는 변경 내용을 짧게 적습니다.

```sh
git switch -c <type>/<short-slug> upstream/main
```

저장소 쓰기 권한이 있다면 원본 저장소를 직접 복제하고 `upstream/main` 대신 `origin/main`에서 브랜치를 분기합니다. 직접 쓰기 권한이 있더라도 변경 사항은 PR로 검토합니다.

## 수정 기준

### 포함할 수 없는 항목

- 게임 실행 파일, 원본 게임 리소스, 추출 자산, 세이브 데이터, 비공개 실행 로그
- 호스트 절대경로, 드라이브 문자, UNC 경로, OS 환경변수 설치 경로, 레지스트리 루트 하이브, 사설망 도메인, 사설 IP 주소
- 개인 계정명, 이메일 주소, API 키, 토큰, 인증 정보, 특정 조직이나 개인 환경 전용 정책
- 특정 상용 타이틀의 메모리 오프셋, 복호화 키, 고유 바이너리 실측값

### 경로와 문서 규칙

- 문서, 스크립트, 매니페스트, 테스트의 모든 경로 예시는 논리 루트(`dev`, `game`, `artifact`, `backup`, `deploy`, 선택 `save`/`temp`)와 검증된 루트 상대 POSIX 경로만 사용합니다.
- 새 절차 문서는 여러 타이틀에서 반복 검증된 일반 원칙일 때만 추가합니다(`engine-triage-and-profile.md` 승격 기준). 타이틀별 수치, 오프셋, 해시, 키 테이블은 각 게임 프로젝트 저장소에 둡니다.
- 6개 스킬의 `SKILL.md`는 `8,192B` 이하로 유지하고, 상세 절차는 `skills/jhf-kr-patch/references/` 아래 16개 문서에 배치합니다.
- 레퍼런스 목록이 바뀌면 `SKILL.md`, `README.md`, `scripts/validate_skill_repo.py`, `CHANGELOG.md`와 매니페스트 3종을 함께 갱신합니다. 대상 매니페스트는 `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.codex-plugin/plugin.json`입니다.
- 문서·이슈·PR 본문은 한국어 합니다체로 문제, 변경 내용, 검증 근거를 직접 서술합니다. 실행하지 않은 검증이나 과거 결과를 이번 변경의 통과 근거로 적지 않습니다.

### 스크립트 규칙

- 동봉 스크립트 2종과 저장소 스크립트는 Python 표준 라이브러리만 사용하며 외부 패키지를 추가하지 않습니다. 대상 동봉 스크립트는 `skills/game-engine-structure-scan/scripts/scan_game_structure.py`와 `skills/jhf-kr-patch-guide/scripts/inspect_patch_state.py`입니다.
- 코드 주석, 예외 메시지, 오류 코드는 영문으로 작성합니다. 주석은 코드 동작을 되풀이하지 않고 의도와 제약(`why`)만 적으며, 오류 코드는 `ERR_<DOMAIN>_<REASON>` 형식을 따릅니다.
- 스캐너의 시그니처나 판정 규칙, 상태 점검기의 파싱이나 판정 규칙을 바꾸면 결정적 합성 픽스처를 해당 스크립트의 `--self-test`에 함께 추가합니다.

## 실행하고 검사합니다

저장소 루트에서 훅을 설치하고 검증기를 실행합니다. Python 3.11 이상을 권장합니다.

```sh
pre-commit install
python -X utf8 scripts/validate_skill_repo.py --strict-tracked
python -X utf8 -O skills/game-engine-structure-scan/scripts/scan_game_structure.py --self-test
python -X utf8 -O skills/jhf-kr-patch-guide/scripts/inspect_patch_state.py --self-test
```

`pre-commit install`은 `.pre-commit-config.yaml`에 따라 두 훅을 함께 등록합니다. `pre-commit`은 `scripts/validate_skill_repo.py --strict-tracked`를, `commit-msg`는 `scripts/check_commit_msg.py`를 실행합니다.

검증기는 다음 항목을 확인합니다.

- 경로, 시크릿, 이메일, 사설 IP 누수와 선택적 로컬 비추적 차단 패턴(`.jhf-kr-patch/extra_leak_patterns.txt`)
- EOF 개행과 마크다운 GFM 렌더링 안전성(단일 틸드 취소선, 구두점 인접 강조 깨짐)
- 6개 스킬의 frontmatter, `openai.yaml`, `SKILL.md` 크기 상한
- 상대 링크, 고아 파일, `README.md` 16개 레퍼런스 목록 일치, 매니페스트 3종 정체성
- 격리 및 최적화 모드로 실행한 동봉 스크립트 2종의 `--self-test`

매니페스트나 스킬 구조를 바꿨다면 로컬에 해당 도구가 있을 때 아래 호환성 검사도 함께 실행합니다.

```sh
claude plugin validate .
```

## PR을 보냅니다

이번 작업에서 수정한 파일만 명시적으로 스테이징합니다. `git add .`나 `git add -A`는 범위 밖 파일이 섞일 수 있으므로 사용하지 않습니다.

```sh
git add <changed-file>
git commit -m "docs(readme): 설치 안내 오타 수정"
git push -u origin <type>/<short-slug>
```

커밋 제목은 `scripts/check_commit_msg.py` 규약인 Conventional Commits 형식을 따릅니다.

- 형식: `<type>[(<scope>)][!]: <설명>`
- 허용 타입: `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `perf`, `build`, `ci`, `style`, `revert`
- 스코프: 선택 사항이며 ASCII 영숫자와 `. _ / -`만 허용합니다.

원본 저장소의 `main`을 대상으로 PR을 열고 아래 항목을 적습니다.

- 해결하는 문제와 변경 후 동작
- 관련 이슈와 변경 범위
- 실제로 실행한 검사와 결과
- 아직 확인하지 못한 사항이나 남은 제약

## 라이선스 및 기여 동의

이 저장소는 [MIT 라이선스](LICENSE)를 따릅니다. 외부 도구 라이선스, 상표, 저작물 및 DRM 경계에 관한 고지는 [NOTICE](NOTICE)에 정리되어 있습니다.

이 저장소에 PR이나 패치를 제출하면 해당 기여물이 본 저장소의 [MIT 라이선스](LICENSE) 조건으로 배포되는 데 동의하고, 제출한 내용에 대해 정당한 기여 권한이 있음을 확인한 것으로 간주합니다.
