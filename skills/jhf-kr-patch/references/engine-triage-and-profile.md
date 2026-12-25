# Engine Triage And Profile

## 목적

새 게임이나 후속 타이틀을 열었을 때 초기 신호만으로 엔진, 패킹, 컨테이너, 인코딩 후보를 좁힌다. Data-Before-Code 원칙과 시리즈 재사용 경계를 적용해 `tooling/notes/<title>_profile.md`와 `.json`을 생성한다.

## 초기 판별 트리 (Decision Tree)

```text
1. 입력 루트 확인: <dev_root>와 <game_root> 분리, 탐색 전용 junction 제외
2. 동봉 결정적 스캐너 실행 (read-only, 표준 라이브러리 전용):
   python -X utf8 <skill_dir>/scripts/scan_game_structure.py --game-root <game_root> --title <title> --out <artifact_dir>/reports/<title>_engine_structure_scan.json
3. 실행파일 검사: PE 아키텍처, Authenticode 분리/오버레이, 섹션 엔트로피/패킹·프로텍터 신호, imports (zlib/lzo/GDI/DirectX/Lua 등)
   ├─ `protector_signals` 감지 -> 원본 `runtime_target` 유지, DRM 우회·언팩 금지(정적 참고본 자동 생성 보류)
   ├─ 압축 패커 단독 감지(`UPX`/`LZEXE`) -> 원본은 유지, 언팩 사본이 있으면 `static_reference` 전용 분리
   └─ 비패킹 -> 재배치·IAT 바인딩 차이를 감안해 섹션 레이아웃·불변 코드 스팬으로 디스크<->로드 모듈 동일성 기록
4. 기성 엔진·알려진 포맷 1차 OSS 분기 (`recommended_next_step` 기준)
   ├─ oss_first_unpack_known_engine (`known_engine`) -> game-engine-deep-research 로 엔진 OSS 1차 언팩/추출 trial (설치·실행 동의 및 추가 웹 리서치 동의 분리)
   ├─ oss_first_unpack_known_format_then_ghidra (커스텀 엔진 + 실행 가능한 `oss_unpack_candidates` 존재) -> 해당 압축/패커/미들웨어 OSS 1차 해제 trial 후 미해결만 `ghidra_seed_hints` 기반 Ghidra 분석으로 인계
   ├─ narrow_rescan_once_then_static_first (불완전·0건 스캔 최우선, 또는 `unknown`) -> 범위 축소 read-only inventory 1회 후 `ghidra_seed_hints` 기반 static-first 또는 사용자 판단
   └─ static_first_ghidra_abi (`custom_engine`, 실행 가능한 OSS 언팩 후보 없음) -> `ghidra_seed_hints` 기반 ghidra-and-abi-analysis.md 직행
5. 컨테이너·압축 후보 분류 (저장 구조 != 출력 구조)
   ├─ zlib/deflate, LZSS/LZ77, RLE, Huffman, XOR stream, rolling key, 다중 청크, 커스텀 테이블
   └─ `oss_unpack_candidates`(QuickBMS/GARbro/offzip 등) trial은 사전 감사·동의 게이트 후 read-only로만 실행
6. 인코딩·폰트·스크립트 자산 분류
   └─ 출시 시기·지역 기준 소스 인코딩 후보(CP950/Big5, CP932/Shift-JIS, UTF-16LE, UTF-8) 기록
7. 첫 최소 검증 명령 1개 선정 -> <title>_profile.md/.json 작성
```

실패한 탐색(`zlib no hit`, `offzip no streams`, `XOR key length mismatch` 등)은 negative evidence로 남겨 같은 조건을 재시도하지 않는다.

## 기성·레트로 엔진 및 미들웨어 시그니처 매트릭스

동봉 스캐너(`<skill_dir>/scripts/scan_game_structure.py`, `<skill_dir>`=`game-engine-structure-scan`)는 30종 기성·레트로 엔진과 5종 미들웨어 증거를 아래 두 갈래로 분리 집계한다.

