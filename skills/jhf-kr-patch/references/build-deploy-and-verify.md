# Build Deploy And Verify

## 목적

승격된 정본 레지스트리에서 Stage 2 봉인 아티팩트를 생성한다. 개발 작업장과 실제 게임 설치 폴더를 오염시키지 않는 비공개 격리 테스트 배포 readback 4종과 회귀 매트릭스 8축 통과 절차를 정의한다.

## Stage 2 봉인 빌드

- `build`는 승격된 정본 레지스트리만 입력으로 받으며 후보 루트를 직접 소비하지 않는다(`pipeline-architecture.md`).
- L0~L3 레이어 캐시를 활용하고 전체 재생성 시 `--no-cache`로 우회한다.
- 산출물은 64자리 해시 `artifact_id`와 `build_id`로 식별한다. 루트 상대 경로만 기록한 `build_plan.json`과 빌드 당시 Git `HEAD` 및 dirty 여부를 담은 `source_provenance.json`을 함께 봉인한다.
- 빌드, 스테이징, 패키징 산출물 내 호스트 경로 유입 `0`건 검사를 실행한다(`workspace-and-path-contract.md`; 바이너리는 `launcher-and-runtime-hook.md` ASCII/UTF-16LE 스캔 포함).

## 기본 빌드·적용·증명 순서

1. 공식 빈 워크북 no-op gate (`0 candidates / 0 errors`).
2. 인코딩·인코딩별 종단/메타데이터 예산·글리프 레지스트리·금지 구두점 budget gate.
3. 매니페스트 및 `(rel_path, entry_id, data_offset, span)` dedupe / 부분 중첩 차단 gate.
4. Stage 2 봉인 아티팩트 생성 및 재디코드 내용·비변경 영역 보존 검증.
5. `<game_root>` 외부 stage apply/restore 해시 일치 검증.
6. 명시 플래그 없는 `<game_root>` 변이 거부(guarded live refusal) 확인.
7. 선택: 아래 비공개 격리 테스트 배포 readback 4종.
8. 사용자 승인 하의 `<game_root>` 백업·적용·기동·복원(`human live gate`).
9. `runtime_memory` -> `same-run L4 visible` 관측 및 회귀 매트릭스 확인.

## 비공개 격리 테스트 배포 패턴

> 예외 경계: 이 패턴은 원본 게임 사본을 **소유자 본인만 접근하는 비공개 테스트 타깃**에 올려 검증하는 경우에 한한다(`workspace-and-path-contract.md`의 원본 자산 외부 공유·재배포 금지 원칙 유지).

필수 결속 입력: `source commit`, 64자리 `artifact_id`, 번들 채널(`candidate` | `dev`), 실제 배포 대상 `<deploy_target>/<title>/<version>`, 검증용 `<artifact_dir>`.

1. 로컬 임시 NTFS 스테이징 폴더(`<temp_root>` 하위)에 게임 순정 사본을 준비하고 런처 `apply`로 봉인 아티팩트를 적용한다(산출물 내 호스트 경로 유입 `0`건 확인).
2. 버전별 신규 하위 폴더(`<deploy_target>/<title>/<version>`)에만 복사한다.
   - 기존 버전을 지울 수 있는 미러나 덮어쓰기 동기화 옵션(예: `/MIR`, `/PURGE`, `--delete`)은 금지한다.
   - 복사 도구의 정상/실패 종료 코드를 구분해 검증한다(예: `robocopy` `0~7` 정상, `>=8` 실패).
3. readback 검증 4종:
   - 배포 경로 대상 `status --artifact <artifact_id>` 실행: 전수 `patched`, `issue_count=0`
   - 핵심 실행/데이터 파일 SHA-256 일치 확인
   - 패키지 `checksums.sha256` 전수 일치 확인. 단, 프로젝트 계약이 `dev` 채널에 한해 payload 체크섬 번들을 생략해도 `status --artifact <artifact_id>`, 핵심 파일 SHA-256 대조, 별도 배포 증거는 생략하지 않는다.
   - 기존 배포 버전 무변경 확인
4. **정리 단계**: 위 readback 4종이 모두 통과한 뒤에만 삭제 대상이 `<temp_root>` 하위임을 확인하고 로컬 임시 스테이징 폴더를 정리한다. 실패 시에는 원인 비교를 위해 보존한다.
5. `verify-package`, 격리 배포 readback, 대화형 `RUNTIME_SMOKE`, same-run L4 visible은 서로 다른 증거층이다. 하위를 상위로 승격하지 않는다.

### 자동화 및 격리 환경 L4 QA 경계

- **조기 종료 fail-closed**: 자동 크롤러나 스크립트 QA에서 스텝 상한(hard cap) 도달이나 반복 프레임 가드 조기 종료를 `PASS`/`completed`로 승격하지 않는다. `complete=false`와 `incomplete_reasons`로 fail-closed 기록한다.
- **비침습 캡처 우선**: 구형 Direct3D9 게임에서 고속 `PrintWindow` 반복 캡처가 `Present`와 경합해 깜빡임이나 프레임 누락을 유발하면 백버퍼 직접 캡처 같은 비침습 방식을 사용한다.
- **비대화형 세션 분리**: OS 창 열거(`EnumWindows` 등)가 실패하는 비대화형 셸이나 샌드박스 데스크톱에서는 GUI/런처 E2E를 대화형 데스크톱 세션으로 분리 실행하고 보고한다.

## 회귀 매트릭스 8축

| 축 | 확인 내용 |
| --- | --- |
| `affected surface` | 수정한 대사·UI·메뉴·월드맵·전투·시스템 메시지 |
| `adjacent records` | 같은 테이블/아카이브 앞뒤 행, 동일 화자·명령군 |
| `load route` | 새 게임, 구 세이브, 맵/전투 전환, 메뉴 오픈 |
| `storage neighbor` | 같은 아카이브 엔트리, 압축 청크, 폰트/비트맵 페이지 |
| `runtime state` | fresh 세이브 vs 구 세이브(save residue), 캐시 초기화 vs 유지 |
| `restore route` | apply -> restore -> 재실행 및 원본 해시 일치 |
| `playthrough path` (`RUNTIME_SMOKE`) | 최소 경로(시작 -> 첫 대화 -> 메뉴 -> 전투 1회 -> 저장/불러오기) 통과 + same-run L4 관측 |
| `text overflow` | 한글 어절 wrap, 수동 개행 제어코드, 텍스트박스 오버플로우 시각 확인 |

결과는 `<artifact_dir>/reports/<title>_regression_matrix.json`에 루트 상대 경로로 기록하고, 누락 축은 사유와 human gate를 명시한다.

## 금지

- 비공개 소유자 전용 경계를 넘는 원본 게임 사본 공유나 재배포, 기존 버전 덮어쓰기(`/MIR`, `/PURGE`)를 금지한다.
- readback 실패 상태에서 비교 원본 스테이징을 삭제하거나 `<temp_root>` 외부 경로를 정리 대상으로 지정하지 않는다.
- `build`, `verify-package`, readback 통과를 L4 visible 완료로 승격하지 않는다.

## 다음 단계

- **실패 시 단일 변수 안정화, 6단 복구 proof 기준표** -> `troubleshooting-and-repair.md`
- **Stage 5T-7P 릴리즈, 유지보수, 핸드오프** -> `release-and-handoff.md`
