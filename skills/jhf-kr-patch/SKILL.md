---
name: jhf-kr-patch
description: >-
  PC 및 레거시 게임 한국어 패치를 시작하거나 분석, 번역, 빌드, 배포, 릴리즈의
  다음 단계를 정할 때 사용한다.
---

# JHF Korean Patch

PC와 레거시 게임 한국어 패치의 8단계 E2E 파이프라인 진입점이다.

## 역할과 경계

1. **단계 가이드**: `jhf-kr-patch-guide`로 인터뷰, 결정 문서화, 스캐폴딩을 진행한다.
2. **단독 감지**: `game-engine-structure-scan`으로 엔진, 압축, 패커, 바이너리 구조를 read-only로 감지한다.
3. **외부 OSS 1차 해제**: `oss_unpack_candidates`는 `game-engine-deep-research`로 외부 OSS 1차 언팩과 추출 trial을 시도한다.
4. **Ghidra 및 런타임 스캐폴딩**: 미해결 구조는 `ghidra_seed_hints` 기반의 정적 분석과 런타임 일반론만 지원한다.
5. **파이프라인 진입**: Stage 0~7P 부트스트랩을 연결한다. 심층 역공학, 커스텀 파서, 훅 구현은 모델과 사용자의 선택 및 프로젝트 local tooling에 위임한다.

## 경로 비의존 규칙

- 호스트 절대경로, 드라이브 문자, UNC, OS 설치 환경변수, 레지스트리 루트 하이브를 하드코딩하지 않는다.
- 루트(`dev_root`, `game_root`, `artifact_dir`, `backup_root`, `deploy_target`, 선택 `save_root`, `temp_root`)는 인자, 환경변수, 비추적 설정으로 주입하고, 저장 경로는 `(root_kind, rel_path)`만 사용한다.
- `rel_path`는 `/` 구분 상대 경로만 허용한다(이탈 시 `ERR_PATH_ESCAPE`). 탐색 전용 junction이나 symlink는 스캔, Git, `cwd`, 복사 및 삭제 소스로 사용하지 않는다.

## 분석 단계 7대 실행 원칙

1. **Data-Before-Code**: 코드보다 L0 고정 데이터, 세이브 잔류, `source_lock` 해시를 먼저 확인한다.
2. **Loaded-Module 기준**: 언팩본은 정적 참고 전용이다. 패킹본의 negative xref로 부재를 단정하지 않으며, 훅 검증은 실제 로드 모듈 메모리(메인 EXE 또는 대상 DLL과 span) 기준으로 수행한다.
3. **알고리즘 vs 인스턴스**: 알고리즘 가족만 가설로 참고하고 키 VA, 청크 변종, 함수 주소는 로컬에서 재증명한다.
4. **ABI 교차검증**: 아키텍처, 컴파일러, ABI를 확정한 뒤 역어셈블리로 호출 규약을 검증한다.
5. **래퍼 분리와 Growth**: wrapper와 inner 오프셋을 분리한다. 소유권, SSO, 할당/해제 쌍, self-alias, 실패 원자성, 수명, 런타임 검증 전에는 growth를 금지한다.
6. **Caller 소유권과 UI Callsite**: 공유 getter나 sink 직결 훅을 피하고 caller xref와 UI callsite를 역추적한다.
7. **컨테이너 선행 검증**: 100% read-only 디코드, no-op round-trip, 물리 구간 중첩 차단을 먼저 통과한다.

## 기본 8단계 파이프라인 및 Stage 대응

```text
1. 환경·경로·안전 -> 2. 리서치·트리아지 -> 3. Ghidra/ABI·컨테이너·표면 분석
-> 4. CLI·리포트 -> 5. 워크북·캐논·승격 -> 6. 폰트·런처·훅
-> 7. 봉인 빌드·격리 배포·안정화 -> 8. 릴리즈·L4 proof·핸드오프
```

- `Phase 1~3`: 사전 분석 및 PoC(pre-Stage)
- `Phase 4`: CLI 및 리포트(Stage 0 기반)
- `Phase 5`: 워크북 및 승격(Stage 1)
- `Phase 6`: 폰트, 런처, 훅(Stage 2~3 구성요소)
- `Phase 7`: 빌드, 적용, 격리 배포(Stage 2~4)
- `Phase 8`: 원격 릴리즈 및 인계(Stage 5T~7P)

## reference 라우팅 표 (16개 전수 연결)