- `strong_magic`: 고유 바이너리 매직.
- `weak_path`: 0바이트를 제외한 파일명, 확장자, 디렉터리 신호(PE 확장자 실행파일명 신호는 헤더 `MZ`/`ZM` 매직 확인 필수).

`.utoc`/`.ucas` 쌍과 동일 파일의 다중 `kind`는 `unique_file_count`로 중복 제거해 `engine_class`와 `confidence`를 산정한다.

판정 기준:
- `known_engine` / `confirmed`: `strong_magic_count >= 1` AND `unique_file_count >= 2`
- `known_engine` / `strong_hypothesis`: `strong_magic_count >= 1` 또는 `unique_file_count >= 2` (매직 없는 레트로 엔진 포함, OSS 우선 분기 유지)
- `unknown` / `weak_hypothesis`: `weak_path` 1건뿐이거나 최상위 2개 엔진이 강도와 파일 수 동점(`ERR_SCAN_MIXED_ENGINE_SIGNALS`)
- `unknown` / `weak_hypothesis` (패킹 선행): 기성 엔진 시그니처가 0건이고 컨테이너와 레거시 실행파일 없이 패킹 신호만 감지된 경우
- `custom_engine` / `weak_hypothesis`: 기성 엔진 시그니처가 0건이고 PE, 레거시 실행파일, 컨테이너 중 하나 이상이 존재할 때 부여한다. 위 패킹 선행 `unknown` 판정이 우선하며, 시그니처 부재만으로 `strong_hypothesis`를 부여하지 않는다.
- 불완전 스캔(`coverage.complete == false` 또는 스캔 0건)이면 `status = "uncertain"`으로 두고 `negative_evidence`를 비운다. `small_unknown_peek_skipped > 0`이면 `coverage.complete`는 유지하되 `coverage.signature_peek_complete = false`와 `WARN_SCAN_PARTIAL_PEEK` 경고를 남기고 전체 부재 `negative_evidence` 3종을 억제한다.

아래 표의 자동 검출과 수동 확인 범위:
- 바이너리 매직과 파일명/경로 규칙은 스캐너가 자동 검출한다.
- 비-바이너리 포맷 표기(`JSON`, `LCF`, `SCI 리소스 맵`, `Scene.pck 헤더` 등)는 파일명/경로 자동 신호 이후 수동으로 확인한다.
- `대표 텍스트·자산 위치 힌트` 열은 추출 후 수동 확인 안내다.
- 확장자 목록 밖이라도 대용량(`>= 1MiB`, `--unknown-container-min-kb`로 조정) 비-평문, 비-미디어 바이너리와 압축 매직 파일은 자동 샘플링한다. 앞 8바이트 hex/ASCII 매직을 `container_candidates`(`source` 5종 정본은 `report-contracts.md` 참조)에 기록한다.
- OSS 매핑은 40개 표시 절단 전 전체 컨테이너에서 수행한다.

### 1. 모던·범용 엔진 (6종)

