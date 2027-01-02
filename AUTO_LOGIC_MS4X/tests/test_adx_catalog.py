import hashlib

import pytest

from autologic_ms4x.services.adx_catalog import (
    ADX_CATALOG,
    MAX_ADX_DOWNLOAD_BYTES,
    catalog_entries,
    download_adx,
    ensure_family_adx,
    get_catalog_entry,
    load_cached_adx,
    profiles_share_protocol,
    DownloadedAdx,
    supported_extended_adx_version,
)


ADX_XML = b'''<?xml version="1.0"?>
<ADXFORMAT version="1.01">
  <ADXHEADER><desc>Offline test</desc><baud>9600</baud><parity>2</parity>
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="0" float="0" />
    <connectcmd>CONNECT</connectcmd><monitorcmd>MONITOR</monitorcmd><disconnectcmd>DISCONNECT</disconnectcmd>
  </ADXHEADER>
  <ADXVALUE id="RPM" idhash="0x01" title="Engine Speed">
    <units>rpm</units><packetoffset>0</packetoffset><sizeinbits>16</sizeinbits>
    <MATH equation="X"><VAR varID="X" type="native" /></MATH>
  </ADXVALUE>
  <ADXMACRO id="CONNECT"><NODE commandID="OPEN" /><NODE commandID="OPEN_REPLY" /></ADXMACRO>
  <ADXMACRO id="MONITOR"><NODE commandID="READ" /><NODE commandID="DATA" /></ADXMACRO>
  <ADXMACRO id="DISCONNECT"><NODE commandID="CLOSE" /><NODE commandID="CLOSE_REPLY" /></ADXMACRO>
  <ADXCSENDCOMMAND id="OPEN"><bytestring>120400</bytestring></ADXCSENDCOMMAND>
  <ADXCLISTENPACKET id="OPEN_REPLY"><headerstring>1204</headerstring></ADXCLISTENPACKET>
  <ADXCSENDCOMMAND id="READ"><bytestring>12050BB0AC</bytestring></ADXCSENDCOMMAND>
  <ADXCLISTENPACKET id="DATA"><packetsize>3</packetsize><headerstring>1256A0</headerstring></ADXCLISTENPACKET>
  <ADXCSENDCOMMAND id="CLOSE"><bytestring>120400</bytestring></ADXCSENDCOMMAND>
  <ADXCLISTENPACKET id="CLOSE_REPLY"><headerstring>1204</headerstring></ADXCLISTENPACKET>
</ADXFORMAT>
'''


class FakeResponse:
    def __init__(self, data: bytes, final_url: str = "https://www.ms4x.net/images/test.adx"):
        self.data = data
        self.final_url = final_url
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, size: int = -1) -> bytes:
        return self.data if size < 0 else self.data[:size]

    def geturl(self) -> str:
        return self.final_url


def test_catalog_is_limited_to_official_ms4x_engine_specific_files():
    assert len(ADX_CATALOG) == 5
    assert len(catalog_entries("MS43")) == 3
    assert all("ms4x.net" in entry.wiki_file_url for entry in ADX_CATALOG)
    assert all("Extended_Log" in entry.file_name for entry in ADX_CATALOG)


def test_download_validates_and_caches_adx_with_source_hash(tmp_path):
    calls = []

    def opener(request, timeout):
        calls.append((request, timeout))
        return FakeResponse(ADX_XML)

    result = download_adx("ms43_m54b30_v2_9", tmp_path, opener=opener)

    assert calls[0][1] == 20
    assert "Special%3ARedirect%2Ffile%2F" in calls[0][0].full_url
    assert result.path.is_file()
    assert result.size_bytes == len(ADX_XML)
    assert result.sha256 == hashlib.sha256(ADX_XML).hexdigest()
    assert result.from_cache is False
    assert load_cached_adx("ms43_m54b30_v2_9", tmp_path).from_cache is True


def test_download_rejects_non_adx_and_keeps_cache_clean(tmp_path):
    with pytest.raises(ValueError, match="nie jest definicją TunerPro ADX"):
        download_adx("ms43_m54b30_v2_9", tmp_path, opener=lambda *_args, **_kwargs: FakeResponse(b"<html />"))

    assert list(tmp_path.iterdir()) == []


def test_download_rejects_oversized_and_external_redirects(tmp_path):
    with pytest.raises(ValueError, match="przekracza dozwolony rozmiar"):
        download_adx(
            "ms43_m54b30_v2_9",
            tmp_path,
            opener=lambda *_args, **_kwargs: FakeResponse(b"x" * (MAX_ADX_DOWNLOAD_BYTES + 1)),
        )

    with pytest.raises(ValueError, match="poza zaufaną domenę HTTPS"):
        download_adx(
            "ms43_m54b30_v2_9",
            tmp_path,
            opener=lambda *_args, **_kwargs: FakeResponse(ADX_XML, "https://example.com/file.adx"),
        )

    assert list(tmp_path.iterdir()) == []


def test_unknown_definition_key_is_not_downloaded(tmp_path):
    with pytest.raises(ValueError, match="Nieznana definicja loggera MS4X"):
        download_adx("unknown", tmp_path, opener=lambda *_args, **_kwargs: FakeResponse(ADX_XML))


def test_family_detection_caches_all_profiles_without_guessing_engine(monkeypatch):
    calls = []

    def cached(key):
        if key == "ms43_m54b22_v2_9":
            return type("Cached", (), {"entry": get_catalog_entry(key), "from_cache": True})()
        raise FileNotFoundError(key)

    def download(key):
        calls.append(key)
        return type("Downloaded", (), {"entry": get_catalog_entry(key), "from_cache": False})()

    monkeypatch.setattr("autologic_ms4x.services.adx_catalog.load_cached_adx", cached)
    monkeypatch.setattr("autologic_ms4x.services.adx_catalog.download_adx", download)
    result = ensure_family_adx("MS43")

    assert result.ecu_family == "MS43"
    assert [item.entry.engine for item in result.available] == [
        "M54B22",
        "M54B25",
        "M54B30",
    ]
    assert calls == ["ms43_m54b25_v2_9", "ms43_m54b30_v2_9"]
    assert result.failures == ()


def test_family_profiles_are_auto_selectable_only_when_protocol_matches(tmp_path):
    first = tmp_path / "m54b22.adx"
    second = tmp_path / "m54b25.adx"
    changed = tmp_path / "m54b30.adx"
    first.write_bytes(ADX_XML)
    second.write_bytes(ADX_XML)
    changed.write_bytes(ADX_XML.replace(b"12050BB0AC", b"12050BB0AD"))

    def profile(key, path):
        return DownloadedAdx(get_catalog_entry(key), path, "test", path.stat().st_size, True)

    matching = [
        profile("ms43_m54b22_v2_9", first),
        profile("ms43_m54b25_v2_9", second),
    ]
    different = [matching[0], profile("ms43_m54b30_v2_9", changed)]

    assert profiles_share_protocol(matching)
    assert not profiles_share_protocol(different)


def test_extended_adx_is_scoped_to_officially_supported_software():
    assert supported_extended_adx_version("MS42", "0110C6") == "v1.7"
    assert supported_extended_adx_version("MS42", "0110C7") == "v1.7"
    assert supported_extended_adx_version("MS42", "0110AD") is None
    assert supported_extended_adx_version("MS43", "7545150A43006900") == "v2.9"
    for version in ("430037", "430055", "430056", "430064", "430066"):
        assert supported_extended_adx_version("MS43", f"7551615A{version}") is None
