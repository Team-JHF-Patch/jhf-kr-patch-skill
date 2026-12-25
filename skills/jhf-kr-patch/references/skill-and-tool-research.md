# Skill And Tool Research

## 목적

새 타이틀 한글화나 역공학에 착수할 때 기존 스킬과 도구를 먼저 확인한다. 외부 에이전트 스킬, 플러그인, 오픈소스 도구는 출처, 커밋 SHA, 내용을 읽기 전용으로 감사한 뒤 프로젝트 로컬에만 고정한다.

## `game-engine-deep-research`와의 경계

| 대상 | 담당 |
| --- | --- |
| 감지된 엔진·포맷에 맞는 unpacker/extractor/repacker 후보 선정 및 read-only trial | `game-engine-deep-research` |
| 공개 OSS 카탈로그 정본 관리, 에이전트 스킬·플러그인·Ghidra 스크립트·보조 도구 출처 감사·고정 | 이 문서 (`skill-and-tool-research.md`) |

## 3단계 리서치·감사·고정 절차

### 1단계: 내부 보유 자산 선확인

외부 검색 전에 현재 환경에 이미 확보된 스킬과 도구를 역할 기준으로 점검한다.

- 핵심 및 보조 역할 스킬: 본 번들 6종과 현재 환경에 설치된 정적 분석(Ghidra), 역공학 워크플로, 명세 추출 계열 스킬. 본 번들은 `jhf-kr-patch`, `jhf-kr-patch-guide`, `jhf-kr-patch-analyze`, `jhf-kr-patch-localize`, `game-engine-structure-scan`, `game-engine-deep-research`다.
- 기존 tooling: `tooling/scripts/`, `tooling/tests/`, 기존 CLI 패키지.
- 인접 타이틀 경험은 `engine-triage-and-profile.md`의 알고리즘 vs 인스턴스 분리 기준으로 `strong_hypothesis`/`weak_hypothesis` 후보로만 참고한다.

### 단계별 적극적 웹 리서치 (기존 도구·명세 우선 확인)

- Phase 2뿐 아니라 Phase 3-7(컨테이너, 압축, ABI, 인코딩, 폰트, 런처, 훅, 오류 보수)에서도 커스텀 구현 전에 유사 사례, 공개 포맷 명세, 검증된 OSS 도구 유무를 먼저 조사한다.
- 읽기 전용 웹 리서치는 `evidence-and-safety-gates.md`의 `approval_span: batch`로 초기에 일괄 허용받을 수 있다. 다만 비공개 원본 바이너리, 추출 텍스트, 개인 경로는 검색어에 포함하지 않는다.
- 거절이나 네트워크 장애는 `OSS 미발견`의 증거가 아니다. 결과 상태를 `not_searched` | `offline_only` | `search_failed` | `no_candidate_found`로 구분해 기록한다. 거절 시에는 오프라인 카탈로그와 로컬 정적 분석으로 진행한다.
- 웹 리서치 허용은 다운로드, 설치, 실행 승인이 아니다. 발견한 도구의 내려받기, 감사, 설치, 실행은 아래 2단계 절차를 별도로 거친다.

### 2단계: Fail-Closed 보안·출처·경로 감사 게이트

외부 스킬·플러그인·도구를 내려받아 설치·실행하기 전에 아래 5단계를 **읽기 전용**으로 수행하고 결과를 사용자에게 보고한다.

1. **공식 출처 확인 및 격리 다운로드 분리**:
   - GitHub 기반 도구: 공식 소유자, 저장소 이름, 생성일, 대상 커밋 SHA, 라이선스를 먼저 확인한다.
   - 비-GitHub 공식 배포(`QuickBMS`, `offzip`, Codeberg `rpatool` 등): `공식 출처 및 버전 확인 -> 격리 다운로드 명시 승인 -> 실제 파일 SHA-256과 내용, 의존성 감사 -> 감사 보고 및 설치와 실행 별도 승인` 순서로 진행한다. 공식 체크섬 미제공 시 내려받기 전 SHA 순환을 만들지 않으며 비공식 미러는 금지한다.
