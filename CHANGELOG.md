# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-31

### Added

- The mailbox domain list is fetched from 22.do (`Mail22Client.domains`,
  `fetch_domains()`, `refresh_domains()`).
- `proxy=` option for HTTP, SOCKS5, and SOCKS5H proxies.
- Message bodies served in 22.do `/view/` frames are loaded.
- `mail22.__version__`.

### Changed

- Releases use plain versions (`0.2.0`) instead of per-commit `.postN` builds.
- The default User-Agent follows the package version.

### Removed

- `DEFAULT_DOMAINS`. Use `client.domains`, or pass `domains=` to set your own.

## [0.1.0] - 2026-12-30

- Initial release.

[0.2.0]: https://github.com/proxy-arp/mail22/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/proxy-arp/mail22/releases/tag/v0.1.0
