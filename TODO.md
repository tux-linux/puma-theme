# TODO

- [ ] **Jaguar Finder / Back-Forward arrows:** the Finder toolbar still uses Jaguar artwork/layout. Port Puma's Finder arrow PICTs (`Localized.rsrc` 7600-7609), Puma's default `toolbar.plist` (no Forward/Search items), and compare/remap the remaining Finder toolbar icons (e.g. Puma's black-monitor Computer icon vs Jaguar's SystemIcons version).
- [ ] **Jaguar Mail setup dialog button shadows:** buttons in Mail's initial setup dialog still lack the Puma push-button text shadow. Check whether those buttons use a different theme font id / HIServices shadow style record than the currently patched records 1–4.
