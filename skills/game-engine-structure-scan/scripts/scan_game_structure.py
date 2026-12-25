#!/usr/bin/env python3
"""Read-only deterministic game engine and structure scanner (stdlib only)."""

from __future__ import annotations

import argparse
import bz2
import hashlib
import json
import math
import os
import random
import re
import stat
import struct
import sys
import tempfile
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

MAX_SECTION_SAMPLE_BYTES = 4 * 1024 * 1024
HEADER_PEEK_BYTES = 64
MAX_PE_BINARIES = 100
MAX_LEGACY_EXECUTABLES = 60
MAX_IMPORTS_PER_PE = 40
MAX_CONTAINER_CANDIDATES = 40
MAX_DEEP_PROBED_CONTAINERS = 16
CONTAINER_PROBE_WINDOW_BYTES = 512 * 1024
MAX_ASSET_SAMPLES = 40
HIGH_ENTROPY_THRESHOLD = 7.2
DEFAULT_EXTENSIONLESS_MIN_KB = 64
DEFAULT_UNKNOWN_CONTAINER_MIN_KB = 1024
MAX_TITLE_LEN = 64
TITLE_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# Bounded linear character classes prevent catastrophic backtracking on binary blobs.
ASCII_FILENAME_RE = re.compile(
    rb"(?<![A-Za-z0-9_/-])[A-Za-z0-9_/-]{2,64}\.[A-Za-z0-9]{1,5}(?![A-Za-z0-9_])"
)
UNREAL_DLL_RE = re.compile(r"(?:^|[^a-z0-9])(ue4|ue5|unreal)(?:[^a-z0-9]|$)")

ACTIONABLE_OSS_ROLES = {"extract", "repack", "static_unpack_only"}
ZLIB_HEADERS: tuple[bytes, ...] = (b"\x78\x01", b"\x78\x5e", b"\x78\x9c", b"\x78\xda")
LHA_METHOD_TAGS: tuple[bytes, ...] = (
    b"-lh0-", b"-lh1-", b"-lh4-", b"-lh5-", b"-lh6-", b"-lh7-", b"-lzs-", b"-lz4-", b"-lz5-",
)
EMBEDDED_LHA_TAGS: tuple[bytes, ...] = (b"-lh1-", b"-lh4-", b"-lh5-", b"-lh6-", b"-lh7-")

# gzip_member is verified via zlib decompression separately to suppress random 3-byte hits.
EMBEDDED_FRAME_MAGICS: tuple[tuple[bytes, str], ...] = (
    (b"\x04\x22\x4d\x18", "lz4_frame"),
    (b"\x28\xb5\x2f\xfd", "zstd_frame"),
    (b"\xfd7zXZ\x00", "xz_stream"),
    (b"PK\x03\x04", "zip_local"),
    (b"MSCF\x00\x00\x00\x00", "ms_cab"),
    (b"ISc(", "installshield_cab"),
    (b"SZDD\x88\xf0\x27\x33", "ms_szdd"),
    (b"KWAJ\x88\xf0\x27\xd1", "ms_kwaj"),
)

PE_MACHINES = {
    0x014C: "x86",
    0x8664: "x64",
    0xAA64: "arm64",
}

VIRTUAL_ONLY_BENIGN_SECTIONS = {"", ".bss", ".tbss", "bss", ".tls", "tls"}
HIGH_ENTROPY_METADATA_SECTIONS = {".pdata", ".xpdata"}
KNOWN_BENIGN_COMPILED_DLL_NAMES = {"lib_burst_generated.dll"}
UNITY_MONO_OSS_TOOLS: tuple[tuple[str, str, str], ...] = (
    ("AssetRipper", "AssetRipper/AssetRipper", "extract"),
    ("UABEA", "nesrak1/UABEA", "repack"),
    ("BepInEx", "BepInEx/BepInEx", "runtime_hook"),
    ("ILSpy", "icsharpcode/ILSpy", "analyze"),
    ("dnSpyEx", "dnSpyEx/dnSpy", "analyze"),
)
HEURISTIC_PACKER_HINTS = {
    "packed_or_encrypted_suspect",
    "unpack_stub_suspect",
    "compressed_resource_section",
}

PACKER_SECTION_SIGNATURES: tuple[tuple[str, str], ...] = (
    ("upx0", "UPX"),
    ("upx1", "UPX"),
    (".vmp0", "VMProtect"),
    (".vmp1", "VMProtect"),
    (".themida", "Themida"),
    (".winlice", "Themida/WinLicense"),
    (".enigma1", "Enigma"),
    (".enigma2", "Enigma"),
    (".aspack", "ASPack"),
    (".adata", "ASPack"),
    (".bind", "SteamStub"),
    (".petite", "Petite"),
    ("pec1", "PECompact"),
    ("pec2", "PECompact"),
    ("mew", "MEW"),
    (".nsp0", "NSPack"),
    (".nsp1", "NSPack"),
    (".nsp2", "NSPack"),
    (".wwp32", "WWPack32"),
    (".neolit", "Neolite"),
    (".rlpack", "RLPack"),
    (".mpress1", "MPRESS"),
    (".mpress2", "MPRESS"),
    (".aspr", "ASProtect"),
    (".cms_t", "SecuROM"),
    (".cms_d", "SecuROM"),
    (".securom", "SecuROM"),
    ("stxt371", "SafeDisc"),
    ("stxt774", "SafeDisc"),
    (".sforce1", "StarForce"),
    (".sforce2", "StarForce"),
    (".sforce3", "StarForce"),
)

CONTAINER_MAGICS: tuple[tuple[bytes, str], ...] = (
    (b"PK\x03\x04", "zip"),
    (b"7z\xbc\xaf\x27\x1c", "7z"),
    (b"Rar!", "rar"),
    (b"\x1f\x8b", "gzip"),
    (b"\x28\xb5\x2f\xfd", "zstd"),
    (b"OggS", "ogg"),
    (b"\x89PNG", "png"),
    (b"DDS ", "dds"),
    (b"\x00\x01\x00\x00", "ttf"),
    (b"OTTO", "otf"),
    (b"SQLite format 3\x00", "sqlite"),
    (b"\x1bLua", "lua_bytecode"),
    (b"SZDD\x88\xf0\x27\x33", "ms_szdd"),
    (b"KWAJ\x88\xf0\x27\xd1", "ms_kwaj"),
    (b"MSCF\x00\x00\x00\x00", "ms_cab"),
    (b"ISc(", "installshield_cab"),
)

CONTAINER_EXTENSIONS = {
    ".pak", ".dat", ".bin", ".arc", ".afs", ".fpk", ".grp", ".res", ".vol", ".pfs",
    ".pck", ".xp3", ".rpa", ".wolf", ".cpk", ".rgssad", ".rgss2a", ".rgss3a",
    ".asar", ".win", ".nsa", ".sar", ".bank", ".fsb", ".bnk", ".acb", ".awb",
    ".bif", ".erf", ".mod", ".hak", ".rim", ".bsa", ".ba2", ".vpk", ".wad",
    ".dcp", ".xnb", ".afa", ".alk", ".ald", ".int", ".ypf", ".pack", ".ags", ".tlk",
    ".cab", ".hdr", ".lzh", ".lha", ".arj", ".z", ".ucas", ".utoc",
}
SIGNAL_MAGIC_EXTENSIONS = {
    ".swf", ".esm", ".esp", ".tra", ".ain", ".cst", ".ybn", ".mjo", ".usm",
}
SIGNAL_MAGIC_FILENAMES = {
    "chitin.key", "dialog.tlk", "data.win", "root.pfs", "app.asar",
}
MAX_SMALL_DEEP_PEEK_PER_EXT = 256
MANAGED_FRAMEWORK_PREFIXES = (
    "system.", "mono.", "mscorlib", "unityengine", "microsoft.",
    "netstandard", "unity.", "sirenix.", "newtonsoft.", "nunit.",
)
FONT_EXTENSIONS = {".ttf", ".otf", ".ttc", ".fon", ".fnt", ".bmf"}
SCRIPT_EXTENSIONS = {
    ".lua", ".luac", ".ks", ".tjs", ".rpy", ".rpyc", ".json", ".xml", ".ini", ".csv", ".txt",
}
PE_EXTENSIONS = {".exe", ".dll", ".asi", ".ocx"}
NON_CONTAINER_EXTENSIONS = PE_EXTENSIONS | FONT_EXTENSIONS | SCRIPT_EXTENSIONS | {
    ".sys", ".pdb", ".lib", ".obj",
    ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tga", ".dds", ".ico", ".tif", ".tiff", ".psd",
    ".wav", ".mp3", ".ogg", ".flac", ".wma", ".aac", ".m4a", ".mid", ".midi", ".opus",
    ".mp4", ".avi", ".wmv", ".mkv", ".mov", ".webm", ".mpg", ".mpeg", ".ogv", ".bik", ".bk2", ".usm",
    ".pdf", ".html", ".htm", ".css", ".js", ".md", ".log",
}
NON_CONTAINER_MAGICS: tuple[bytes, ...] = (
    b"MZ", b"ZM", b"OggS", b"\x89PNG", b"\xff\xd8\xff", b"BM", b"RIFF", b"DDS ",
    b"fLaC", b"ID3", b"\x00\x01\x00\x00", b"OTTO", b"BIKi", b"KB2",
)
ARCHIVE_MAGIC_LABELS = {
    "zip", "7z", "rar", "gzip", "zstd", "sqlite",
    "ms_szdd", "ms_kwaj", "ms_cab", "installshield_cab", "lha_lzh", "arj",
}
STANDARD_ARCHIVE_MAGICS = {"zip", "7z", "rar", "gzip", "zstd", "arj", "sqlite"}

ENGINE_OSS_MAP: dict[str, tuple[tuple[str, str, str], ...]] = {
    "unity": (
        ("AssetRipper", "AssetRipper/AssetRipper", "extract"),
        ("UABEA", "nesrak1/UABEA", "repack"),
        ("BepInEx", "BepInEx/BepInEx", "runtime_hook"),
        ("Il2CppDumper", "Perfare/Il2CppDumper", "analyze"),
        ("Cpp2IL", "SamboyCoding/Cpp2IL", "analyze"),
    ),
    "unreal": (
        ("FModel", "4sval/FModel", "extract"),
        ("repak", "trumank/repak", "repack"),
        ("retoc", "trumank/retoc", "repack"),
        ("RE-UE4SS", "UE4SS-RE/RE-UE4SS", "runtime_hook"),
    ),
    "rpgmaker_mv_mz": (
        ("RPGMakerDecrypter", "uuksu/RPGMakerDecrypter", "extract"),
        ("rvpacker-txt-rs", "RPG-Maker-Translation-Tools/rvpacker-txt-rs", "repack"),
    ),
    "rpgmaker_rgss": (
        ("RPGMakerDecrypter", "uuksu/RPGMakerDecrypter", "extract"),
        ("rvpacker-txt-rs", "RPG-Maker-Translation-Tools/rvpacker-txt-rs", "repack"),
    ),
    "rpgmaker_2k_2k3": (
        ("rvpacker-txt-rs", "RPG-Maker-Translation-Tools/rvpacker-txt-rs", "repack"),
    ),
    "renpy": (
        ("unrpyc", "CensoredUsername/unrpyc", "extract"),
        ("rpatool", "Codeberg official repo", "repack"),
    ),
    "godot": (
        ("GDRETools", "GDRETools/gdsdecomp", "repack"),
    ),
    "gamemaker": (
        ("UndertaleModTool", "UnderminersTeam/UndertaleModTool", "repack"),
    ),
    "kirikiri": (
        ("GARbro", "morkt/GARbro", "extract"),
        ("arc_unpacker", "vn-tools/arc_unpacker", "extract"),
    ),
    "wolf_rpg": (
        ("WolfDec", "Sinflower/WolfDec", "extract"),
    ),
    "bgi_ethornell": (
        ("GARbro", "morkt/GARbro", "extract"),
        ("arc_unpacker", "vn-tools/arc_unpacker", "extract"),
    ),
    "artemis": (
        ("GARbro", "morkt/GARbro", "extract"),
        ("arc_unpacker", "vn-tools/arc_unpacker", "extract"),
    ),
    "nscripter_onscripter": (
        ("GARbro", "morkt/GARbro", "extract"),
        ("arc_unpacker", "vn-tools/arc_unpacker", "extract"),
    ),
    "tyrano_electron": (
        ("GARbro", "morkt/GARbro", "extract"),
    ),
    "adobe_air_flash": (
        ("JPEXS", "jindrapetrik/jpexs-decompiler", "extract"),
        ("binwalk", "ReFirmLabs/binwalk", "analyze"),
    ),
    "infinity_engine": (
        ("WeiDU", "WeiDUorg/weidu", "repack"),
        ("NearInfinity", "Argent77/NearInfinity", "repack"),
    ),
    "aurora_odyssey": (
        ("xoreos-tools", "xoreos/xoreos-tools", "extract"),
    ),
    "gamebryo_creation": (
        ("xEdit", "TES5Edit/TES5Edit", "repack"),
        ("xTranslator", "MGuffin/xTranslator", "repack"),
    ),
    "source_goldsrc": (
        ("VPKEdit", "craftablescience/VPKEdit", "repack"),
        ("ValveResourceFormat", "ValveResourceFormat/ValveResourceFormat", "extract"),
    ),
    "idtech_build": (
        ("SLADE", "sirjuddington/SLADE", "repack"),
    ),
    "ags": (
        ("ags", "adventuregamestudio/ags", "repack"),
        ("agsutils", "rofl0r/agsutils", "repack"),
    ),
    "wintermute": (
        ("ScummVM", "scummvm/scummvm", "analyze"),
        ("scummvm-tools", "scummvm/scummvm-tools", "extract"),
    ),
    "sierra_sci": (
        ("ScummVM", "scummvm/scummvm", "analyze"),
        ("scummvm-tools", "scummvm/scummvm-tools", "extract"),
    ),
    "xna_monogame_fna": (
        ("xnbcli", "LeonBlade/xnbcli", "repack"),
        ("ILSpy", "icsharpcode/ILSpy", "analyze"),
    ),
    "alicesoft_system": (
        ("alice-tools", "nunuhara/alice-tools", "repack"),
    ),
    "reallive_siglus": (
        ("SiglusExtract", "xmoezzz/SiglusExtract", "repack"),
    ),
    "catsystem2": (
        ("GARbro", "morkt/GARbro", "extract"),
        ("arc_unpacker", "vn-tools/arc_unpacker", "extract"),
    ),
    "yuris": (
        ("GARbro", "morkt/GARbro", "extract"),
        ("arc_unpacker", "vn-tools/arc_unpacker", "extract"),
    ),
    "majiro": (
        ("GARbro", "morkt/GARbro", "extract"),
        ("arc_unpacker", "vn-tools/arc_unpacker", "extract"),
    ),
    "qlie": (
        ("GARbro", "morkt/GARbro", "extract"),
        ("arc_unpacker", "vn-tools/arc_unpacker", "extract"),
    ),
}

MIDDLEWARE_OSS_MAP: dict[str, tuple[tuple[str, str, str], ...]] = {
    "criware": (
        ("CriFsV2Lib", "Sewer56/CriFsV2Lib", "extract"),
    ),
}

COMPRESSION_OSS_MAP: dict[str, tuple[tuple[str, str, str], ...]] = {
    "ms_szdd": (("libmspack", "kyz/libmspack", "extract"),),
    "ms_kwaj": (("libmspack", "kyz/libmspack", "extract"),),
    "ms_cab": (("libmspack", "kyz/libmspack", "extract"),),
    "installshield_cab": (("unshield", "twogood/unshield", "extract"),),
    "lha_lzh": (("lhasa", "fragglet/lhasa", "extract"),),
    "lha_method_tag": (("lhasa", "fragglet/lhasa", "extract"),),
    "zlib_stream_verified": (
        ("offzip", "Aluigi official", "extract"),
        ("binwalk", "ReFirmLabs/binwalk", "analyze"),
        ("QuickBMS", "Aluigi official", "extract"),
    ),
    "zlib_prefix_decoded": (
        ("offzip", "Aluigi official", "extract"),
        ("binwalk", "ReFirmLabs/binwalk", "analyze"),
        ("QuickBMS", "Aluigi official", "extract"),
    ),
    "gzip_member": (
        ("binwalk", "ReFirmLabs/binwalk", "analyze"),
        ("QuickBMS", "Aluigi official", "extract"),
    ),
    "lz4_frame": (
        ("binwalk", "ReFirmLabs/binwalk", "analyze"),
        ("QuickBMS", "Aluigi official", "extract"),
    ),
    "zstd_frame": (
        ("binwalk", "ReFirmLabs/binwalk", "analyze"),
        ("QuickBMS", "Aluigi official", "extract"),
    ),
    "xz_stream": (
        ("binwalk", "ReFirmLabs/binwalk", "analyze"),
        ("QuickBMS", "Aluigi official", "extract"),
    ),
    "bzip2_stream": (
        ("binwalk", "ReFirmLabs/binwalk", "analyze"),
        ("QuickBMS", "Aluigi official", "extract"),
    ),
    "zip_local": (
        ("binwalk", "ReFirmLabs/binwalk", "analyze"),
        ("QuickBMS", "Aluigi official", "extract"),
    ),
}

# Static-reference unpacking only; never replace DRM-protected runtime executables.
STATIC_PACKER_OSS_MAP: dict[str, tuple[tuple[str, str, str], ...]] = {
    "UPX": (("UPX", "upx/upx", "static_unpack_only"),),
    "UPX_DOS": (("UPX", "upx/upx", "static_unpack_only"),),
    "LZEXE": (("unlzexe", "mywave82/unlzexe", "static_unpack_only"),),
}

DRM_OR_PROTECTOR_HINTS = {
    "SteamStub", "SecuROM", "SafeDisc", "StarForce",
    "VMProtect", "Themida", "Themida/WinLicense", "Enigma", "ASProtect",
}

IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
IO_REPARSE_TAG_SYMLINK = 0xA000000C
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400

AUX_BINARY_KEYWORDS = (
    "unins", "setup", "install", "redist", "vcredist",
    "dxsetup", "crash", "updater", "config", "editor", "unitycrashhandler",
    "start_protected_game", "easyanticheat", "battleye", "beclient", "beservice",
    "anticheat", "crashreport", "ue4prereq", "ueprereq",
)
BACKUP_NAME_MARKERS = (".bak", ".old", ".orig", "unpacked", "decrypted", "dump")


def shannon_entropy(data: bytes) -> float:
    """Compute Shannon entropy in bits per byte over a bounded sample."""
    if not data:
        return 0.0
    counts = Counter(data)
    length = len(data)
    ent = 0.0
    for count in counts.values():
        p = count / length
        ent -= p * math.log2(p)
    return round(ent, 3)


def sha256_file(path: Path, max_bytes: int) -> tuple[str | None, bool]:
    """Return (hex_digest_or_none, had_io_error)."""
    try:
        if path.stat().st_size > max_bytes:
            return None, False
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest(), False
    except OSError:
        return None, True


def is_reparse_link(path: Path) -> bool:
    """Detect symlinks and Windows mount-point/symlink junctions without blocking cloud placeholders."""
    try:
        if path.is_symlink():
            return True
        if os.name == "nt":
            st = os.lstat(path)
            attrs = getattr(st, "st_file_attributes", 0)
            if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
                tag = getattr(st, "st_reparse_tag", 0)
                if tag in (IO_REPARSE_TAG_MOUNT_POINT, IO_REPARSE_TAG_SYMLINK):
                    return True
        return False
    except OSError:
        # Fail closed when link metadata cannot be verified.
        return True