| 엔진 | 핵심 파일·디렉터리·DLL 신호 | 매직 바이트 | 대표 텍스트·자산 위치 힌트 |
| --- | --- | --- | --- |
| `unity` (Mono / IL2CPP) | `UnityPlayer.dll`, `GameAssembly.dll`, `mono-2.0-bdwgc.dll`, `*_Data/globalgamemanagers`, `Managed/Assembly-CSharp.dll`, `il2cpp_data/Metadata/global-metadata.dat` | `UnityFS` | `TextAsset`, `MonoBehaviour`, `sharedassets*.assets`, `resources.assets` |
| `unreal` (UE4 / UE5) | `Engine/Binaries/`, `Content/Paks/*.pak`, `.utoc`+`.ucas` IoStore 쌍, `UE4`/`Unreal` DLL | Pak footer `E1 12 6F 5A` (LE `0x5A6F12E1`) | `.locres`, `.uasset`/`.uexp` (`FText` String Table) |
| `godot` | `.pck` 또는 실행파일 tail `GDPC` | `GDPC` | `.translation`, `.po`, `.csv`, `.gd`/`.gdc` |
| `gamemaker` | `data.win`, `audiogroup*.dat` | `FORM` + `GEN8` | `STRG` 청크, 외부 언어 JSON/INI |
| `xna_monogame_fna` | `.xnb`, `Microsoft.Xna.Framework.dll`, `MonoGame.Framework.dll`, `FNA.dll` | `XNBw`, `XNBm`, `XNBx` | `Content/*.xnb` 직렬화 리소스 |
| `adobe_air_flash` | `Adobe AIR/`, `.swf` | `FWS`, `CWS`, `ZWS` | SWF 텍스트 태그, 외부 XML/JSON |

### 2. 클래식·레트로 PC RPG·어드벤처·FPS (8종)

| 엔진 | 핵심 파일·디렉터리·DLL 신호 | 매직 바이트 | 대표 텍스트·자산 위치 힌트 |
| --- | --- | --- | --- |
| `infinity_engine` | `chitin.key`, `dialog.tlk`, `.bif` | `KEY V1  `, `TLK V1  `, `BIFFV1  ` | `dialog.tlk` 문자열 테이블 및 `.bif` 내부 리소스 |
| `aurora_odyssey` | `dialog.tlk`, `.erf`/`.mod`/`.hak`, `.rim` | `TLK V3.0`, `ERF V1.0`, `MOD V1.0`, `HAK V1.0`, `RIM V1.0` | `dialog.tlk`, `.dlg` 대화·모듈 리소스 |
| `gamebryo_creation` | `.esm`/`.esp`, `.bsa`, `.ba2`, `data/strings/*.strings` | `TES3`, `TES4`, `BSA` (`+ NUL`), `BTDX` | 플러그인 레코드, `.strings`/`.dlstrings`/`.ilstrings` |
| `source_goldsrc` | `.vpk`, `.wad`, `tier0.dll`, `vstdlib.dll` | `34 12 AA 55` (VPK), `WAD2`, `WAD3` | `resource/*_*.txt`, VPK 내부 텍스트·폰트 |
| `idtech_build` | `.pak`, `.wad`, `.grp` | `PACK`, `IWAD`, `PWAD`, `KenSilverman` | 팔레트 비트맵 폰트, 내부 정의·스크립트 텍스트 |
| `ags` | `acsetup.cfg`, `.ags`/`.dat`, `.tra`, `game28.dta`/`ac2game.dta` | `CLIB` (`+ 1A`), `AGSTranslation` (`+ NUL`) | `.trs`/`.tra` 번역 테이블, 내장 대사 테이블 |
| `wintermute` | `.dcp`, `wme.exe`, `string.tab` | `DE AD C0 DE` + `JUNK` | `string.tab` 문자열 테이블, 스크립트 자산 |
| `sierra_sci` | `resource.map`, `resource.000`, `resource.cfg` | SCI 리소스 맵 | 메시지/텍스트 리소스, 뷰·폰트 테이블 |

### 3. 일본·동아시아 레거시 VN·RPG (16종)

