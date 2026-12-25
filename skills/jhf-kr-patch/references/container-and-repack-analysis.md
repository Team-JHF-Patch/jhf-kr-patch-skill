# Container And Repack Analysis

## 목적

아카이브, 컨테이너, 압축/암호화 계층을 번역 및 출력 계층과 분리해 분석한다. 아래 4가지 게이트를 모두 통과한 컨테이너만 안전하게 리팩한다.

- 100% read-only 디코드
- no-op round-trip
- 좌표별 dedupe 및 부분 중첩 차단
- 재디코드 내용 검증

**1차 외부 OSS trial 연동**: 알려진 엔진, 압축, 패커, 미들웨어는 `game-engine-deep-research`의 외부 OSS 1차 추출 및 해제 trial을 먼저 시도한다. round-trip까지 충족하면 바로 워크북과 파이프라인으로 진입한다. OSS 미지원, 리팩 불가, 커스텀 구조만 스캐너의 `ghidra_seed_hints`와 프로브 결과를 바탕으로 아래 커스텀 분해에 진입한다.

## 다단 컨테이너 분해 분석

압축 플래그가 있어도 단순 zlib로 단정하지 않고, 계층을 아래 순서로 분해해 각각 검증한다.

```text
header / version / footer / entry table
  -> seed / key-token generator (타이틀별 키 테이블 VA/파일 오프셋 재확인)
  -> XOR / 스트림 치환 변환
  -> 다중 청크 테이블 / 정렬(alignment) / 플래그
  -> flag별 inflate 또는 raw copy payload
  -> checksum 검증
```

컨테이너 유형별 주의점(알고리즘 가족만 참고하고 인스턴스 값은 복사하지 않는다):

- **암호화 래퍼 아카이브**: header, version, entry 크기가 비슷해도 타이틀별 키 테이블 VA와 시드가 다를 수 있으므로 로컬에서 재탐색한다.
- **다중 청크와 XOR 스트림 컨테이너**: 단순 zlib가 아닌 seed/key-token, 다중 바이트 XOR, 다중 청크 구조일 수 있다. 한 타이틀의 bounded-span writer를 다른 타이틀의 다중 청크 컨테이너에 그대로 이식하지 않는다.
- **index/payload 분리 pack과 LZSS 계열**: index table과 payload 영역이 분리되어 있으면 free-length 재삽입 시 모든 포인터와 오프셋을 전수 재배치하고 decode-back을 검증한다.

### 확장자 없는 리소스 및 독자 바이너리 초기 정량 프로브 기준

`<skill_dir>/scripts/scan_game_structure.py`(`<skill_dir>`=`game-engine-structure-scan`)는 아래 대상에 대해 read-only 심층 프로브를 수행한다.

- 대상: 확장자 없는 바이너리 리소스(`extensionless_binary`, `--extensionless-min-kb`, 기본 `64KB`)와 미지 확장자 가족(`unknown_extension_groups`, 평문 제외).
- 배분 방식: 상위 40개 컨테이너 안에서 `(ext, top_dir)` 그룹별 대표 1개씩을 우선 배정하고, 남은 칸을 크기순으로 채워 최대 16개까지 프로브한다.

