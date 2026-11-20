import pytest

from adapters.ConnectionManager import split_header_pcm


def test_splits_speakers_and_pcm():
    assert split_header_pcm(b'{"speakers": ["Anna", "Ben"]}\r\n\r\n\x01\x00\x02\x00') == (
        b"\x01\x00\x02\x00",
        ["Anna", "Ben"],
    )


def test_pcm_containing_the_separator_stays_intact():
    pcm = b"\x01\x00\r\n\r\n\x02\x00"
    assert split_header_pcm(b'{"speakers": []}\r\n\r\n' + pcm) == (pcm, [])


def test_missing_speakers_means_nobody():
    assert split_header_pcm(b"{}\r\n\r\n\x01\x00") == (b"\x01\x00", [])


def test_frame_without_separator_is_rejected():
    with pytest.raises(ValueError):
        split_header_pcm(b'{"speakers": []}')


@pytest.mark.parametrize("header", [b'{"speakers": "Anna"}', b'{"speakers": ["Anna", 3]}'])
def test_invalid_speakers_are_rejected(header):
    with pytest.raises(ValueError):
        split_header_pcm(header + b"\r\n\r\n\x01\x00")