| 엔진 | 핵심 파일·디렉터리·DLL 신호 | 매직 바이트 | 대표 텍스트·자산 위치 힌트 |
| --- | --- | --- | --- |
| `rpgmaker_mv_mz` | `www/data/System.json` 또는 `data/System.json`, `js/rpg_core.js`/`rmmz_core.js`, `nw.exe`, `.rpgmvp`/`.png_` | JSON | `data/*.json` (맵·이벤트·DB), 플러그인 JS |
| `rpgmaker_rgss` | `RGSS1*.dll`/`RGSS2*.dll`/`RGSS3*.dll`, `.rgssad`/`.rgss2a`/`.rgss3a`, `.rxdata`/`.rvdata`/`.rvdata2` | `RGSSAD` (`+ NUL`) | Ruby Marshal 데이터 파일 (`Data/*.r*data*`) |
| `rpgmaker_2k_2k3` | `RPG_RT.exe`, `RPG_RT.ldb`, `RPG_RT.lmt`, `.lmu` | LCF 구조 | `RPG_RT.ldb` 및 `Map*.lmu` |
| `renpy` | `renpy/` 디렉터리, `.rpa`, `.rpyc` | `RPA-3.0`, `RPA-2.0` | `game/*.rpy`, `game/tl/<lang>/` |
| `kirikiri` | `.xp3`, `krkr*.dll`/`tvp*.dll`, `.tjs`, `.ks` | `XP3\r\n \n...` | `.ks` 시나리오, `.tjs` 스크립트 |
| `wolf_rpg` | `Data.wolf`/`.wolf`, `Data/BasicData/` | `DX` | `.mps` 맵, `.dat` 공통 이벤트/DB |
| `bgi_ethornell` | `BGI.exe`, 암호화/압축 아카이브 | `PackFile    `, `BURIKO ARC20` | 스크립트 바이너리 및 리소스 아카이브 |
| `artemis` | `root.pfs`, `.pfs` | `pf8`, `pf6` | Lua/AST 시나리오 스크립트 |
| `nscripter_onscripter` | `nscript.dat`, `arc.nsa`/`arc.sar` | NSA/SAR 테이블 | `nscript.dat` 또는 `0.txt` |
| `tyrano_electron` | `resources/app.asar`, `tyrano/` 디렉터리 | ASAR 헤더 | `.ks` 시나리오, `data/scenario/` |
| `alicesoft_system` | `.afa`, `.alk`, `.ain`, `.ald`, `AliceStart.ini`, `System40.exe` | `AFAH`, `ALK0`, `AI2` (`+ NUL`), `VERS` | `.ain` 스크립트 문자열, `.afa`/`.ald` 리소스 |
| `reallive_siglus` | `SiglusEngine.exe`/`RealLive.exe`, `Scene.pck`, `Gameexe.dat`, `seen.txt` | `Scene.pck` 헤더 | `Scene.pck`/`.se` 시나리오, `Gameexe.dat` 설정 |
| `catsystem2` | `.int`, `.cst`, `cs2.exe` | `KIF` (`+ NUL`), `CatScene` | `.cst` 시나리오 스크립트 |
| `yuris` | `.ypf`, `.ybn` | `YPF` (`+ NUL`), `YSTB` | `.ybn` 바이트코드 스크립트 |
| `majiro` | `.arc`, `.mjo` | `MajiroArcV`, `MajiroObj` | `.mjo` 컴파일 스크립트 |
| `qlie` | `GameData/*.pack` (EOF trailer 검사) | trailer `FilePackVer` | `.pack` 내부 시나리오·정의 텍스트 |

### 4. 미들웨어 (분리 보고, 5종)

| 미들웨어 | 핵심 파일·확장자·DLL 신호 | 매직 바이트 | 판정 원칙 |
| --- | --- | --- | --- |
| `criware` | `.cpk`, `.acb`, `.awb`, `cri_ware_*.dll`, `.usm`(영상 전용·컨테이너 프로브 제외) | `CPK `, `@UTF`, `AFS2`, `CRID` | 엔진 판정에 섞지 않고 별도 `middleware_signals`로 기록(`.usm` 단독은 OSS 추출 후보 미생성) |
| `fmod` | `fmod*.dll`, `.bank`, `.fsb` | FMOD 은행 헤더 | 동일 |
| `wwise` | `.pck`, `.bnk` | `AKPK`, `BKHD` | 동일 |
| `bink` | `bink*.dll`, `.bik` | Bink 헤더 | 동일 |
| `steam_api` | `steam_api.dll`, `steam_api64.dll` | PE DLL | 동일 |