2. **내용 사전 감사**: `SKILL.md`, 동봉 스크립트, 설정, 의존성(`node_modules` 등)의 네트워크 호출, 원격 쓰기, 자격 증명 접근, 셸 인젝션 위험을 확인한다.
3. **경로 비의존 CLI 호출 가능성 확인**: 개인 절대경로 하드코딩 없이 인자나 환경변수로 호출할 수 있는지 확인한다. Windows에서 확장자 없는 POSIX shebang 직접 실행을 강제하는지도 점검한다.
4. **금지 기준 (Fail-Closed)**:
   - 인기 순위, 설치 수, 스캐너 배지만으로 추천하거나 설치하지 않는다.
   - 설치 및 갱신 명령에 `-y`, `--yes`, `--all`, `--bypass-audit` 같은 무인·감사우회 플래그를 붙이지 않는다.
   - 출처가 불명확한 호스팅이나 정체 불명의 패키지, 미검증 바이너리 킷은 차단한다.
5. **명시 승인 대기**: 감사한 커밋 SHA, 위험 요소, 입출력 범위, 제거 방법을 보고해 사용자 승인을 받은 뒤에만 설치한다(`evidence-and-safety-gates.md` 동의 게이트).

### 3단계: 프로젝트 로컬 고정 및 안착 후 경량화

- 승인된 외부 스킬은 전역 환경이 아닌 `<dev_root>/.agents/skills/`에 고정한다. 출처, 저장소, 스킬 경로, 커밋 SHA, 해시는 `skills-lock.json`(선택)에 기록한다.
- pure-router 스킬은 추가하지 않는다(`workspace-and-path-contract.md`의 온보딩 기간 `jhf-kr-patch` 예외만 허용).
- 프로젝트 자체 정본 파이프라인(`pipeline.md`, `suite_manifest.json`)과 `AGENTS.md` 라우팅이 안착하면, 필요한 안전, 동의, 릴리즈 규칙을 프로젝트 정본으로 이관하고 링크 유효성을 확인한다. 그 뒤 역할이 끝난 온보딩 및 라우터 스킬을 `.agents/skills/`에서 제거한다.

## 공개 OSS 도구 출발 후보 카탈로그 (사전 감사 필수)

아래 목록은 탐색 출발점일 뿐 설치나 실행 승인이 아니다. 실제 사용 전에는 위 2단계 Fail-Closed 보안, 출처, 경로 감사 게이트를 통과하고 사용자 명시 승인을 받아야 한다. 확인 항목은 공식 소유자, 저장소, 생성일, 대상 커밋 SHA(비-GitHub는 URL, 버전, 파일 SHA-256), 라이선스, 내용 읽기 전용 감사다.

