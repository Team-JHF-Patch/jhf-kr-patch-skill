# Surface And Runtime Ownership

## 목적

파일에서 추출한 문자열이 실제 게임 화면의 어느 소비자(callsite)로 흘러가는지 분리해 규명하고, 최소 위험 탐침(probe)과 런타임 추적(trace)으로 소유권을 증명한다. 런타임 대사 호출 구조 분석(Phase 3B)은 프로젝트별 차이가 크므로 스캐폴딩과 안전 불변식 제공 뒤 모델·사용자 판단과 프로젝트 local tooling에 위임한다.

## 텍스트 표면 분류 및 행 키 설계

모든 추출 행은 아래 축으로 분류해 `surface_type`과 런타임 참조 키를 분리한다.

- `surface_type`: `system`, `dialogue`, `ui`, `worldmap`, `newgame`, `font`, `asset`, `unknown`
- `source_kind`: 컨테이너·포맷 식별자(타이틀별 정의; 예: `archive`, `script`, `.rdata`, `font`, `bitmap`, `save`)
- `file_kind`: `csv`, `txt`, `binary`, `font`, `image`
- 키 보존: 물리 `line_no`와 런타임 인덱스(0-based/1-based 여부 명시; 예: `dialogue_id`, `actor_id`, `text_table_id`)가 다르면 **둘 다 별도 컬럼**으로 보존한다.

## 파일 레코드 존재 ≠ 실제 UI 소비자

정적 테이블의 특정 레코드(예: 스킬 테이블 record N)를 수정해 proof 문자열을 넣었는데도 실제 인게임 패널(예: 전투 공격 하위목록 hover 설명)에 안 보이는 사례가 흔하다.

- "파일에 존재한다"와 "목표 화면이 실제로 그 경로를 읽는다"를 엄격히 분리한다.
- proof 문자열이 미표시되면 번역을 계속 고치지 말고, **실제 UI 화면의 consumer/callsite에서 데이터 로더까지 역추적**해 매핑 불일치를 먼저 해소한다.
- UI ID 공간이 sparse한지, direct callsite와 vtable callsite가 섞여 있는지, 인자가 즉시 포인터/포맷 문자열/오브젝트 버퍼/`GetText` 반환값 중 무엇인지 구분한다.

## Save Residue & 오버레이 오염 분리

- 기존 세이브 슬롯은 이전 패치 상태의 문자열(이름, 직업, 지명 등)을 자체적으로 저장하고 있어, 패치 후에도 한·중·구버전 번역이 섞여 보일 수 있다.
- 상태창·로드 화면·전투 표시 혼재가 보이면 반드시 **fresh post-patch 세이브**와 **기존 세이브**를 분리해 판정한다.

## 런타임 탐침 우선순위 & 외부 트레이서 충돌 회피

관찰 우선순위(영향 범위가 좁은 곳 -> 넓은 곳):
1. 파일/아카이브 로더 또는 row loader
2. 스크립트 커맨드 브리지
3. UI setter 인자 생성부
4. `RenderString`/`TextOut` 싱크
5. 폰트·글리프 계층

### Trace 실행 및 충돌 회피 규칙

- Frida·디버거 스크립트는 먼저 구문 및 positive/no-hit sample fixture로만 검증한다(이 단계는 `trace_ready`일 뿐 attach proof 아님).
- **동일 RVA 중첩 훅 충돌 회피**: 대상 프로세스에 프록시 DLL이 이미 특정 RVA를 inline hook하고 있다면, 같은 RVA에 Frida 등 외부 트레이서를 중첩 attach해 충돌시키지 않는다. 기존 프록시 훅의 로그 계측 또는 비충돌 상위/하위 지점을 사용한다.
- 이벤트 출력은 기계 판독 가능한 JSON 라인(예: `{"event":"hit","function":"...","rel_path":"...","observed":true}`)으로 남긴다.
- live attach 후 hit가 없으면 ① 주소 불일치(VA/RVA/module base), ② 경로 미도달, ③ 타깃 바이너리 불일치, ④ 잘못된 표면 가설(UI callsite 오인) 중 무엇인지 분리한다.
- 긴 런타임 추적 시에는 고유 마커 1건과 상위 후보 묶음 계측·JSONL 집계를 권장하며, 2회 연속 `no-hit`이면 계측 스크립트만 고치지 말고 정적 전제(로드 모듈 바이트·image base·callsite) 점검으로 관점을 전환한다.

## 단일 변수 PoC 사다리

한 번에 하나의 위험만 닫는다. 여러 변수를 묶으면 성공해도 원인을 잃는다.

| Probe | 검증하는 것 | 인정되는 proof layer |
| --- | --- | --- |
| `no-op build` | 빈 입력에서 산출물 변경 0건 | 없음(파이프라인 건전성) |
| `copied archive probe` | 복사본 아카이브 단일 payload 교체·재디코드 | `extraction` |
| `synthetic marker row probe` | 워크북 -> 매니페스트 -> 키 라우팅 정확성(release prose 아님) | `extraction` / `build_apply` |
| `staged apply/restore` | `<game_root>` 밖에서 적용·복원 해시 일치 | `build_apply` |
| `guarded live refusal` | 명시 플래그 없이는 `<game_root>` 변이 거부 | `build_apply` |
| `live memory probe` | 실제 프로세스 메모리에 marker/bytes 도달 | `runtime_memory` |
| `same-run visible probe` | 같은 실행에서 목표 화면에 정상 표시 | `runtime_visible` |

## Hook 설계 전 Stop Condition

아래 중 하나라도 해당하면 hook 설계를 중단하고 `templates/evidence-packet.md` 기반 증거 노트를 갱신한다.
- 정적 후보가 live 실행 경로에서 hit되지 않음
- 정적 참고본과 실제 로드 모듈 바이트가 다름
- VA / RVA / file offset 기준이 섞였음
- hook이 의도한 표면보다 앞선 공통 경로에서 동작을 바꿈

## 다음 단계

- **인코딩, 종단/슬롯 예산, 커스텀 글리프 provenance** -> `encoding-and-font-analysis.md`
- **인라인 훅 최소 안전 조건** -> `launcher-and-runtime-hook.md`
- **구조 규명 텍스트 워크북 추출 및 승격** -> `workbook-and-promotion.md`
