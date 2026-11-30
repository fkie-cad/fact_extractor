from pathlib import Path

import pytest

from plugins.unpacking.netcomm.code.netcomm_enc_img import is_netcomm_image, unpack_function
from test.unit.unpacker.test_unpacker import TestUnpackerBase

TEST_DATA_DIR = Path(__file__).parent / 'data'
DLINK_TEST_FILE = Path(__file__).parent.parent.parent / 'dlink' / 'test' / 'data' / 'testfile.encrpted_img'
# the plaintext of all test files: 90 bytes (padded to 96 bytes for encryption)
EXPECTED_PLAINTEXT = b''.join(
    (b'UBI#\x01\x00\x00\x00' + f'block {i} foobar'.encode()).ljust(32, b'\0') for i in range(3)
)[:90]


@pytest.mark.parametrize(
    ('path', 'expected'),
    [
        (TEST_DATA_DIR / 'test_nf20mesh.encrpted_img', True),
        (TEST_DATA_DIR / 'test_unknown_key.encrpted_img', True),
        (TEST_DATA_DIR / 'test_small_blocks.encrpted_img', True),
        (DLINK_TEST_FILE, False),
    ],
)
def test_is_netcomm_image(path, expected):
    assert is_netcomm_image(path) == expected


def test_decrypt_each_block_separately(tmp_path):
    # block size 32 instead of 0x20000: three blocks, each encrypted with CBC starting with the IV again
    # The magic rule only matches block size 0x20000 (the only one seen in real images), so libmagic detects this
    # file as D-Link encrpted_img. That is intended: call the plugin directly instead of using MIME detection.
    meta_data = unpack_function(str(TEST_DATA_DIR / 'test_small_blocks.encrpted_img'), str(tmp_path))
    assert 'NF20MESH' in meta_data['output']
    files = list(tmp_path.iterdir())
    assert len(files) == 1
    assert files[0].read_bytes() == EXPECTED_PLAINTEXT


def test_decrypt_image_starting_with_padding(tmp_path):
    # e.g. the NL20MESH: a flash image whose first bytes are an empty area before the bootloader
    meta_data = unpack_function(str(TEST_DATA_DIR / 'test_zero_padding.encrpted_img'), str(tmp_path))
    assert 'NF20MESH' in meta_data['output']
    files = list(tmp_path.iterdir())
    assert len(files) == 1
    assert files[0].read_bytes() == b'\0' * 32 + b'bootloader foobar'


class TestNetCommEncImg(TestUnpackerBase):
    def test_unpacker_selection_generic(self):
        self.check_unpacker_selection('firmware/netcomm-encrpted-img', 'NetComm encrpted_img')

    def test_extraction(self):
        in_file = TEST_DATA_DIR / 'test_nf20mesh.encrpted_img'
        files, meta_data = self.unpacker.extract_files_from_file(in_file, self.tmp_dir.name)
        assert meta_data['plugin_used'] == 'NetComm encrpted_img'
        assert 'NF20MESH' in meta_data['output']
        assert len(files) == 1
        assert Path(files[0]).read_bytes() == EXPECTED_PLAINTEXT

    def test_extraction_unknown_key(self):
        in_file = TEST_DATA_DIR / 'test_unknown_key.encrpted_img'
        files, meta_data = self.unpacker.extract_files_from_file(in_file, self.tmp_dir.name)
        assert meta_data['plugin_used'] == 'NetComm encrpted_img'
        assert 'none of the known keys' in meta_data['output']
        assert len(files) == 0
