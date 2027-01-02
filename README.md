# AUTO_LOGIC MS4X

Windows workbench for BMW Siemens MS42/MS43. It includes DS2/K-line ECU identification and read, exact bundled XDF matching across six MS43 profiles and MS42 0110C6, automatic in-app ADX retrieval and protocol comparison, local Quick Mods, offline checksum tools for two exact profiles, CSV logging, and offline simulation.

Quick Mods only creates a separate local BIN copy. A raw DTC response can be read from the tested MS43 path; it is not decoded, and clearing DTCs, adaptation procedures, and ECU write remain unavailable. Checksum correction works offline only for MS42 0110C6 and MS43 430069; it does not include boot checksum validation.

Start here: [`AUTO_LOGIC_MS4X/README.md`](AUTO_LOGIC_MS4X/README.md). On Windows, double-click [`AUTO_LOGIC_MS4X/RUN_AUTO_LOGIC_MS4X.bat`](AUTO_LOGIC_MS4X/RUN_AUTO_LOGIC_MS4X.bat) after installing the dependencies once. Release tags automatically build an installer; see [`AUTO_LOGIC_MS4X/docs/RELEASES.md`](AUTO_LOGIC_MS4X/docs/RELEASES.md).