| 프로브 항목 | 관측 값·기준 | 초기 구조 해석·다음 단계 |
| --- | --- | --- |
| 분할 엔트로피 (`header`/`body`/`tail`) | `header < 5.8`, `body >= 7.0` | 평문 인덱스/헤더 + 압축 또는 암호화 payload (`plain_index_plus_compressed_or_encrypted_payload`) |
| 분할 엔트로피 (`header` 높음, `tail` 낮음) | `header >= 7.0`, `tail < 5.8` | 압축·암호화 payload + 꼬리 평문 인덱스 (`compressed_payload_plus_plain_footer_index`) |
| 분할 엔트로피 (`body` 낮음, `tail` 높음) | `body < 5.8`, `tail >= 7.0` | 평문 본문 + 꼬리 고엔트로피 영역 (`plain_body_plus_high_entropy_tail`) |
| 분할 엔트로피 (전체 높음/낮음) | `header`·`body` 모두 `>= 7.5` / `header`·`body` 모두 `< 5.8` | 전체 암호화·압축(`whole_file_encrypted_or_compressed`) / 비압축·고정 레코드 묶음(`uncompressed_or_structured_pack`) |
| 임베디드 압축 (`embedded_compression`) | `zlib_stream_verified`(EOF까지 해제 `>= 16B`), `zlib_prefix_decoded`(잘린 스트림 앞 `>= 64B` 해제), `gzip_member`(실제 해제 `>= 16B`), `bzip2_stream`(`BZh[1-9]` + `1AY&SY` 블록 매직), `lz4_frame`, `zstd_frame`, `xz_stream`, `zip_local`, `ms_cab`, `installshield_cab`, `ms_szdd`, `ms_kwaj`, `lha_method_tag`(`-lh1-`, `-lh4-`~`-lh7-`) | offset 0 이후 커스텀 헤더 뒤 압축 스트림 존재(`zlib_scan_capped` 포함, 외부 컨테이너 동일 offset 0 매직 제외) -> `offzip` 또는 단일 청크 추출 시험 |
| 난독화 힌트 (`obfuscation_hints`) | `dominant_byte_stat`은 통계로만 기록한다. 비-평문 바이너리(표본 `>= 1024B`, 최빈 바이트 `!= 0` & 비율 `>= 0.15`)에서 해당 바이트 XOR 복호 시 알려진 매직 출현, ASCII 파일명 `>= 2`건 증가, 가독 비율 급상승 중 하나가 성립할 때만 기록한다. | 단일 바이트 XOR 의심 (`single_byte_xor_suspect`) |
| 인덱스·PE 오버레이 (`index_hints`, `overlay_size`) | 소형 파일 중복 방지가 적용된 앞/끝 ASCII 파일명 패턴 수, `<4I` 파일 크기 이내 값, Authenticode 서명을 제외한 PE 오버레이(`overlay_size > 0`, `overlay_magic`) | 엔트리 테이블·스트라이드 역추적 또는 실행파일 내장 아카이브 분리 |

## 100% Read-Only Decode 및 No-Op Round-Trip 게이트

- `decode_all_entries=true`(전 엔트리 성공)가 아니거나 누락 엔트리 원인이 설명되지 않으면 워크북 통합과 번역 리팩 진입을 보류한다.
- **빈 공식 워크북 빌더 no-op**: 수정된 번역을 넣기 전에 빈 공식 워크북 입력 결과 아카이브 전체가 원본과 `byte-identical`이어야 한다. 1바이트라도 불필요하게 바뀌면 파이프라인 버그로 보고 먼저 수정한다.
- **포맷 분석용 강제 rebuild round-trip**: 명시적으로 허용된 포맷에 한해 원본 payload 강제 재빌드 시 헤더, 엔트리 순서, 메타데이터, 재디코드 payload 일치를 `contract-equivalent`로 인정한다. 단, 강제 rebuild 통과가 빈 워크북 no-op의 바이트 변경을 정당화하지 않는다.

## 파서 구조 식별자와 대량 주석 분리

- 스크립트 아카이브에는 수십만~수백만 줄의 주석이 섞여 있을 수 있다. 주석 라인은 추출 단계에서 표시 텍스트와 분리해 카운트만 기록하고 워크북을 오염시키지 않는다.
- **파서 구조 식별자 보존**: 대괄호(`[...]`) 섹션 키, LHS 파서 키, 명령어 토큰처럼 엔진이 원문 바이트 그대로 매칭하는 식별자는 표시 인코딩 검사에서 분리해 source-exact로 보존한다. 값(value), 대사, UI 표시 문자열의 인코딩 오류는 계속 hard failure로 차단한다.

## 안전 리팩 6단계 계약