def is_safe_inside(candidate: Path, root_resolved: Path) -> bool:
    """Reject symlinks, junctions, and resolved paths escaping the target root."""
    if is_reparse_link(candidate):
        return False
    try:
        resolved = candidate.resolve(strict=False)
        resolved.relative_to(root_resolved)
        return True
    except (OSError, ValueError):
        return False


def validate_title(title: str) -> bool:
    """Validate filename-safe logical title_id matching inspect_patch_state.py."""
    if not title or len(title) > MAX_TITLE_LEN:
        return False
    if title in (".", "..") or ".." in title or title.startswith(("-", ".")):
        return False
    return TITLE_RE.fullmatch(title) is not None


def is_out_outside_game_root(out_path: Path, game_root_resolved: Path) -> bool:
    """Verify --out and all existing ancestors stay strictly outside game_root."""
    if ".." in out_path.parts:
        return False
    try:
        if out_path.exists() and out_path.is_dir():
            return False
    except OSError:
        return False

    # Inspect out_path and existing ancestors for junctions, symlinks, or extended-path aliases.
    probe = out_path if out_path.is_absolute() else Path.cwd() / out_path
    for part in (probe, *probe.parents):
        if part.exists() or part.is_symlink():
            try:
                if os.path.samefile(part, game_root_resolved):
                    return False
            except OSError:
                return False
            if is_reparse_link(part):
                try:
                    part.resolve(strict=False).relative_to(game_root_resolved)
                    return False
                except ValueError:
                    pass
                except OSError:
                    return False
            try:
                part_stat = os.lstat(part)
                if stat.S_ISLNK(part_stat.st_mode):
                    return False
            except OSError:
                return False

    try:
        resolved = probe.resolve(strict=False)
        resolved.relative_to(game_root_resolved)
        return False
    except ValueError:
        return True
    except OSError:
        return False


def write_report_atomic(out_path: Path, payload: str, game_root_resolved: Path) -> None:
    """Atomically replace out_path with a new inode so hardlinked targets are never mutated."""
    if ".." in out_path.parts or not is_out_outside_game_root(out_path, game_root_resolved):
        raise OSError("ERR_SCAN_OUT_UNSAFE_TARGET: output target resolves inside game_root or uses '..'")
    target = out_path.resolve(strict=False)
    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    if is_reparse_link(parent):
        raise OSError("ERR_SCAN_OUT_UNSAFE_TARGET: output parent is a symlink or junction")
    if (target.exists() or target.is_symlink()) and is_reparse_link(target):
        raise OSError("ERR_SCAN_OUT_UNSAFE_TARGET: output target is a symlink or junction")
    if not is_out_outside_game_root(target, game_root_resolved):
        raise OSError("ERR_SCAN_OUT_UNSAFE_TARGET: output target resolves inside game_root")

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=parent,
            prefix=".scan_tmp_",
            suffix=".json",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except OSError:
                pass


def sanitize_name_segment(segment: str) -> tuple[str, bool, bool]:
    """Escape POSIX-disallowed characters and surrogates per segment while preserving valid Unicode."""
    parts: list[str] = []
    had_surrogate = False
    had_escaped = False
    for ch in segment:
        code = ord(ch)
        if 0xDC80 <= code <= 0xDCFF:
            for b in ch.encode("utf-8", errors="surrogateescape"):
                parts.append(f"_x{b:02x}_")
            had_surrogate = True
        elif 0xD800 <= code <= 0xDFFF:
            parts.append(f"_u{code:04x}_")
            had_surrogate = True
        elif ch in ("\\", ":", "/") or code < 0x20 or code == 0x7F:
            parts.append(f"_x{code:02x}_")
            had_escaped = True
        else:
            parts.append(ch)
    return "".join(parts), had_surrogate, had_escaped


def sanitize_rel_path(raw_rel: str) -> tuple[str, bool]:
    """Ensure serialized relative paths remain valid UTF-8 POSIX strings without backslashes or colons."""
    out_parts: list[str] = []
    changed = False
    for seg in raw_rel.split("/"):
        if seg in ("", ".", ".."):
            if seg:
                out_parts.append("_seg_dot_" if seg == "." else "_seg_dotdot_")
                changed = True
            continue
        clean_seg, seg_surr, seg_esc = sanitize_name_segment(seg)
        out_parts.append(clean_seg)
        if seg_surr or seg_esc:
            changed = True
    return "/".join(out_parts), changed


def rva_to_offset(rva: int, sections: list[dict[str, Any]]) -> int | None:
    for sec in sections:
        vaddr = sec["virtual_address"]
        span = max(sec["virtual_size"], sec["raw_size"])
        if vaddr <= rva < vaddr + span:
            delta = rva - vaddr
            if delta < sec["raw_size"]:
                return sec["raw_ptr"] + delta
    return None


def read_c_string(buf: bytes, offset: int, max_len: int = 128) -> str:
    if offset < 0 or offset >= len(buf):
        return ""
    end = buf.find(b"\x00", offset, min(len(buf), offset + max_len))
    if end == -1:
        end = min(len(buf), offset + max_len)
    return buf[offset:end].decode("ascii", errors="ignore")


def probe_mz_kind(path: Path) -> str:
    """Classify MZ/ZM binaries as PE, non-PE legacy executable, other, or io_error."""
    try:
        file_size = path.stat().st_size
        with path.open("rb") as fh:
            head = fh.read(64)
            if len(head) < 2 or head[:2] not in (b"MZ", b"ZM"):
                return "other"
            if head[:2] == b"MZ" and len(head) >= 64:
                pe_offset = struct.unpack_from("<I", head, 60)[0]
                if 0 < pe_offset <= file_size - 4:
                    fh.seek(pe_offset)
                    if fh.read(4) == b"PE\x00\x00":
                        return "pe"
            return "non_pe"
    except OSError:
        return "io_error"