| 분야 / 엔진 | 도구명 (`owner/repo` 또는 공식 출처) | 주 용도 (추출 / 리팩 / 런타임) |
| --- | --- | --- |
| 정적·PE·동적 분석 | `Ghidra` (`NationalSecurityAgency/ghidra`) | 디컴파일·Headless 분석·스크립팅 |
| 정적·PE·동적 분석 | `Detect It Easy` (`horsicq/Detect-It-Easy`) | 컴파일러·패커·프로텍터 정밀 식별 |
| 정적·PE·동적 분석 | `PE-bear` (`hasherezade/pe-bear`) | PE 헤더·섹션·임포트 시각화 |
| 정적·PE·동적 분석 | `x64dbg` (`x64dbg/x64dbg`) | Windows x86/x64 동적 디버깅·언팩 관찰 |
| 정적·PE·동적 분석 | `Frida` (`frida/frida`) | 동적 계측·함수 후킹 트레이싱 |
| 정적·PE·동적 분석 | `Cutter / Rizin` (`rizinorg/cutter`) | 오픈소스 역어셈블리·디컴파일 프레임워크/GUI |
| 정적·PE·동적 분석 | `ILSpy` (`icsharpcode/ILSpy`), `dnSpyEx` (`dnSpyEx/dnSpy`) | `.NET`/Unity Mono/XNA 어셈블리 역컴파일·디버깅 |
| 바이너리·압축 분석 | `ImHex` (`WerWolv/ImHex`) | 패턴 언어 기반 커스텀 바이너리 헤더·구조 분석 |
| 바이너리·압축 분석 | `Kaitai Struct` (`kaitai-io/kaitai_struct`) | 선언적 바이너리 컨테이너 스키마(`.ksy`) 및 파서 생성 |
| 범용 컨테이너 | `GARbro` (`morkt/GARbro`) | 비주얼 노벨 계열 아카이브 탐색·추출 (리팩은 별도 확인) |
| 범용 컨테이너 | `arc_unpacker` (`vn-tools/arc_unpacker`, archived 여부·마지막 커밋 사전 확인) | CLI 기반 이미지·오디오·스크립트 추출 |
| 범용 컨테이너 | `binwalk` (`ReFirmLabs/binwalk`) | 임베디드 파일·압축 스트림 시그니처 탐색 |
| 범용 컨테이너 | `QuickBMS` (Aluigi 공식 배포, 비공식 GitHub 미러 주의) | 스크립트 기반 컨테이너 추출·제한적 재삽입 |
| 범용 컨테이너 | `offzip` (Aluigi 공식 배포, 비공식 GitHub 미러 주의) | 오프셋 0 이후 임베디드 raw deflate/zlib 스트림 탐색 |
| Unity | `AssetRipper` (`AssetRipper/AssetRipper`) | 에셋 분석·추출 (복원 중심) |
| Unity | `UABEA` (`nesrak1/UABEA`) | AssetBundle/SerializedFile 읽기·편집·리팩 |
| Unity | `BepInEx` (`BepInEx/BepInEx`) | Mono/IL2CPP 런타임 플러그인 로더 |
| Unity | `XUnity.AutoTranslator` (`bbepis/XUnity.AutoTranslator`) | 런타임 텍스트 후킹·폰트 교체 참조 구현 |
| Unity | `Il2CppDumper` (`Perfare/Il2CppDumper`), `Cpp2IL` (`SamboyCoding/Cpp2IL`) | IL2CPP 메타데이터·더미 어셈블리 복원 |
| Unreal (UE4/UE5) | `FModel` (`4sval/FModel`) | 패키지·에셋 탐색 및 추출 |
| Unreal (UE4/UE5) | `repak` (`trumank/repak`) | UE `.pak` CLI 추출·리팩(round-trip) |
| Unreal (UE4/UE5) | `retoc` (`trumank/retoc`) | UE IoStore(`.utoc`/`.ucas`) 변환·추출·리팩 |
| Unreal (UE4/UE5) | `RE-UE4SS` (`UE4SS-RE/RE-UE4SS`) | 런타임 Lua/C++ 후킹·SDK 덤프 |
| RPG Maker | `RPGMakerDecrypter` (`uuksu/RPGMakerDecrypter`) | RGSS/MV/MZ 암호화 아카이브 추출 |
| RPG Maker | `rvpacker-txt-rs` (`RPG-Maker-Translation-Tools/rvpacker-txt-rs`) | 텍스트 추출·리빌드(round-trip) |
| Ren'Py | `unrpyc` (`CensoredUsername/unrpyc`) | `.rpyc` 바이트코드 디컴파일 |
| Ren'Py | `rpatool` (Codeberg 공식 저장소 확인) | `.rpa` 아카이브 추출·재생성 |
| Godot | `GDRETools` (`GDRETools/gdsdecomp`) | `.pck` 추출·재생성 및 `.gdc` 디컴파일 |
| GameMaker | `UndertaleModTool` (`UnderminersTeam/UndertaleModTool`) | `data.win` 분석·편집·리팩 |
| Wolf RPG | `WolfDec` (`Sinflower/WolfDec`) | `.wolf` 아카이브 복호화·추출 |
| Infinity Engine | `WeiDU` (`WeiDUorg/weidu`), `NearInfinity` (`Argent77/NearInfinity`) | `dialog.tlk`/`.bif` 추출·모딩·리빌드 |
| Aurora / Odyssey | `xoreos-tools` (`xoreos/xoreos-tools`) | `.erf`/`.rim`/`.tlk` 검사·변환·추출 |
| Gamebryo / Creation | `xEdit` (`TES5Edit/TES5Edit`), `xTranslator` (`MGuffin/xTranslator`) | `.esm`/`.esp`/`.bsa`/`.strings` 번역·검증 |
| Source / GoldSrc | `VPKEdit` (`craftablescience/VPKEdit`), `ValveResourceFormat` (`ValveResourceFormat/ValveResourceFormat`) | `.vpk` 탐색·추출·패킹 및 리소스 뷰어 |
| id Tech / Doom | `SLADE` (`sirjuddington/SLADE`) | `.wad`/`.pk3` 아카이브·그래픽 편집·리팩 |
| AGS | `ags` (`adventuregamestudio/ags`), `agsutils` (`rofl0r/agsutils`) | `.ags`/`.tra` 추출·리팩·번역 파일 처리 |
| Wintermute / SCI / SCUMM | `ScummVM` (`scummvm/scummvm`), `scummvm-tools` (`scummvm/scummvm-tools`) | 클래식 어드벤처 엔진 호환 런타임·리소스 도구 |
| XNA / MonoGame / FNA | `xnbcli` (`LeonBlade/xnbcli`) | `.xnb` 에셋 추출·리팩(round-trip) |
| AliceSoft System | `alice-tools` (`nunuhara/alice-tools`) | `.afa`/`.ain`/`.ald` 추출·편집·리빌드 |
| RealLive / Siglus | `SiglusExtract` (`xmoezzz/SiglusExtract`), `rldev` 계열(공식 포크·출처 사전 감사 필수) | `Scene.pck`/시나리오 추출·리팩·디컴파일 |
| Adobe AIR / Flash | `JPEXS` (`jindrapetrik/jpexs-decompiler`) | `.swf` 텍스트·리소스 추출·편집 |
| CatSystem2 / YU-RIS / Majiro / QLiE | `GARbro` (`morkt/GARbro`), `arc_unpacker` (`vn-tools/arc_unpacker`, archived 주의) | 추출 중심(리팩·스크립트 재컴파일 도구는 엔진별 별도 사전 감사) |
| CRIWARE | `CriFsV2Lib` (`Sewer56/CriFsV2Lib`) | `.cpk` 아카이브 추출 |
| 폰트·이미지 | `fonttools` (`fonttools/fonttools`), `FontForge` (`fontforge/fontforge`) | TTF/OTF/WOFF 분석·병합·생성 |
| 폰트·이미지 | `Pillow` (`python-pillow/Pillow`), `msdf-atlas-gen` (`Chlumsky/msdf-atlas-gen`) | 비트맵/팔레트/크로마키 이미지 처리·MSDF 아틀라스 생성 |
| 1990년대 패커·압축·DOS | `UPX` (`upx/upx`) | 공식 UPX 언패킹 (`static_reference` 참고본 전용, `runtime_target` 교체 금지) |
| 1990년대 패커·압축·DOS | `unlzexe` (`mywave82/unlzexe`) | DOS LZEXE(`LZ09`/`LZ91`) 정적 분석용 언패킹 |
| 1990년대 패커·압축·DOS | `unshield` (`twogood/unshield`) | InstallShield CAB(`ISc(`) 추출 |
| 1990년대 패커·압축·DOS | `lhasa` (`fragglet/lhasa`) | LHA/LZH(`-lh0-`~`-lh7-`) 아카이브 추출 |
| 1990년대 패커·압축·DOS | `libmspack` (`kyz/libmspack`) | Microsoft CAB(`MSCF`)·SZDD·KWAJ·CHM 압축 해제 |
| 1990년대 패커·압축·DOS | `DOSBox-X` (`joncampbell123/dosbox-x`), `DOSBox Staging` (`dosbox-staging/dosbox-staging`) | DOS/Win9x/PC-98 에뮬레이션 및 디버깅 검증 환경 |

## 산출물

```text
<artifact_dir>/reports/<title>_skill_tool_research.md
skills-lock.json   (외부 스킬을 로컬 고정한 경우, 선택)
```

## 금지

- 사전 감사 없이 외부 스킬·플러그인·스크립트를 설치하거나 실행하지 않는다.
- 감사한 커밋 SHA와 다른 브랜치/최신 HEAD로 조용히 교체 설치하지 않는다.
- 프로젝트 전용 스킬을 전역 스킬 디렉터리에 상시 적재하지 않는다.

## 다음 단계

- **엔진 판별 트리, Data-Before-Code, 프로필 생성** -> `engine-triage-and-profile.md`
- **Ghidra Headless 및 ABI 교차검증** -> `ghidra-and-abi-analysis.md`