## PE 패커·프로텍터·컴파일러 정량 지표표

| 지표 | 판정 기준 | 의미·주의점 |
| --- | --- | --- |
| 섹션 Shannon 엔트로피 | `< 6.5` | 일반 코드·데이터(비압축 추정) |
| 섹션 Shannon 엔트로피 | `6.5 ~ 7.2` | 리소스 압축·난독화 혼합 가능성 |
| 섹션 Shannon 엔트로피 | `>= 7.2` (`.rsrc` 제외 / `.rsrc`) | 일반 섹션은 `high_entropy`(`packed_or_encrypted_suspect`), `.rsrc`는 `rsrc_high_entropy`(`compressed_resource_section`)로 분리한다. 다만 `PE32+`(x64/ARM64) 예외 테이블(`.pdata`/`.xpdata`)과 Unity 플러그인 경로(`_data/plugins/`) `lib_burst_generated.dll`은 휴리스틱 고엔트로피에서 제외하며 예외 발동 시 `no_pe_packing_signal_detected` 부재 근거도 억제한다. 실제 패커와 프로텍터 섹션명 탐지는 유지한다. |
| 가상 전용 섹션 | `SizeOfRawData == 0` AND `VirtualSize > 0` (`.bss`/`.tbss`/`bss`/`.tls`/`tls`, Unity 플러그인 경로 `_data/plugins/`의 `lib_burst_generated.dll` 제외) | 언팩 스텁 메모리 영역 의심 |
| 일반 압축 패커 섹션 | `UPX0`/`UPX1`, `.aspack`/`.adata`, `.petite`, `pec1`/`pec2`(PECompact), `MEW`, `.nsp0`~`.nsp2`(NSPack), `.wwp32`(WWPack32), `.neolit`(Neolite), `.rlpack`(RLPack), `.mpress1`/`.mpress2`(MPRESS) | `UPX`는 정적 분석 참고본(`static_reference_only`) 후보로 보고 나머지는 `unmapped_known_formats`로 보고한다(Detect It Easy 식별 권장). 동일 파일에 프로텍터가 공존하면 정적 언팩 후보도 보류한다. |
| DRM·프로텍터 섹션 | `.vmp0`/`.vmp1`(VMProtect), `.themida`/`.winlice`(Themida/WinLicense), `.enigma1`/`.enigma2`(Enigma), `.aspr`(ASProtect), `.bind`(SteamStub), `.cms_t`/`.cms_d`/`.securom`(SecuROM), `stxt371`/`stxt774`(SafeDisc), `.sforce1`~`.sforce3`(StarForce) | 별도 `protector_signals`로 분리하고 `oss_unpack_candidates`에서 제외한다. 식별과 정상 실행 관찰만 허용하며 DRM 우회, 언팩, 수정 EXE 재배포를 금지한다. |
| PE 오버레이·Authenticode | DataDirectory index 4(file offset + size) 서명 테이블 제외 후 잔여 바이트 `>= 16B` | 서명 테이블과 8바이트 정렬 패딩을 오버레이 오인에서 제외하고 잔여 오버레이의 `overlay_magic` 검사 |
| PE 포맷·CLR 헤더 | `PE32`(x86) vs `PE32+`(x64/ARM64), CLR DataDirectory RVA `!= 0` | `.NET` 관리 어셈블리 여부와 ABI 계열 1차 확정 |

## 1990년대 고전 DOS 패킹·익스텐더·압축 포맷 지표표

동봉 스캐너(`<skill_dir>/scripts/scan_game_structure.py`)는 non-PE `MZ`/`ZM` 실행파일(`legacy_executables`)과 1990년대 고전 설치·아카이브 압축 매직을 read-only로 식별한다. 언패킹 결과는 정적 분석 참고본(`static_reference`)으로만 분리하며 DRM 우회·crack 용도로 사용하지 않는다.

