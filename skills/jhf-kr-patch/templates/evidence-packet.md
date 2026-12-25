---
type: evidence-packet
status: active
target: "<title/surface>"
updated: YYYY-MM-DD
---

# Evidence Packet: <target/task>

> 모든 경로는 호스트 절대경로 없이 `root_kind` (`dev|game|artifact|backup|deploy|save|temp`) + 루트 상대 POSIX `rel_path`로만 적는다.

## Target Identity

- Logical roots: `dev_root` / `game_root` / `artifact_dir` / `backup_root` (선택: `deploy_target`, `save_root`, `temp_root`)
- Runtime target (`game`):
- Static reference binary (`dev` / `artifact`, 참고 전용):
- Structure scan report (`coverage.complete`, `status`, `recommended_next_step`):
- 1st-pass OSS unpack trial (승인 여부·출처/버전·SHA 감사·실행 여부·결과):
- Source lock / `_originals/manifest.json` hash:
- Open text layer: `L0 Storage | L1 Runtime source | L2 Lookup | L3 Visible cache | L4 Render`
- Forbidden actions:

## Confirmed Facts

- [CONFIRMED]

## Hypotheses

- [STRONG HYPOTHESIS]
- [WEAK HYPOTHESIS]

## Unknowns

- [UNKNOWN]

## Static & ABI Map

- Architecture / compiler / ABI family:
- Ghidra seed hints (`primary_binaries` / `packing_caveats` / `suggested_anchors`):
- Ghidra project/export (full-filename label):
- Disassembly ABI cross-check (예: x86 `mov ecx`/`push`/`ret N`, x64/기타는 해당 ABI 기준):
- Growth gate (layout/unit/ownership/SSO/CRT pair/self-alias/fail atomicity/lifetime + runtime verification): `growth_supported=false | true`
- Caller ownership / UI callsite mapping:
- Address basis (image base, VA vs RVA vs file offset):

## Resource & Encoding Map

- Archives & 100% read-only decode / no-op round-trip:
- Span coordinate & dedupe/overlap check `(rel_path, entry_id, data_offset, span)`:
- Encoding / terminator & metadata budget / byte provenance (`runtime_argument|installed_disk_pe|loaded_module_memory|candidate_pe|generated_include|historical_fixture`):
- Workbook / `glyph_registry.json` (or seeded registry) / CSV 0-diff parity:

## Hook Safety & Design Contract

- Chosen layer / rejected layers:
- Target module & loaded-module signature match (`exact bytes are law`):
- Trampoline `copy_len` / rel-branch relocation / thread safety / `FlushInstructionCache` / `readable_range` / detach / burst latch:
- Rollback & stop conditions:

## Proof Layers

| Layer | Status | Evidence (`root_kind:rel_path` / hash) |
| --- | --- | --- |
| Extraction | pending | |
| Build/apply | pending | |
| Package/release | pending | |
| Runtime memory | pending | |
| Runtime-visible | pending | |

## Regression

| Affected | Adjacent | Restore proof |
| --- | --- | --- |

## Surface Map

- Observed surfaces:
- Unobserved surfaces:
- Save residue check (fresh vs old save):

## Next Action

- Next command (logical root options only):
- Next human gate:
- What would invalidate this plan:

## Handoff

- phase_completed:
- stop_line:
- repo_packet:
- repo_reports:
- next_command:
- human_gate:
- do_not_claim:
- invalidation_conditions:
