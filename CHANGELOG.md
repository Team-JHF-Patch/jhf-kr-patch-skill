# Changelog

## Version Policy

- 버전 표기와 플러그인 매니페스트·Git 태그는 모두 SemVer 3자리(`<major>.<minor>.<patch>`, 예: `0.3.0`)로 통일합니다.
- 호환 변경·문서/정책 보강은 `<patch>`, 기능/구조 개편은 `<minor>`, 장기 안정화 승격은 `1.0.0`을 올립니다.

## 0.4.4 - 2026-12-26

공개 문서, 스킬 문서, 레퍼런스 전반의 가독성과 표기 일관성을 정제하고 계약 문구를 실제 점검기 동작에 맞춰 다듬었습니다.

- **문서 구조 및 계약 문구 정교화**:
  - `skills/jhf-kr-patch/references/report-contracts.md`의 부재 근거 억제, 예산 승격, 완료 판정, Phase 1 검증 경계, 출력 안전 규칙을 하위 불릿으로 분해했습니다. Phase 5 완료 조건은 실제 상태 점검기 판정 기준(`경로 중첩 및 공통 단계 차단 없음`)과 맞췄습니다.
  - `ghidra-and-abi-analysis.md`의 Phase 3A 이후 조기 진입 표현(`조기 진입할 수 있다`), `launcher-and-runtime-hook.md`의 복원 후 재조회 범위(`전체 원본 해시`, `이전 상태로 되돌리거나`), `release-and-handoff.md`의 `dual-repo` 적용 범위(`모든 공개 릴리즈`), `jhf-kr-patch-localize/SKILL.md`의 상태 문서 기록 위치를 명확히 했습니다.
- **문체 및 표기 통일**:
  - `README.md`와 `CONTRIBUTING.md`의 장문 설명과 검증기 항목 목록을 정리했습니다(`Claude code` 표기 수정 포함).
  - 6개 `SKILL.md`와 16개 레퍼런스의 해라체 및 체언 종결 문장, 과밀 가운뎃점·중첩 괄호, 일반 산문 em dash, 유니코드 화살표(`->`/`<->`), Stage 표 범위 표기를 일관되게 정리했습니다.
- **메타데이터 동기화**:
  - 매니페스트 3종(`.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.codex-plugin/plugin.json`)과 `scripts/validate_skill_repo.py`(`EXPECTED_VERSION="0.4.4"`)를 `0.4.4`로 맞췄습니다.

## 0.4.3 - 2026-12-26

증거 승격 방어, 스캐너 엔진 확정 기준·부분 검사 부재 근거 억제·경로 정제, `source_lock` 구조 검증을 강화하고 사용 기대치 문구를 보강했습니다.

- **증거 승격 방어 (`skills/jhf-kr-patch-guide/scripts/inspect_patch_state.py`)**:
  - `profile_verified_budget` 승격 시 trace가 존재하면 `proof_layers.runtime_memory == "success"`를 필수로 요구해 `pending`/누락 상태의 대체 근거 우회를 차단했습니다. 독립 `runtime_budget_evidence`는 trace 부재 시 주입된 `dev`/`artifact`/`game`의 비공란 실재 파일(JSON이면 오류 없음·타이틀 일치 확인)만 선언적 근거로 인정합니다.
  - `prepared-promotion-plan.json`의 해시 필드(`sha256`/`plan_sha256`, 64-hex 대소문자 허용)와 구조 엔트리(`entries`/`files`/`inputs`/`outputs`) 전체 유효성을 검사하고, `human_reviewed: true`와 `preflight` `target.title` 일치를 Phase 5 완료 조건에 포함했습니다(실제 파일 재해시는 로컬 CLI 책임).
  - `source_lock` 전용 스키마 검증(`entries` 필수, 원소 필드·64-hex·0 이상 정수 `size`·중복 금지)을 추가해 비정상 JSON은 `needs_review`, 빈 `entries: []`는 `in_progress`(합의 `skipped` 허용), `baseline="unverified"`는 `done`+`source_lock_baseline_unverified` 주의 경고로 분리했습니다.