| 분류 | 포맷 / 기술 | 시그니처·매직·확장자 | 초기 분석 메모 |
| --- | --- | --- | --- |
| DOS 실행파일 패커 | `PKLITE` | 앞 `128B` 내 `PKLITE` | MZ 스텁 압축, `unmapped_known_formats` 보고(수동 정적 참고본 검토) |
| DOS 실행파일 패커 | `LZEXE` | 오프셋 `24..48` 내 `LZ09` / `LZ91` | `unlzexe` 등 정적 분석용 언패커 후보(`static_reference_only`) |
| DOS 실행파일 패커 | `EXEPACK` | 스텁 `64KiB` 내 `Packed file is corrupt` | Microsoft 고전 링커 압축(고메모리 로드 버그 문구) |
| DOS 실행파일 패커 | `DIET` | 오프셋 `24..64` 내 `dlz` / `diet`(대소문자 무관) | MZ 실행파일 압축 스텁 |
| DOS 실행파일 패커 | `WWPACK` | 스텁 앞 `2KiB` 내 `WWPACK` | DOS 실행파일 패커 |
| DOS 실행파일 패커 | `UPX-DOS` | 스텁 앞 `4KiB` 내 `UPX!` | 공식 `UPX` 도구로 `static_reference` 참고본 추출 가능 |
| 32-bit DOS 익스텐더 | `DOS/4GW`, `DOS/32A`, `PMODE/W`, `CauseWay`, `DJGPP/CWSDPMI` | 스텁 내 `DOS/4GW`, `DOS/32A`, `PMODE/W`, `CauseWay`, `CWSDPMI`/`GO32` | 16비트 real-mode 스텁이 아니라 32비트 protected-mode 본체 오프셋 분리 필요 |
| 레거시 실행파일 포맷 | `Win16 NE`, `DOS LE`, `OS/2·DOS LX` | 오프셋 60 포인터 위치 `NE` / `LE` / `LX` | 일반 PE와 분리해 `legacy_executables`에 기록 |
| 고전 설치·압축 | Microsoft `SZDD` / `KWAJ` | `SZDD 88 F0 27 33` / `KWAJ 88 F0 27 D1` (`.ex_`·`.da_` 등) | `libmspack` 계열로 압축 해제 시험 |
| 고전 압축 아카이브 | `LHA / LZH` | 오프셋 `2..7` 메서드 태그 `-lh0-`, `-lh1-`, `-lh4-`부터 `-lh7-`, `-lzs-`, `-lz4-`, `-lz5-` (`.lzh`/`.lha`) | PC-98/일본 DOS 게임에서 빈발, `lhasa` 계열 후보 |
| 고전 설치 아카이브 | Microsoft `CAB` / InstallShield `CAB` | `MSCF 00 00 00 00` / `ISc(` (`.cab`/`.hdr`) | `libmspack` / `unshield` 계열로 추출 시험 |
| 고전 압축 아카이브 | `ARJ` | `.arj` + 선두 `60 EA` | 확장자 조건 병행으로 2바이트 오탐 방지(`unmapped_known_formats` 표준 아카이브로 기록) |

## Data-Before-Code 원칙

데이터 설계·세이브 잔류·입력 오염이 증상을 설명할 수 있는 국소 이상 동작, 한·중 혼재 출력, 예상과 다른 텍스트 노출이 나타났을 때의 기본 1차 진단 순서다.