0. **원본 백업과 SHA-256 취득**: 리팩 대상 컨테이너 원본을 `<artifact_dir>/stage/backup/`(또는 `<backup_root>`)에 복사하고 SHA-256을 루트 상대 매니페스트로 기록한다. 완료 전에는 다음 단계로 넘어가지 않는다.
1. **매니페스트 로드, 좌표별 Dedupe, 부분 중첩 차단**:
   - 논리 좌표 키는 `(rel_path, entry_id, data_offset, span)`을 사용한다. 이 키로 물리 아카이브와 다단 컨테이너 내부의 엔트리 및 청크 계층을 구분해야 한다. 단일 평면 파일은 `entry_id=""`로 두고 오프셋 기준을 명시한다.
   - 완전 일치(`exact duplicate`): 같은 좌표와 같은 치환값만 1회 쓰기로 dedupe한다. 같은 좌표에 다른 치환값이 오면 즉시 fail-closed 중단한다.
   - 물리 출력 버퍼 검사 및 부분 중첩 차단: 실제 쓰기 전에 같은 물리 출력 버퍼에 매핑된 모든 구간을 `entry_id`와 무관하게 비교한다. 서로 다른 엔트리 간 공유나 부분 중첩(`partial/nested overlap`)을 찾고, 공유 구간은 명시적으로 검증된 동일 치환만 허용한다. 물리 매핑, 원본 경계, 기대 바이트, 쓰기 범위 중 하나라도 미확인인 항목은 즉시 fail-closed 중단한다.
2. **인코딩 및 예산 통과, 빈 결과 차단**:
   - 변환, 종단 바이트, 포인터 재계산 규칙은 `encoding-and-font-analysis.md`를 따른다.
   - 인코더가 실패 상태나 빈 바이트를 반환하면 후보 파일을 디스크에 쓰지 않고 `all_ok=False`와 실패 상태를 리포트에 남긴다.
3. **컨테이너 재빌드와 분리 집계**:
   - 원본 엔트리 순서, 메타데이터, 정렬을 보존한다.
   - dedupe 정합성 혼선을 막기 위해 `manifest_row_count`(매칭 워크북 행 수), `unique_write_span_count`(dedupe 후 고유 쓰기 스팬 수), `changed_entry_count`(변경 엔트리 수)를 따로 기록한다.
4. **재디코드 내용 및 비변경 영역 검증**:
   - 생성된 아카이브를 즉시 다시 read-only 디코드해 `header`, `footer`, `checksum`, `entry_count`를 확인한다.
   - 변경 대상으로 지정한 모든 `stable_id`와 스팬의 재디코드 결과 일치를 확인한다. 비변경 엔트리와 인접 레코드의 논리 payload가 그대로 보존됐는지도 함께 검증해 JSON 리포트로 남긴다.
   - 빈 공식 워크북 `no-op`(`byte-identical`), 강제 rebuild round-trip(`contract-equivalent`, 허용 포맷 한정 및 payload 일치 포함), 번역 리팩 입력(재디코드 내용 검증) 기준을 구분해 판정한다.
5. **스테이지 apply -> restore 해시 대조**:
   - `<game_root>`가 아닌 `<artifact_dir>/stage/`에서 적용 후 복원한다. 복원된 파일 SHA-256이 0단계 원본 해시와 정확히 일치하는지 검증한다.

## 산출물

```text
<artifact_dir>/patch_build/
<artifact_dir>/reports/<title>_container_contract_report.json
<artifact_dir>/reports/<title>_repack_contract_report.json
tooling/scripts/inspect_<title>_container.py
tooling/scripts/build_<title>_patch_archives.py
```

## 금지

- 부분 중첩 스팬이나 원본 기대 바이트 미확인 항목을 허용한 채 컨테이너를 덮어쓰지 않는다.
- 구조 및 개수 검증 통과만으로 의도한 엔트리 내용과 비변경 영역 보존 검증을 생략하지 않는다.
- 리팩 성공을 런타임 로드나 화면 표시(L4) 증거로 승격하지 않는다.

## 다음 단계

- **텍스트 표면 분류, UI Callsite 역추적, 런타임 탐침** -> `surface-and-runtime-ownership.md`
- **인코딩, 종단 예산, 커스텀 글리프 provenance** -> `encoding-and-font-analysis.md`
- **실패 시 단일 변수 안정화 루프** -> `troubleshooting-and-repair.md`
