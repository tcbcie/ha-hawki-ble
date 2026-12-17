"""Read-only firmware fingerprint over Bluetooth (Nordic McuMgr / SMP).

Sends one SMP "image state read" (group 1, command 0) and reads the Device
Information firmware revision. Nothing is written to the device's flash: the
SMP request only asks for the list of installed images, with their version
and SHA-256 hash. McuMgr has no command to download an image, so the hash is
the most that can be read back.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import struct
from typing import Any

SMP_SERVICE = "8d53dc1d-1db7-4cd3-868b-8a527460aa84"
SMP_CHAR = "da2e7828-fbce-4e01-ae9e-261174997c48"
DIS_FIRMWARE = "00002a26-0000-1000-8000-00805f9b34fb"
HAWKI_FIRMWARE = "00001965-1322-ffdd-3533-886fdadce133"  # ASCII, e.g. "0106"

OP_READ, OP_READ_RSP = 0, 1
GROUP_IMAGE, CMD_STATE = 1, 0


# --- minimal CBOR (RFC 8949) decoder: the types an SMP response uses ---------
class CborError(ValueError):
    pass


def cbor_loads(data: bytes) -> Any:
    value, pos = _cbor(data, 0)
    return value


def _uint(data: bytes, pos: int, info: int) -> tuple[int, int]:
    if info < 24:
        return info, pos
    size = {24: 1, 25: 2, 26: 4, 27: 8}.get(info)
    if size is None or pos + size > len(data):
        raise CborError("bad length")
    return int.from_bytes(data[pos:pos + size], "big"), pos + size


def _cbor(data: bytes, pos: int) -> tuple[Any, int]:
    if pos >= len(data):
        raise CborError("truncated")
    ib = data[pos]
    major, info = ib >> 5, ib & 0x1F
    pos += 1
    if major == 7:
        simple = {20: False, 21: True, 22: None, 23: None}
        if info in simple:
            return simple[info], pos
        raise CborError("unsupported simple/float")
    indefinite = info == 31 and major in (2, 3, 4, 5)
    if not indefinite:
        n, pos = _uint(data, pos, info)
    if major == 0:
        return n, pos
    if major == 1:
        return -1 - n, pos
    if major in (2, 3):
        if indefinite:
            chunks = []
            while data[pos] != 0xFF:
                chunk, pos = _cbor(data, pos)
                chunks.append(chunk)
            pos += 1
            out = b"".join(c if isinstance(c, bytes) else c.encode() for c in chunks)
        else:
            out, pos = data[pos:pos + n], pos + n
        return (bytes(out) if major == 2 else bytes(out).decode("utf-8", "replace")), pos
    if major == 4:
        items = []
        while (data[pos] != 0xFF) if indefinite else (len(items) < n):
            item, pos = _cbor(data, pos)
            items.append(item)
        return items, pos + (1 if indefinite else 0)
    if major == 5:
        out: dict[Any, Any] = {}
        while (data[pos] != 0xFF) if indefinite else (len(out) < n):
            k, pos = _cbor(data, pos)
            v, pos = _cbor(data, pos)
            out[k] = v
        return out, pos + (1 if indefinite else 0)
    if major == 6:  # tag: ignore, return the tagged value
        return _cbor(data, pos)
    raise CborError(f"unsupported major type {major}")


# --- SMP framing -------------------------------------------------------------
def image_state_request(seq: int = 0) -> bytes:
    payload = b"\xa0"  # empty CBOR map
    return struct.pack(">BBHHBB", OP_READ, 0, len(payload), GROUP_IMAGE, seq & 0xFF, CMD_STATE) + payload


class SmpAssembler:
    """Collects notification fragments into one SMP response."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, chunk: bytes) -> bytes | None:
        self.buf += chunk
        if len(self.buf) < 8:
            return None
        length = struct.unpack(">H", self.buf[2:4])[0]
        if len(self.buf) < 8 + length:
            return None
        return bytes(self.buf[: 8 + length])


@dataclass
class ImageInfo:
    slot: int | None
    version: str | None
    hash: str | None  # hex
    active: bool | None
    confirmed: bool | None
    pending: bool | None


@dataclass
class Fingerprint:
    images: list[ImageInfo] = field(default_factory=list)
    dis_firmware: str | None = None
    hawki_firmware: str | None = None

    @property
    def active(self) -> ImageInfo | None:
        act = [i for i in self.images if i.active]
        return (act or self.images or [None])[0]

    @property
    def hash(self) -> str | None:
        return self.active.hash if self.active else None

    @property
    def version(self) -> str | None:
        return self.active.version if self.active else None

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version, "hash": self.hash,
            "dis_firmware": self.dis_firmware, "hawki_firmware": self.hawki_firmware,
            "images": [i.__dict__ for i in self.images],
        }


def parse_image_state(frame: bytes) -> list[ImageInfo]:
    op, _flags, length, group, _seq, cmd = struct.unpack(">BBHHBB", frame[:8])
    if op != OP_READ_RSP or group != GROUP_IMAGE or cmd != CMD_STATE:
        raise ValueError(f"unexpected SMP response op={op} group={group} cmd={cmd}")
    body = cbor_loads(frame[8 : 8 + length])
    if not isinstance(body, dict):
        raise ValueError("SMP body is not a map")
    if "images" not in body:
        rc = body.get("rc", (body.get("err") or {}).get("rc"))
        raise ValueError(f"SMP error rc={rc}")
    out = []
    for img in body["images"]:
        h = img.get("hash")
        out.append(ImageInfo(
            slot=img.get("slot"), version=img.get("version"),
            hash=h.hex() if isinstance(h, (bytes, bytearray)) else None,
            active=img.get("active"), confirmed=img.get("confirmed"), pending=img.get("pending"),
        ))
    return out


async def read_fingerprint(client: Any, timeout: float = 10.0) -> Fingerprint:
    """Read the fingerprint with a connected Bleak-style client."""
    fp = Fingerprint()
    for uuid, attr in ((DIS_FIRMWARE, "dis_firmware"), (HAWKI_FIRMWARE, "hawki_firmware")):
        try:
            raw = await client.read_gatt_char(uuid)
            setattr(fp, attr, bytes(raw).decode("ascii", "replace").strip("\x00 ").strip() or None)
        except Exception:  # noqa: BLE001 - optional characteristics
            pass

    loop = asyncio.get_running_loop()
    done: asyncio.Future[bytes] = loop.create_future()
    asm = SmpAssembler()

    def on_notify(_sender: Any, data: bytearray) -> None:
        frame = asm.feed(bytes(data))
        if frame is not None and not done.done():
            done.set_result(frame)

    await client.start_notify(SMP_CHAR, on_notify)
    try:
        await client.write_gatt_char(SMP_CHAR, image_state_request(), response=False)
        frame = await asyncio.wait_for(done, timeout)
    finally:
        try:
            await client.stop_notify(SMP_CHAR)
        except Exception:  # noqa: BLE001
            pass
    fp.images = parse_image_state(frame)
    return fp
