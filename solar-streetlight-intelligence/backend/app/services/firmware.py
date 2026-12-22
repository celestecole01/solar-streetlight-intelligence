"""Firmware file analysis (pure, read-only). Never executes or flashes anything."""
import hashlib
import math
import re
import struct

BLOCK = 4096
MACHINES = {94: "Xtensa", 243: "RISC-V", 40: "ARM", 62: "x86-64", 3: "x86"}
CHIP_IDS = {0: "ESP32", 2: "ESP32-S2", 5: "ESP32-C3", 9: "ESP32-S3", 12: "ESP32-C2", 13: "ESP32-C6"}
APP_DESC_MAGIC = 0xABCD5432
_VERSION_RE = re.compile(rb"(?:ESP-IDF|IDF|v)\s?v?\d+\.\d+(?:\.\d+)?[\w.\-+]*")


def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in counts if c)


def entropy_summary(data: bytes) -> dict:
    blocks = [entropy(data[i:i + BLOCK]) for i in range(0, len(data), BLOCK)] or [0.0]
    return {"overall": round(entropy(data), 3), "block_size": BLOCK, "blocks": len(blocks),
            "min": round(min(blocks), 3), "max": round(max(blocks), 3),
            "mean": round(sum(blocks) / len(blocks), 3),
            "high_entropy_fraction": round(sum(b > 7.5 for b in blocks) / len(blocks), 3),
            "note": "High entropy suggests compressed or encrypted content; it is not proof of either."}


def parse_elf(data: bytes) -> dict | None:
    if data[:4] != b"\x7fELF" or len(data) < 52:
        return None
    cls, endian = data[4], "<" if data[5] == 1 else ">"
    if cls != 1:
        return {"class": "ELF64" if cls == 2 else "unknown", "note": "only ELF32 headers are parsed in detail"}
    e_type, e_machine, _, e_entry, _, e_shoff, _, _, _, _, e_shentsize, e_shnum, e_shstrndx = struct.unpack(
        endian + "HHIIIIIHHHHHH", data[16:52])
    info = {"class": "ELF32", "endianness": "little" if endian == "<" else "big", "type": e_type,
            "machine": MACHINES.get(e_machine, f"unknown({e_machine})"), "entry": hex(e_entry), "sections": []}
    if e_shnum and e_shoff and e_shoff + e_shnum * e_shentsize <= len(data) and e_shentsize >= 40:
        hdrs = [struct.unpack(endian + "IIIIIIIIII", data[e_shoff + i * e_shentsize:e_shoff + i * e_shentsize + 40])
                for i in range(min(e_shnum, 128))]
        if e_shstrndx < len(hdrs):
            off, size = hdrs[e_shstrndx][4], hdrs[e_shstrndx][5]
            strtab = data[off:off + size]
            for h in hdrs:
                end = strtab.find(b"\0", h[0])
                if h[0] < len(strtab) and end != -1:
                    info["sections"].append({"name": strtab[h[0]:end].decode("ascii", "replace"), "size": h[5]})
    return info


def parse_esp_image(data: bytes) -> dict | None:
    if len(data) < 24 or data[0] != 0xE9:
        return None
    segs, flash_mode = data[1], data[2]
    chip = struct.unpack("<H", data[12:14])[0]
    info = {"segments": segs, "flash_mode": flash_mode, "chip": CHIP_IDS.get(chip, f"unknown({chip})")}
    if len(data) >= 32 + 256 and struct.unpack("<I", data[32:36])[0] == APP_DESC_MAGIC:
        def s(a, n): return data[a:a + n].split(b"\0")[0].decode("ascii", "replace")
        info["app_desc"] = {"version": s(48, 32), "project_name": s(80, 32), "build_time": s(112, 16),
                            "build_date": s(128, 16), "idf_version": s(144, 32),
                            "elf_sha256": data[176:208].hex()}
    return info


def parse_intel_hex(text: str) -> dict | None:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines or not lines[0].startswith(":"):
        return None
    total, base, lo, hi, bad = 0, 0, None, 0, 0
    for l in lines:
        try:
            raw = bytes.fromhex(l[1:])
        except ValueError:
            return None
        if len(raw) < 5 or raw[0] != len(raw) - 5:
            bad += 1
            continue
        if sum(raw) & 0xFF:
            bad += 1
            continue
        rtype, addr = raw[3], (raw[1] << 8) | raw[2]
        if rtype == 0:
            a = base + addr
            total += raw[0]
            lo = a if lo is None else min(lo, a)
            hi = max(hi, a + raw[0])
        elif rtype == 4:
            base = ((raw[4] << 8) | raw[5]) << 16
    return {"data_bytes": total, "address_range": [hex(lo or 0), hex(hi)], "bad_records": bad,
            "checksums_ok": bad == 0}


def analyze(data: bytes, filename: str = "") -> dict:
    out = {"filename": filename, "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
           "format": "bin", "details": None, "entropy": entropy_summary(data), "version_strings": []}
    elf = parse_elf(data)
    esp = None if elf else parse_esp_image(data)
    hx = None
    if not elf and not esp:
        try:
            hx = parse_intel_hex(data.decode("ascii"))
        except UnicodeDecodeError:
            hx = None
    if elf:
        out["format"], out["details"] = "elf", elf
    elif esp:
        out["format"], out["details"] = "esp32_image", esp
    elif hx:
        out["format"], out["details"] = "intel_hex", hx
    seen = []
    for m in _VERSION_RE.finditer(data[:4_000_000]):
        s = m.group(0).decode("ascii", "replace")
        if s not in seen:
            seen.append(s)
        if len(seen) >= 10:
            break
    out["version_strings"] = seen
    out["limitations"] = ["Static, read-only analysis. No execution, flashing or signature verification."]
    return out


def compare(a: bytes, b: bytes) -> dict:
    n = min(len(a), len(b))
    diff_blocks = sum(1 for i in range(0, n, BLOCK) if a[i:i + BLOCK] != b[i:i + BLOCK])
    first = next((i for i in range(n) if a[i] != b[i]), None)
    blocks = max(1, -(-n // BLOCK))
    return {"identical": a == b, "sha256_a": hashlib.sha256(a).hexdigest(), "sha256_b": hashlib.sha256(b).hexdigest(),
            "size_a": len(a), "size_b": len(b), "size_delta": len(b) - len(a),
            "first_difference_offset": first if first is not None else (n if len(a) != len(b) else None),
            "differing_blocks": diff_blocks, "compared_blocks": blocks,
            "differing_block_pct": round(100 * diff_blocks / blocks, 2)}