| 페이즈 | 핵심 범위 | 읽을 문서 |
| --- | --- | --- |
| 1. 환경·안전 | 루트 분리, `rel_path`, readiness, 순정 봉인 순서, 하네스/셸 규약, commit 금지 | `references/workspace-and-path-contract.md` |
| 1. 환경·안전 | L0~L4 진단, `confidence` enum, 실패 enum, `exact bytes`, DRM/동의 게이트 | `references/evidence-and-safety-gates.md` |
| 2. 리서치·트리아지 | 외부 스킬/도구 출처 및 커밋 SHA 사전 감사, 로컬 고정 | `references/skill-and-tool-research.md` |
| 2. 리서치·트리아지 | 판별 트리(`unknown` 포함), Data-Before-Code, 선례 격리, 프로필 | `references/engine-triage-and-profile.md` |
| 3. 기술분석 | Ghidra Headless, 아키텍처별 ABI 교차검증, 래퍼/Growth, caller 소유권 | `references/ghidra-and-abi-analysis.md` |
| 3. 기술분석 | 다단 컨테이너, 100% decode/round-trip, 좌표별 dedupe, 중첩 차단, 재디코드 | `references/container-and-repack-analysis.md` |
| 3. 기술분석 | 표면 분류, UI callsite 역추적, 세이브 잔류, 트레이서 충돌 회피, PoC 사다리 | `references/surface-and-runtime-ownership.md` |
| 3·6. 인코딩·폰트 | 인코딩별 종단, 슬롯 예산, provenance, `glyph_registry` 시딩, 잔상/DPI | `references/encoding-and-font-analysis.md` |
| 4. 파이프라인 | 부트스트랩, 패치 CLI vs 전용 guard, Stage 0~7P, clean-trunk, worktree 계약 | `references/pipeline-architecture.md` |
| 4. 파이프라인 | 공통 JSON 스키마(Phase 1~8 포함), 봉인 매니페스트 계약 | `references/report-contracts.md` |
| 5. 워크북·캐논 | 스키마, 제어코드, 원자적 IO vs 다중 승격 일관성, 0-diff, `review-contract` | `references/workbook-and-promotion.md` |
| 5. 워크북·캐논 | 캐논 정본 단일화, `approved` 3조건, 사람 검수 필수 `reviewed` 승격 | `references/canon-and-translation-quality.md` |
| 6. 런처·훅 | Roslyn `/deterministic`, `/pathmap`, 탐지 우선순위, 소유권 `restore`, 훅 최소 조건 | `references/launcher-and-runtime-hook.md` |
| 7. 빌드·배포 | Stage 2 봉인 빌드, `artifact_id`/채널, 비공개 격리 배포, 회귀 8축 | `references/build-deploy-and-verify.md` |
| 7. 안정화 | 단일 변수 보수 루프, 6단 복구 proof 기준표, 실전 함정 사전 | `references/troubleshooting-and-repair.md` |
| 8. 릴리즈·인계 | Stage 5T->7P(단일/이중 저장소), `A1~E5`, Gate 1·2, claim, 핸드오프 | `references/release-and-handoff.md` |

복합 proof는 `templates/evidence-packet.md`, 단계·결정 로그는 `templates/guide-state.md`를 복사해 `tooling/notes/`에 작성한다.

## 호출 시 동작 방식

신규 착수·단계 가이드·결정 문서화는 `jhf-kr-patch-guide`로 라우팅하고, 단일 기술 작업은 아래 순서를 따른다. 엔진 미식별 게임은 `game-engine-structure-scan`을 먼저 실행한다. 후속 분기는 리포트의 `recommended_next_step` 단일 정본을 따르며, 웹 리서치, 도구 설치, 실행 동의는 서로 분리한다.

1. **현재 truth 확인**: `session_boot.md`, `tooling/notes/<title>_master_status.md`, `source_lock`이 있으면 먼저 확인한다. 없으면 신규 착수로 진행한다.
2. **페이즈 분류**: 요청에 맞는 1~2개 페이즈를 고른다.
3. **필수 문서 실제 열람**: 라우팅 표에서 고른 reference를 직접 열어 읽는다. 제목이나 표 요약만으로 다음 단계를 판단하지 않는다.
   - `<game_root>` 변경, 외부 도구 설치/실행, 프록시 DLL/훅/인젝션, 외부 전송/네트워크 리서치, 격리 배포, 원격 태그/릴리즈가 걸린 작업은 `references/evidence-and-safety-gates.md`도 반드시 먼저 읽어 확인한다.
4. **단일 산출물 및 게이트 판정**: 한 번에 하나의 변수와 artifact만 다룬다. 최고 완료 proof layer와 미실행 단계를 분리해 보고한다.

## 금지 및 주의

- `<game_root>` 변경은 사용자 명시 동의 후에만 수행한다.
- DRM 우회, crack, 수정된 실행파일 전체 교체 배포는 동의 여부와 무관하게 거부한다.
- 정적 참고 바이너리를 런타임이나 배포 타깃으로 바꾸지 않는다.
- `exact bytes are law`와 정적 offset≠runtime proof: `references/evidence-and-safety-gates.md`.
- commit/배포 금지 자산과 경로 계약: `references/workspace-and-path-contract.md`.
- release claim과 `A1~E5` 정본: `references/release-and-handoff.md`.
