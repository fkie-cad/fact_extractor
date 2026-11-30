"""
This plugin decrypts NetComm "encrpted_img" firmware images (e.g. NL19MESH, NF20MESH, NF71).

They start with the same magic as D-Link's encrpted_img images, but have a different layout:

    char   magic[12];     /* "encrpted_img" */
    uint32 orig_size;     /* big endian: size of the decrypted image */
    uint32 block_size;    /* big endian: 0x20000 (the flash erase block size) */
    ...                   /* AES-256-CBC ciphertext, orig_size padded to 16 bytes */

Every block of block_size bytes is encrypted separately (CBC starts again with the IV). Key and IV are build options
(ENCRYPTION_KEY and INITIALIZATION_VECTOR in the Broadcom build profile) and differ between devices, so we try the
known ones and accept the first one that decrypts to a known file format.
"""

from __future__ import annotations

import struct
from pathlib import Path

from Crypto.Cipher import AES

NAME = 'NetComm encrpted_img'
MIME_PATTERNS = ['firmware/netcomm-encrpted-img']
VERSION = '0.1.0'

MAGIC = b'encrpted_img'
HEADER = struct.Struct('>12sII')

# (key, IV, device): key and IV are zero-padded to 32 and 16 bytes
# The key seems to be the build target name from the GPL code release.
# See also https://forum.hashkiller.io/index.php?threads/unpublished-wpa-key-algorithms.19944/page-45#post-363822
KNOWN_KEYS = [
    (b'NETCOMM_NL19MESH', b'NETCOMM', 'NL19MESH'),
    (b'NTC_NF20MESH', b'NETCOMM', 'NF20MESH'),  # also used by the NL20MESH
    (b'NTC_NF20', b'NETCOMM', 'NF20'),
    (b'NF71_PUB', b'NetComm', 'NF71'),
    (b'NS71_PUB', b'NetComm', 'NS71'),
]
# The CF60 (e.g. CF60.NC.AU-R6B012) also uses this format, but its key is not publicly known.

# magic bytes at the start of the decrypted image
PLAINTEXT_MAGICS = [
    b'UBI#',  # UBI
    b'\xd0\x0d\xfe\xed',  # flattened device tree (e.g. Broadcom pkgtb)
    b'\x19\x85\xe0\x01',  # JFFS2 (big endian) directory entry
    b'\x19\x85\xe0\x02',  # JFFS2 (big endian) inode
]
# padding at the start of the decrypted image (e.g. a flash image starting with an empty area before the bootloader)
PLAINTEXT_PADDING = [b'\x00' * AES.block_size, b'\xff' * AES.block_size]


def is_netcomm_image(file_path: str | Path) -> bool:
    path = Path(file_path)
    with path.open('rb') as fp:
        header = fp.read(HEADER.size)
    if len(header) < HEADER.size:
        return False
    magic, orig_size, block_size = HEADER.unpack(header)
    padded_size = -(-orig_size // AES.block_size) * AES.block_size
    return (
        magic == MAGIC
        and orig_size > 0
        and _is_power_of_two(block_size)
        and block_size >= AES.block_size
        and HEADER.size + padded_size == path.stat().st_size
    )


def _is_power_of_two(number: int) -> bool:
    """
    A power of two has exactly one bit set. Subtracting 1 clears this bit and sets all bits below it, so both
    numbers have no bit in common and their bitwise AND is 0, e.g. for 8:
          0b1000  (8)
        & 0b0111  (8 - 1)
          ------
          0b0000
    """
    return number > 0 and number & (number - 1) == 0


def _pad(value: bytes, length: int) -> bytes:
    return value.ljust(length, b'\0')


def _decrypt_block(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    return AES.new(_pad(key, 32), AES.MODE_CBC, _pad(iv, 16)).decrypt(ciphertext)


def find_key(first_block: bytes) -> tuple[bytes, bytes, str] | None:
    for key, iv, device in KNOWN_KEYS:
        plaintext = _decrypt_block(key, iv, first_block[: AES.block_size])
        if plaintext in PLAINTEXT_PADDING or any(plaintext.startswith(magic) for magic in PLAINTEXT_MAGICS):
            return key, iv, device
    return None


def unpack_function(file_path: str, tmp_dir: str) -> dict:
    input_path = Path(file_path)
    if not is_netcomm_image(input_path):
        return {'output': 'Not a NetComm encrpted_img image (unexpected header)'}
    with input_path.open('rb') as fp:
        _, orig_size, block_size = HEADER.unpack(fp.read(HEADER.size))
        key_info = find_key(fp.read(AES.block_size))
        if key_info is None:
            return {'output': 'NetComm encrpted_img image, but none of the known keys matches'}
        key, iv, device = key_info
        fp.seek(HEADER.size)
        output_path = Path(tmp_dir) / f'{input_path.name}.decrypted'
        remaining = orig_size
        with output_path.open('wb') as out:
            while remaining > 0:
                ciphertext = fp.read(block_size)
                if not ciphertext:
                    break
                plaintext = _decrypt_block(key, iv, ciphertext)
                out.write(plaintext[:remaining])
                remaining -= len(plaintext)
    return {'output': f'Decrypted image with the key of the {device} to {output_path.name}'}


# ----> Do not edit below this line <----
def setup(unpack_tool):
    for item in MIME_PATTERNS:
        unpack_tool.register_plugin(item, (unpack_function, NAME, VERSION))
