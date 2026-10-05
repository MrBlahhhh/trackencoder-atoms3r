"""esptool CLI with one read block in flight for the Atom's native USB link.

The default 64-block read window stalls on the bench Atom/Windows USB path.
Only the host read window changes; no flash writes or eFuse changes occur.
Requires the esptool package. Pass its normal read-flash CLI arguments.
"""
import hashlib
import struct
import esptool
from esptool.loader import ESPLoader

original_read_flash = ESPLoader.read_flash


def read_flash_one_block(self, offset, length, progress_fn=None):
    if not self.IS_STUB:
        return original_read_flash(self, offset, length, progress_fn)
    block_size = self.FLASH_SECTOR_SIZE
    self.check_command("read flash", self.ESP_CMDS["READ_FLASH"],
                       struct.pack("<IIII", offset, length, block_size, 1))
    result = bytearray()
    while len(result) < length:
        self._port.timeout = 5
        block = self.read()
        if len(block) != min(block_size, length - len(result)):
            raise RuntimeError("Unexpected backup block length")
        result.extend(block)
        self.write(struct.pack("<I", len(result)))
        if len(result) % (1024 * 1024) == 0 or len(result) == length:
            print(f"Backup: {len(result)}/{length} bytes", flush=True)
    if hashlib.md5(result).digest() != self.read():
        raise RuntimeError("Backup digest did not match; do not use this capture")
    return bytes(result)


if __name__ == "__main__":
    ESPLoader.read_flash = read_flash_one_block
    esptool.main()