1. **L0 고정 데이터 디코드 먼저 확인**: 적 속성저항, 스탯, 성장률, 면역 플래그, 스크립트 조건문 등 데이터 설계가 원인인지 먼저 판정한다. 예를 들어 고정 데이터의 내재 저항이나 면역 플래그로 인한 0데미지를 실행 버그로 오인한 사례가 있다.
2. **세이브 슬롯 잔류(save residue) 분리**: 구 세이브에 저장된 이전 문자열과 fresh 세이브를 분리해 재현한다.
3. **`source_lock` 순정 해시 대조**: 빌드 입력에 과거 팬 패치나 legacy 오버레이 파일이 섞이지 않았는지 원본 해시와 대조한다.

단, L0 변경과 로드가 이미 증명된 UI 미표시, 렌더러 잔상, 캐시 문제는 위 항목을 반복하지 않는다. 확보된 증거층(`surface-and-runtime-ownership.md`, `encoding-and-font-analysis.md`)에서 바로 역추적한다.

## 시리즈·인접 타이틀 재사용 경계표

같은 시리즈나 유사 엔진이라도 "알고리즘 가족"만 재사용 후보로 두고, "인스턴스 값"은 절대 복사하지 않는다.

| 구분 | 재사용 후보 (로컬 검증 전 `strong_hypothesis`/`weak_hypothesis`) | 절대 복사 금지 (반드시 로컬 재탐색·재증명) |
| --- | --- | --- |
| 컨테이너 | 아카이브 헤더 구조·암호화/파싱 **알고리즘 가족** | **키 테이블 VA/파일 오프셋**, 버전 변종, 엔트리 크기 |
| 압축·리팩 | 다중 청크·XOR 토큰 분해 **분석 방식** | 청크 플래그 변종, 압축 writer 구현(bounded-span writer 이식 금지 등) |
| 폰트 | 슬롯 수식 가족 (예: `cell^2 + header` 구조 개념) | 실제 슬롯 수·폰트 셀 크기별 바이트 오프셋·사용 폰트 크기 가정 |
| 인코딩·텍스트 | DBCS 1바이트/고바이트 토크나이저 가족 추론 | 함수 주소(VA/RVA), 문자열 래퍼 오프셋, 제어코드 매핑 |
| 워크북·파이프라인 | `stable_id`, 컬럼 가변성, `suite_manifest.json` 구조 | 이전 타이틀의 번역값·고유 해시·런타임 `site_id`·exact bytes |

## `<title>_profile.md` & `.json` 계약

저장 위치: `tooling/notes/<title>_profile.md` 및 `.json`. `.json` 파일은 `report-contracts.md`의 공통 JSON 스키마(`root_kind`, `rel_path`, `sha256`, `failure_type`, 정규 `confidence` enum)를 준용한다.

필수 항목:
- `title_id`, `root_kind`별 상대 경로 규칙, `runtime_target`(스캐너 `runtime_target_candidates` 검증 후 확정), `static_reference`
- `engine_class`(`known_engine` | `custom_engine` | `unknown`), `confidence`, `coverage`, `negative_evidence`, `recommended_next_step`
- 스캐너 인계 필드:
  - `oss_unpack_candidates`: 1차 OSS 해제 후보
  - `protector_signals`: 분리된 DRM 및 프로텍터 식별 신호
  - `unmapped_known_formats`: 표준 아카이브 및 미매핑 패커
  - `ghidra_seed_hints`: 정적 분석 시드, 주의점, 앵커
- 점검기 판정 연동 필드(선택):
  - `narrow_rescan_completed`: 재스캔 수행 여부
  - `growth_supported`: 런타임 확장 가능 여부
  - `budget_verified` 및 `runtime_budget_evidence`: trace 부재 시 주입된 `dev`/`artifact`/`game` 실재 파일 선언적 근거. JSON이면 비공란, 오류 없음, 타이틀 일치를 확인하며 표면별 성장 안전성은 프로젝트 분석 책임이다.
  - `requires_glyph_registry`: 커스텀 글리프 레지스트리 필수 여부
