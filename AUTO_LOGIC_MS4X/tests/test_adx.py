from autologic_ms4x.services.adx import AdxDefinition
from autologic_ms4x.services.ds2 import _valid_checksum


ADX = """<?xml version="1.0"?>
<ADXFORMAT version="1.01">
  <ADXHEADER>
    <desc>Test logger MS43</desc><baud>9600</baud><parity>2</parity>
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="0" float="0" />
    <connectcmd>CONNECT</connectcmd><monitorcmd>MONITOR</monitorcmd><disconnectcmd>DISCONNECT</disconnectcmd>
  </ADXHEADER>
  <ADXVALUE id="RPM" idhash="0x01" title="Engine Speed">
    <units>rpm</units><packetoffset>0</packetoffset><sizeinbits>16</sizeinbits><flags>0x02</flags>
    <MATH equation="0.1*X"><VAR varID="X" type="native" /></MATH>
  </ADXVALUE>
  <ADXVALUE id="COOLANT" idhash="0x02" title="Coolant">
    <units>deg C</units><packetoffset>2</packetoffset><sizeinbits>8</sizeinbits>
    <MATH equation="X-40"><VAR varID="X" type="native" /></MATH>
  </ADXVALUE>
  <ADXBITMASK id="IDLE" title="Idle" flags="0">
    <packetoffset>2</packetoffset><operand>0x01</operand><result>0x01</result>
  </ADXBITMASK>
  <ADXMACRO id="CONNECT"><NODE commandID="OPEN" /><NODE commandID="OPEN_REPLY" /></ADXMACRO>
  <ADXMACRO id="MONITOR"><NODE commandID="READ" /><NODE commandID="DATA" /></ADXMACRO>
  <ADXMACRO id="DISCONNECT"><NODE commandID="CLOSE" /><NODE commandID="CLOSE_REPLY" /></ADXMACRO>
  <ADXCSENDCOMMAND id="OPEN"><bytestring size="0x4">120400</bytestring></ADXCSENDCOMMAND>
  <ADXCLISTENPACKET id="OPEN_REPLY"><listentimeout>300</listentimeout><headerstring>1204</headerstring></ADXCLISTENPACKET>
  <ADXCSENDCOMMAND id="READ" baud="125000"><bytestring>12050BB0AC</bytestring></ADXCSENDCOMMAND>
  <ADXCLISTENPACKET id="DATA" baud="125000"><packetsize>3</packetsize><listentimeout>400</listentimeout><headerstring>1256A0</headerstring></ADXCLISTENPACKET>
  <ADXCSENDCOMMAND id="CLOSE" baud="125000"><bytestring>120400</bytestring></ADXCSENDCOMMAND>
  <ADXCLISTENPACKET id="CLOSE_REPLY" baud="125000"><headerstring>1204</headerstring></ADXCLISTENPACKET>
</ADXFORMAT>
"""


def test_adx_loads_logger_macros_and_decodes_payload(tmp_path):
    path = tmp_path / "ms43-test.adx"
    path.write_text(ADX, encoding="utf-8")
    definition = AdxDefinition.load(path)

    decoded = {item.identifier: item.value for item in definition.decode_payload(bytes((0x10, 0x27, 0x2A)))}

    assert definition.initial_baud == 9600
    assert definition.parity == "E"
    assert definition.monitor.request.data == bytes.fromhex("12050BB0AC")
    assert decoded["RPM"] == 1000.0
    assert decoded["COOLANT"] == 2.0
    assert decoded["IDLE"] == 0.0


def test_ds2_xor_checksum_validator_accepts_verified_logger_frame():
    assert _valid_checksum(bytes.fromhex("12050BB0AC"))
    assert not _valid_checksum(bytes.fromhex("12050BB0AD"))


def test_adx_parser_rejects_non_adx_file(tmp_path):
    path = tmp_path / "not-adx.xml"
    path.write_text("<root />", encoding="utf-8")

    try:
        AdxDefinition.load(path)
    except ValueError as error:
        assert "nie jest definicją TunerPro ADX" in str(error)
    else:
        raise AssertionError("Non-ADX XML must be rejected")