- **스캐너 신뢰도·경로 계약 (`skills/game-engine-structure-scan/scripts/scan_game_structure.py`)**:
  - PE 확장자 파일명 약한 증거는 헤더 `MZ`/`ZM` 매직 확인 시에만 인정하고, `globalgamemanagers` 매칭을 정확 경계로 좁혔으며, 엔진 `confirmed` 기준을 `strong_magic_count >= 1 AND unique_file_count >= 2`로 제한했습니다(매직 없는 레트로 엔진은 `known_engine`/`strong_hypothesis`로 OSS 분기 유지).
  - `small_unknown_peek_skipped > 0`이면 `coverage.signature_peek_complete = false`와 `WARN_SCAN_PARTIAL_PEEK` 경고를 남기고 전체 부재 `negative_evidence` 3종을 억제했습니다(`managed_dlls_skipped_by_limit`/`malformed_pe_count` 시 엔진·패킹 부재 억제 포함).
  - 세그먼트 단위 `sanitize_name_segment()`를 도입해 `\`, `:`, `/`, 제어문자, 비정상 UTF-8 surrogate를 표시용 `_xHH_`/`_uHHHH_`로 치환(정상 한글 보존, `ERR_SCAN_ESCAPED_NAME`)하고 확장자 키도 정제된 이름에서 추출하도록 고쳤습니다.
- **문서·메타데이터 정비**:
  - `README.md`에 기존 자산 재사용 및 프로젝트별 도구 수정·확장 전제와 동봉 스크립트 자동화 범위를 명시했습니다.
  - `report-contracts.md`, `workbook-and-promotion.md`, `workspace-and-path-contract.md`, `engine-triage-and-profile.md`, `game-engine-structure-scan/SKILL.md`, 매니페스트 3종, `scripts/validate_skill_repo.py`(`EXPECTED_VERSION="0.4.3"`)를 동기화했습니다.

## 0.4.2 - 2026-12-26

상태 점검기의 수동 기성 엔진 확정 분기, GFM 마크다운 검증기 경계 조건, 스키마·리서치 계약 문서를 정합화했습니다.

- `skills/jhf-kr-patch-guide/scripts/inspect_patch_state.py`: 재스캔 후 프로필에서 `engine_class="known_engine"`으로 확정한 경우 Phase 2 완료 판정·`recommended_skill`·`recommended_action`도 OSS 매트릭스 존재 여부를 일관되게 요구하도록 `requires_oss_matrix`를 통일하고 `Case 36c` 회귀 단언을 보강했습니다.
- `scripts/validate_skill_repo.py`: `EXPECTED_VERSION="0.4.2"`로 갱신하고, GFM 검증기의 밑줄(`_`) 구두점 판정, 짝수 백슬래시 뒤 인라인 코드 마스킹, 링크 URL·오토링크·HTML 주석·4칸 들여쓰기 코드블록 예외, 표 구분행 기반 `is_table_row` 판정 및 self-test를 보강했습니다.
- `skills/jhf-kr-patch/references/report-contracts.md`, `skills/game-engine-deep-research/SKILL.md`: 휴리스틱 예외 발동 시 `no_pe_packing_signal_detected` 억제 조건과 `known_engine` 심층 리서치 발동 시 완전 스캔(`status == "success"`) 전제를 동기화했습니다.

## 0.4.1 - 2026-12-25

멀티-엔진 실전 읽기 전용 검증에서 확인된 스캐너·상태 점검기 마찰점을 해소하고, GFM 마크다운 렌더링 자동 검사를 검증기에 추가했습니다.

- **스캐너 정밀화 (`skills/game-engine-structure-scan/scripts/scan_game_structure.py`)**:
  - 불완전 또는 0건 스캔(`scan_complete == false`) 시 `recommended_next_step`을 `narrow_rescan_once_then_static_first`로 통일했습니다.
  - Unity Mono/IL2CPP 증거에 따라 OSS 도구를 분기해 Mono 전용 타이틀에는 `ILSpy`·`dnSpyEx`를 제안하고 IL2CPP 전용 도구(`Il2CppDumper`, `Cpp2IL`)를 제외합니다.
  - `PE32+`(x64/ARM64) 예외 처리 메타데이터 섹션(`.pdata`, `.xpdata`)과 Unity 플러그인 경로(`_data/plugins/`)의 Burst 컴파일 산출물(`lib_burst_generated.dll`)에 대한 휴리스틱 고엔트로피·가상 섹션 오탐을 분리하고, 예외 발동 시 `no_pe_packing_signal_detected` 부재 근거를 억제했습니다(실제 패커·프로텍터 섹션명 탐지는 그대로 유지).
  - 결정적 합성 회귀 `--self-test`를 27케이스로 확장했습니다.
- **상태 점검기·문서 정비**:
  - `skills/jhf-kr-patch-guide/scripts/inspect_patch_state.py`: `static_first` 경로에서 Phase 2 완료 시 불필요한 OSS 매트릭스·리서치 누락 표기를 제거하되 재스캔 후 프로필 `known_engine` 확정 시에는 유지하도록 정리하고 `--self-test`를 36케이스로 확장했습니다.
  - `skills/jhf-kr-patch/references/workspace-and-path-contract.md`: 초기 read-only 탐색 예외(`source_lock` 최소 필드 유지·`baseline=unverified`·`--game-root` 전달·Phase 1 합의 `skipped` 및 Phase 5/6 전 순정 봉인·readiness 재검증)를 명시했습니다.
- **GFM 렌더링 검증 가드 (`scripts/validate_skill_repo.py`)**:
  - `EXPECTED_VERSION="0.4.1"`로 갱신하고, 마크다운 문서의 단일 틸드 취소선(`ERR_MD_GFM_TILDE`, 문단·코드펜스·표 셀·이스케이프·공백 경계 포함)과 구두점 인접 여는/닫는 강조 깨짐(`ERR_MD_BROKEN_BOLD`) 자동 검사를 추가했습니다.

## 0.4.0 - 2026-12-25

6개 스킬 대칭 2-트랙(분석·번역 병행 후 합류) 아키텍처로 재편하고, 대화형 단계별 가이드와 결정적 상태 점검기(`inspect_patch_state.py`), 번역·캐논 전용 정책 스킬을 도입했습니다.

- **6개 스킬 대칭 2-트랙 아키텍처 및 신규 스킬 3종 도입**:
  - `jhf-kr-patch-guide`: 동봉 상태 점검기로 산출물과 2-트랙 상태를 읽기 전용 점검한 뒤, 0라운드 부트스트랩과 진행 모드(`guide`/`direct`)·우선 트랙(`analyze`/`localize`/`parallel`) 분리 질문으로 열린 결정만 라운드별로 인터뷰합니다. 사용자 가설 격리·우선 검증, 중도 도입 `skipped` 선언, 직행 모드(`session_boot.md`) 전환을 지원합니다.
  - `jhf-kr-patch-analyze`: 번역 캐논·윤문 문맥을 분리한 채 Phase 2~3B(엔진 스캔·OSS 1차 해제 조율, Ghidra 정적 분석·컨테이너·인코딩 스캐폴딩, 런타임 대사 호출 구조 위임, 3A 완료 분기 질문, 번역 트랙 기술 쟁점 해소)를 전담합니다. `game-engine-structure-scan`과 `game-engine-deep-research`의 반환 경로를 분석 트랙으로 통일했습니다.
  - `jhf-kr-patch-localize`: Ghidra·런처 문맥을 분리한 채 Phase 4~5(고유명사·인물 관계 수집 기반 캐논 생성, `[고유명사 확인]`·`[관계/말투 확인]` 대화형 카드, `no-grow` 안전선, 6대 번역 품질 정책, 사람 검수 권위, 외부 추출본 기반 워크북 부트스트랩)를 전담합니다.
  - 공통(Phase 1) -> 분석 트랙(Phase 2-3B) || 번역 트랙(Phase 4-5, 정적 추출 또는 워크북 보유 시 조기 진입) -> 합류(Phase 6-8, 빌드·런처·안정화·릴리즈) 경계, `Handoff Queue` 양방향 전환, `templates/guide-state.md` 상태 문서를 정립했습니다.
- **결정적 프로젝트 상태 점검기 신설 (`skills/jhf-kr-patch-guide/scripts/inspect_patch_state.py`)**:
  - Python 표준 라이브러리 전용 read-only 상태 점검기(`*_guide_inspection.json`, 호스트 절대경로 0건): 논리 루트 중첩·상위 경로 symlink/junction 차단, `--title` 파일명 안전 `title_id`(`^[A-Za-z0-9._-]+$`, 1~64자) 통일, `--out` 원자적 교체 및 타 타이틀·비호환 리포트 덮어쓰기 거부(`ERR_GUIDE_OUT_REFUSE_OVERWRITE`), 중복 JSON 키·비표준 상수·비-객체 `proof_layers`·`report_type` 12종·`counts.files_scanned == 0` 모순 차단을 구현했습니다.
  - `guide_state.md`의 `Current Position`(`active_track`/`translation_budget_mode`/`current_phase`) 파싱과 실측 괴리 경고·`recommended_action`, `3A`/`3B` 분리 행 엄격 건너뜀(두 행 모두 존재하고 `skipped`일 때만 Phase 3 건너뜀), `original_span_no_grow` 기본 예산과 프로필 `title_id`·bool 플래그·실재 근거·정상 trace 기반 `profile_verified_budget` 승격을 적용했습니다.
  - `prepared-promotion-plan.json`의 `target.title` 일치·봉인 해시/엔트리·`human_reviewed`·`promoted` AND 판정(부정값·비-bool·모순 상태·`errors` 차단), Phase 6 자체 배포 증명(`build_apply == "success"`), Phase 8 L4 가시 증명 전 `in_progress`(`package_release_verified_l4_pending`) 유지, 전역 차단 중 허용 필드·긍정 노트·합류 완료 표기 억제, 커스텀 글리프 미시딩(`analyze`) 및 Phase 4 CLI 전용(`jhf-kr-patch`) 담당 라우팅, 중도 도입·합류 후 `skipped` 시 `scope_reassessment_required` 재평가, 결정적 합성 회귀 `--self-test` 35케이스를 포함했습니다.
- **문서 문체 정제·계약 정합화 및 검증기·CI 동기화**:
  - 6개 `SKILL.md`(`<= 8,192B`)와 16개 레퍼런스 문서의 가독성과 실행 명확성을 정제하고, `report-contracts.md`(상태 점검 스키마·허용 `report_type` 12종·`prepared-promotion-plan.json` 필드·Phase 5 `done` vs `convergence.ready` 조건 분리), `workbook-and-promotion.md`(`reviewed_by`/`reviewed_at`·`source_span_bytes`/`payload_budget_bytes`·3단계 승격 봉인 필드), `canon-and-translation-quality.md`(`approved` 조건 통일), `encoding-and-font-analysis.md`(커스텀 글리프 최초 시딩 담당 명시), `README.md`, `CONTRIBUTING.md`, 매니페스트 3종(`0.4.0`)을 동기화했습니다.
  - `scripts/validate_skill_repo.py`(`EXPECTED_VERSION="0.4.0"`): 필수 스킬 6종(`EXPECTED_SKILLS`) 및 `inspect_patch_state.py` `-I -B -O` `--self-test` 자동 연동을 추가하고, `.github/workflows/validate.yml`로 Linux·Windows 자동 무결성 검증을 구성했습니다.

## 0.3.0 - 2026-12-25

결정적 엔진·구조 스캐너(`scan_game_structure.py`) 도입과 4단 스캐폴딩·위임 아키텍처 개편을 반영하고, 검증기·안전·릴리즈·문서 계약 정합성을 강화했습니다.

- **결정적 엔진·구조 스캐너 신설 및 강화 (`skills/game-engine-structure-scan/scripts/scan_game_structure.py`)**:
  - 표준 라이브러리 전용 read-only 스캐너 신설: PE32/PE32+·CLR·Authenticode Security Directory(index 4) 오버레이 분리·Rich 헤더·툴체인 힌트·섹션 Shannon 엔트로피(`.rsrc` 고엔트로피 및 `.bss`/`.tbss`/`bss`/`.tls`/`tls` 분리)·Win32/CD-ROM 패커/프로텍터 섹션·DOS MZ/NE/LE/LX 패커(`PKLITE`/`LZEXE` `LZ09`·`LZ91`/`EXEPACK`/`DIET`/`WWPACK`/`UPX-DOS`)·DOS 익스텐더(`DOS/4GW`/`DOS/32A`/`PMODE/W`/`CauseWay`/`DJGPP`)·기성·레트로 엔진 30종/미들웨어 5종 시그니처·`.pack` EOF trailer 및 UE `.pak` footer(`E1 12 6F 5A`, LE `0x5A6F12E1`)·고전 압축(`SZDD`/`KWAJ`/`LHA` `-lh0-`·`-lh1-`·`-lh4-`~`-lh7-`/`MSCF`/`ISc(`/ARJ)·확장자 없는 바이너리(`extensionless_binary`)·미지 확장자 가족(`unknown_extension_groups`).
  - 안전성·불완전 스캔: `--game-root` 자체 링크 거부(`ERR_SCAN_ROOT_SYMLINK`), Windows junction/reparse point 차단(MountPoint/Symlink 한정), 방문 디렉터리 순환 방지·재검사, `--title` 검증(`ERR_SCAN_TITLE_INVALID`), `--out` `..` 및 `samefile` 기반 확장 경로 우회 차단, 하드링크 원본 변이를 막는 임시 파일 작성·`os.replace` 원자적 출력 교체, 역슬래시 없는 비-UTF-8 파일명 정규화, stdout UTF-8 재설정, `scan_root` 분리(`inputs: []`).
  - `coverage`(`complete`, `truncated_by_max_files`, `read_errors`, `dir_errors`, `pe_skipped_by_limit`, `managed_dlls_skipped_by_limit`, `legacy_skipped_by_limit`, `small_unknown_peek_skipped`, `malformed_pe_count`, `containers_total`, `containers_truncated`, `probed_containers`)와 `negative_evidence` 억제 규칙을 구현했습니다. 불완전·0건 스캔 시 `status: "uncertain"`으로 전환하고, PE/non-PE 상한 분리 및 잘린 섹션 테이블(`malformed_pe`) 감지를 반영했습니다.
  - 2패스 PE 우선순위 파싱(`.exe`·네이티브 DLL·`Assembly-CSharp` 우선, Unity Mono `Managed/` 프레임워크 DLL 분리), `os.scandir`+스마트 헤더 읽기 고속화, `target.runtime_target` 공란 유지 및 점수 기반 `runtime_target_candidates`(안티치트 부트스트래퍼 감점, `*-Shipping.exe`·`Binaries/Win64/`·`Win32/` 보정 가점)를 적용했습니다.
  - DRM·프로텍터(`ASProtect` 포함)를 `protector_signals`로 분리하고 `protected_files`를 선행 수집해 모든 `oss_unpack_candidates` 대상에서 제외하며, `criware`는 실제 아카이브(`.cpk`/`.acb`/`.awb`) 경로만 추출 대상으로 넘기고 `.usm`(`CRID`)은 미들웨어 신호 전용으로 분리했습니다. `.ucas`/`.utoc`를 컨테이너로 편입하고 `unmapped_known_formats`를 별도 보고합니다.
  - 엔진 증거를 `strong_magic`/`weak_path`로 분리하고 `.utoc`/`.ucas` 쌍·단일 파일 중복 제거(`unique_file_count`), `defaultdict` 빈 키 생성 차단, 0바이트 더미 차단, 1·2위 동점 혼합 경고(`ERR_SCAN_MIXED_ENGINE_SIGNALS`), `custom_engine` 상한(`weak_hypothesis`), `unknown` 우선 4갈래 `recommended_next_step`, Godot dead `elif` 제거, Unreal DLL 단어 경계 매칭, 절단 전 전체 컨테이너 OSS 매핑, `rvpacker-txt-rs` 갱신 및 `JPEXS` 추가를 반영했습니다.
  - `(ext, top_dir)` 그룹별 대표 1개 우선 16개 심층 프로브, 평문(ASCII/UTF-8/UTF-16LE) 차단, 일본어/영어/UTF-16LE 평문 XOR 미오탐 및 복호 근거 기반 `single_byte_xor_suspect`, `zlib_stream_verified`/`zlib_prefix_decoded` 분리, 실제 해제 기반 `gzip_member`, `BZh[1-9]` + `1AY&SY` 블록 매직 기반 `bzip2_stream`, 외부 offset-0 매직 중복 제외, 꼬리 인덱스 라벨 정정, 선형 `ASCII_FILENAME_RE`를 적용했습니다.
  - `--self-test`의 `assert`를 `check()`로 교체(`-O` 최적화 대응), `random.Random(20261225)` 결정화, 하드링크 쓰기 실패 전파, 30종 엔진 전수 도달성 및 회귀 테스트 24케이스를 포함했습니다.
- **검증기·커밋 훅·Pre-commit·`.gitignore` 강화**:
  - `scripts/validate_skill_repo.py`(`EXPECTED_VERSION="0.3.0"`): 읽기 전 루트 경계 선검사(`ensure_inside_root`), `git rev-parse --show-toplevel` 확인 및 0건 스캔 실패, 3개 스킬 `SKILL.md` 크기(`<= 8,192B`) 및 `description` 꺾쇠괄호(`<`, `>`) 차단, 유니코드 드라이브/UNC/`file` 삼중 슬래시/유니코드 이중 슬래시/시스템 절대경로(`etc`, `usr` 하위; `env` shebang 제외)/소문자 레지스트리/환경변수·`os.getenv`/`${HOME}`/`~`·사설 IPv4(문장 끝 마침표 포함) 탐지, BOM·제로폭 문자·추적된 금지 바이너리 차단, 선택적 로컬 비추적 패턴(`.jhf-kr-patch/extra_leak_patterns.txt`), 엄격한 자체 YAML 파서(중복 키·escape·탭 들여쓰기 거부), 동반 스킬 `../` 및 확장 `script_path_re`, `-I -B -O` 격리·최적화 스캐너 `--self-test`(`SELFTEST_OK` 정확 일치), `--strict-tracked`(Git 추적 실패 시 fail-closed), `.gitattributes`/`LICENSE` EOF 검사를 반영했습니다.
  - `scripts/check_commit_msg.py`: Conventional Commits `!` 표기 및 `Merge branches`/`Merge commit`/`remote-tracking branches`/`Reapply`/`amend!`·단일 문자 `fixup! X` 허용, 가시 문자 없는 제목 차단, 오류 출력 시 원문 재출력 생략, docstring 갱신.
  - `.pre-commit-config.yaml`: `pre-commit-hooks` `rev` 커밋 SHA 고정(`cef0300fd0fc4d2a87a85fa2093c6b283ea36f4b`), 미사용 `check-toml` 제거, `validate_skill_repo.py --strict-tracked` 기본 활성.
  - `.gitignore`: 에이전트 로컬 폴더(`.claude/`, `.codex/`, `.agents/`), OS/편집기 잔여물, 게임 미디어·폰트·아카이브 자산(`*.bmp`~`*.otf`, `*.webp`, `*.woff`, `*.woff2`, `*.ucas`, `*.utoc`, `*.usm`, `*.cpk`) 추가(`.claude-plugin/`, `.codex-plugin/`, `scripts/` 추적 유지).
- **4단 구조화·안전·릴리즈·문서 정합성 동기화 (`v0.3.0`)**:
  - `SKILL.md` 3종(`description` 꺾쇠괄호 제거 및 비-GitHub 대체 감사 조건 일치), `openai.yaml` 3종, `README.md`, `CONTRIBUTING.md`, `evidence-packet.md`, `engine-triage-and-profile.md`(엔진 30종/미들웨어 5종 시그니처 매트릭스, 자동 신호 vs 수동 포맷 확인 구분, PE/프로텍터 분리, 1990년대 DOS·압축 지표표, UE Pak LE 바이트 정정), `skill-and-tool-research.md`(공개 OSS 카탈로그, 비-GitHub 공식 배포 대체 감사 규격, `arc_unpacker` archived 주의, `rvpacker-txt-rs`, `JPEXS`), `container-and-repack-analysis.md`(분할 엔트로피·임베디드 압축 정량 표), `report-contracts.md`(스캐너 전용 스키마 명시), `ghidra-and-abi-analysis.md`, `surface-and-runtime-ownership.md`를 동기화했습니다.
  - `release-and-handoff.md`: `A1`/`D4` `git fetch origin` 선행, `baseline_state`(`present`/`verified_absent`/`lookup_failed`), `C4`/`C5` 분리 및 `C5` enum, `dual-repo` `E1` 태그 분리, `E4`의 `E2` 동일 스키마 재대조 및 `stable`/`pre-release` 전환 값 명시, 저장소 이전 시 구 소유자 계정 보유·업데이터 SHA-256 검증(서명은 권장).
  - `evidence-and-safety-gates.md`: 동의 필요(`<game_root>`)와 항상 거부(DRM/수정 EXE 전체 교체 배포) 분리, 로컬 해시 일치 델타 적용 경계, 훅 검증 대상 모듈(메인 EXE 또는 대상 DLL) 통일, `approval_span: batch`에서 `Stage 7P`/`E4` 제외, 번역물 2차적저작물 표현 정정.
  - `launcher-and-runtime-hook.md`, `container-and-repack-analysis.md`, `encoding-and-font-analysis.md`: `restore` 첫 변경 전 백업 바이트 전수 검증·기본 무변경 중단(부분 복원 분리), 언팩 시점/정지 스레드 IP 확인·`DllMain` 로더 락 회피·PE 타임스탬프 고정 옵션, 빈 워크북 no-op(`byte-identical`) vs 강제 rebuild(`contract-equivalent`) 분리, 물리 출력 버퍼 기준 엔트리 간 중첩 차단, `slot_total_bytes` vs `payload_budget_bytes` 정규화.
  - `SKILL.md` 경량화 및 현재 truth 확인 1단계 이동, 동반 스킬 `../jhf-kr-patch/references/…` 경로·엔진 리서치 분기 조건·`unknown` 종료 조건 통일, `reviewed`/`preflight`/`workbook_gate` 순환 해소, `worktree_integration_guard` 선택 계약 분리, `report-contracts.md` 예시 JSON 정합화, `term_priority_policy.md`·`canon/` 트리 명시.

## 0.2.1 - 2026-12-25

타이틀·환경 종속 표현을 일반화하고 최신 파이프라인·런타임·QA·릴리즈 운영 정책을 반영했습니다.

- **타이틀·외부 환경 종속성 일반화**:
  - 외부 노트·환경 종속 연동과 특정 타이틀 예시를 일반화해 순수 repo-local 핸드오프 및 타이틀 독립 원칙으로 정비했습니다.
  - 매니페스트 3종(`v0.2.1`)의 `description`을 사용 시점 중심의 간결한 문장으로 정리했습니다.
- **최신 파이프라인·운영 정책 반영**:
  - **Windows 로케일 안전성**: UTF-8 모드 Python에서 비-UTF-8(예: CP949/OEM) `tasklist` 출력
    디코딩 오류를 방지하고 디코딩 실패 시 `STOPPED` 오판 없이 fail-closed 중단합니다.
  - **세이브 독립 패키지 공존 & 단일 정책 참조**: 세이브를 건드리지 않는 패키지(`save_slots=[]` 등)는
    기존 사용자 세이브를 변이·삭제하지 않고 `apply`/`status`/`restore`를 통과하며, 업데이터·가드의
    `owner/repo`는 단일 정책 파일에서 참조합니다.
  - **인라인 훅 & Baked Graphics**: 훅의 호출 규약·레지스터·원본 반환값(예: `HRESULT`) 보존,
    팔레트 크로마키 인덱스 무손실 보존 및 델타 승격, 런타임 참조 0건 미사용 레거시 자산(dead asset) 구분을 명시했습니다.
  - **자동화·격리 QA 경계**: 크롤러 스텝 상한·반복 가드 조기 종료의 `complete=false` fail-closed 기록,
    구형 Direct3D9 백버퍼 직접 캡처 등 비침습 캡처 우선, 비대화형 데스크톱 GUI E2E 분리를 추가했습니다.
  - **릴리즈·인증·노트 계약**: 지정 계정 `gh auth token` 우선 조회(폴백 credential helper, `/user` 일치 확인),
    공통 렌더러 기반 선택적 GFM 표 릴리즈 노트·금지어 검증, ZIP 내부 `RELEASE_NOTES.md` 자기 SHA 미포함,
    저장소 이전 시 `301` 리다이렉트 유지를 위한 구 슬러그 비움 정책을 반영했습니다.
- **검증기·훅 고도화**:
  - `scripts/validate_skill_repo.py`에 시크릿/토큰, 이메일 주소 등 민감정보 탐지 패턴과
    조각 결합 self-test를 추가하고 allowlist를 동기화했습니다.
  - `scripts/check_commit_msg.py`의 주석·docstring을 영문(`why` 중심)으로 전환하고
    `ERR_COMMIT_MSG_*` 표준 에러 코드를 추가했습니다.

## 0.2.0 - 2026-12-22

현행 파이프라인, 최신 하네스 경량화 원칙, Windows-native 셸 및 코드 주석/예외
규약, **경로 비의존 아키텍처**, 다작품 분석 경험 압축, 및 검증·릴리즈 계약을 반영해 전면 재구조화했습니다.

- **구조 통합 및 경량화 (8단계 기준 16개 reference)**:
  - 분산된 reference를 8단계 E2E 파이프라인 기준 16개 reference로 재편했습니다:
    `workspace-and-path-contract`, `evidence-and-safety-gates`,
    `skill-and-tool-research`, `engine-triage-and-profile`,
    `ghidra-and-abi-analysis`, `container-and-repack-analysis`,
    `surface-and-runtime-ownership`, `encoding-and-font-analysis`,
    `pipeline-architecture`, `report-contracts`, `workbook-and-promotion`,
    `canon-and-translation-quality`, `launcher-and-runtime-hook`,
    `build-deploy-and-verify`, `troubleshooting-and-repair`,
    `release-and-handoff`.
- **경로 비의존·안전·소유권 게이트 정교화**:
  - 논리 루트(`dev`, `game`, `artifact`, `backup`, `deploy`, 선택 `save`/`temp`)와
    `rel_path` 루트 이탈 차단(`ERR_PATH_ESCAPE`), 비추적 설정 `git check-ignore`,
    착수 전 readiness·순정 판정→격리→봉인 순서·`source_lock` 계약을 정비했습니다.
  - 진입점(`SKILL.md`)에 안전 문서 필수 열람 규칙과 DRM 우회 거부를 추가하고,
    `evidence-and-safety-gates.md`에 `confidence` enum 대응표, `approval_span`,
    원격 3단계(tag/draft/publish) 동의 분리, `Steam/DRM 인접 실험` 동의 행을 보강했습니다.
  - `reviewed` 승격의 사람 검토 필수 조건, 캐논 정본 단일화 및 `approved` 3조건,
    커스텀 글리프 레지스트리 대상 타이틀 한정 시딩 절차, 다중 파일 승격 롤백 일관성,
    런처 게임 루트 명시 인자 1순위 및 `patched_sha256`/`added_files` 소유권 보호 `restore`를 추가했습니다.
- **분석·파이프라인·릴리즈 결속 계약 보강**:
  - 아키텍처별 ABI 교차검증 범위(`32-bit x86` 사례 명시), 문자열 래퍼 Growth의
    단위·소유권·COW/view·런타임 검증 필수 조건, 다단 컨테이너 좌표별 dedupe와
    부분 중첩 fail-closed 차단·재디코드 내용/비변경 보존 검증, 인코딩별 종단·메타데이터
    예산식, 인라인 훅 최소 안전 조건(상대 분기 재배치·스레드 안전·`FlushInstructionCache`)을 반영했습니다.
  - Stage 0 부트스트랩, 단일 패치 CLI와 전용 guard 분리, 단일 저장소 기본(`A→B→C→E`,
    guard 미도입 시 표준 `git tag` + `gh release` CLI 및 핵심 5축 경량 결속) +
    이중 저장소 선택(`D1~D4` PR rebase merge·`release_finalize`) 분기 경계(기존 계약 우선·충돌 중단,
    Gate 1·2 반려 규칙, `E1~E5` 원격·baseline·채널별 latest 재검증, `dual-repo` `D1~D3` 동의 행), `A1~E5` 릴리즈 체크리스트,
    `Human Gate 1·2`·`RUNTIME_SMOKE` 정의, 6단 복구 proof 기준표, Roslyn `/pathmap`·
    네이티브 프리픽스 매핑·ASCII/UTF-16LE 경로 스캔을 반영했습니다.
- **검증기·커밋 훅 고도화 (`scripts/validate_skill_repo.py`, `scripts/check_commit_msg.py`, `.pre-commit-config.yaml`)**:
  - Git 관리 파일 대상 스캔, 원문·이스케이프 축약본·디코드 JSON 문자열 경로 누수 검사,
    조각 결합 내장 양성/음성 self-test, EOF 개행, 필수 스킬 3종 및 엄격한 frontmatter/`openai.yaml`
    파싱, 저장소 전역 상대 링크·템플릿 고아·`README.md` reference 목록 일치, 매니페스트 3종 정체성,
    strict commit scope 검증, `pre-commit` 자동 훅 연동을 적용했습니다.

## 0.1.1 - 2026-06-29

초기 구조 정비와 인코딩·폰트·증거 계층·릴리즈 유지보수 계약을 보강했습니다.

- 한글 폰트 빌드·주입 절차, 인코딩/버퍼 변환 계약, 5-레이어 `proof_layers`,
  정규 실패 분류 enum 통합, 리팩 backup/hash 0단계, 단일 정본 포인터화,
  교차참조 체인, 타이틀 고유 심볼 예시 격리, 라우터 표준화, 라이프사이클 끝단 보강,
  `tooling/localization/` 경로 통일 및 `master_status` 1차 문서화를 반영했습니다.

## 0.1.0 - 2026-06-29

첫 배포입니다.

- PC/레거시 게임 한국어 패치 파이프라인을 Agent Skill 형태로 정리했습니다.
- `jhf-kr-patch`, `game-engine-structure-scan`, `game-engine-deep-research`
  스킬과 Codex/Claude 플러그인 호환 메타데이터를 포함했습니다.
