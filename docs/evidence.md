# Reference versions

| Input | Revision or SHA-256 |
| --- | --- |
| [ESP-IDF v5.5.5](https://github.com/espressif/esp-idf/tree/b774170ff46c393eeb5e495ea37936038d3f4f4f/components/ieee802154) | `b774170ff46c393eeb5e495ea37936038d3f4f4f` |
| [BetaWise wireless research](https://github.com/betawise/betawise/tree/3386901b15dd8fb3a7c00914545682dd614b3508/research/wireless-server) | `3386901b15dd8fb3a7c00914545682dd614b3508` |
| [NeoTools](https://github.com/lykahb/neotools/tree/1f0c957cbac96664e55769ad6e2873038e3bc565) | `1f0c957cbac96664e55769ad6e2873038e3bc565` |
| NEOManager3_9_3USPC.zip | `ca87e733af62a24e4713a1b04059fae0ea03f47754240b7da64cfec9e821d0f0` |
| Decoded receiver 01.20 | `a8a336bc5129687a8153017c80f191af2b4a7a28caff49d16a7df2bffeb9814d` |
| Radio resource 01.30 | `669fb7f797d8b9f97df3f6b6ee01bbe198dfc86bfe6eb25ba8b2c18e2b3f7753` |
| Radio resource 02.00 | `7c2795b1188e67b7f399c18fe082bad8e4da29f82d6b34b822afb6331302a725` |

For local analysis, keep the pinned checkouts under `references/betawise` and
`references/neotools`. Windows collapses two unrelated FileManager test files
whose names differ only in case. The wireless scripts are unaffected.

Run `python tools/inspect_manager.py PATH_TO_ZIP` with the owner's US archive.
It checks the archive hash, extracts selected cabinet members with Windows
expand.exe and calls the pinned BetaWise decoders. The receiver has 448 pages.
The radio resources contain 2,438 and 2,662 records respectively. The public
repository omits the private instruction listing. We inspected the decoded
images locally, with Capstone 5.0.6 for Thumb. Never run the vendor executables
as part of extraction. Keep all outputs under the ignored vendor-private folder.

The [NEO 2 manual](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=155)
describes network search. The installed versions can differ from the archive.
The reported wireless version 1.3 suggests resource 01.30. We have no dump of the
device's radio or proof of its chip revision.