def parse_pe_file(path: Path, rel_path: str, hash_max_bytes: int) -> tuple[dict[str, Any] | None, str]:
    """Parse PE headers, section entropy, packer markers, imports, Authenticode, and overlay."""
    try:
        file_size = path.stat().st_size
        with path.open("rb") as fh:
            head = fh.read(64)
            if len(head) < 64 or head[:2] != b"MZ":
                return None, "not_pe"
            pe_offset = struct.unpack_from("<I", head, 60)[0]
            if pe_offset == 0 or pe_offset > file_size - 4:
                return None, "not_pe"
            fh.seek(pe_offset)
            sig = fh.read(4)
            if sig != b"PE\x00\x00":
                return None, "not_pe"
            coff = fh.read(20)
            if len(coff) < 20:
                return None, "malformed_pe"
            machine, num_sections, _, _, _, opt_size, _ = struct.unpack_from("<HHIIIHH", coff, 0)
            if opt_size == 0 or pe_offset + 24 + opt_size > file_size:
                return None, "malformed_pe"
            opt_header = fh.read(opt_size)
            if len(opt_header) < 2:
                return None, "malformed_pe"
            opt_magic = struct.unpack_from("<H", opt_header, 0)[0]

            pe_format = "unknown"
            image_base = 0
            num_rva = 0
            dd_offset = 0
            if opt_magic == 0x010B and len(opt_header) >= 96:
                pe_format = "PE32"
                image_base = struct.unpack_from("<I", opt_header, 28)[0]
                num_rva = struct.unpack_from("<I", opt_header, 92)[0]
                dd_offset = 96
            elif opt_magic == 0x020B and len(opt_header) >= 112:
                pe_format = "PE32+"
                image_base = struct.unpack_from("<Q", opt_header, 24)[0]
                num_rva = struct.unpack_from("<I", opt_header, 108)[0]
                dd_offset = 112

            def data_dir(index: int) -> tuple[int, int]:
                pos = dd_offset + index * 8
                if index >= num_rva or pos + 8 > len(opt_header):
                    return (0, 0)
                return struct.unpack_from("<II", opt_header, pos)

            import_rva, _ = data_dir(1)
            # Security directory (index 4) stores a raw file offset, not an RVA.
            sec_dir_off, sec_dir_size = data_dir(4)
            clr_rva, _ = data_dir(14)

            sec_table_pos = pe_offset + 24 + opt_size
            expected_sec_bytes = min(num_sections, 96) * 40
            if expected_sec_bytes > 0 and sec_table_pos + expected_sec_bytes > file_size:
                return None, "malformed_pe"
            fh.seek(sec_table_pos)
            sec_raw = fh.read(expected_sec_bytes)
            if len(sec_raw) < expected_sec_bytes:
                return None, "malformed_pe"
            raw_sections: list[dict[str, Any]] = []
            public_sections: list[dict[str, Any]] = []
            packing_hits: list[dict[str, Any]] = []
            max_entropy = 0.0
            heuristic_exemptions = 0
            rl_norm = "/" + rel_path.lower()
            is_benign_compiled = (
                rl_norm.rsplit("/", 1)[-1] in KNOWN_BENIGN_COMPILED_DLL_NAMES
                and "_data/plugins/" in rl_norm
            )
            is_pe32_plus = pe_format == "PE32+"

            for idx in range(len(sec_raw) // 40):
                base = idx * 40
                name = sec_raw[base:base + 8].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
                vsize, vaddr, rsize, rptr = struct.unpack_from("<IIII", sec_raw, base + 8)
                sample_ent = 0.0
                if rsize > 0 and rptr < file_size:
                    to_read = min(rsize, MAX_SECTION_SAMPLE_BYTES, file_size - rptr)
                    fh.seek(rptr)
                    sample_ent = shannon_entropy(fh.read(to_read))
                max_entropy = max(max_entropy, sample_ent)
                sec_info = {
                    "name": name,
                    "virtual_address": vaddr,
                    "virtual_size": vsize,
                    "raw_ptr": rptr,
                    "raw_size": rsize,
                }
                raw_sections.append(sec_info)
                public_sections.append({
                    "name": name,
                    "virtual_size": vsize,
                    "raw_size": rsize,
                    "entropy": sample_ent,
                })

                name_lower = name.lower()
                for marker, packer_name in PACKER_SECTION_SIGNATURES:
                    if name_lower == marker:
                        packing_hits.append({
                            "rel_path": rel_path,
                            "signal": "section_name",
                            "packer_hint": packer_name,
                            "detail": name,
                        })
                if sample_ent >= HIGH_ENTROPY_THRESHOLD:
                    if name_lower == ".rsrc":
                        packing_hits.append({
                            "rel_path": rel_path,
                            "signal": "rsrc_high_entropy",
                            "packer_hint": "compressed_resource_section",
                            "detail": f"{name}:{sample_ent}",
                        })
                    elif (is_pe32_plus and name_lower in HIGH_ENTROPY_METADATA_SECTIONS) or is_benign_compiled:
                        heuristic_exemptions += 1
                    else:
                        packing_hits.append({
                            "rel_path": rel_path,
                            "signal": "high_entropy",
                            "packer_hint": "packed_or_encrypted_suspect",
                            "detail": f"{name}:{sample_ent}",
                        })
                if rsize == 0 and vsize > 0 and name_lower not in VIRTUAL_ONLY_BENIGN_SECTIONS:
                    if is_benign_compiled:
                        heuristic_exemptions += 1
                    else:
                        packing_hits.append({
                            "rel_path": rel_path,
                            "signal": "virtual_only_section",
                            "packer_hint": "unpack_stub_suspect",
                            "detail": f"{name}:vsize={vsize}",
                        })

            imports: list[str] = []
            if import_rva:
                imp_off = rva_to_offset(import_rva, raw_sections)
                if imp_off is not None and imp_off < file_size:
                    fh.seek(0)
                    # Only map the whole binary when small; otherwise read just descriptor area.
                    if file_size <= 8 * 1024 * 1024:
                        blob = fh.read()
                        cur = imp_off
                        while cur + 20 <= len(blob) and len(imports) < MAX_IMPORTS_PER_PE:
                            _, _, _, name_rva, first_thunk = struct.unpack_from("<IIIII", blob, cur)
                            if name_rva == 0 and first_thunk == 0:
                                break
                            str_off = rva_to_offset(name_rva, raw_sections)
                            if str_off is not None:
                                dll_name = read_c_string(blob, str_off).lower()
                                if dll_name and dll_name not in imports:
                                    imports.append(dll_name)
                            cur += 20
                    else:
                        fh.seek(imp_off)
                        desc_win = fh.read(min(20 * MAX_IMPORTS_PER_PE, file_size - imp_off))
                        for i in range(0, len(desc_win) - 19, 20):
                            _, _, _, name_rva, first_thunk = struct.unpack_from("<IIIII", desc_win, i)
                            if name_rva == 0 and first_thunk == 0:
                                break
                            str_off = rva_to_offset(name_rva, raw_sections)
                            if str_off is not None and str_off < file_size:
                                fh.seek(str_off)
                                raw_name = fh.read(128).split(b"\x00", 1)[0].decode("ascii", errors="ignore").lower()
                                if raw_name and raw_name not in imports:
                                    imports.append(raw_name)

            has_rich_header = False
            if pe_offset > 64:
                fh.seek(64)
                rich_win = fh.read(min(pe_offset, 4096) - 64)
                has_rich_header = b"Rich" in rich_win

            tail_tag = ""
            if file_size >= 4:
                fh.seek(file_size - 4)
                if fh.read(4) == b"GDPC":
                    tail_tag = "GDPC"

            pe_end = max((s["raw_ptr"] + s["raw_size"] for s in raw_sections), default=0)
            has_authenticode = False
            authenticode_size = 0
            overlay_size = max(0, file_size - pe_end)
            overlay_sample_off = pe_end
            if sec_dir_off > 0 and sec_dir_size > 0 and sec_dir_off + sec_dir_size <= file_size:
                has_authenticode = True
                authenticode_size = sec_dir_size
                if sec_dir_off >= pe_end:
                    pre_cert = sec_dir_off - pe_end
                    post_cert = max(0, file_size - (sec_dir_off + sec_dir_size))
                    if pre_cert < 16 and post_cert == 0:
                        # Exclude 8-byte alignment padding directly preceding Authenticode table.
                        overlay_size = 0
                    else:
                        overlay_size = (pre_cert if pre_cert >= 16 else 0) + post_cert
                        overlay_sample_off = pe_end if pre_cert >= 16 else sec_dir_off + sec_dir_size

            overlay_head_hex = ""
            overlay_magic = "unknown"
            if overlay_size >= 16 and overlay_sample_off < file_size:
                fh.seek(overlay_sample_off)
                ov_head = fh.read(64)
                overlay_head_hex = ov_head[:8].hex()
                overlay_magic = match_magic_name(ov_head)

            toolchain_hints: set[str] = set()
            if has_rich_header:
                toolchain_hints.add("msvc_rich_header")
            if clr_rva != 0:
                toolchain_hints.add("dotnet_clr")
            sec_names_lower = {s["name"].lower() for s in raw_sections}
            if {"code", "data", "bss"}.issubset(sec_names_lower):
                toolchain_hints.add("borland_delphi")
            for imp in imports:
                if imp.startswith(("vcruntime", "msvcp", "msvcr")):
                    toolchain_hints.add("msvc_crt")
                elif imp.startswith("mfc"):
                    toolchain_hints.add("mfc")
                elif imp == "msvbvm60.dll":
                    toolchain_hints.add("vb6")
                elif imp == "d3d9.dll":
                    toolchain_hints.add("direct3d9")
                elif imp == "d3d11.dll":
                    toolchain_hints.add("direct3d11")
                elif imp == "ddraw.dll":
                    toolchain_hints.add("directdraw")
                elif imp == "opengl32.dll":
                    toolchain_hints.add("opengl")
                elif imp == "gdi32.dll":
                    toolchain_hints.add("gdi")
                elif "sdl" in imp:
                    toolchain_hints.add("sdl")
                elif "lua" in imp:
                    toolchain_hints.add("lua_runtime")
                elif "zlib" in imp:
                    toolchain_hints.add("zlib_dll")

            digest, hash_err = sha256_file(path, hash_max_bytes)
            if hash_err:
                return None, "io_error"

            return {
                "root_kind": "game",
                "rel_path": rel_path,
                "size": file_size,
                "sha256": digest,
                "arch": PE_MACHINES.get(machine, "unknown"),
                "pe_format": pe_format,
                "image_base": f"0x{image_base:x}",
                "is_dotnet": clr_rva != 0,
                "has_rich_header": has_rich_header,
                "has_authenticode": has_authenticode,
                "authenticode_size": authenticode_size,
                "toolchain_hints": sorted(toolchain_hints),
                "overlay_size": overlay_size,
                "overlay_head_hex": overlay_head_hex,
                "overlay_magic": overlay_magic,
                "max_section_entropy": max_entropy,
                "sections": public_sections,
                "imports": imports,
                "tail_tag": tail_tag,
                "packing_hits": packing_hits,
                "heuristic_exemptions": heuristic_exemptions,
            }, "ok"
    except OSError:
        return None, "io_error"


def peek_header(path: Path) -> tuple[bytes, bool]:
    try:
        with path.open("rb") as fh:
            return fh.read(HEADER_PEEK_BYTES), False
    except OSError:
        return b"", True


def peek_tail(path: Path, size: int = 64) -> tuple[bytes, bool]:
    """Read a bounded trailer window for formats that store signatures at EOF."""
    try:
        file_size = path.stat().st_size
        if file_size <= 0:
            return b"", False
        with path.open("rb") as fh:
            fh.seek(max(0, file_size - size))
            return fh.read(size), False
    except OSError:
        return b"", True


def is_likely_binary(sample: bytes) -> bool:
    """Distinguish binary resource bundles from plain text files (including UTF-16 prose)."""
    if not sample or is_probable_plaintext(sample):
        return False
    if b"\x00" in sample:
        return True
    ctrl_count = sum(1 for b in sample if (b < 32 and b not in (9, 10, 13)) or b == 127)
    return (ctrl_count / len(sample)) >= 0.10


def is_probable_plaintext(sample: bytes) -> bool:
    """Detect ASCII, UTF-8, UTF-16, or CP932 prose so natural text never triggers XOR hints."""
    if not sample:
        return False
    if sample.startswith((b"\xff\xfe", b"\xfe\xff", b"\xef\xbb\xbf")):
        return True
    # Check UTF-16LE/BE alternating NUL pattern on a bounded prefix.
    prefix = sample[:4096]
    if len(prefix) >= 32:
        even_nul = sum(1 for b in prefix[0::2] if b == 0) / (len(prefix) // 2)
        odd_nul = sum(1 for b in prefix[1::2] if b == 0) / (len(prefix) // 2)
        if (even_nul >= 0.35 and odd_nul < 0.10) or (odd_nul >= 0.35 and even_nul < 0.10):
            return True
    # Single-byte non-space fills (e.g., XORed zero padding like 0x5a) are not prose.
    top_byte, top_count = Counter(prefix).most_common(1)[0]
    if top_byte != 0x20 and (top_count / len(prefix)) >= 0.50:
        return False
    # UTF-16 without BOM using common CJK high bytes (0x30..0x9f) and low control ratio.
    if b"\x00" not in prefix:
        for encoding in ("utf-8", "cp932"):
            try:
                decoded = prefix.decode(encoding, errors="strict")
                printable = sum(1 for ch in decoded if ch.isprintable() or ch in "\r\n\t")
                if decoded and (printable / len(decoded)) >= 0.90:
                    return True
            except UnicodeDecodeError:
                pass
    # Truncate at a safe boundary for multi-byte UTF-8/CP932 text.
    if b"\x00" not in prefix:
        for encoding in ("utf-8", "cp932"):
            decoded = prefix.decode(encoding, errors="ignore")
            raw_len = len(prefix)
            enc_len = len(decoded.encode(encoding, errors="ignore"))
            if raw_len > 0 and enc_len / raw_len >= 0.97:
                printable = sum(1 for ch in decoded if ch.isprintable() or ch in "\r\n\t")
                if decoded and (printable / len(decoded)) >= 0.92:
                    return True
    # Heuristic for UTF-16LE CJK text lacking BOM (many 0x30/0x31/0x4e..0x9f high bytes).
    if len(prefix) >= 64:
        hi_bytes = prefix[1::2]
        cjk_hi = sum(1 for b in hi_bytes if b == 0x30 or 0x4E <= b <= 0x9F or b == 0xFF)
        if cjk_hi / len(hi_bytes) >= 0.65:
            return True
    return False


def is_known_decoded_magic(buf: bytes) -> bool:
    if any(buf.startswith(m) for m, _ in CONTAINER_MAGICS):
        return True
    if any(buf.startswith(m) for m, _ in EMBEDDED_FRAME_MAGICS):
        return True
    if buf.startswith((b"MZ", b"ZM", b"OggS", b"RIFF", b"fLaC", b"ID3", b"BIKi", b"KB2")):
        return True
    return False


def scan_embedded_compression(window: bytes, outer_magic: str = "") -> tuple[list[dict[str, Any]], bool]:
    """Detect embedded compression frames inside a window, skipping matching offset-0 outer headers."""
    hits: list[dict[str, Any]] = []
    zlib_scan_capped = False
    outer_skip_map = {
        "zip": "zip_local",
        "ms_cab": "ms_cab",
        "installshield_cab": "installshield_cab",
        "ms_szdd": "ms_szdd",
        "ms_kwaj": "ms_kwaj",
        "lha_lzh": "lha_method_tag",
    }
    skip_kind_at_zero = outer_skip_map.get(outer_magic, "")

    zlib_verified_cnt = 0
    zlib_verified_first: int | None = None
    zlib_prefix_cnt = 0
    zlib_prefix_first: int | None = None
    attempts = 0
    pos = 0
    wlen = len(window)
    while pos < wlen - 2:
        next_pos = -1
        for hdr in ZLIB_HEADERS:
            idx = window.find(hdr, pos)
            if idx != -1 and (next_pos == -1 or idx < next_pos):
                next_pos = idx
        if next_pos == -1:
            break
        # RFC 1950 header check filters false-positive byte pairs before calling zlib.
        cmf, flg = window[next_pos], window[next_pos + 1]
        if ((cmf << 8) + flg) % 31 == 0 and (cmf & 0x0F) == 8:
            if attempts >= 24:
                zlib_scan_capped = True
                break
            attempts += 1
            try:
                dec = zlib.decompressobj()
                out = dec.decompress(window[next_pos:next_pos + 65536], 4096)
                if dec.eof and len(out) >= 16:
                    zlib_verified_cnt += 1
                    if zlib_verified_first is None:
                        zlib_verified_first = next_pos
                elif not dec.eof and len(out) >= 64:
                    zlib_prefix_cnt += 1
                    if zlib_prefix_first is None:
                        zlib_prefix_first = next_pos
            except zlib.error:
                pass
        pos = next_pos + 1

    if zlib_verified_cnt > 0 and zlib_verified_first is not None:
        hits.append({
            "kind": "zlib_stream_verified",
            "hit_count": zlib_verified_cnt,
            "first_offset": zlib_verified_first,
            "scan_capped": zlib_scan_capped,
        })
    if zlib_prefix_cnt > 0 and zlib_prefix_first is not None:
        hits.append({
            "kind": "zlib_prefix_decoded",
            "hit_count": zlib_prefix_cnt,
            "first_offset": zlib_prefix_first,
            "scan_capped": zlib_scan_capped,
        })

    # Verify gzip members via decompression to eliminate random 3-byte magic false positives.
    gz_cnt = 0
    gz_first: int | None = None
    gz_attempts = 0
    cursor = 0
    while cursor < wlen - 10 and gz_attempts < 24:
        idx = window.find(b"\x1f\x8b\x08", cursor)
        if idx == -1:
            break
        gz_attempts += 1
        try:
            dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
            out = dec.decompress(window[idx:idx + 65536], 1024)
            if len(out) >= 16:
                gz_cnt += 1
                if gz_first is None:
                    gz_first = idx
        except zlib.error:
            pass
        cursor = idx + 3
    if gz_cnt > 0 and gz_first is not None:
        hits.append({"kind": "gzip_member", "hit_count": gz_cnt, "first_offset": gz_first})

    for magic, kind in EMBEDDED_FRAME_MAGICS:
        cnt = 0
        first: int | None = None
        cursor = 0
        while True:
            idx = window.find(magic, cursor)
            if idx == -1:
                break
            if idx == 0 and kind == skip_kind_at_zero:
                cursor = idx + len(magic)
                continue
            if first is None:
                first = idx
            cnt += 1
            cursor = idx + len(magic)
            if cnt >= 64:
                break
        if cnt > 0 and first is not None:
            hits.append({"kind": kind, "hit_count": cnt, "first_offset": first})

    # Require the 6-byte bzip2 block pi magic (1AY&SY) after BZh[1-9] so large -9 blocks still match.
    bz_cnt = 0
    bz_first: int | None = None
    cursor = 0
    while cursor < wlen - 10:
        idx = window.find(b"BZh", cursor)
        if idx == -1 or idx + 10 > wlen:
            break
        if ord("1") <= window[idx + 3] <= ord("9") and window[idx + 4:idx + 10] == b"\x31\x41\x59\x26\x53\x59":
            if bz_first is None:
                bz_first = idx
            bz_cnt += 1
            if bz_cnt >= 64:
                break
            cursor = idx + 10
        else:
            cursor = idx + 3
    if bz_cnt > 0 and bz_first is not None:
        hits.append({"kind": "bzip2_stream", "hit_count": bz_cnt, "first_offset": bz_first})

    lha_cnt = 0
    lha_first: int | None = None
    for tag in EMBEDDED_LHA_TAGS:
        cursor = 0
        while True:
            idx = window.find(tag, cursor)
            if idx == -1:
                break
            if idx == 2 and skip_kind_at_zero == "lha_method_tag":
                cursor = idx + len(tag)
                continue
            if lha_first is None or idx < lha_first:
                lha_first = idx
            lha_cnt += 1
            cursor = idx + len(tag)
            if lha_cnt >= 64:
                break
        if lha_cnt >= 64:
            break
    if lha_cnt > 0 and lha_first is not None:
        hits.append({"kind": "lha_method_tag", "hit_count": lha_cnt, "first_offset": lha_first})

    return hits, zlib_scan_capped


def probe_container_binary(path: Path, file_size: int, outer_magic: str = "") -> tuple[dict[str, Any], bool]:
    """Compute split entropy, embedded compression, XOR evidence, and index clues."""
    try:
        with path.open("rb") as fh:
            window = fh.read(CONTAINER_PROBE_WINDOW_BYTES)
            if file_size > 4096:
                fh.seek(file_size - 4096)
                tail_buf = fh.read(4096)
            else:
                tail_buf = window
    except OSError:
        return {}, True

    header_slice = window[:4096]
    body_slice = window[4096:260 * 1024] if len(window) > 4096 else window
    header_ent = shannon_entropy(header_slice)
    body_ent = shannon_entropy(body_slice)
    tail_ent = shannon_entropy(tail_buf)

    if header_ent < 5.8 and body_ent >= 7.0:
        layout_hint = "plain_index_plus_compressed_or_encrypted_payload"
    elif header_ent >= 7.0 and tail_ent < 5.8:
        layout_hint = "compressed_payload_plus_plain_footer_index"
    elif body_ent < 5.8 and tail_ent >= 7.0:
        layout_hint = "plain_body_plus_high_entropy_tail"
    elif header_ent >= 7.5 and body_ent >= 7.5:
        layout_hint = "whole_file_encrypted_or_compressed"
    elif header_ent < 5.8 and body_ent < 5.8:
        layout_hint = "uncompressed_or_structured_pack"
    else:
        layout_hint = "mixed_entropy"

    obf_sample = window[:65536]
    dominant_byte_stat: dict[str, Any] = {}
    obfuscation_hints: list[dict[str, Any]] = []
    if obf_sample:
        top_byte, top_count = Counter(obf_sample).most_common(1)[0]
        top_ratio = top_count / len(obf_sample)
        dominant_byte_stat = {
            "dominant_byte_hex": f"0x{top_byte:02x}",
            "dominant_ratio": round(top_ratio, 3),
        }
        if (
            len(obf_sample) >= 1024
            and top_byte != 0
            and top_ratio >= 0.15
            and not is_probable_plaintext(obf_sample)
        ):
            raw_prefix = obf_sample[:4096]
            xored = bytes(b ^ top_byte for b in raw_prefix)
            xor_reasons: list[str] = []
            if is_known_decoded_magic(xored) and not is_known_decoded_magic(raw_prefix):
                xor_reasons.append("decoded_known_magic")
            raw_fn_hits = len(ASCII_FILENAME_RE.findall(raw_prefix))
            xor_fn_hits = len(ASCII_FILENAME_RE.findall(xored))
            if xor_fn_hits >= raw_fn_hits + 2:
                xor_reasons.append("decoded_ascii_filenames")
            raw_printable = sum(1 for b in raw_prefix if 32 <= b < 127) / len(raw_prefix)
            xor_readable = sum(1 for b in xored if b == 0 or b in (9, 10, 13) or 32 <= b < 127) / len(xored)
            if raw_printable < 0.35 and xor_readable >= 0.70 and len(set(xored)) >= 12:
                xor_reasons.append("printable_ratio_jump")
            if xor_reasons:
                obfuscation_hints.append({
                    "hint": "single_byte_xor_suspect",
                    "dominant_byte_hex": f"0x{top_byte:02x}",
                    "dominant_ratio": round(top_ratio, 3),
                    "evidence": xor_reasons,
                })

    if file_size <= 20480:
        ascii_buf = window[:file_size]
    else:
        ascii_buf = window[:16384] + b"\x00" + tail_buf
    ascii_hits = len(ASCII_FILENAME_RE.findall(ascii_buf))
    u32_in_range: list[int] = []
    if len(window) >= 16:
        for val in struct.unpack_from("<4I", window, 0):
            if 0 < val <= file_size:
                u32_in_range.append(val)

    emb_hits, zlib_capped = scan_embedded_compression(window, outer_magic=outer_magic)
    return {
        "header_entropy": header_ent,
        "body_entropy": body_ent,
        "tail_entropy": tail_ent,
        "layout_hint": layout_hint,
        "dominant_byte_stat": dominant_byte_stat,
        "embedded_compression": emb_hits,
        "zlib_scan_capped": zlib_capped,
        "obfuscation_hints": obfuscation_hints,
        "index_hints": {
            "ascii_filename_hits": ascii_hits,
            "u32_le_in_range": u32_in_range,
        },
    }, False


def parse_dos_mz_file(path: Path, rel_path: str, hash_max_bytes: int) -> tuple[dict[str, Any] | None, str]:
    """Inspect non-PE MZ/ZM executables for 1990s DOS/Win16 packers and extenders."""
    try:
        file_size = path.stat().st_size
        with path.open("rb") as fh:
            stub_64k = fh.read(65536)
            if len(stub_64k) < 2 or stub_64k[:2] not in (b"MZ", b"ZM"):
                return None, "not_mz"
            fh.seek(0)
            ent_sample = fh.read(262144)

            fmt = "DOS_MZ"
            if len(stub_64k) >= 64:
                ext_off = struct.unpack_from("<I", stub_64k, 60)[0]
                if 0 < ext_off <= file_size - 2:
                    if ext_off + 2 <= len(stub_64k):
                        ext_sig = stub_64k[ext_off:ext_off + 2]
                    else:
                        fh.seek(ext_off)
                        ext_sig = fh.read(2)
                    if ext_sig == b"NE":
                        fmt = "Win16_NE"
                    elif ext_sig == b"LE":
                        fmt = "DOS_LE"
                    elif ext_sig == b"LX":
                        fmt = "OS2_or_DOS_LX"
    except OSError:
        return None, "io_error"

    head = stub_64k[:128]
    packer_hints: list[str] = []
    packing_hits: list[dict[str, Any]] = []

    def add_packer(name: str, detail: str) -> None:
        if name not in packer_hints:
            packer_hints.append(name)
        packing_hits.append({
            "rel_path": rel_path,
            "signal": "dos_packer_signature",
            "packer_hint": name,
            "detail": detail,
        })

    if b"PKLITE" in head:
        add_packer("PKLITE", "header_128")
    # LZEXE 0.90 writes signature "LZ09" (not "LZ90"); 0.91 writes "LZ91".
    if b"LZ09" in head[24:48] or b"LZ91" in head[24:48]:
        add_packer("LZEXE", "header_lz09_lz91")
    if b"Packed file is corrupt" in stub_64k:
        add_packer("EXEPACK", "stub_error_msg")
    if b"dlz" in head[24:64] or b"diet" in head[24:64].lower():
        add_packer("DIET", "header_diet_dlz")
    if b"WWPACK" in stub_64k[:2048]:
        add_packer("WWPACK", "stub_2k")
    if b"UPX!" in stub_64k[:4096]:
        add_packer("UPX_DOS", "stub_4k")

    extender_hints: list[str] = []
    for marker, label in (
        (b"DOS/4GW", "DOS/4GW"),
        (b"DOS/32A", "DOS/32A"),
        (b"PMODE/W", "PMODE/W"),
        (b"CauseWay", "CauseWay"),
    ):
        if marker in stub_64k and label not in extender_hints:
            extender_hints.append(label)
    if (b"CWSDPMI" in stub_64k or b"GO32" in stub_64k) and "DJGPP/CWSDPMI" not in extender_hints:
        extender_hints.append("DJGPP/CWSDPMI")

    entropy = shannon_entropy(ent_sample)
    if entropy >= HIGH_ENTROPY_THRESHOLD:
        packing_hits.append({
            "rel_path": rel_path,
            "signal": "high_entropy",
            "packer_hint": "packed_or_encrypted_suspect",
            "detail": f"legacy_exe:{entropy}",
        })

    digest, hash_err = sha256_file(path, hash_max_bytes)
    if hash_err:
        return None, "io_error"

    return {
        "root_kind": "game",
        "rel_path": rel_path,
        "size": file_size,
        "sha256": digest,
        "format": fmt,
        "entropy": entropy,
        "packer_hints": packer_hints,
        "extender_hints": extender_hints,
        "packing_hits": packing_hits,
    }, "ok"


def match_magic_name(head: bytes, ext: str = "") -> str:
    for magic, label in CONTAINER_MAGICS:
        if head.startswith(magic):
            return label
    if len(head) >= 7 and head[2:7] in LHA_METHOD_TAGS:
        return "lha_lzh"
    # Restrict 2-byte ARJ magic matching by extension to avoid false positives.
    if ext == ".arj" and head.startswith(b"\x60\xea"):
        return "arj"
    return "unknown"


def add_evidence(
    bucket: dict[str, dict[str, dict[str, str]]],
    owner: str,
    kind: str,
    rel_path: str,
    strength: str = "weak_path",
) -> None:
    # Deduplicate by kind while upgrading weak_path to strong_magic if a later file carries magic.
    existing = bucket[owner].get(kind)
    if existing is None:
        bucket[owner][kind] = {"path": rel_path, "strength": strength}
    elif existing["strength"] != "strong_magic" and strength == "strong_magic":
        bucket[owner][kind] = {"path": rel_path, "strength": strength}


def evaluate_signals(
    rel_path: str,
    head: bytes,
    pe_info: dict[str, Any] | None,
    engine_ev: dict[str, dict[str, dict[str, str]]],
    mw_ev: dict[str, dict[str, dict[str, str]]],
    tail: bytes = b"",
    file_size: int = 1,
) -> None:
    rl = rel_path.lower()
    name = rl.rsplit("/", 1)[-1]
    ext = Path(name).suffix
    non_empty = file_size > 0
    is_pe_ext = ext in PE_EXTENSIONS
    has_mz_magic = head[:2] in (b"MZ", b"ZM")

    def add_weak(owner: str, kind: str) -> None:
        if non_empty and (not is_pe_ext or has_mz_magic):
            add_evidence(engine_ev, owner, kind, rel_path, strength="weak_path")

    def add_strong(owner: str, kind: str) -> None:
        add_evidence(engine_ev, owner, kind, rel_path, strength="strong_magic")

    def add_mw(owner: str, kind: str, strength: str = "weak_path") -> None:
        if strength == "strong_magic" or (non_empty and (not is_pe_ext or has_mz_magic)):
            add_evidence(mw_ev, owner, kind, rel_path, strength=strength)

    # Unity
    if name == "unityplayer.dll":
        add_weak("unity", "runtime_dll")
    elif name == "gameassembly.dll":
        add_weak("unity", "il2cpp_runtime")
    elif name in {"mono-2.0-bdwgc.dll", "mono.dll"}:
        add_weak("unity", "mono_runtime")
    elif rl.endswith("_data/globalgamemanagers") or rl.endswith("_data/globalgamemanagers.assets"):
        add_weak("unity", "globalgamemanagers")
    elif rl.endswith("_data/managed/assembly-csharp.dll"):
        add_weak("unity", "managed_assembly")
    elif rl.endswith("_data/il2cpp_data/metadata/global-metadata.dat"):
        add_weak("unity", "il2cpp_metadata")
    if head.startswith(b"UnityFS"):
        add_strong("unity", "unityfs_magic")

    # Unreal
    if "engine/binaries/" in rl:
        add_weak("unreal", "engine_binaries_dir")
    if "content/paks/" in rl and ext == ".pak":
        add_weak("unreal", "content_pak")
    if ext == ".pak":
        pak_pos = tail.rfind(b"\xe1\x12\x6f\x5a")
        if pak_pos != -1 and len(tail) - pak_pos >= 44:
            pak_ver = struct.unpack_from("<I", tail, pak_pos + 4)[0]
            if 1 <= pak_ver <= 12:
                add_strong("unreal", "ue_pak_magic")
    if ext in {".utoc", ".ucas"}:
        add_weak("unreal", f"iostore_{ext[1:]}")
    if name.endswith(".dll") and UNREAL_DLL_RE.search(name[:-4]):
        add_weak("unreal", "runtime_dll")

    # RPG Maker MV / MZ
    if rl.endswith("www/data/system.json") or rl.endswith("data/system.json"):
        add_weak("rpgmaker_mv_mz", "system_json")
    if rl.endswith("js/rpg_core.js") or rl.endswith("js/rmmz_core.js"):
        add_weak("rpgmaker_mv_mz", "core_js")
    if name in {"nw.exe", "nw_elf.dll"}:
        add_weak("rpgmaker_mv_mz", "nwjs_runtime")
    if ext in {".rpgmvp", ".png_"}:
        add_weak("rpgmaker_mv_mz", "encrypted_asset")

    # RPG Maker XP / VX / VX Ace (RGSS)
    if name.startswith(("rgss1", "rgss2", "rgss3")) and ext == ".dll":
        add_weak("rpgmaker_rgss", "rgss_dll")
    if head.startswith(b"RGSSAD\x00"):
        add_strong("rpgmaker_rgss", "rgss_archive")
    elif ext in {".rgssad", ".rgss2a", ".rgss3a"}:
        add_weak("rpgmaker_rgss", "rgss_ext")
    if ext in {".rxdata", ".rvdata", ".rvdata2"}:
        add_weak("rpgmaker_rgss", "ruby_marshal_data")

    # RPG Maker 2000 / 2003
    if name == "rpg_rt.exe":
        add_weak("rpgmaker_2k_2k3", "rpg_rt_exe")
    elif name == "rpg_rt.ldb":
        add_weak("rpgmaker_2k_2k3", "rpg_rt_ldb")
    elif name == "rpg_rt.lmt":
        add_weak("rpgmaker_2k_2k3", "rpg_rt_lmt")
    elif ext == ".lmu":
        add_weak("rpgmaker_2k_2k3", "lmu_map")

    # Ren'Py
    if rl.startswith("renpy/") or "/renpy/" in rl:
        add_weak("renpy", "renpy_dir")
    if head.startswith((b"RPA-3.0", b"RPA-2.0")):
        add_strong("renpy", "rpa_archive")
    elif ext == ".rpa":
        add_weak("renpy", "rpa_ext")
    if ext == ".rpyc":
        add_weak("renpy", "rpyc_script")

    # Godot
    if (ext == ".pck" and head.startswith(b"GDPC")) or (pe_info and pe_info.get("tail_tag") == "GDPC"):
        add_strong("godot", "gdpc_magic")

    # GameMaker
    if name == "data.win" and head.startswith(b"FORM") and head[8:12] == b"GEN8":
        add_strong("gamemaker", "data_win_gen8")
    if name.startswith("audiogroup") and ext == ".dat":
        add_weak("gamemaker", "audiogroup_dat")

    # Kirikiri
    if ext == ".xp3" and head.startswith(b"XP3\r\n \n\x1a\x8b\x67\x01"):
        add_strong("kirikiri", "xp3_magic")
    elif ext == ".xp3":
        add_weak("kirikiri", "xp3_ext")
    if (name.startswith("krkr") or name.startswith("tvp")) and ext == ".dll":
        add_weak("kirikiri", "runtime_dll")
    if ext in {".tjs", ".ks"}:
        add_weak("kirikiri", "script_ext")

    # Wolf RPG Editor
    if ext == ".wolf" and head.startswith(b"DX"):
        add_strong("wolf_rpg", "wolf_dx_magic")
    elif name == "data.wolf" or ext == ".wolf":
        add_weak("wolf_rpg", "wolf_archive")
    if "data/basicdata/" in rl:
        add_weak("wolf_rpg", "basicdata_dir")

    # BGI / Ethornell
    if name == "bgi.exe":
        add_weak("bgi_ethornell", "bgi_exe")
    if head.startswith((b"PackFile    ", b"BURIKO ARC20")):
        add_strong("bgi_ethornell", "bgi_arc_magic")

    # Artemis
    if ext == ".pfs" and head.startswith((b"pf8", b"pf6")):
        add_strong("artemis", "pfs_magic")
    if name == "root.pfs":
        add_weak("artemis", "root_pfs")

    # NScripter / ONScripter
    if name == "nscript.dat":
        add_weak("nscripter_onscripter", "nscript_dat")
    if name in {"arc.nsa", "arc.sar"}:
        add_weak("nscripter_onscripter", "nsa_sar_archive")

    # Tyrano / Electron
    if rl.endswith("resources/app.asar"):
        if len(head) >= 16 and struct.unpack_from("<I", head, 0)[0] == 4 and b'{"files"' in head[:64]:
            add_strong("tyrano_electron", "app_asar")
        else:
            add_weak("tyrano_electron", "app_asar")
    if rl.startswith("tyrano/") or "/tyrano/" in rl:
        add_weak("tyrano_electron", "tyrano_dir")

    # Adobe AIR / Flash
    if rl.startswith("adobe air/") or "/adobe air/" in rl:
        add_weak("adobe_air_flash", "adobe_air_dir")
    if ext == ".swf" and head.startswith((b"FWS", b"CWS", b"ZWS")):
        add_strong("adobe_air_flash", "swf_magic")

    # Infinity Engine
    if name == "chitin.key" and head.startswith(b"KEY V1  "):
        add_strong("infinity_engine", "key_v1_magic")
    if name == "dialog.tlk" and head.startswith(b"TLK V1  "):
        add_strong("infinity_engine", "tlk_v1_magic")
    if ext == ".bif" and head.startswith(b"BIFFV1  "):
        add_strong("infinity_engine", "biff_v1_magic")

    # Aurora / Odyssey
    if name == "dialog.tlk" and head.startswith(b"TLK V3.0"):
        add_strong("aurora_odyssey", "tlk_v3_magic")
    if ext in {".erf", ".mod", ".hak"} and head.startswith((b"ERF V1.0", b"MOD V1.0", b"HAK V1.0")):
        add_strong("aurora_odyssey", "erf_mod_hak_magic")
    if ext == ".rim" and head.startswith(b"RIM V1.0"):
        add_strong("aurora_odyssey", "rim_v1_magic")

    # Gamebryo / Creation Engine
    if ext in {".esm", ".esp"} and head.startswith((b"TES3", b"TES4")):
        add_strong("gamebryo_creation", "tes_plugin_magic")
    if ext == ".bsa" and head.startswith(b"BSA\x00"):
        add_strong("gamebryo_creation", "bsa_magic")
    if ext == ".ba2" and head.startswith(b"BTDX"):
        add_strong("gamebryo_creation", "ba2_btdx_magic")
    if "data/strings/" in rl and ext == ".strings":
        add_weak("gamebryo_creation", "strings_table")

    # Source / GoldSrc
    if ext == ".vpk" and head.startswith(b"\x34\x12\xaa\x55"):
        add_strong("source_goldsrc", "vpk_magic")
    if ext == ".wad" and head.startswith((b"WAD2", b"WAD3")):
        add_strong("source_goldsrc", "wad23_magic")
    if name in {"tier0.dll", "vstdlib.dll"}:
        add_weak("source_goldsrc", "runtime_dll")

    # id Tech / Build
    if ext == ".pak" and head.startswith(b"PACK"):
        add_strong("idtech_build", "id_pack_magic")
    if ext == ".wad" and head.startswith((b"IWAD", b"PWAD")):
        add_strong("idtech_build", "doom_wad_magic")
    if ext == ".grp" and head.startswith(b"KenSilverman"):
        add_strong("idtech_build", "build_grp_magic")

    # Adventure Game Studio (AGS)
    if name == "acsetup.cfg":
        add_weak("ags", "acsetup_cfg")
    if ext in {".ags", ".dat"} and head.startswith(b"CLIB\x1a"):
        add_strong("ags", "clib_magic")
    if ext == ".tra" and head.startswith(b"AGSTranslation\x00"):
        add_strong("ags", "ags_translation_magic")
    if name in {"game28.dta", "ac2game.dta"}:
        add_weak("ags", "game_dta")

    # Wintermute Engine
    if ext == ".dcp" and head.startswith(b"\xde\xad\xc0\xdeJUNK"):
        add_strong("wintermute", "dcp_magic")
    if name == "wme.exe":
        add_weak("wintermute", "wme_exe")
    if name == "string.tab":
        add_weak("wintermute", "string_tab")

    # Sierra SCI
    if name == "resource.map":
        add_weak("sierra_sci", "resource_map")
    if name == "resource.000":
        add_weak("sierra_sci", "resource_000")
    if name == "resource.cfg":
        add_weak("sierra_sci", "resource_cfg")

    # XNA / MonoGame / FNA
    if ext == ".xnb" and head.startswith((b"XNBw", b"XNBm", b"XNBx")):
        add_strong("xna_monogame_fna", "xnb_magic")
    if name in {"microsoft.xna.framework.dll", "monogame.framework.dll", "fna.dll"}:
        add_weak("xna_monogame_fna", "runtime_dll")

    # AliceSoft System
    if ext == ".afa" and head.startswith(b"AFAH"):
        add_strong("alicesoft_system", "afa_magic")
    if ext == ".alk" and head.startswith(b"ALK0"):
        add_strong("alicesoft_system", "alk_magic")
    if ext == ".ain" and head.startswith((b"AI2\x00", b"VERS")):
        add_strong("alicesoft_system", "ain_magic")
    if ext == ".ald":
        add_weak("alicesoft_system", "ald_archive")
    if name in {"alicestart.ini", "system40.exe"}:
        add_weak("alicesoft_system", "config_or_exe")

    # RealLive / SiglusEngine
    if name in {"siglusengine.exe", "reallive.exe"}:
        add_weak("reallive_siglus", "runtime_exe")
    if name == "scene.pck":
        add_weak("reallive_siglus", "scene_pck")
    if name == "gameexe.dat":
        add_weak("reallive_siglus", "gameexe_dat")
    if name == "seen.txt":
        add_weak("reallive_siglus", "seen_txt")

    # CatSystem2
    if ext == ".int" and head.startswith(b"KIF\x00"):
        add_strong("catsystem2", "kif_int_magic")
    if ext == ".cst" and head.startswith(b"CatScene"):
        add_strong("catsystem2", "catscene_cst_magic")
    if name == "cs2.exe":
        add_weak("catsystem2", "cs2_exe")

    # YU-RIS
    if ext == ".ypf" and head.startswith(b"YPF\x00"):
        add_strong("yuris", "ypf_magic")
    if ext == ".ybn" and head.startswith(b"YSTB"):
        add_strong("yuris", "ystb_ybn_magic")

    # Majiro
    if ext == ".arc" and head.startswith(b"MajiroArcV"):
        add_strong("majiro", "majiro_arc_magic")
    if ext == ".mjo" and head.startswith(b"MajiroObj"):
        add_strong("majiro", "majiro_obj_magic")

    # QLiE
    if ext == ".pack" and b"FilePackVer" in tail:
        add_strong("qlie", "qlie_pack_trailer")
    if ext == ".pack" and "gamedata/" in rl:
        add_weak("qlie", "gamedata_pack_dir")

    # Middleware (kept separate from engine classification)
    if (ext == ".cpk" and head.startswith(b"CPK ")) or (ext == ".acb" and head.startswith(b"@UTF")):
        add_mw("criware", f"{ext[1:]}_magic", strength="strong_magic")
    if ext == ".awb" and head.startswith(b"AFS2"):
        add_mw("criware", "awb_afs2_magic", strength="strong_magic")
    if name.startswith("cri_ware_") and ext == ".dll":
        add_mw("criware", "runtime_dll")
    if ext == ".usm" and head.startswith(b"CRID"):
        add_mw("criware", "usm_video", strength="strong_magic")

    if name.startswith("fmod") and ext == ".dll":
        add_mw("fmod", "runtime_dll")
    if ext in {".bank", ".fsb"}:
        add_mw("fmod", "audio_bank")

    if ext == ".pck" and head.startswith(b"AKPK"):
        add_mw("wwise", "akpk_magic", strength="strong_magic")
    if ext == ".bnk" and head.startswith(b"BKHD"):
        add_mw("wwise", "bkhd_magic", strength="strong_magic")

    if name.startswith("bink") and ext == ".dll":
        add_mw("bink", "runtime_dll")
    if ext == ".bik":
        add_mw("bink", "bik_video")

    if name in {"steam_api.dll", "steam_api64.dll"}:
        add_mw("steam_api", "runtime_dll")


def normalize_evidence_file_key(rel_path: str) -> str:
    # Pair UE IoStore .utoc/.ucas files as a single logical asset source.
    rl = rel_path.lower()
    if rl.endswith((".utoc", ".ucas")):
        return rl[:-5]
    return rl


def score_binary_candidate(entry: dict[str, Any], kind: str) -> tuple[int, list[str]]:
    rel_path = entry["rel_path"]
    rl = rel_path.lower()
    name = rl.rsplit("/", 1)[-1]
    ext = Path(name).suffix
    depth = rel_path.count("/")
    size = entry.get("size", 0)
    score = 0
    reasons: list[str] = []

    if ext == ".exe":
        score += 100
        reasons.append("exe")
    elif ext in {".dll", ".asi", ".ocx"}:
        score -= 40
        reasons.append("library")

    if depth == 0:
        score += 40
        reasons.append("root_depth_0")
    elif depth == 1:
        score += 15
        reasons.append("depth_1")
    else:
        score -= 10 * min(depth, 4)
        reasons.append(f"depth_{depth}")

    if size >= 1024 * 1024:
        score += 20
        reasons.append("size_ge_1m")
    elif size >= 256 * 1024:
        score += 10
        reasons.append("size_ge_256k")

    t_hints = set(entry.get("toolchain_hints", []))
    if t_hints & {"direct3d9", "direct3d11", "directdraw", "opengl", "sdl", "dotnet_clr"}:
        score += 15
        reasons.append("game_or_render_import")

    is_aux = any(kw in name for kw in AUX_BINARY_KEYWORDS)
    is_backup = any(mark in rl for mark in BACKUP_NAME_MARKERS) or name.startswith("__")
    if is_aux:
        score -= 60
        reasons.append("aux_or_installer")
    elif "launcher" in name:
        score -= 20
        reasons.append("launcher")

    if is_backup:
        score -= 120
        reasons.append("backup_or_static_ref")

    # Promote Unreal-style nested shipping binaries above root launchers or anti-cheat stubs.
    rl_norm = "/" + rl
    if ext == ".exe" and not is_aux and not is_backup:
        if name.endswith("-shipping.exe"):
            score += 80
            reasons.append("engine_shipping_binary")
        elif "/binaries/win64/" in rl_norm or "/binaries/win32/" in rl_norm:
            score += 50
            reasons.append("engine_shipping_binary")

    if kind == "legacy":
        reasons.append(entry.get("format", "legacy"))
    return score, reasons


def rank_runtime_target_candidates(
    pe_binaries: list[dict[str, Any]],
    legacy_executables: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[tuple[str, dict[str, Any]]]]:
    scored: list[tuple[int, int, str, str, dict[str, Any], list[str]]] = []
    for pe in pe_binaries:
        sc, reasons = score_binary_candidate(pe, "pe")
        scored.append((sc, pe.get("size", 0), pe["rel_path"], "pe", pe, reasons))
    for leg in legacy_executables:
        sc, reasons = score_binary_candidate(leg, "legacy")
        scored.append((sc, leg.get("size", 0), leg["rel_path"], "legacy", leg, reasons))
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    public = [
        {
            "root_kind": "game",
            "rel_path": rel_path,
            "kind": kind,
            "score": sc,
            "reasons": reasons,
        }
        for sc, _, rel_path, kind, _, reasons in scored[:5]
    ]
    ordered = [(kind, entry) for _, _, _, kind, entry, _ in scored]
    return public, ordered


def is_backup_like_name(rel_path: str) -> bool:
    rl = rel_path.lower()
    name = rl.rsplit("/", 1)[-1]
    return any(mark in rl for mark in BACKUP_NAME_MARKERS) or name.startswith("__")


def select_containers_for_probe(
    container_candidates: list[dict[str, Any]],
    max_probe: int,
) -> list[dict[str, Any]]:
    """Reserve one deep-probe slot per (ext, top_dir) group before filling remaining slots by size."""
    if max_probe <= 0 or not container_candidates:
        return []
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in container_candidates:
        rel_path = item["rel_path"]
        ext = Path(rel_path).suffix.lower() or "<no_ext>"
        top_dir = rel_path.split("/", 1)[0] if "/" in rel_path else "<root>"
        groups[(ext, top_dir)].append(item)

    group_order = sorted(
        groups.items(),
        key=lambda kv: (-sum(it["size"] for it in kv[1]), kv[0]),
    )
    selected: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    for _, items in group_order:
        if len(selected) >= max_probe:
            break
        ranked = sorted(items, key=lambda it: (is_backup_like_name(it["rel_path"]), -it["size"], it["rel_path"]))
        pick = ranked[0]
        selected.append(pick)
        seen_paths.add(pick["rel_path"])

    for item in container_candidates:
        if len(selected) >= max_probe:
            break
        if item["rel_path"] not in seen_paths:
            selected.append(item)
            seen_paths.add(item["rel_path"])
    return selected


def build_oss_unpack_candidates(
    engine_candidates: list[dict[str, Any]],
    mw_ev: dict[str, dict[str, dict[str, str]]],
    all_containers: list[dict[str, Any]],
    packing_signals: list[dict[str, Any]],
    legacy_executables: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Map detected engines, formats, and packers to OSS candidates while isolating DRM protectors."""
    results: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    # Collect protected paths first so no OSS candidate ever targets a DRM/protector-flagged file.
    protected_files: set[str] = set()
    protector_paths: dict[str, list[str]] = defaultdict(list)
    unmapped_packers: dict[str, list[str]] = defaultdict(list)
    for sig in packing_signals:
        hint = sig.get("packer_hint", "")
        rp = sig.get("rel_path", "")
        if hint in DRM_OR_PROTECTOR_HINTS:
            protector_paths[hint].append(rp)
            if rp:
                protected_files.add(rp)
        elif hint and hint not in STATIC_PACKER_OSS_MAP and hint not in HEURISTIC_PACKER_HINTS:
            unmapped_packers[hint].append(rp)
    for leg in legacy_executables:
        rp = leg.get("rel_path", "")
        for hint in leg.get("packer_hints", []):
            if hint in DRM_OR_PROTECTOR_HINTS:
                protector_paths[hint].append(rp)
                if rp:
                    protected_files.add(rp)
            elif hint and hint not in STATIC_PACKER_OSS_MAP and hint not in HEURISTIC_PACKER_HINTS:
                unmapped_packers[hint].append(rp)

    def add_candidate(
        trigger_source: str,
        detected_key: str,
        paths: list[str],
        tools: tuple[tuple[str, str, str], ...],
        static_reference_only: bool = False,
        note: str = "",
    ) -> None:
        dedupe_key = (trigger_source, detected_key)
        if dedupe_key in seen_keys or not tools:
            return
        unique_paths: list[str] = []
        for p in paths:
            if p and p not in protected_files and p not in unique_paths:
                unique_paths.append(p)
            if len(unique_paths) >= 5:
                break
        if not unique_paths:
            return
        seen_keys.add(dedupe_key)
        entry: dict[str, Any] = {
            "trigger_source": trigger_source,
            "detected_key": detected_key,
            "target_rel_paths": unique_paths,
            "candidate_tools": [
                {"name": name, "source": source, "role": role}
                for name, source, role in tools
            ],
            "static_reference_only": static_reference_only,
            "requires_audit_and_consent": True,
        }
        if note:
            entry["note"] = note
        results.append(entry)

    for eng in engine_candidates:
        if eng["strong_magic_count"] >= 1 or eng["unique_file_count"] >= 2:
            eng_name = eng["engine"]
            if eng_name in ENGINE_OSS_MAP:
                tools = ENGINE_OSS_MAP[eng_name]
                if eng_name == "unity":
                    ev_kinds = set(eng.get("evidence_kinds", []))
                    is_il2cpp = bool(ev_kinds & {"il2cpp_runtime", "il2cpp_metadata"})
                    is_mono = bool(ev_kinds & {"mono_runtime", "managed_assembly"})
                    if is_mono and not is_il2cpp:
                        tools = UNITY_MONO_OSS_TOOLS
                add_candidate(
                    "known_engine",
                    eng_name,
                    eng.get("sample_paths", []),
                    tools,
                )

    for mw_name, ev_map in sorted(mw_ev.items()):
        if not ev_map or mw_name not in MIDDLEWARE_OSS_MAP:
            continue
        target_paths = [ev_map[k]["path"] for k in sorted(ev_map.keys())]
        if mw_name == "criware":
            archive_kinds = {"cpk_magic", "acb_magic", "awb_afs2_magic"}
            # Keep videos (.usm) and runtime DLLs out of CriFsV2Lib extraction targets.
            target_paths = [ev_map[k]["path"] for k in sorted(ev_map.keys()) if k in archive_kinds]
            if not target_paths:
                continue
        add_candidate(
            "middleware",
            mw_name,
            target_paths,
            MIDDLEWARE_OSS_MAP[mw_name],
        )

    magic_paths: dict[str, list[str]] = defaultdict(list)
    embedded_paths: dict[str, list[str]] = defaultdict(list)
    unmapped_archives: dict[str, list[str]] = defaultdict(list)
    for cont in all_containers:
        m_hint = cont.get("magic_hint", "")
        if m_hint in COMPRESSION_OSS_MAP:
            magic_paths[m_hint].append(cont["rel_path"])
        elif m_hint in STANDARD_ARCHIVE_MAGICS:
            unmapped_archives[m_hint].append(cont["rel_path"])
        probe = cont.get("probe") or {}
        for emb in probe.get("embedded_compression", []):
            e_kind = emb.get("kind", "")
            if e_kind in COMPRESSION_OSS_MAP:
                embedded_paths[e_kind].append(cont["rel_path"])

    for m_key in sorted(magic_paths):
        add_candidate("container_magic", m_key, magic_paths[m_key], COMPRESSION_OSS_MAP[m_key])
    for e_key in sorted(embedded_paths):
        add_candidate("embedded_compression", e_key, embedded_paths[e_key], COMPRESSION_OSS_MAP[e_key])

    static_packer_paths: dict[str, list[str]] = defaultdict(list)
    suppressed_static: list[str] = []
    for sig in packing_signals:
        hint = sig.get("packer_hint", "")
        rp = sig.get("rel_path", "")
        if hint in STATIC_PACKER_OSS_MAP:
            if rp in protected_files:
                if rp not in suppressed_static:
                    suppressed_static.append(rp)
            else:
                static_packer_paths[hint].append(rp)
    for leg in legacy_executables:
        rp = leg.get("rel_path", "")
        for hint in leg.get("packer_hints", []):
            if hint in STATIC_PACKER_OSS_MAP:
                if rp in protected_files:
                    if rp not in suppressed_static:
                        suppressed_static.append(rp)
                else:
                    static_packer_paths[hint].append(rp)

    for p_key in sorted(static_packer_paths):
        add_candidate(
            "static_packer",
            p_key,
            static_packer_paths[p_key],
            STATIC_PACKER_OSS_MAP[p_key],
            static_reference_only=True,
        )

    protector_signals: list[dict[str, Any]] = []
    for d_key in sorted(protector_paths):
        unique_paths = list(dict.fromkeys(p for p in protector_paths[d_key] if p))[:5]
        protector_signals.append({
            "protector": d_key,
            "target_rel_paths": unique_paths,
            "analysis_tool": {
                "name": "Detect It Easy",
                "source": "horsicq/Detect-It-Easy",
                "role": "analyze",
            },
            "drm_bypass_forbidden": True,
        })

    unmapped_known_formats: list[dict[str, Any]] = []
    for fmt_key in sorted(unmapped_archives):
        unique_paths = list(dict.fromkeys(p for p in unmapped_archives[fmt_key] if p))[:5]
        unmapped_known_formats.append({
            "kind": "standard_archive",
            "format": fmt_key,
            "target_rel_paths": unique_paths,
            "note": "standard_archive_no_bundled_engine_unpacker",
        })
    for pack_key in sorted(unmapped_packers):
        unique_paths = list(dict.fromkeys(p for p in unmapped_packers[pack_key] if p))[:5]
        unmapped_known_formats.append({
            "kind": "unmapped_packer",
            "format": pack_key,
            "target_rel_paths": unique_paths,
            "note": "inspect_with_detect_it_easy_no_static_unpacker_mapped",
        })

    return results, protector_signals, unmapped_known_formats, suppressed_static


def build_ghidra_seed_hints(
    ordered_binaries: list[tuple[str, dict[str, Any]]],
    packing_signals: list[dict[str, Any]],
    protector_signals: list[dict[str, Any]],
    suppressed_static_packers: list[str],
    container_candidates: list[dict[str, Any]],
    unknown_extension_groups: list[dict[str, Any]],
) -> dict[str, Any]:
    """Assemble lightweight static-analysis seed hints without performing deep RE."""
    primary_binaries: list[dict[str, Any]] = []
    top_five = ordered_binaries[:5]
    for kind, entry in top_five:
        if kind == "pe":
            primary_binaries.append({
                "rel_path": entry["rel_path"],
                "arch": entry["arch"],
                "pe_format": entry["pe_format"],
                "image_base": entry["image_base"],
                "is_dotnet": entry["is_dotnet"],
                "overlay_size": entry["overlay_size"],
                "toolchain_hints": entry["toolchain_hints"],
                "max_section_entropy": entry["max_section_entropy"],
            })
        else:
            primary_binaries.append({
                "rel_path": entry["rel_path"],
                "format": entry["format"],
                "packer_hints": entry["packer_hints"],
                "extender_hints": entry["extender_hints"],
                "entropy": entry["entropy"],
            })

    packing_caveats: list[str] = []
    if packing_signals:
        packing_caveats.append("keep_original_runtime_target_separate_from_static_reference")
        packing_caveats.append("do_not_treat_packed_disk_negative_xrefs_as_runtime_absence")
    if protector_signals:
        packing_caveats.append("drm_bypass_and_modified_exe_redistribution_forbidden")
    if suppressed_static_packers:
        packing_caveats.append("static_unpack_suppressed_due_to_coexisting_protector")
    if any(sig.get("signal") == "high_entropy" for sig in packing_signals):
        packing_caveats.append("high_entropy_binary_verify_unpack_or_loaded_module_memory")

    priority_containers: list[dict[str, Any]] = []
    for cont in container_candidates:
        probe = cont.get("probe")
        if not probe:
            continue
        priority_containers.append({
            "rel_path": cont["rel_path"],
            "size": cont["size"],
            "source": cont["source"],
            "magic_hint": cont["magic_hint"],
            "layout_hint": probe.get("layout_hint", ""),
            "embedded_compression_kinds": [
                e["kind"] for e in probe.get("embedded_compression", []) if e.get("kind")
            ],
            "obfuscation_hints": probe.get("obfuscation_hints", []),
            "ascii_filename_hits": probe.get("index_hints", {}).get("ascii_filename_hits", 0),
        })
        if len(priority_containers) >= 8:
            break

    anchors: set[str] = set()
    for kind, entry in top_five:
        if kind == "pe":
            t_hints = set(entry.get("toolchain_hints", []))
            if "dotnet_clr" in t_hints:
                anchors.add("dotnet_metadata_inspect_with_ilspy")
            if "msvc_crt" in t_hints or "msvc_rich_header" in t_hints:
                anchors.add("verify_x86_x64_abi_and_string_wrapper_layout")
            if "zlib_dll" in t_hints:
                anchors.add("trace_zlib_inflate_callers")
            if "lua_runtime" in t_hints:
                anchors.add("trace_lua_script_loader_bridge")
            if t_hints & {"direct3d9", "direct3d11", "directdraw", "opengl", "gdi"}:
                anchors.add("locate_text_loader_before_render_sink")
            if entry.get("overlay_size", 0) > 0:
                anchors.add("inspect_pe_overlay_archive_boundary")
        else:
            if entry.get("extender_hints"):
                anchors.add("separate_16bit_stub_from_32bit_protected_mode_payload")
    for pc in priority_containers:
        if pc["embedded_compression_kinds"]:
            anchors.add("trace_embedded_compression_chunk_reader")
        if pc["obfuscation_hints"]:
            anchors.add("check_single_byte_xor_or_stream_decoder")
        if pc["ascii_filename_hits"] > 0:
            anchors.add("locate_archive_entry_table_by_filename_refs")
        if pc["layout_hint"] == "plain_index_plus_compressed_or_encrypted_payload":
            anchors.add("map_header_index_table_to_payload_offsets")

    return {
        "handoff_boundary": "scaffold_only_deep_re_delegated_to_model_and_user",
        "primary_binaries": primary_binaries,
        "packing_caveats": packing_caveats,
        "priority_containers": priority_containers,
        "unknown_extension_groups": unknown_extension_groups[:8],
        "suggested_anchors": sorted(anchors),
    }


def classify_engine(
    engine_ev: dict[str, dict[str, dict[str, str]]],
    pe_count: int,
    container_count: int,
    packing_count: int,
    legacy_exe_count: int = 0,
) -> tuple[str, str, list[dict[str, Any]], bool]:
    candidates: list[dict[str, Any]] = []
    for engine, ev_map in engine_ev.items():
        if not ev_map:
            continue
        strong_count = sum(1 for item in ev_map.values() if item["strength"] == "strong_magic")
        unique_files = {normalize_evidence_file_key(item["path"]) for item in ev_map.values()}
        candidates.append({
            "engine": engine,
            "evidence_count": len(ev_map),
            "strong_magic_count": strong_count,
            "unique_file_count": len(unique_files),
            "evidence_kinds": sorted(ev_map.keys()),
            "sample_paths": [ev_map[k]["path"] for k in sorted(ev_map.keys())],
        })
    candidates.sort(
        key=lambda item: (
            -item["strong_magic_count"],
            -item["unique_file_count"],
            -item["evidence_count"],
            item["engine"],
        )
    )

    mixed_tie = False
    if candidates:
        top = candidates[0]
        if len(candidates) >= 2:
            second = candidates[1]
            top_strong = top["strong_magic_count"] >= 1 or top["unique_file_count"] >= 2
            sec_strong = second["strong_magic_count"] >= 1 or second["unique_file_count"] >= 2
            if (
                top_strong
                and sec_strong
                and (top["strong_magic_count"], top["unique_file_count"])
                == (second["strong_magic_count"], second["unique_file_count"])
            ):
                mixed_tie = True
                return "unknown", "weak_hypothesis", candidates, mixed_tie
        if top["strong_magic_count"] >= 1 and top["unique_file_count"] >= 2:
            return "known_engine", "confirmed", candidates, mixed_tie
        if top["strong_magic_count"] >= 1 or top["unique_file_count"] >= 2:
            return "known_engine", "strong_hypothesis", candidates, mixed_tie
        return "unknown", "weak_hypothesis", candidates, mixed_tie

    if packing_count > 0 and container_count == 0 and legacy_exe_count == 0:
        return "unknown", "weak_hypothesis", candidates, mixed_tie
    if pe_count > 0 or legacy_exe_count > 0 or container_count > 0:
        # Absence of known signatures alone cannot elevate custom_engine above weak_hypothesis.
        return "custom_engine", "weak_hypothesis", candidates, mixed_tie
    return "unknown", "unknown", candidates, mixed_tie


def is_managed_non_core_dll(rel_path: str) -> bool:
    """Identify Unity Mono Managed/ framework DLLs without treating native or game DLLs as benign."""
    rl_norm = "/" + rel_path.lower()
    name = rl_norm.rsplit("/", 1)[-1]
    return (
        "/managed/" in rl_norm
        and name.endswith(".dll")
        and not name.startswith("assembly-csharp")
        and name.startswith(MANAGED_FRAMEWORK_PREFIXES)
    )


def is_reparse_stat(st: os.stat_result) -> bool:
    if stat.S_ISLNK(st.st_mode):
        return True
    if os.name == "nt":
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
            tag = getattr(st, "st_reparse_tag", 0)
            if tag in (IO_REPARSE_TAG_MOUNT_POINT, IO_REPARSE_TAG_SYMLINK):
                return True
    return False


def scan_game_root(
    game_root: Path,
    title: str,
    max_files: int,
    hash_max_mb: int,
    unknown_container_min_kb: int = DEFAULT_UNKNOWN_CONTAINER_MIN_KB,
    extensionless_min_kb: int = DEFAULT_EXTENSIONLESS_MIN_KB,
) -> dict[str, Any]:
    root_resolved = game_root.resolve()
    hash_max_bytes = max(1, hash_max_mb) * 1024 * 1024
    unknown_min_bytes = max(1, unknown_container_min_kb) * 1024
    extensionless_min_bytes = max(1, extensionless_min_kb) * 1024

    engine_ev: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
    mw_ev: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
    pe_binaries: list[dict[str, Any]] = []
    legacy_executables: list[dict[str, Any]] = []
    packing_signals: list[dict[str, Any]] = []
    raw_containers: list[dict[str, Any]] = []
    selected_paths: set[str] = set()
    unknown_ext_pool: dict[str, list[dict[str, Any]]] = defaultdict(list)
    font_candidates: list[dict[str, str]] = []
    script_candidates: list[dict[str, str]] = []
    ext_counter: Counter[str] = Counter()
    small_peek_counts: Counter[str] = Counter()
    mz_candidates: list[tuple[str, Path, int, str, bytes]] = []
    warnings: list[str] = []

    file_count = 0
    skipped_symlinks = 0
    dir_errors = 0
    read_errors = 0
    pe_skipped_by_limit = 0
    managed_dlls_skipped_by_limit = 0
    legacy_skipped_by_limit = 0
    small_unknown_peek_skipped = 0
    malformed_pe_count = 0
    heuristic_packing_exemptions = 0
    truncated = False
    surrogate_warned = False
    escaped_name_warned = False
    visited_dirs: set[Path] = set()

    # Pass 1: fast scandir traversal with smart header reads and deferred PE/legacy parsing.
    dir_stack: list[tuple[Path, str]] = [(root_resolved, "")]
    while dir_stack and not truncated:
        cur_path, cur_rel_prefix = dir_stack.pop()
        if cur_path != root_resolved and not is_safe_inside(cur_path, root_resolved):
            skipped_symlinks += 1
            continue
        try:
            cur_resolved = cur_path.resolve(strict=False)
        except OSError:
            dir_errors += 1
            continue
        if cur_resolved in visited_dirs:
            continue
        visited_dirs.add(cur_resolved)

        try:
            with os.scandir(cur_path) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            dir_errors += 1
            continue

        child_dirs: list[tuple[Path, str]] = []
        depth = cur_rel_prefix.count("/") + (1 if cur_rel_prefix else 0)
        for entry in entries:
            try:
                if entry.is_symlink():
                    skipped_symlinks += 1
                    continue
                st = entry.stat(follow_symlinks=False)
            except OSError:
                read_errors += 1
                continue
            if is_reparse_stat(st):
                skipped_symlinks += 1
                continue

            epath = Path(entry.path)
            safe_name, seg_surr, seg_esc = sanitize_name_segment(entry.name)
            if seg_surr and not surrogate_warned:
                warnings.append("ERR_SCAN_NON_UTF8_NAME: one or more filenames contained invalid UTF-8 bytes")
                surrogate_warned = True
            if seg_esc and not escaped_name_warned:
                warnings.append(
                    "ERR_SCAN_ESCAPED_NAME: one or more filenames contained POSIX-disallowed characters and were escaped for display"
                )
                escaped_name_warned = True
            rel_path = f"{cur_rel_prefix}/{safe_name}" if cur_rel_prefix else safe_name
            if stat.S_ISDIR(st.st_mode):
                if not is_safe_inside(epath, root_resolved):
                    skipped_symlinks += 1
                    continue
                try:
                    d_resolved = epath.resolve(strict=False)
                except OSError:
                    dir_errors += 1
                    continue
                if d_resolved in visited_dirs:
                    skipped_symlinks += 1
                    continue
                child_dirs.append((epath, rel_path))
                continue

            if not stat.S_ISREG(st.st_mode):
                continue

            if file_count >= max_files:
                truncated = True
                warnings.append(f"ERR_SCAN_TRUNCATED: reached max_files={max_files}")
                break
            file_count += 1

            name_lower = safe_name.lower()
            dot_idx = name_lower.rfind(".")
            ext = name_lower[dot_idx:] if dot_idx > 0 else "<no_ext>"
            ext_counter[ext] += 1
            csize = st.st_size

            is_unknown_ext = ext not in CONTAINER_EXTENSIONS and ext not in NON_CONTAINER_EXTENSIONS
            need_binary_sample = is_unknown_ext and csize >= extensionless_min_bytes
            head = b""
            likely_bin = False
            if need_binary_sample:
                try:
                    with epath.open("rb") as fh_bin:
                        sample = fh_bin.read(4096)
                    head = sample[:HEADER_PEEK_BYTES]
                    likely_bin = is_likely_binary(sample)
                except OSError:
                    read_errors += 1
            else:
                need_usm_peek = ext == ".usm" and "usm_video" not in mw_ev.get("criware", {})
                need_peek = (
                    ext in PE_EXTENSIONS
                    or ext in CONTAINER_EXTENSIONS
                    or (ext in SIGNAL_MAGIC_EXTENSIONS and ext != ".usm")
                    or need_usm_peek
                    or name_lower in SIGNAL_MAGIC_FILENAMES
                )
                if not need_peek and is_unknown_ext:
                    if depth <= 1 or ext.endswith("_") or small_peek_counts[ext] < MAX_SMALL_DEEP_PEEK_PER_EXT:
                        need_peek = True
                        small_peek_counts[ext] += 1
                    else:
                        small_unknown_peek_skipped += 1
                if need_peek:
                    head, head_err = peek_header(epath)
                    if head_err:
                        read_errors += 1

            is_mz_like = head[:2] in (b"MZ", b"ZM")
            if ext in PE_EXTENSIONS or is_mz_like:
                mz_candidates.append((rel_path, epath, csize, ext, head[:2]))

            tail = b""
            if ext == ".pack":
                tail, tail_err = peek_tail(epath, 64)
                if tail_err:
                    read_errors += 1
            elif ext == ".pak" and csize >= 44 and "ue_pak_magic" not in engine_ev.get("unreal", {}):
                tail, tail_err = peek_tail(epath, 256)
                if tail_err:
                    read_errors += 1
            evaluate_signals(rel_path, head, None, engine_ev, mw_ev, tail=tail, file_size=csize)

            magic_hint = match_magic_name(head, ext=ext)
            source_kind = ""
            ascii_hint = "".join(chr(b) if 32 <= b < 127 else "." for b in head[:8])

            if ext in CONTAINER_EXTENSIONS:
                source_kind = "known_extension"
            elif is_unknown_ext and not head.startswith(NON_CONTAINER_MAGICS):
                if likely_bin or magic_hint in ARCHIVE_MAGIC_LABELS:
                    unknown_ext_pool[ext].append({
                        "rel_path": rel_path,
                        "fpath": epath,
                        "size": csize,
                        "magic_hint": magic_hint,
                        "head_hex": head[:8].hex(),
                        "head_ascii": ascii_hint,
                        "likely_binary": likely_bin,
                    })
                if magic_hint in ARCHIVE_MAGIC_LABELS:
                    source_kind = "unknown_ext_known_magic"
                elif ext == "<no_ext>" and likely_bin and csize >= extensionless_min_bytes:
                    source_kind = "extensionless_binary"
                elif likely_bin and csize >= unknown_min_bytes:
                    source_kind = "large_unknown_binary"

            if source_kind:
                selected_paths.add(rel_path)
                raw_containers.append({
                    "root_kind": "game",
                    "rel_path": rel_path,
                    "fpath": epath,
                    "size": csize,
                    "source": source_kind,
                    "magic_hint": magic_hint,
                    "head_hex": head[:8].hex(),
                    "head_ascii": ascii_hint,
                })

            if ext in FONT_EXTENSIONS and len(font_candidates) < MAX_ASSET_SAMPLES:
                font_candidates.append({"root_kind": "game", "rel_path": rel_path})

            if ext in SCRIPT_EXTENSIONS and len(script_candidates) < MAX_ASSET_SAMPLES:
                script_candidates.append({"root_kind": "game", "rel_path": rel_path})

        for item in reversed(child_dirs):
            dir_stack.append(item)

    # Pass 2: parse executables by priority so deep Managed/ DLLs never crowd out main EXEs.
    def mz_priority(item: tuple[str, Path, int, str, bytes]) -> tuple[int, bool, bool, int, int, str]:
        rp, _, sz, ex, _ = item
        rl = rp.lower()
        nm = rl.rsplit("/", 1)[-1]
        if ex == ".exe":
            tier = 0
        elif is_managed_non_core_dll(rp):
            tier = 3
        elif ex in PE_EXTENSIONS:
            tier = 1
        else:
            tier = 2
        is_aux = any(kw in nm for kw in AUX_BINARY_KEYWORDS) or "launcher" in nm
        return (tier, is_backup_like_name(rp), is_aux, rp.count("/"), -sz, rp)

    for rel_path, fpath, _, ext, head2 in sorted(mz_candidates, key=mz_priority):
        if not is_safe_inside(fpath, root_resolved):
            skipped_symlinks += 1
            continue
        is_mz_like = head2 in (b"MZ", b"ZM")
        mz_kind = probe_mz_kind(fpath) if is_mz_like else "other"
        if mz_kind == "io_error":
            read_errors += 1
            continue
        if mz_kind == "pe":
            if len(pe_binaries) < MAX_PE_BINARIES:
                pe_info, pe_status = parse_pe_file(fpath, rel_path, hash_max_bytes)
                if pe_status == "ok" and pe_info is not None:
                    packing_signals.extend(pe_info.pop("packing_hits", []))
                    heuristic_packing_exemptions += int(pe_info.pop("heuristic_exemptions", 0))
                    pe_binaries.append(pe_info)
                    if pe_info.get("tail_tag") == "GDPC":
                        add_evidence(engine_ev, "godot", "gdpc_magic", rel_path, strength="strong_magic")
                elif pe_status == "malformed_pe":
                    malformed_pe_count += 1
                    warnings.append(f"ERR_SCAN_MALFORMED_PE: {rel_path}")
                elif pe_status == "io_error":
                    read_errors += 1
            elif is_managed_non_core_dll(rel_path):
                managed_dlls_skipped_by_limit += 1
            else:
                pe_skipped_by_limit += 1
        elif mz_kind == "non_pe":
            if len(legacy_executables) < MAX_LEGACY_EXECUTABLES:
                legacy_info, leg_status = parse_dos_mz_file(fpath, rel_path, hash_max_bytes)
                if leg_status == "ok" and legacy_info is not None:
                    packing_signals.extend(legacy_info.pop("packing_hits", []))
                    legacy_executables.append(legacy_info)
                elif leg_status == "io_error":
                    read_errors += 1
            else:
                legacy_skipped_by_limit += 1

    # Promote cohesive binary unknown-extension families and summarize them for triage.
    unknown_extension_groups: list[dict[str, Any]] = []
    for ext_key, items in sorted(unknown_ext_pool.items()):
        total_bytes = sum(it["size"] for it in items)
        has_selected = any(it["rel_path"] in selected_paths for it in items)
        if has_selected or (len(items) >= 2 and total_bytes >= 256 * 1024):
            magics = sorted({it["head_ascii"] for it in items if it["head_ascii"]})[:8]
            unknown_extension_groups.append({
                "extension": ext_key,
                "file_count": len(items),
                "total_bytes": total_bytes,
                "sample_magics": magics,
            })
            for it in items:
                if (
                    it["rel_path"] not in selected_paths
                    and it["likely_binary"]
                    and it["size"] >= extensionless_min_bytes
                ):
                    selected_paths.add(it["rel_path"])
                    raw_containers.append({
                        "root_kind": "game",
                        "rel_path": it["rel_path"],
                        "fpath": it["fpath"],
                        "size": it["size"],
                        "source": "unknown_ext_family",
                        "magic_hint": it["magic_hint"],
                        "head_hex": it["head_hex"],
                        "head_ascii": it["head_ascii"],
                    })
    unknown_extension_groups.sort(key=lambda g: (-g["total_bytes"], g["extension"]))

    # Rank containers by descending size, then allocate deep probes per (ext, top_dir) group.
    raw_containers.sort(key=lambda item: (-item["size"], item["rel_path"]))
    container_candidates = raw_containers[:MAX_CONTAINER_CANDIDATES]
    probe_targets = select_containers_for_probe(container_candidates, MAX_DEEP_PROBED_CONTAINERS)
    probed_count = 0
    for item in probe_targets:
        fpath = item.get("fpath")
        if fpath is None:
            continue
        if not is_safe_inside(fpath, root_resolved) or not fpath.is_file():
            read_errors += 1
            continue
        probe_res, probe_err = probe_container_binary(fpath, item["size"], outer_magic=item.get("magic_hint", ""))
        if probe_err:
            read_errors += 1
        elif probe_res:
            item["probe"] = probe_res
            probed_count += 1

    # Remove internal Path objects before JSON serialization.
    for item in raw_containers:
        item.pop("fpath", None)

    large_unknown_count = sum(1 for item in raw_containers if item["source"] == "large_unknown_binary")
    extensionless_count = sum(1 for item in raw_containers if item["source"] == "extensionless_binary")

    engine_class, confidence, engine_candidates, mixed_tie = classify_engine(
        engine_ev,
        pe_count=len(pe_binaries),
        container_count=len(raw_containers),
        packing_count=len(packing_signals),
        legacy_exe_count=len(legacy_executables),
    )
    if mixed_tie:
        warnings.append("ERR_SCAN_MIXED_ENGINE_SIGNALS: top engine candidates tied on evidence strength")

    mw_signals = [
        {
            "middleware": mw,
            "evidence_count": len(ev_map),
            "evidence_kinds": sorted(ev_map.keys()),
            "sample_paths": [ev_map[k]["path"] for k in sorted(ev_map.keys())],
        }
        for mw, ev_map in sorted(mw_ev.items())
        if ev_map
    ]

    runtime_target_candidates, ordered_binaries = rank_runtime_target_candidates(
        pe_binaries=pe_binaries,
        legacy_executables=legacy_executables,
    )

    # Map OSS candidates across all discovered containers before display truncation.
    oss_unpack_candidates, protector_signals, unmapped_known_formats, suppressed_static = (
        build_oss_unpack_candidates(
            engine_candidates=engine_candidates,
            mw_ev=mw_ev,
            all_containers=raw_containers,
            packing_signals=packing_signals,
            legacy_executables=legacy_executables,
        )
    )
    ghidra_seed_hints = build_ghidra_seed_hints(
        ordered_binaries=ordered_binaries,
        packing_signals=packing_signals,
        protector_signals=protector_signals,
        suppressed_static_packers=suppressed_static,
        container_candidates=container_candidates,
        unknown_extension_groups=unknown_extension_groups,
    )

    containers_truncated = max(0, len(raw_containers) - len(container_candidates))
    cov_complete = (
        not truncated
        and read_errors == 0
        and dir_errors == 0
        and pe_skipped_by_limit == 0
        and legacy_skipped_by_limit == 0
    )
    coverage = {
        "complete": cov_complete,
        "signature_peek_complete": cov_complete and small_unknown_peek_skipped == 0,
        "truncated_by_max_files": truncated,
        "read_errors": read_errors,
        "dir_errors": dir_errors,
        "pe_skipped_by_limit": pe_skipped_by_limit,
        "managed_dlls_skipped_by_limit": managed_dlls_skipped_by_limit,
        "legacy_skipped_by_limit": legacy_skipped_by_limit,
        "small_unknown_peek_skipped": small_unknown_peek_skipped,
        "malformed_pe_count": malformed_pe_count,
        "containers_total": len(raw_containers),
        "containers_truncated": containers_truncated,
        "probed_containers": probed_count,
    }
    scan_complete = coverage["complete"] and file_count > 0

    has_actionable_oss = any(
        tool.get("role") in ACTIONABLE_OSS_ROLES
        for cand in oss_unpack_candidates
        for tool in cand.get("candidate_tools", [])
    )
    if not scan_complete:
        recommended_next = "narrow_rescan_once_then_static_first"
    elif engine_class == "known_engine":
        recommended_next = "oss_first_unpack_known_engine"
    elif engine_class == "unknown":
        recommended_next = "narrow_rescan_once_then_static_first"
    elif engine_class == "custom_engine" and has_actionable_oss:
        recommended_next = "oss_first_unpack_known_format_then_ghidra"
    else:
        recommended_next = "static_first_ghidra_abi"

    negative_evidence: list[str] = []
    if scan_complete:
        if small_unknown_peek_skipped > 0:
            warnings.append(
                f"WARN_SCAN_PARTIAL_PEEK: small_unknown_peek_skipped={small_unknown_peek_skipped}; negative evidence suppressed"
            )
        if (
            not engine_candidates
            and small_unknown_peek_skipped == 0
            and managed_dlls_skipped_by_limit == 0
            and malformed_pe_count == 0
        ):
            negative_evidence.append("no_known_engine_signature_matched")
        if (
            not packing_signals
            and small_unknown_peek_skipped == 0
            and managed_dlls_skipped_by_limit == 0
            and malformed_pe_count == 0
            and heuristic_packing_exemptions == 0
        ):
            negative_evidence.append("no_pe_packing_signal_detected")
        if not mw_signals and small_unknown_peek_skipped == 0:
            negative_evidence.append("no_known_middleware_signature_matched")
        status = "success"
        extraction_layer = "success"
        stop_line = "extraction_complete"
    else:
        warnings.append(
            "ERR_SCAN_INCOMPLETE: coverage incomplete or zero files scanned; negative evidence suppressed"
        )
        status = "uncertain"
        extraction_layer = "uncertain"
        stop_line = "extraction_pending"

    return {
        "report_type": "engine_structure_scan",
        "schema_version": "0.2",
        "status": status,
        "failure_type": None,
        "target": {
            "title": title,
            "version": "",
            "runtime_target": "",
        },
        "scan_root": {"root_kind": "game", "scope": "root"},
        "inputs": [],
        "outputs": [],
        "coverage": coverage,
        "counts": {
            "files_scanned": file_count,
            "skipped_symlinks": skipped_symlinks,
            "pe_binaries": len(pe_binaries),
            "legacy_executables": len(legacy_executables),
            "packing_signals": len(packing_signals),
            "protector_signals": len(protector_signals),
            "container_candidates": len(container_candidates),
            "containers_total": len(raw_containers),
            "large_unknown_binaries": large_unknown_count,
            "extensionless_binaries": extensionless_count,
            "oss_unpack_candidates": len(oss_unpack_candidates),
            "unmapped_known_formats": len(unmapped_known_formats),
            "font_candidates": len(font_candidates),
            "script_candidates": len(script_candidates),
        },
        "runtime_target_candidates": runtime_target_candidates,
        "engine_class": engine_class,
        "confidence": confidence,
        "engine_candidates": engine_candidates,
        "middleware_signals": mw_signals,
        "protector_signals": protector_signals,
        "oss_unpack_candidates": oss_unpack_candidates,
        "unmapped_known_formats": unmapped_known_formats,
        "ghidra_seed_hints": ghidra_seed_hints,
        "pe_binaries": pe_binaries,
        "legacy_executables": legacy_executables,
        "packing_signals": packing_signals,
        "container_candidates": container_candidates,
        "unknown_extension_groups": unknown_extension_groups,
        "font_candidates": font_candidates,
        "script_candidates": script_candidates,
        "extension_summary": dict(ext_counter.most_common(30)),
        "negative_evidence": negative_evidence,
        "recommended_next_step": recommended_next,
        "warnings": warnings,
        "errors": [],
        "proof_layers": {
            "extraction": extraction_layer,
            "build_apply": "pending",
            "package_release": "pending",
            "runtime_memory": "pending",
            "runtime_visible": "pending",
        },
        "stop_line": stop_line,
        "next_gate": "engine_triage_review",
    }


def build_synthetic_pe(
    section_name: bytes,
    section_data: bytes,
    pe32_plus: bool = False,
    rich_header: bool = False,
    overlay: bytes = b"",
    authenticode: bytes = b"",
) -> bytes:
    """Build a minimal syntactically valid PE image for self-test verification."""
    pe_offset = 128 if rich_header else 64
    dos = bytearray(pe_offset)
    dos[0:2] = b"MZ"
    struct.pack_into("<I", dos, 60, pe_offset)
    if rich_header:
        dos[64:68] = b"DanS"
        dos[84:88] = b"Rich"

    pe_sig = b"PE\x00\x00"
    machine = 0x8664 if pe32_plus else 0x014C
    opt_size = 240 if pe32_plus else 224
    coff = struct.pack("<HHIIIHH", machine, 1, 0, 0, 0, opt_size, 0)

    opt = bytearray(opt_size)
    dd_offset = 112 if pe32_plus else 96
    if pe32_plus:
        struct.pack_into("<H", opt, 0, 0x020B)
        struct.pack_into("<Q", opt, 24, 0x140000000)
        struct.pack_into("<I", opt, 108, 16)
    else:
        struct.pack_into("<H", opt, 0, 0x010B)
        struct.pack_into("<I", opt, 28, 0x400000)
        struct.pack_into("<I", opt, 92, 16)

    raw_ptr = 512
    sec = bytearray(40)
    sec[0:len(section_name[:8])] = section_name[:8]
    struct.pack_into("<IIII", sec, 8, max(len(section_data), 4096), 4096, len(section_data), raw_ptr)

    cert_off = raw_ptr + len(section_data) + len(overlay)
    if authenticode:
        # 8-byte alignment padding between overlay/sections and WIN_CERTIFICATE.
        pad = (8 - (cert_off % 8)) % 8
        overlay = overlay + (b"\x00" * pad)
        cert_off = raw_ptr + len(section_data) + len(overlay)
        struct.pack_into("<II", opt, dd_offset + 4 * 8, cert_off, len(authenticode))

    header = bytes(dos) + pe_sig + coff + bytes(opt) + bytes(sec)
    padded_header = header.ljust(raw_ptr, b"\x00")
    return padded_header + section_data + overlay + authenticode


def check(cond: bool, msg: str) -> None:
    """Fail loudly even when Python runs with -O optimization."""
    if not cond:
        raise RuntimeError(f"ERR_SCAN_SELFTEST: {msg}")


def collect_json_strings(obj: Any) -> list[str]:
    strings: list[str] = []
    if isinstance(obj, str):
        strings.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            strings.append(str(k))
            strings.extend(collect_json_strings(v))
    elif isinstance(obj, list):
        for item in obj:
            strings.extend(collect_json_strings(item))
    return strings


def write_engine_fixture(root: Path, files: dict[str, bytes]) -> None:
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def run_self_test() -> int:
    rng = random.Random(20261225)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()

        # 1. Reachability matrix across all 30 supported known/retro engines.
        pe_stub = build_synthetic_pe(b".text", b"A" * 64)
        engine_fixtures: dict[str, dict[str, bytes]] = {
            "unity": {
                "UnityPlayer.dll": pe_stub,
                "GameAssembly.dll": pe_stub,
                "Foo_Data/globalgamemanagers": b"\x00" * 32,
            },
            "unreal": {
                "Engine/Binaries/Win64/UE4Game.dll": pe_stub,
                "Game/Content/Paks/pakchunk0.pak": b"\x00" * 32,
            },
            "rpgmaker_mv_mz": {
                "www/data/System.json": b"{}",
                "js/rpg_core.js": b"//",
                "nw.exe": pe_stub,
            },
            "rpgmaker_rgss": {
                "Game.rgss3a": b"RGSSAD\x00\x03" + b"\x00" * 16,
                "RGSS301.dll": pe_stub,
            },
            "rpgmaker_2k_2k3": {
                "RPG_RT.exe": pe_stub,
                "RPG_RT.ldb": b"\x00" * 16,
                "RPG_RT.lmt": b"\x00" * 16,
            },
            "renpy": {
                "game/archive.rpa": b"RPA-3.0 0000000000000000\n",
                "renpy/bootstrap.py": b"#",
            },
            "godot": {
                "game.pck": b"GDPC" + b"\x00" * 32,
            },
            "gamemaker": {
                "data.win": b"FORM\x00\x00\x00\x00GEN8" + b"\x00" * 16,
            },
            "kirikiri": {
                "data.xp3": b"XP3\r\n \n\x1a\x8b\x67\x01" + b"\x00" * 32,
                "krkr.dll": pe_stub,
            },
            "wolf_rpg": {
                "Data.wolf": b"DX\x06\x00" + b"\x00" * 24,
                "Data/BasicData/SysDataBase.dat": b"\x00" * 16,
            },
            "bgi_ethornell": {
                "data.arc": b"PackFile    " + b"\x00" * 16,
                "BGI.exe": pe_stub,
            },
            "artemis": {
                "root.pfs": b"pf8\x00" + b"\x00" * 16,
            },
            "nscripter_onscripter": {
                "nscript.dat": b"\x00" * 32,
                "arc.nsa": b"\x00" * 32,
            },
            "tyrano_electron": {
                "resources/app.asar": struct.pack("<IIII", 4, 24, 20, 16) + b'{"files":{}}' + b"\x00" * 8,
            },
            "adobe_air_flash": {
                "main.swf": b"CWS\x0a" + b"\x00" * 16,
            },
            "infinity_engine": {
                "chitin.key": b"KEY V1  " + b"\x00" * 16,
                "dialog.tlk": b"TLK V1  " + b"\x00" * 16,
                "data.bif": b"BIFFV1  " + b"\x00" * 16,
            },
            "aurora_odyssey": {
                "dialog.tlk": b"TLK V3.0" + b"\x00" * 16,
                "mod.erf": b"ERF V1.0" + b"\x00" * 16,
            },
            "gamebryo_creation": {
                "test.esm": b"TES4" + b"\x00" * 16,
                "test.bsa": b"BSA\x00" + b"\x00" * 16,
            },
            "source_goldsrc": {
                "pak01_dir.vpk": b"\x34\x12\xaa\x55" + b"\x00" * 16,
                "tier0.dll": pe_stub,
            },
            "idtech_build": {
                "doom.wad": b"IWAD" + b"\x00" * 16,
            },
            "ags": {
                "acsetup.cfg": b"[misc]\n",
                "data.ags": b"CLIB\x1a" + b"\x00" * 16,
                "ko.tra": b"AGSTranslation\x00" + b"\x00" * 16,
            },
            "wintermute": {
                "data.dcp": b"\xde\xad\xc0\xdeJUNK" + b"\x00" * 16,
            },
            "sierra_sci": {
                "resource.map": b"\x00" * 16,
                "resource.000": b"\x00" * 16,
                "resource.cfg": b"videoDrv=VGA",
            },
            "xna_monogame_fna": {
                "Content/font.xnb": b"XNBw" + b"\x00" * 16,
            },
            "alicesoft_system": {
                "a.afa": b"AFAH" + b"\x00" * 16,
                "a.ain": b"AI2\x00" + b"\x00" * 16,
                "AliceStart.ini": b"[main]\n",
            },
            "reallive_siglus": {
                "SiglusEngine.exe": pe_stub,
                "Scene.pck": b"\x00" * 16,
                "Gameexe.dat": b"\x00" * 16,
            },
            "catsystem2": {
                "s.int": b"KIF\x00" + b"\x00" * 16,
                "ep01.cst": b"CatScene" + b"\x00" * 16,
            },
            "yuris": {
                "arc.ypf": b"YPF\x00" + b"\x00" * 16,
            },
            "majiro": {
                "data.arc": b"MajiroArcV3.000\x00",
            },
            "qlie": {
                "GameData/data0.pack": b"\x00" * 32 + b"FilePackVer3.0\x00\x00",
            },
        }
        check(set(engine_fixtures.keys()) == set(ENGINE_OSS_MAP.keys()), "fixture set must match all 30 engines")
        for eng_name, files in engine_fixtures.items():
            e_dir = base / f"eng_{eng_name}"
            write_engine_fixture(e_dir, files)
            rep = scan_game_root(e_dir, f"{eng_name}_test", 1000, 8)
            check(rep["engine_class"] == "known_engine", f"{eng_name}: got {rep['engine_class']}")
            check(rep["engine_candidates"][0]["engine"] == eng_name, f"{eng_name}: wrong winner {rep['engine_candidates']}")
            check(rep["recommended_next_step"] == "oss_first_unpack_known_engine", f"{eng_name}: wrong next step")
            check(rep["status"] == "success" and rep["coverage"]["complete"] is True, f"{eng_name}: incomplete")
            if eng_name in {"infinity_engine", "ags", "alicesoft_system", "kirikiri", "gamebryo_creation", "catsystem2"}:
                check(rep["confidence"] == "confirmed", f"{eng_name}: expected confirmed, got {rep['confidence']}")
            if eng_name in {"unity", "rpgmaker_mv_mz", "godot", "gamemaker", "artemis", "qlie", "yuris", "majiro"}:
                check(rep["confidence"] == "strong_hypothesis", f"{eng_name}: expected strong_hypothesis, got {rep['confidence']}")

        umag_dir = base / "unity_magic_confirmed"
        write_engine_fixture(
            umag_dir,
            {
                "UnityPlayer.dll": pe_stub,
                "Foo_Data/globalgamemanagers": b"UnityFS\x00" + b"\x00" * 24,
            },
        )
        umag_rep = scan_game_root(umag_dir, "umag_test", 1000, 8)
        check(
            umag_rep["engine_class"] == "known_engine" and umag_rep["confidence"] == "confirmed",
            f"unity with magic should confirm: {umag_rep['confidence']}",
        )

        # 2. Verify updated OSS tool mappings (rvpacker-txt-rs and JPEXS).
        rm_rep = scan_game_root(base / "eng_rpgmaker_mv_mz", "rm_oss", 1000, 8)
        rm_tools = {t["name"] for c in rm_rep["oss_unpack_candidates"] for t in c["candidate_tools"]}
        check("rvpacker-txt-rs" in rm_tools and "rvpacker-txt-rs-lib" not in rm_tools, f"rm tools: {rm_tools}")
        swf_rep = scan_game_root(base / "eng_adobe_air_flash", "swf_oss", 1000, 8)
        swf_tools = {t["name"] for c in swf_rep["oss_unpack_candidates"] for t in c["candidate_tools"]}
        check("JPEXS" in swf_tools, f"swf tools: {swf_tools}")

        # 3. Custom engine baseline + weak_hypothesis + decoded JSON absolute path check.
        c_dir = base / "custom"
        c_dir.mkdir(parents=True)
        (c_dir / "game.exe").write_bytes(build_synthetic_pe(b".text", b"E" * 64))
        (c_dir / "data.arc").write_bytes(b"MYAR\x01\x00\x00\x00" + b"\x00" * 24)
        c_rep = scan_game_root(c_dir, "custom_test", 1000, 8)
        check(c_rep["engine_class"] == "custom_engine", f"custom class: {c_rep['engine_class']}")
        check(c_rep["confidence"] == "weak_hypothesis", f"custom confidence: {c_rep['confidence']}")
        check(c_rep["inputs"] == [] and c_rep["scan_root"] == {"root_kind": "game", "scope": "root"}, "scan_root contract")
        check(c_rep["target"]["runtime_target"] == "", "runtime_target must stay empty")
        decoded_strings = collect_json_strings(json.loads(json.dumps(c_rep, ensure_ascii=False)))
        base_str = str(base).lower()
        c_dir_str = str(c_dir).lower()
        check(
            all(base_str not in s.lower() and c_dir_str not in s.lower() for s in decoded_strings),
            "absolute path leaked in decoded JSON strings",
        )

        # 4. Title validation & --out inside game_root & hardlink-safe atomic replace.
        check(not validate_title("../evil"), "title traversal must be rejected")
        check(not validate_title("a/b") and not validate_title("a:b"), "title separators must be rejected")
        check(not validate_title("Game Name") and not validate_title("-bad"), "title spaces/leading dash rejected")
        check(validate_title("sample_title-01"), "valid title rejected")
        check(not is_out_outside_game_root(c_dir / "report.json", c_dir.resolve()), "inside out rejected")
        hl_src = c_dir / "orig.dat"
        hl_src.write_bytes(b"ORIGINAL_DATA")
        hl_out = base / "report_hl.json"
        linked = False
        try:
            os.link(hl_src, hl_out)
            linked = True
        except OSError:
            pass
        if linked:
            write_report_atomic(hl_out, '{"ok": true}\n', c_dir.resolve())
            check(hl_src.read_bytes() == b"ORIGINAL_DATA", "hardlinked source was mutated")
            check(hl_out.read_text(encoding="utf-8") == '{"ok": true}\n', "atomic write content mismatch")
        check(not is_out_outside_game_root(c_dir / "sub" / ".." / ".." / "escape.json", c_dir.resolve()), "dotdot out rejected")

        # 5. UPX + coexisting DRM protector isolation (SecuROM / ASProtect).
        p_dir = base / "packed"
        p_dir.mkdir(parents=True)
        (p_dir / "packed.exe").write_bytes(build_synthetic_pe(b"UPX0", rng.randbytes(65536)))
        p_rep = scan_game_root(p_dir, "packed_test", 1000, 8)
        p_upx = [c for c in p_rep["oss_unpack_candidates"] if c["trigger_source"] == "static_packer" and c["detected_key"] == "UPX"]
        check(p_upx and p_upx[0]["static_reference_only"] is True, "standalone UPX missing")

        drm_dir = base / "drm_mix"
        drm_dir.mkdir(parents=True)
        # Construct PE with both UPX0 and .securom plus an ASProtect DLL.
        raw_upx = bytearray(build_synthetic_pe(b"UPX0", b"U" * 64))
        pe_off = struct.unpack_from("<I", raw_upx, 60)[0]
        struct.pack_into("<H", raw_upx, pe_off + 6, 2)
        sec2 = bytearray(40)
        sec2[0:8] = b".securom"
        struct.pack_into("<IIII", sec2, 8, 4096, 8192, 0, 0)
        raw_upx[pe_off + 24 + 224 + 40:pe_off + 24 + 224 + 80] = sec2
        (drm_dir / "game.exe").write_bytes(bytes(raw_upx))
        (drm_dir / "helper.dll").write_bytes(build_synthetic_pe(b".aspr", b"A" * 64))
        drm_rep = scan_game_root(drm_dir, "drm_test", 1000, 8)
        prot_names = {p["protector"] for p in drm_rep["protector_signals"]}
        check({"SecuROM", "ASProtect"}.issubset(prot_names), f"missing protectors: {prot_names}")
        check(
            not any(c["trigger_source"] == "packer_analysis" for c in drm_rep["oss_unpack_candidates"]),
            "protectors leaked into oss_unpack_candidates",
        )
        check(
            not any(c["detected_key"] == "UPX" for c in drm_rep["oss_unpack_candidates"]),
            "UPX should be suppressed when coexisting with protector",
        )
        check(
            "static_unpack_suppressed_due_to_coexisting_protector" in drm_rep["ghidra_seed_hints"]["packing_caveats"],
            "missing suppression caveat",
        )

        # 6. runtime_target candidate ranking ignores DLLs, installers, and backups.
        rt_dir = base / "ranking"
        (rt_dir / "sub").mkdir(parents=True)
        (rt_dir / "sub" / "AAA_Plugin.dll").write_bytes(pe_stub)
        (rt_dir / "Game.exe.bak").write_bytes(pe_stub)
        (rt_dir / "unins000.exe").write_bytes(pe_stub)
        (rt_dir / "Game.exe").write_bytes(build_synthetic_pe(b".text", b"G" * (300 * 1024)))
        rt_rep = scan_game_root(rt_dir, "rank_test", 1000, 8)
        check(rt_rep["target"]["runtime_target"] == "", "runtime_target must stay empty")
        check(rt_rep["runtime_target_candidates"][0]["rel_path"] == "Game.exe", f"bad rank: {rt_rep['runtime_target_candidates']}")

        # 7. Incomplete scan (max_files truncation) reports uncertain and suppresses negative_evidence.
        tr_dir = base / "trunc"
        tr_dir.mkdir(parents=True)
        for i in range(5):
            (tr_dir / f"f{i}.txt").write_text("hi", encoding="utf-8")
        tr_rep = scan_game_root(tr_dir, "trunc_test", 2, 8)
        check(tr_rep["status"] == "uncertain", f"expected uncertain: {tr_rep['status']}")
        check(tr_rep["proof_layers"]["extraction"] == "uncertain", "extraction layer must be uncertain")
        check(tr_rep["stop_line"] == "extraction_pending", "stop_line must be extraction_pending")
        check(tr_rep["negative_evidence"] == [], "negative_evidence must be empty when incomplete")
        check(tr_rep["coverage"]["truncated_by_max_files"] is True, "truncated flag missing")

        # 8. Authenticode security directory excluded from PE overlay; .rsrc high entropy separated.
        auth_dir = base / "auth"
        auth_dir.mkdir(parents=True)
        signed_pe = build_synthetic_pe(b".text", b"S" * 64, authenticode=b"\x00\x02\x00\x00" + b"C" * 512)
        (auth_dir / "signed.exe").write_bytes(signed_pe)
        (auth_dir / "rsrc.exe").write_bytes(build_synthetic_pe(b".rsrc", rng.randbytes(65536)))
        (auth_dir / "ov.exe").write_bytes(
            build_synthetic_pe(b".text", b"Z" * 64, rich_header=True, overlay=b"OVLY" + b"\x00" * 2048)
        )
        auth_rep = scan_game_root(auth_dir, "auth_test", 1000, 8)
        pe_map = {p["rel_path"]: p for p in auth_rep["pe_binaries"]}
        check(pe_map["signed.exe"]["has_authenticode"] is True, "authenticode flag missing")
        check(pe_map["signed.exe"]["overlay_size"] == 0, f"authenticode counted as overlay: {pe_map['signed.exe']}")
        check(pe_map["ov.exe"]["overlay_size"] == 2052 and pe_map["ov.exe"]["has_rich_header"] is True, "real overlay missing")
        rsrc_sigs = [s for s in auth_rep["packing_signals"] if s["rel_path"] == "rsrc.exe"]
        check(rsrc_sigs and rsrc_sigs[0]["signal"] == "rsrc_high_entropy", f"rsrc misclassified: {rsrc_sigs}")

        # 9. 1990s DOS LZ09 / DIET / LHarc -lh1- and PECompact unmapped packer.
        dos_dir = base / "dos1990s"
        dos_dir.mkdir(parents=True)
        (dos_dir / "lz09.exe").write_bytes(b"MZ" + b"\x00" * 26 + b"LZ09" + b"\x00" * 64)
        (dos_dir / "diet.exe").write_bytes(b"MZ" + b"\x00" * 26 + b"diet" + b"\x00" * 64)
        (dos_dir / "game.exe").write_bytes(
            b"MZ" + b"\x00" * 28 + b"PKLITE" + b"\x00" * 32 + b"DOS/4GW\x00" + b"\x00" * 64
        )
        (dos_dir / "old.lzh").write_bytes(b"\x20\x00-lh1-" + b"\x00" * 32)
        (dos_dir / "win95.exe").write_bytes(build_synthetic_pe(b"pec2", b"P" * 64))
        dos_rep = scan_game_root(dos_dir, "dos_test", 1000, 8)
        all_packers = {h for ex in dos_rep["legacy_executables"] for h in ex["packer_hints"]}
        check({"LZEXE", "DIET", "PKLITE"}.issubset(all_packers), f"dos packers: {all_packers}")
        arc_map = {c["rel_path"]: c for c in dos_rep["container_candidates"]}
        check(arc_map["old.lzh"]["magic_hint"] == "lha_lzh", "lh1 not detected")
        unmapped_names = {u["format"] for u in dos_rep["unmapped_known_formats"]}
        check("PECompact" in unmapped_names, f"PECompact missing from unmapped_known_formats: {unmapped_names}")

        # 10. Plaintext 1.1MiB blocked; JP/EN/UTF-16LE prose must not trigger XOR; real XOR detected.
        txt_dir = base / "plaintext"
        txt_dir.mkdir(parents=True)
        (txt_dir / "README.qzx").write_bytes(b"Plain ASCII readme line.\n" * 46000)
        (txt_dir / "jp_u8.dat").write_bytes("あいうえおかきくけこ".encode("utf-8") * 4000)
        (txt_dir / "jp_cp932.dat").write_bytes("あいうえおかきくけこ".encode("cp932") * 4000)
        (txt_dir / "jp_u16.dat").write_bytes("あいうえおかきくけこ".encode("utf-16le") * 4000)
        xor_plain = (b"hero.bin\x00map01.dat\x00ui.spr\x00" + b"STORY_TEXT_LINE_DATA_" * 40)[:4096]
        (txt_dir / "xor.dat").write_bytes(bytes(b ^ 0x5A for b in xor_plain) + b"\x5a" * 40000)
        txt_rep = scan_game_root(txt_dir, "txt_test", 1000, 8)
        t_map = {c["rel_path"]: c for c in txt_rep["container_candidates"]}
        check("README.qzx" not in t_map, "large plaintext promoted to container")
        for jp_name in ("jp_u8.dat", "jp_cp932.dat", "jp_u16.dat"):
            check(not t_map[jp_name]["probe"]["obfuscation_hints"], f"XOR false positive on {jp_name}")
        xor_hints = t_map["xor.dat"]["probe"]["obfuscation_hints"]
        check(xor_hints and xor_hints[0]["hint"] == "single_byte_xor_suspect", f"real XOR missed: {xor_hints}")

        # 11. Small ISc( CAB behind 45 large .bin files keeps unshield OSS candidate & group probing.
        cab_dir = base / "cab_crowded"
        (cab_dir / "data").mkdir(parents=True)
        (cab_dir / "inst").mkdir(parents=True)
        for i in range(45):
            (cab_dir / "data" / f"big_{i:02d}.bin").write_bytes(b"\x00" * 1024 + b"\x01" * 1024)
        (cab_dir / "inst" / "data1.cab").write_bytes(b"ISc(" + b"\x00" * 128)
        cab_rep = scan_game_root(cab_dir, "cab_test", 1000, 8)
        cab_tools = {t["name"] for c in cab_rep["oss_unpack_candidates"] for t in c["candidate_tools"]}
        check("unshield" in cab_tools, f"unshield dropped by container cap: {cab_tools}")

        # 12. Full zlib_stream_verified vs truncated zlib_prefix_decoded; random gzip bytes rejected.
        z_dir = base / "zlib_split"
        z_dir.mkdir(parents=True)
        full_z = zlib.compress(b"HELLO_ARCHIVE_PAYLOAD_" * 20, 9)
        large_plain = "".join(f"RECORD_{i:04d}_TEXT_ENTRY\n" for i in range(600)).encode("ascii")
        raw_large_z = zlib.compress(large_plain, 6)
        trunc_z = raw_large_z[:len(raw_large_z) // 2]
        header_idx = (b"hero.bin\x00map01.dat\x00ui.spr\x00").ljust(4096, b"\x00")
        (z_dir / "Data").write_bytes(header_idx + full_z + rng.randbytes(100 * 1024 - 4096 - len(full_z)))
        (z_dir / "Partial.bin").write_bytes(b"\x00" * 4096 + trunc_z + b"\x00" * 20000)
        z_rep = scan_game_root(z_dir, "z_test", 1000, 8)
        z_map = {c["rel_path"]: c for c in z_rep["container_candidates"]}
        d_probe = z_map["Data"]["probe"]
        check(d_probe["index_hints"]["ascii_filename_hits"] >= 3, f"unexpected hit count: {d_probe}")
        check(
            any(e["kind"] == "zlib_stream_verified" for e in d_probe["embedded_compression"]),
            f"missing zlib_stream_verified: {d_probe}",
        )
        p_probe = z_map["Partial.bin"]["probe"]
        check(
            any(e["kind"] == "zlib_prefix_decoded" for e in p_probe["embedded_compression"]),
            f"missing zlib_prefix_decoded: {p_probe}",
        )
        gz_hits, _ = scan_embedded_compression(b"\x1f\x8b\x08" + rng.randbytes(200))
        check(not any(e["kind"] == "gzip_member" for e in gz_hits), f"gzip false positive: {gz_hits}")

        # 13. Small file tail-label orientation & no duplicated ASCII filename hits.
        s_dir = base / "small_tail"
        s_dir.mkdir(parents=True)
        small_buf = b"hero.bin\x00" + b"\x00" * (16384 - 9) + rng.randbytes(4096)
        (s_dir / "pack.bin").write_bytes(small_buf)
        s_rep = scan_game_root(s_dir, "s_test", 1000, 8)
        s_probe = s_rep["container_candidates"][0]["probe"]
        check(s_probe["layout_hint"] == "plain_body_plus_high_entropy_tail", f"bad tail label: {s_probe}")
        check(s_probe["index_hints"]["ascii_filename_hits"] == 1, f"duplicated ascii hits: {s_probe}")

        # 14. queue4.dll not falsely classified as Unreal; 0-byte or fake-text DLL dummies do not confirm engine.
        fp_dir = base / "false_pos"
        fp_dir.mkdir(parents=True)
        (fp_dir / "queue4.dll").write_bytes(pe_stub)
        (fp_dir / "RPG_RT.exe").write_bytes(b"")
        (fp_dir / "RPG_RT.ldb").write_bytes(b"")
        (fp_dir / "RPG_RT.lmt").write_bytes(b"")
        fp_rep = scan_game_root(fp_dir, "fp_test", 1000, 8)
        check(fp_rep["engine_class"] == "custom_engine", f"false engine hit: {fp_rep['engine_candidates']}")

        fake_u = base / "fake_unity"
        (fake_u / "Foo_Data").mkdir(parents=True)
        (fake_u / "UnityPlayer.dll").write_bytes(b"not a dll")
        (fake_u / "GameAssembly.dll").write_bytes(b"not a dll")
        (fake_u / "Foo_Data" / "globalgamemanagers").write_bytes(b"not a manager")
        (fake_u / "Foo_Data" / "globalgamemanagers.bak").write_bytes(b"backup copy")
        fake_u_rep = scan_game_root(fake_u, "fake_u_test", 1000, 8)
        check(
            fake_u_rep["engine_class"] == "unknown" and fake_u_rep["confidence"] == "weak_hypothesis",
            f"fake unity falsely promoted: {fake_u_rep['engine_class']} {fake_u_rep['confidence']}",
        )
        u_ev = [e for e in fake_u_rep["engine_candidates"] if e["engine"] == "unity"]
        check(u_ev and u_ev[0]["unique_file_count"] == 1, f"fake DLLs or .bak counted as unity evidence: {u_ev}")

        # 15. Unity Mono Managed/ DLL flood must not starve main EXE or force uncertain status.
        mono_dir = base / "unity_mono_flood"
        managed_dir = mono_dir / "A_Data" / "Managed"
        managed_dir.mkdir(parents=True)
        for i in range(115):
            (managed_dir / f"System.Mod{i:03d}.dll").write_bytes(pe_stub)
        (managed_dir / "Assembly-CSharp.dll").write_bytes(pe_stub)
        (mono_dir / "A_Data" / "globalgamemanagers").write_bytes(b"\x00" * 32)
        (mono_dir / "UnityPlayer.dll").write_bytes(pe_stub)
        (mono_dir / "ZGame.exe").write_bytes(build_synthetic_pe(b".text", b"Z" * 1024))
        mono_rep = scan_game_root(mono_dir, "mono_flood_test", 1000, 8)
        mono_pes = {p["rel_path"] for p in mono_rep["pe_binaries"]}
        check("ZGame.exe" in mono_pes and "A_Data/Managed/Assembly-CSharp.dll" in mono_pes, f"starved PEs: {sorted(mono_pes)[:5]}")
        check(mono_rep["runtime_target_candidates"][0]["rel_path"] == "ZGame.exe", f"wrong mono rank: {mono_rep['runtime_target_candidates']}")
        check(mono_rep["coverage"]["managed_dlls_skipped_by_limit"] > 0, f"expected managed skips: {mono_rep['coverage']}")
        check(mono_rep["coverage"]["pe_skipped_by_limit"] == 0, f"unexpected core PE skips: {mono_rep['coverage']}")
        check(mono_rep["coverage"]["complete"] is True and mono_rep["status"] == "success", f"mono incomplete: {mono_rep['status']}")

        # 16. bzip2_stream rejects random/PEM false positives and verifies real streams.
        fake_bz, _ = scan_embedded_compression(b"BZh8QIH4D5" + rng.randbytes(200))
        check(not any(e["kind"] == "bzip2_stream" for e in fake_bz), f"bzip2 false positive: {fake_bz}")
        real_bz, _ = scan_embedded_compression(b"\x00" * 16 + bz2.compress(b"REAL_BZIP2_PAYLOAD_" * 10))
        check(any(e["kind"] == "bzip2_stream" for e in real_bz), f"real bzip2 missed: {real_bz}")

        # 17. Anti-cheat stub ranked below UE *-Shipping.exe; UE .pak footer & CRIWARE .usm handling.
        ue_dir = base / "ue_shipping"
        (ue_dir / "Engine" / "Binaries" / "Win64").mkdir(parents=True)
        (ue_dir / "Game" / "Binaries" / "Win64").mkdir(parents=True)
        (ue_dir / "Game" / "Content" / "Paks").mkdir(parents=True)
        (ue_dir / "Movies").mkdir(parents=True)
        (ue_dir / "start_protected_game.exe").write_bytes(build_synthetic_pe(b".text", b"E" * (1200 * 1024)))
        (ue_dir / "Engine" / "Binaries" / "Win64" / "UE4Game.dll").write_bytes(pe_stub)
        (ue_dir / "Game" / "Binaries" / "Win64" / "Title-Win64-Shipping.exe").write_bytes(
            build_synthetic_pe(b".text", b"S" * (1200 * 1024))
        )
        (ue_dir / "Game" / "Content" / "Paks" / "pakchunk0.pak").write_bytes(
            b"\x00" * 128 + b"\xe1\x12\x6f\x5a" + struct.pack("<I", 11) + b"\x00" * 36
        )
        (ue_dir / "Movies" / "intro.usm").write_bytes(b"CRID" + b"\x00" * 1024)
        ue_rep = scan_game_root(ue_dir, "ue_shipping_test", 1000, 8)
        check(
            ue_rep["runtime_target_candidates"][0]["rel_path"] == "Game/Binaries/Win64/Title-Win64-Shipping.exe",
            f"bad UE shipping rank: {ue_rep['runtime_target_candidates']}",
        )
        check(ue_rep["engine_class"] == "known_engine" and ue_rep["confidence"] == "confirmed", f"UE pak magic not confirmed: {ue_rep['engine_candidates']}")
        mw_map = {m["middleware"]: m["evidence_kinds"] for m in ue_rep["middleware_signals"]}
        check("criware" in mw_map and "usm_video" in mw_map["criware"], f"usm middleware missing: {mw_map}")
        check(not any(c["rel_path"].endswith(".usm") for c in ue_rep["container_candidates"]), "usm leaked into containers")
        check(not any(c["detected_key"] == "criware" for c in ue_rep["oss_unpack_candidates"]), "usm-only criware triggered OSS unpack")

        # 18. Custom .pak and non-CRID .usm must not create empty defaultdict engine/middleware entries.
        cp_dir = base / "custom_pak"
        cp_dir.mkdir(parents=True)
        (cp_dir / "game.exe").write_bytes(pe_stub)
        (cp_dir / "data.pak").write_bytes(b"MYPK" + b"\x00" * 120)
        (cp_dir / "clip.usm").write_bytes(b"NOPE" + b"\x00" * 120)
        cp_rep = scan_game_root(cp_dir, "cp_test", 1000, 8)
        check(cp_rep["engine_class"] == "custom_engine" and not cp_rep["engine_candidates"], f"empty engine leak: {cp_rep['engine_candidates']}")
        check(not cp_rep["middleware_signals"], f"empty middleware leak: {cp_rep['middleware_signals']}")
        check("no_known_engine_signature_matched" in cp_rep["negative_evidence"], "missing negative evidence")

        # 19. Protected UnityPlayer.dll must never appear in any OSS candidate target_rel_paths.
        pu_dir = base / "prot_unity"
        pu_dir.mkdir(parents=True)
        (pu_dir / "UnityPlayer.dll").write_bytes(build_synthetic_pe(b".aspr", b"A" * 64))
        (pu_dir / "GameAssembly.dll").write_bytes(pe_stub)
        pu_rep = scan_game_root(pu_dir, "pu_test", 1000, 8)
        prot_set = {p for ps in pu_rep["protector_signals"] for p in ps["target_rel_paths"]}
        oss_set = {p for oc in pu_rep["oss_unpack_candidates"] for p in oc["target_rel_paths"]}
        check(prot_set and not (prot_set & oss_set), f"protected path leaked into OSS: {prot_set & oss_set}")

        # 20. Mixed engine tie routes to unknown + narrow_rescan_once_then_static_first.
        mx_dir = base / "mixed_tie"
        mx_dir.mkdir(parents=True)
        (mx_dir / "a.pck").write_bytes(b"GDPC" + b"\x00" * 32)
        (mx_dir / "b.swf").write_bytes(b"FWS\x0a" + b"\x00" * 32)
        mx_rep = scan_game_root(mx_dir, "mx_test", 1000, 8)
        check(mx_rep["engine_class"] == "unknown", f"mixed tie class: {mx_rep['engine_class']}")
        check(mx_rep["recommended_next_step"] == "narrow_rescan_once_then_static_first", f"mixed tie route: {mx_rep['recommended_next_step']}")

        # 21. Large bzip2 level-9 stream (> 64KiB compressed) detected via 1AY&SY block magic.
        big_bz = bz2.compress(rng.randbytes(150000), compresslevel=9)
        large_bz_hits, _ = scan_embedded_compression(b"\x00" * 16 + big_bz)
        check(any(e["kind"] == "bzip2_stream" for e in large_bz_hits), "large bzip2 -9 stream missed")

        # 22. 120KB UTF-16LE English prose must not be promoted as extensionless_binary.
        u16_dir = base / "u16_prose"
        u16_dir.mkdir(parents=True)
        (u16_dir / "ReadMe").write_bytes(("Hello localization world.\r\n" * 2400).encode("utf-16le"))
        u16_rep = scan_game_root(u16_dir, "u16_test", 1000, 8)
        check(not any(c["rel_path"] == "ReadMe" for c in u16_rep["container_candidates"]), "UTF-16LE prose promoted")

        # 23. Small unknown-extension peek cap marks signature_peek_complete=false and suppresses negative evidence.
        pk_dir = base / "peek_cap"
        (pk_dir / "sub" / "deep").mkdir(parents=True)
        for i in range(258):
            (pk_dir / "sub" / "deep" / f"f{i:03d}.foo").write_bytes(b"X" * 32)
        (pk_dir / "sub" / "deep" / "f258.foo").write_bytes(build_synthetic_pe(b"UPX0", b"U" * 64))
        (pk_dir / "sub" / "deep" / "f259.foo").write_bytes(b"UnityFS\x00" + b"\x00" * 24)
        pk_rep = scan_game_root(pk_dir, "pk_test", 1000, 8)
        check(pk_rep["coverage"]["small_unknown_peek_skipped"] > 0, "peek skip not recorded")
        check(pk_rep["coverage"]["complete"] is True, "peek cap keeps inventory complete=true")
        check(pk_rep["coverage"]["signature_peek_complete"] is False, "peek cap marks signature_peek_complete=false")
        check(pk_rep["negative_evidence"] == [], f"partial peek leaked negative evidence: {pk_rep['negative_evidence']}")
        check(any(w.startswith("WARN_SCAN_PARTIAL_PEEK:") for w in pk_rep["warnings"]), "partial peek warning missing")
        check(pk_rep["status"] == "success", "peek cap should not fail complete scan")

        # 24. Non-framework DLL in Managed/ counts as pe_skipped_by_limit, not managed framework skip.
        mn_dir = base / "managed_native"
        mn_m = mn_dir / "A_Data" / "Managed"
        mn_m.mkdir(parents=True)
        for i in range(105):
            (mn_m / f"System.Mod{i:03d}.dll").write_bytes(pe_stub)
        (mn_dir / "Plugins" / "Managed").mkdir(parents=True)
        (mn_dir / "Plugins" / "Managed" / "custom_native.dll").write_bytes(build_synthetic_pe(b".aspr", b"N" * 64))
        mn_rep = scan_game_root(mn_dir, "mn_test", 1000, 8)
        check(mn_rep["coverage"]["managed_dlls_skipped_by_limit"] > 0, "framework managed skip missing")
        check("no_pe_packing_signal_detected" not in mn_rep["negative_evidence"], "false no-packing claim with skipped managed DLLs")
        check("no_known_engine_signature_matched" not in mn_rep["negative_evidence"], "false no-engine claim with skipped managed DLLs")

        # 25. Incomplete truncated scan always recommends narrow_rescan_once_then_static_first.
        tr_dir = base / "truncated_next"
        tr_dir.mkdir(parents=True)
        for i in range(10):
            (tr_dir / f"blob{i}.dat").write_bytes(b"X" * 32)
        tr_rep = scan_game_root(tr_dir, "tr_test", 5, 8)
        check(tr_rep["status"] == "uncertain", f"truncated status wrong: {tr_rep['status']}")
        check(
            tr_rep["recommended_next_step"] == "narrow_rescan_once_then_static_first",
            f"truncated next step wrong: {tr_rep['recommended_next_step']}",
        )

        # 26. Unity Mono recommends ILSpy/dnSpyEx without Il2CppDumper/Cpp2IL; IL2CPP keeps Il2Cpp tools.
        um_dir = base / "unity_mono"
        (um_dir / "A_Data" / "Managed").mkdir(parents=True)
        (um_dir / "UnityPlayer.dll").write_bytes(pe_stub)
        (um_dir / "mono-2.0-bdwgc.dll").write_bytes(pe_stub)
        (um_dir / "A_Data" / "Managed" / "Assembly-CSharp.dll").write_bytes(pe_stub)
        um_rep = scan_game_root(um_dir, "um_test", 1000, 8)
        um_tools = [t["name"] for c in um_rep["oss_unpack_candidates"] if c["detected_key"] == "unity" for t in c["candidate_tools"]]
        check("ILSpy" in um_tools and "dnSpyEx" in um_tools, f"unity mono tools missing: {um_tools}")
        check("Il2CppDumper" not in um_tools and "Cpp2IL" not in um_tools, f"unity mono leaked il2cpp tools: {um_tools}")

        ui_dir = base / "unity_il2cpp"
        (ui_dir / "A_Data" / "il2cpp_data" / "Metadata").mkdir(parents=True)
        (ui_dir / "UnityPlayer.dll").write_bytes(pe_stub)
        (ui_dir / "GameAssembly.dll").write_bytes(pe_stub)
        (ui_dir / "A_Data" / "il2cpp_data" / "Metadata" / "global-metadata.dat").write_bytes(b"\xaf\x1b\xb1\xfa" + b"\x00" * 32)
        ui_rep = scan_game_root(ui_dir, "ui_test", 1000, 8)
        ui_tools = [t["name"] for c in ui_rep["oss_unpack_candidates"] if c["detected_key"] == "unity" for t in c["candidate_tools"]]
        check("Il2CppDumper" in ui_tools and "Cpp2IL" in ui_tools, f"unity il2cpp tools missing: {ui_tools}")

        mx_dir = base / "unity_mixed"
        (mx_dir / "A_Data" / "il2cpp_data" / "Metadata").mkdir(parents=True)
        (mx_dir / "UnityPlayer.dll").write_bytes(pe_stub)
        (mx_dir / "mono-2.0-bdwgc.dll").write_bytes(pe_stub)
        (mx_dir / "GameAssembly.dll").write_bytes(pe_stub)
        (mx_dir / "A_Data" / "il2cpp_data" / "Metadata" / "global-metadata.dat").write_bytes(b"\xaf\x1b\xb1\xfa" + b"\x00" * 32)
        mx_rep = scan_game_root(mx_dir, "mx_test", 1000, 8)
        mx_tools = [t["name"] for c in mx_rep["oss_unpack_candidates"] if c["detected_key"] == "unity" for t in c["candidate_tools"]]
        check("Il2CppDumper" in mx_tools and "Cpp2IL" in mx_tools, f"unity mixed should prefer il2cpp tools: {mx_tools}")

        # 27. Scoped PE32+ metadata and Unity plugins Burst DLL suppress heuristic noise and no-packing claim, while keeping negative/protector checks.
        bn_dir = base / "benign_heur"
        (bn_dir / "A_Data" / "Plugins" / "x86_64").mkdir(parents=True)
        (bn_dir / "B_Data" / "Plugins").mkdir(parents=True)
        rand_sec = rng.randbytes(4096)
        (bn_dir / "Shipping.exe").write_bytes(build_synthetic_pe(b".pdata", rand_sec, pe32_plus=True))
        (bn_dir / "Shipping2.exe").write_bytes(build_synthetic_pe(b".xpdata", rand_sec, pe32_plus=True))
        (bn_dir / "A_Data" / "Plugins" / "x86_64" / "lib_burst_generated.dll").write_bytes(build_synthetic_pe(b".data", rand_sec))
        (bn_dir / "B_Data" / "Plugins" / "lib_burst_generated.dll").write_bytes(build_synthetic_pe(b".data", b""))
        bn_rep = scan_game_root(bn_dir, "bn_test", 1000, 8)
        check(bn_rep["packing_signals"] == [], f"unexpected heuristic noise: {bn_rep['packing_signals']}")
        check(
            "no_pe_packing_signal_detected" not in bn_rep["negative_evidence"],
            "heuristic exemption must suppress no_pe_packing_signal_detected",
        )

        bn_neg_dir = base / "benign_heur_neg"
        (bn_neg_dir / "misc").mkdir(parents=True)
        (bn_neg_dir / "x86_pdata.exe").write_bytes(build_synthetic_pe(b".pdata", rand_sec, pe32_plus=False))
        (bn_neg_dir / "misc" / "lib_burst_generated.dll").write_bytes(build_synthetic_pe(b".text", rand_sec))
        bn_neg_rep = scan_game_root(bn_neg_dir, "bn_neg_test", 1000, 8)
        neg_hits = {ps["rel_path"] for ps in bn_neg_rep["packing_signals"] if ps["signal"] == "high_entropy"}
        check(
            "x86_pdata.exe" in neg_hits and "misc/lib_burst_generated.dll" in neg_hits,
            f"out-of-scope PE heuristics should still flag high_entropy: {bn_neg_rep['packing_signals']}",
        )

        bp_dir = base / "burst_protected"
        (bp_dir / "A_Data" / "Plugins" / "x86_64").mkdir(parents=True)
        (bp_dir / "A_Data" / "Plugins" / "x86_64" / "lib_burst_generated.dll").write_bytes(build_synthetic_pe(b".vmp0", b"V" * 64))
        bp_rep = scan_game_root(bp_dir, "bp_test", 1000, 8)
        check(any(ps["protector"] == "VMProtect" for ps in bp_rep["protector_signals"]), "protector on burst dll missed")

        # 28. Segment sanitization escapes POSIX-disallowed chars and surrogates while preserving valid Hangul.
        s_bs, surr_bs, esc_bs = sanitize_name_segment("weird\\name.dat")
        check(s_bs == "weird_x5c_name.dat" and not surr_bs and esc_bs, f"backslash escape failed: {s_bs}")
        s_col, surr_col, esc_col = sanitize_name_segment("colon:name.dat")
        check(s_col == "colon_x3a_name.dat" and not surr_col and esc_col, f"colon escape failed: {s_col}")
        s_ctl, surr_ctl, esc_ctl = sanitize_name_segment("ctrl\x01.dat")
        check(s_ctl == "ctrl_x01_.dat" and not surr_ctl and esc_ctl, f"ctrl escape failed: {s_ctl}")
        s_han, surr_han, esc_han = sanitize_name_segment("한글\udcff.dat")
        check(s_han == "한글_xff_.dat" and surr_han and not esc_han, f"hangul+surrogate failed: {s_han}")
        s_lone, surr_lone, _ = sanitize_name_segment("lone\ud800.dat")
        check(s_lone == "lone_ud800_.dat" and surr_lone, f"lone surrogate failed: {s_lone}")
        s_ext, surr_ext, _ = sanitize_name_segment("x.d\udcff")
        json.dumps({"ext": s_ext.lower()}).encode("utf-8")
        check(surr_ext and s_ext == "x.d_xff_", f"surrogate ext failed: {s_ext}")
        rp_dot, rp_dot_chg = sanitize_rel_path("../a\\b")
        check(rp_dot == "_seg_dotdot_/a_x5c_b" and rp_dot_chg, f"sanitize_rel_path failed: {rp_dot}")
        if os.name == "posix":
            px_dir = base / "posix_special"
            px_dir.mkdir(parents=True)
            (px_dir / "weird\\name.dat").write_bytes(b"Z" * 32)
            px_rep = scan_game_root(px_dir, "px_test", 1000, 8)
            check(any(w.startswith("ERR_SCAN_ESCAPED_NAME:") for w in px_rep["warnings"]), "posix escaped warning missing")
            json.dumps(px_rep, ensure_ascii=False).encode("utf-8")

    print("SELFTEST_OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only deterministic game structure scanner.")
    parser.add_argument("--game-root", type=Path, help="Injected game root directory (read-only).")
    parser.add_argument("--title", default="unknown_title", help="Logical title label for the report.")
    parser.add_argument("--out", type=Path, help="Optional JSON output path outside game_root.")
    parser.add_argument("--max-files", type=int, default=20000, help="Maximum files to scan.")
    parser.add_argument("--hash-max-mb", type=int, default=32, help="Max PE size in MB for SHA-256.")
    parser.add_argument(
        "--unknown-container-min-kb",
        type=int,
        default=DEFAULT_UNKNOWN_CONTAINER_MIN_KB,
        help="Min size in KB to sample unknown-extension non-media binaries.",
    )
    parser.add_argument(
        "--extensionless-min-kb",
        type=int,
        default=DEFAULT_EXTENSIONLESS_MIN_KB,
        help="Min size in KB to sample extensionless binary resource bundles.",
    )
    parser.add_argument("--self-test", action="store_true", help="Run built-in synthetic self-tests.")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    if not validate_title(args.title):
        print(
            "ERR_SCAN_TITLE_INVALID: --title must be 1..64 chars matching [A-Za-z0-9._-] without leading '.'/'-' or '..'",
            file=sys.stderr,
        )
        return 1

    if args.game_root is None or not args.game_root.is_dir():
        print("ERR_SCAN_ROOT_INVALID: --game-root must point to an existing directory", file=sys.stderr)
        return 1
    if is_reparse_link(args.game_root):
        print("ERR_SCAN_ROOT_SYMLINK: --game-root must not be a symlink or junction", file=sys.stderr)
        return 1

    game_root_resolved = args.game_root.resolve()
    if args.out is not None and not is_out_outside_game_root(args.out, game_root_resolved):
        print("ERR_SCAN_OUT_INSIDE_GAME_ROOT: --out must stay outside --game-root", file=sys.stderr)
        return 1

    report = scan_game_root(
        game_root=game_root_resolved,
        title=args.title,
        max_files=max(1, args.max_files),
        hash_max_mb=max(1, args.hash_max_mb),
        unknown_container_min_kb=max(1, args.unknown_container_min_kb),
        extensionless_min_kb=max(1, args.extensionless_min_kb),
    )
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"

    if args.out is not None:
        try:
            write_report_atomic(args.out, payload, game_root_resolved)
        except OSError as exc:
            print(f"ERR_SCAN_OUT_WRITE: failed to write report ({exc})", file=sys.stderr)
            return 1
        print(
            f"OK: status={report['status']} engine_class={report['engine_class']} "
            f"confidence={report['confidence']} files={report['counts']['files_scanned']} "
            f"pe={report['counts']['pe_binaries']}"
        )
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