- 컨테이너, 압축, 인코딩, 폰트, 스크립트 후보 매트릭스(`evidence`, `confidence`, `next_test`)
- `confirmed`, `strong_hypothesis`, `weak_hypothesis`, `unknown` 분리. 시리즈 선례는 로컬 증명 전까지 `strong_hypothesis` 또는 `weak_hypothesis`로 둔다.
- 실행 가능한 다음 단일 검증 명령과 stale 무효화 조건(원본 해시 또는 게임 버전 변경)
- 선택 항목 `release_topology`(`single-repo` | `dual-repo`, 온보딩 초안용). 릴리즈 착수 시 정본은 `tooling/agent_context/pipeline.md`나 프로젝트 전용 release contract가 우선한다.

## 지식 승격 및 강등 기준

```text
Observation (<artifact_dir>/reports/)
  -> Evidence packet (tooling/notes/*_evidence_packet.md)
  -> Per-title profile (tooling/notes/<title>_profile.*)
  -> Series note (둘 이상 타이틀에서 확인된 판단 방식·주의점만)
  -> Reusable rule (타이틀 고유명 없이도 유효하고 실패 비용을 줄이는 절차)
```

강등·승격 금지 조건: 단일 타이틀의 offset·key·table에만 의존, 특정 선택 도구를 필수로 만듦, 반례 존재·fallback 부재, static proof만으로 runtime 동작 단정.

## 다작품 분석 기반 주의점 & 프로필 템플릿

> 주의: 아래 항목은 여러 PC/레거시 타이틀 분석에서 반복 확인된 범용 주의점이다. 모든 주소·키·오프셋·포맷 변종은 대상 타이틀에서 반드시 로컬 재증명한다.

- **EXE/DLL stem 충돌**: 실행파일과 동반 DLL의 이름 stem이 같을 때 출력이 덮어씌워질 수 있으므로 Ghidra export에 full filename(`name.ext`)을 사용한다.
- **DRM 활성 본체 vs 정적 참고본**: 실제 런타임 타깃과 언팩된 정적 참고 바이너리를 엄격히 분리하고, 훅 검증은 로드된 모듈 메모리 기준으로 수행한다.
- **패킹/암호화 negative xref 함정**: 디스크 바이너리 패킹·암호화로 정적 xref가 0건이어도 런타임 경로 부재를 단정하지 않으며, 컨테이너 쓰기는 좌표별 dedupe를 강제한다.
- **알고리즘 가족 vs 키 VA 분리**: 유사한 아카이브 헤더·암호화 알고리즘 가족이라도 타이틀별 키 테이블 VA·청크 플래그는 상이하므로 반드시 로컬 재탐색한다.
- **다중 청크 writer 이식 금지**: 다중 청크·다중 바이트 XOR 컨테이너에 단일 청크/bounded-span writer를 그대로 이식하지 않는다.
- **고정 슬롯 vs 가변 길이 & UI 소비자 분리**: 고정폭 슬롯(종단 바이트 예산)과 가변 길이(free-length 포인터 재배치) 표면을 분리하고, 정적 레코드 ID와 실제 UI 패널 호출 경로가 다를 수 있음을 가정한다.
- **legacy 오버레이 입력 혼용 금지**: 과거 팬 패치나 legacy 오버레이 스테이징 파일을 `source_lock` 빌드 입력으로 섞지 않는다.

신규 타이틀 프로필 기본 항목: 엔진 계열/연도/인코딩 후보, 컨테이너 후보, 스크립트·텍스트 브리지 후보, 폰트 방식 후보, 선례 참조 여부, cross-title 주의점, repo-local 노트 경로(상대).

## 다음 단계

- **Ghidra Headless, ABI 교차검증, 래퍼/Growth 게이트** -> `ghidra-and-abi-analysis.md`
- **다단 컨테이너 분해, Span Dedupe, 무결성 리팩** -> `container-and-repack-analysis.md`
- **텍스트 표면 분류, UI Callsite 역추적** -> `surface-and-runtime-ownership.md`
