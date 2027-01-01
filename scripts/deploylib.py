#!/usr/bin/env python3
"""Shared helpers for fetching Puma assets and deploying to target VMs.

The command-line scripts normally provide all connection details directly:

  scripts/fetch_puma.py <puma-ip> <ssh-password>
  scripts/deploy.py <jaguar|tiger> <target-ip> <ssh-password>
  scripts/revert.py <jaguar|tiger> <target-ip> <ssh-password>

``scripts/vm.local`` and environment variables remain optional overrides for
advanced use; no environment variables are required for normal operation.

Recognized optional settings:
  TARGET_OS           target name (jaguar, tiger)
  TARGET_HOST         target VM hostname/IP
  TARGET_USER         SSH user (required unless given as user@host)
  TARGET_PORT         SSH port (default: 22)
  TARGET_SSH_PASS     SSH/sudo password (password auth via sshpass)
  TARGET_SSH_OPTS     extra ssh options
  PUMA_HOST           Puma VM hostname/IP (fetch_puma.py takes this on CLI)
  PUMA_USER           Puma SSH user (required unless given as user@host)
  PUMA_PORT           Puma SSH port (default: 22)
  PUMA_SSH_PASS       Puma SSH password
  PUMA_DIR            local fetched Puma asset root (default: work/puma)
  PUMA_EXTRAS         local Puma Extras.rsrc
  PUMA_FONT           local Puma LucidaGrande.dfont
  PUMA_CLOCK_BUNDLE   local Puma Clock.menu bundle
  PUMA_PREF_PANES     local Puma PreferencePanes resource root
  PUMA_DOCK_RESOURCES local Puma Dock Resources (left/middle/right.pdf)
  FONT_RENDERING_PATCH set to 0/false to keep Jaguar's native CoreGraphics
                      glyph quantization instead of patching it to Puma's path
  BUILD_DIR           local artifact directory (default: build/deploy-<target>)
  BACKUP_DIR          guest backup directory (default: /var/backups)
  WAIT_SSH_TIMEOUT    seconds to wait for the guest to come back (default: 720)
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PUMA_DIR = ROOT / "work" / "puma"

PUMA_EXTRAS_MD5 = "c8c7af59769b52fd976a246a87e26fe1"
PUMA_FONT_MD5 = "366abb052da001070e6c190d88c1aa77"
PUMA_CLOCK_MD5 = "2ac428a24cce2692e297711210456467"
PUMA_DOCK_PDF_MD5 = {
    "left.pdf": "9163a5d51b47447428c86509c10fb46b",
    "middle.pdf": "bdfd98566d047a6815c14c0040d0afa4",
    "right.pdf": "2f1a8085b757bb6784d17c037072a1b3",
}
PUMA_PREF_ICON_MD5 = {
    "DesktopPictures.prefPane/Contents/Resources/DesktopPictures.tiff": "9b1f88360609981fa2c20bc8b84c4406",
    "Keyboard.prefPane/Contents/Resources/Keyboard.tiff": "316c01ffd63318661b3128425f7baf0b",
    "Mouse.prefPane/Contents/Resources/Mouse.tiff": "dbb3c195cab4774b4e012b2d4aa2ca6c",
    "UniversalAccessPref.prefPane/Contents/Resources/UniversalAccessPref.tiff": "32c74df182c7e224c5dd670d68095e3e",
}
PUMA_FINDER_LOCALIZED_MD5 = "669a537255bb1c1163af63adbaadf29a"
PUMA_FINDER_TOOLBAR_MD5 = "61daa0292eff808290c5a9b97ce94773"
PUMA_FINDER_COMPUTER_MD5 = "c577409f649da80d41b31dcd74d8fa69"
PUMA_FINDER_ICON_MD5 = "026dbb713ddceae8d2d7e0a801e01d5b"
PUMA_FIND_ICON_MD5 = "09583ec6f67417d4baa71cb0fa1f2a08"
PUMA_HOME_ICNS_MD5 = "c4e420d78798d227cd94f60fb60977eb"

# Puma Clock.menu is a directory bundle, so it is backed up as a tar and
# installed/reverted by atomically swapping the directory in its parent.
CLOCK_BUNDLE = {
    "key": "ClockMenu",
    "name": "Clock.menu",
    "path": "/System/Library/CoreServices/Menu Extras/Clock.menu",
    "backup": "Clock.menu.jaguar-orig.tar",
    "executable": "Contents/MacOS/Clock",
    "orig_absent": ["Contents/MacOS/Clock"],
    "orig_files": {
        "Contents/Info.plist": "a3deb4965995c52b5307019268215530",
        "Contents/version.plist": "c1845873f4a21b976c1fbc8342e55a7b",
        "Contents/Resources/Clock_Base.tif": "941797c3e8b04018e3979b61c69fa555",
        "Contents/Resources/Clock_BaseWhite.tif": "540fc78ebe10b674e2612c2379ceb84a",
        "Contents/Resources/English.lproj/InfoPlist.strings": "1654f0d2301075670bee29020c3cd010",
        "Contents/Resources/English.lproj/Localizable.strings": "7c390a24935e0dd61135b4a6c5dc1019",
    },
    "final_files": {
        "Contents/Info.plist": "9ee8e535dd64aab26967072bc018eaa6",
        "Contents/PkgInfo": "189f15f054a11445de17ea02b1dc4213",
        "Contents/version.plist": "c0e1f6a282734f9bacf12e7c6f2b93a5",
        "Contents/MacOS/Clock": "6e892ed59ec7b24f9a38afa87392d60f",
        "Contents/Resources/Clock_Base.tif": "941797c3e8b04018e3979b61c69fa555",
        "Contents/Resources/Clock_BaseWhite.tif": "540fc78ebe10b674e2612c2379ceb84a",
        "Contents/Resources/English.lproj/InfoPlist.strings": "08ad6a147a85d2c3e17bb5525243cca1",
        "Contents/Resources/English.lproj/Localizable.strings": "1d10fdcd9051ec32e843c769ede4ad24",
    },
}

# Jaguar's Dock.app keeps its executable and resources, but its background
# drawing calls are redirected to a Puma-style CGPattern painter and Puma's
# PDF-derived PNG textures are added.  Puma's original Dock could not run on
# Jaguar (it needs 10.1-only private HIServices symbols), so the whole bundle
# is backed up as a tar and installed/reverted by directory swap like Clock.
DOCK_BUNDLE = {
    "key": "Dock",
    "name": "Dock.app",
    "path": "/System/Library/CoreServices/Dock.app",
    "backup": "Dock.app.jaguar-orig.tar",
    "executable": "Contents/MacOS/Dock",
    "orig_absent": [
        "Contents/Resources/left.png",
        "Contents/Resources/middle.png",
        "Contents/Resources/right.png",
    ],
    "orig_binary": "bd6348ff2a35841d54325cf00381e7af",
    "orig_files": {
        "Contents/Info.plist": "224aec5f2af18525cb70f2bbaf764a07",
        "Contents/MacOS/Dock": "bd6348ff2a35841d54325cf00381e7af",
        "Contents/PkgInfo": "aacffba7844db98f860ee99573d57fdc",
        "Contents/Resources/Dock.icns": "9b9eb319002bc8dbeb71d6abc2fb147d",
        "Contents/Resources/dockling.icns": "382fe2ae2a1a17990afebbaa37a16cc2",
        "Contents/Resources/English.lproj/default.plist": "4a293f2cd8ec171ddaec4f6eec92a0be",
        "Contents/Resources/English.lproj/DockMenus.plist": "de7718ecbd4190bdfee61dd9b45a3627",
        "Contents/Resources/English.lproj/InfoPlist.strings": "2ff4d5ac38285cc436b035f56a413623",
        "Contents/Resources/finder.png": "646d8d4f3381afd63b081c63ee5aff62",
        "Contents/Resources/notfound.png": "20c052a1693df65c278984d03956ef1d",
        "Contents/Resources/poof.png": "7760262ca69d8c70ace070496b8caf9e",
        "Contents/Resources/resizecursor.png": "253ded134c316de4238f27a84796ac0c",
        "Contents/Resources/resizecursorv.png": "374768d67524e914324cb4ead56d6ce8",
        "Contents/Resources/trashempty.png": "4fbfb3e18c43a974f626e178ac0d19e5",
        "Contents/Resources/trashfull.png": "87ab80192ed03f1d8b670264df2585ba",
        "Contents/Resources/url.png": "aaac240140ac228fa79b8607071bfc55",
        "Contents/version.plist": "637a207b8178ce92849e11da7f48d839",
    },
    "final_files": {
        "Contents/Info.plist": "224aec5f2af18525cb70f2bbaf764a07",
        "Contents/MacOS/Dock": "36fbcc8121fc31498824c88b7c1a6b97",
        "Contents/PkgInfo": "aacffba7844db98f860ee99573d57fdc",
        "Contents/Resources/Dock.icns": "9b9eb319002bc8dbeb71d6abc2fb147d",
        "Contents/Resources/dockling.icns": "382fe2ae2a1a17990afebbaa37a16cc2",
        "Contents/Resources/English.lproj/default.plist": "4a293f2cd8ec171ddaec4f6eec92a0be",
        "Contents/Resources/English.lproj/DockMenus.plist": "de7718ecbd4190bdfee61dd9b45a3627",
        "Contents/Resources/English.lproj/InfoPlist.strings": "2ff4d5ac38285cc436b035f56a413623",
        "Contents/Resources/finder.png": "646d8d4f3381afd63b081c63ee5aff62",
        "Contents/Resources/left.png": "7557821773042fb4025b68d3a195fef4",
        "Contents/Resources/middle.png": "62468db88b1b46702a7fd7b2e8a6167c",
        "Contents/Resources/notfound.png": "20c052a1693df65c278984d03956ef1d",
        "Contents/Resources/poof.png": "7760262ca69d8c70ace070496b8caf9e",
        "Contents/Resources/resizecursor.png": "253ded134c316de4238f27a84796ac0c",
        "Contents/Resources/resizecursorv.png": "374768d67524e914324cb4ead56d6ce8",
        "Contents/Resources/right.png": "0360b94462cbb660e47b0b30c4011895",
        "Contents/Resources/trashempty.png": "4fbfb3e18c43a974f626e178ac0d19e5",
        "Contents/Resources/trashfull.png": "87ab80192ed03f1d8b670264df2585ba",
        "Contents/Resources/url.png": "aaac240140ac228fa79b8607071bfc55",
        "Contents/version.plist": "637a207b8178ce92849e11da7f48d839",
    },
}

TARGETS_JAGUAR = [
    {
        "key": "HIToolbox",
        "name": "HIToolbox",
        "path": "/System/Library/Frameworks/Carbon.framework/Versions/A/Frameworks/HIToolbox.framework/Versions/A/HIToolbox",
        "backup": "HIToolbox.jaguar-orig",
        "mode": "755",
        "orig_md5": "41507d933ed53beca1bf28f9e58eb3f8",
        "final_md5": "a83cafd5a0893d22474527d0427452fa",
    },
    {
        "key": "AppKit",
        "name": "AppKit",
        "path": "/System/Library/Frameworks/AppKit.framework/Versions/C/AppKit",
        "backup": "AppKit.jaguar-orig",
        "mode": "755",
        "orig_md5": "e374e82118f50ab695ede1174ef1c5f3",
        "final_md5": "c343ba672eb9a54d21fbac72abbb8eba",
    },
    {
        "key": "Extras",
        "name": "Extras.rsrc",
        "path": "/System/Library/Frameworks/Carbon.framework/Versions/A/Frameworks/HIToolbox.framework/Versions/A/Resources/Extras.rsrc",
        "backup": "Extras.rsrc.jaguar-orig",
        "mode": "644",
        "orig_md5": "815f42941f1ab09b4602d277584fb4fa",
        # Direct Puma pxm merge (no rendered titlebar-tile override: Puma and
        # Jaguar stock 2004/2005/2267/2268 tiles are pixel-identical, and the
        # rendered tiles had desktop-blue corner pixels baked in, breaking
        # rounded window corners).  See tools/build_extras.py.
        "final_md5": "e1f880c0fcd885c71327bfc34fc6cd89",
    },
    {
        "key": "HIServices",
        "name": "HIServices",
        "path": "/System/Library/Frameworks/ApplicationServices.framework/Versions/A/Frameworks/HIServices.framework/Versions/A/HIServices",
        "backup": "HIServices.jaguar-orig",
        "mode": "755",
        "orig_md5": "4ff351686ba5370626a32d45c54e1b31",
        "final_md5": "298661ae0dca5ce5a9afcf1d09566816",
    },
    {
        "key": "CoreGraphics",
        "name": "CoreGraphics",
        "path": "/System/Library/Frameworks/ApplicationServices.framework/Versions/A/Frameworks/CoreGraphics.framework/Versions/A/CoreGraphics",
        "backup": "CoreGraphics.jaguar-orig",
        "mode": "755",
        "orig_md5": "3f1cdac45fe22f5bbf323938aa1b81e4",
        "final_md5": "d1c018291f938dc5c6ac6eaca1a62f33",
    },
    {
        "key": "LucidaGrande",
        "name": "LucidaGrande.dfont",
        "path": "/System/Library/Fonts/LucidaGrande.dfont",
        "backup": "LucidaGrande.dfont.jaguar-orig",
        "mode": "644",
        "orig_md5": "58efe5f45290436b94780794d37eb04b",
        "final_md5": "366abb052da001070e6c190d88c1aa77",
    },
    {
        "key": "PrefIconDesktop",
        "name": "DesktopPictures.tiff",
        "path": "/System/Library/PreferencePanes/DesktopPictures.prefPane/Contents/Resources/DesktopPictures.tiff",
        "backup": "DesktopPictures.tiff.jaguar-orig",
        "mode": "644",
        "orig_md5": "075fc2da8b6980e66bfd58c186b41fa7",
        "final_md5": "9b1f88360609981fa2c20bc8b84c4406",
        "puma_rel": "DesktopPictures.prefPane/Contents/Resources/DesktopPictures.tiff",
    },
    {
        "key": "PrefIconKeyboard",
        "name": "Keyboard.tiff",
        "path": "/System/Library/PreferencePanes/Keyboard.prefPane/Contents/Resources/Keyboard.tiff",
        "backup": "Keyboard.tiff.jaguar-orig",
        "mode": "644",
        "orig_md5": "a8204430b6ff0f0501c62e0772fe37a8",
        "final_md5": "316c01ffd63318661b3128425f7baf0b",
        "puma_rel": "Keyboard.prefPane/Contents/Resources/Keyboard.tiff",
    },
    {
        "key": "PrefIconMouse",
        "name": "Mouse.tiff",
        "path": "/System/Library/PreferencePanes/Mouse.prefPane/Contents/Resources/Mouse.tiff",
        "backup": "Mouse.tiff.jaguar-orig",
        "mode": "644",
        "orig_md5": "79b657c893e73d59eed84d1b3dc82e89",
        "final_md5": "dbb3c195cab4774b4e012b2d4aa2ca6c",
        "puma_rel": "Mouse.prefPane/Contents/Resources/Mouse.tiff",
    },
    {
        "key": "PrefIconUniversalAccess",
        "name": "UniversalAccessPref.tiff",
        "path": "/System/Library/PreferencePanes/UniversalAccessPref.prefPane/Contents/Resources/UniversalAccessPref.tiff",
        "backup": "UniversalAccessPref.tiff.jaguar-orig",
        "mode": "644",
        "orig_md5": "a4aaef7c070a0ecdd624762f6dde7ca6",
        "final_md5": "32c74df182c7e224c5dd670d68095e3e",
        "puma_rel": "UniversalAccessPref.prefPane/Contents/Resources/UniversalAccessPref.tiff",
    },
    {
        "key": "FinderLocalized",
        "name": "Finder Localized.rsrc",
        "path": "/System/Library/CoreServices/Finder.app/Contents/Resources/English.lproj/Localized.rsrc",
        "backup": "Finder-Localized.rsrc.jaguar-orig",
        "mode": "644",
        "orig_md5": "ef3354202613ea9689394b993a3e3c01",
        "final_md5": "fa7e84955723e2083d5d44f9353ee477",
    },
    {
        "key": "FinderToolbar",
        "name": "Finder toolbar.plist",
        "path": "/System/Library/CoreServices/Finder.app/Contents/Resources/toolbar.plist",
        "backup": "Finder-toolbar.plist.jaguar-orig",
        "mode": "644",
        "orig_md5": "d38e5d55142f4ae733d46120e69dd7db",
        "final_md5": "61daa0292eff808290c5a9b97ce94773",
    },
    {
        "key": "FinderComputerIcon",
        "name": "Finder computer icon (iMac.icns)",
        "path": "/System/Library/CoreServices/SystemIcons.bundle/Contents/Resources/iMac.icns",
        "backup": "iMac.icns.jaguar-orig",
        "mode": "644",
        "orig_md5": "d08838de69f0cf0b35a69eabddbb99df",
        "final_md5": "c577409f649da80d41b31dcd74d8fa69",
    },
]

# Puma Clock.menu also runs on Tiger with the same class-name compatibility
# edits used for Jaguar.  Tiger's original bundle has no MacOS/Clock binary
# and ships extra WindowClock resources, which the backup tar preserves.
CLOCK_BUNDLE_TIGER = {
    "key": "ClockMenu",
    "name": "Clock.menu",
    "path": "/System/Library/CoreServices/Menu Extras/Clock.menu",
    "backup": "Clock.menu.tiger-orig.tar",
    "executable": "Contents/MacOS/Clock",
    "orig_absent": ["Contents/MacOS/Clock", "Contents/PkgInfo"],
    "orig_files": {
        "Contents/Info.plist": "394d32466bd7e0738b491c956d06209b",
        "Contents/version.plist": "fd2c312e01731a1b488791132aaf4743",
        "Contents/Resources/Clock_Base.tif": "bbdc1e10434b3195aaaed79d803261c1",
        "Contents/Resources/Clock_BaseWhite.tif": "92857c6dc9ee908b41dcc0d3c293ae96",
        "Contents/Resources/English.lproj/InfoPlist.strings": "f7f540a8ed3a21cb29827bf739d190e5",
        "Contents/Resources/English.lproj/Localizable.strings": "67639fa070806f267d0f611a409c1610",
    },
    "final_files": CLOCK_BUNDLE["final_files"],
}

# Tiger's Dock.app keeps its executable, but its background drawing calls are
# redirected to a Puma-style CGPattern painter (see tools/patch_dock_tiger.py,
# the Tiger counterpart of DOCK_BUNDLE above) and the Puma PDF-derived PNG
# textures are added.  The whole bundle is backed up as a tar and
# installed/reverted by directory swap like Clock.
DOCK_BUNDLE_TIGER = {
    "key": "Dock",
    "name": "Dock.app",
    "path": "/System/Library/CoreServices/Dock.app",
    "backup": "Dock.app.tiger-orig.tar",
    "executable": "Contents/MacOS/Dock",
    "orig_absent": [
        "Contents/Resources/left.png",
        "Contents/Resources/middle.png",
        "Contents/Resources/right.png",
    ],
    "orig_files": {
        "Contents/Info.plist": "2858e44a6af68ed599cc13ddd4f67ada",
        "Contents/MacOS/Dock": "efc65a85f226b722df9b6c6eb43b7991",
        "Contents/PkgInfo": "aacffba7844db98f860ee99573d57fdc",
        "Contents/Resources/Dock.icns": "9b9eb319002bc8dbeb71d6abc2fb147d",
        "Contents/Resources/dockling.icns": "382fe2ae2a1a17990afebbaa37a16cc2",
        "Contents/Resources/English.lproj/default.plist": "5634603de3137ed23437cdb7d9c881c2",
        "Contents/Resources/English.lproj/DockMenus.plist": "b2e8356bfff081890fa60349102c79c2",
        "Contents/Resources/English.lproj/InfoPlist.strings": "4ea44bd38925be8f274bc03e6d966730",
        "Contents/Resources/finder.png": "6844fd626e257c83adea520f714ae757",
        "Contents/Resources/notfound.png": "20c052a1693df65c278984d03956ef1d",
        "Contents/Resources/poof.png": "7760262ca69d8c70ace070496b8caf9e",
        "Contents/Resources/resizecursor.png": "253ded134c316de4238f27a84796ac0c",
        "Contents/Resources/resizecursorv.png": "374768d67524e914324cb4ead56d6ce8",
        "Contents/Resources/trashempty.png": "4fbfb3e18c43a974f626e178ac0d19e5",
        "Contents/Resources/trashfull.png": "87ab80192ed03f1d8b670264df2585ba",
        "Contents/Resources/url.png": "aaac240140ac228fa79b8607071bfc55",
        "Contents/version.plist": "0d7a3807f55dad2fbeacffb87bce5cbb",
    },
    "final_files": {
        "Contents/Info.plist": "2858e44a6af68ed599cc13ddd4f67ada",
        "Contents/MacOS/Dock": "87ed3fdb051da4bd52c224ae50e9b9ec",
        "Contents/PkgInfo": "aacffba7844db98f860ee99573d57fdc",
        "Contents/Resources/Dock.icns": "9b9eb319002bc8dbeb71d6abc2fb147d",
        "Contents/Resources/dockling.icns": "382fe2ae2a1a17990afebbaa37a16cc2",
        "Contents/Resources/English.lproj/default.plist": "5634603de3137ed23437cdb7d9c881c2",
        "Contents/Resources/English.lproj/DockMenus.plist": "b2e8356bfff081890fa60349102c79c2",
        "Contents/Resources/English.lproj/InfoPlist.strings": "4ea44bd38925be8f274bc03e6d966730",
        "Contents/Resources/finder.png": "696a2137e49a5a473edd99e179d9b031",
        "Contents/Resources/left.png": "7557821773042fb4025b68d3a195fef4",
        "Contents/Resources/middle.png": "62468db88b1b46702a7fd7b2e8a6167c",
        "Contents/Resources/notfound.png": "20c052a1693df65c278984d03956ef1d",
        "Contents/Resources/poof.png": "7760262ca69d8c70ace070496b8caf9e",
        "Contents/Resources/resizecursor.png": "253ded134c316de4238f27a84796ac0c",
        "Contents/Resources/resizecursorv.png": "374768d67524e914324cb4ead56d6ce8",
        "Contents/Resources/right.png": "0360b94462cbb660e47b0b30c4011895",
        "Contents/Resources/trashempty.png": "4fbfb3e18c43a974f626e178ac0d19e5",
        "Contents/Resources/trashfull.png": "87ab80192ed03f1d8b670264df2585ba",
        "Contents/Resources/url.png": "aaac240140ac228fa79b8607071bfc55",
        "Contents/version.plist": "0d7a3807f55dad2fbeacffb87bce5cbb",
    },
}

TARGETS_TIGER = [
    {
        "key": "HIToolbox",
        "name": "HIToolbox",
        "path": "/System/Library/Frameworks/Carbon.framework/Versions/A/Frameworks/HIToolbox.framework/Versions/A/HIToolbox",
        "backup": "HIToolbox.tiger-orig",
        "mode": "755",
        "orig_md5": "b5ef577a795a6989822ff13f308caf1f",
        "final_md5": "d81bd900320d0a282fa9310ea27292eb",
    },
    {
        "key": "Extras",
        "name": "Extras.rsrc",
        "path": "/System/Library/Frameworks/Carbon.framework/Versions/A/Frameworks/HIToolbox.framework/Versions/A/Resources/Extras.rsrc",
        "backup": "Extras.rsrc.tiger-orig",
        "mode": "644",
        "orig_md5": "4add805b0aafccfb0585b3c0019175ae",
        # Puma button states kept in their own slots (slot 1 = light
        # pressed, slot 3 = dark default-pressed) plus the AppKit patch
        # that stops the default-pressed path overpainting dark with
        # light; see build_extras_tiger.py / patch_appkit_tiger.py.
        "final_md5": "02efab5b0a3d21a3b5f0dad86bc131ff",
    },
    {
        "key": "HIServices",
        "name": "HIServices",
        "path": "/System/Library/Frameworks/ApplicationServices.framework/Versions/A/Frameworks/HIServices.framework/Versions/A/HIServices",
        "backup": "HIServices.tiger-orig",
        "mode": "755",
        "orig_md5": "72767d454338161b416698ff3d23b94e",
        "final_md5": "72767d454338161b416698ff3d23b94e",
    },
    {
        "key": "AppKit",
        "name": "AppKit",
        "path": "/System/Library/Frameworks/AppKit.framework/Versions/C/AppKit",
        "backup": "AppKit.tiger-orig",
        "mode": "755",
        "orig_md5": "fc21c17e608a4e81d9fc995e9340b76e",
        "final_md5": "1ef1c8bdce512eb502fe02f250305c5e",
    },
    # LucidaGrande intentionally not deployed on Tiger: Puma's 10.1 dfont
    # (even with OS/2/gasp grafted) is not fully ATS-compatible on 10.4.11 and
    # caused fallback rendering/slowness and broke Clock.menu after reboot.
    {
        "key": "SearchWidgetNormal1",
        "name": "MDSearchWidget_Normal-1.tiff",
        "path": "/System/Library/CoreServices/Search.bundle/Contents/Resources/MDSearchWidget_Normal-1.tiff",
        "backup": "MDSearchWidget_Normal-1.tiff.tiger-orig",
        "mode": "644",
        "orig_md5": "81200a66537bc0cf1c78a3d1b721e844",
        "final_md5": "b6ae0c5124e88ad8bec6a5a21d1f652d",
    },
    {
        "key": "SearchWidgetNormal6",
        "name": "MDSearchWidget_Normal-6.tiff",
        "path": "/System/Library/CoreServices/Search.bundle/Contents/Resources/MDSearchWidget_Normal-6.tiff",
        "backup": "MDSearchWidget_Normal-6.tiff.tiger-orig",
        "mode": "644",
        "orig_md5": "007c102e773d7238b5a8c09e73e8e79b",
        "final_md5": "846ff219cd3d81b5bcd83ed6083d17f3",
    },
    {
        "key": "FinderIcon",
        "name": "Finder.icns",
        "path": "/System/Library/CoreServices/Finder.app/Contents/Resources/Finder.icns",
        "backup": "Finder.icns.tiger-orig",
        "mode": "644",
        "orig_md5": "897bbc1640fae39e2a41e78cc5f5bce2",
        "final_md5": "026dbb713ddceae8d2d7e0a801e01d5b",
    },
    {
        "key": "FindIcon",
        "name": "find.icns",
        "path": "/System/Library/CoreServices/Finder.app/Contents/Resources/find.icns",
        "backup": "find.icns.tiger-orig",
        "mode": "644",
        "orig_md5": "ac0f38b88f36a749b59ae0a1e9a558cb",
        "final_md5": "09583ec6f67417d4baa71cb0fa1f2a08",
    },
    {
        "key": "ComputerIcon",
        "name": "iMac.icns (CoreTypes)",
        "path": "/System/Library/CoreServices/CoreTypes.bundle/Contents/Resources/iMac.icns",
        "backup": "iMac.icns.tiger-orig",
        "mode": "644",
        "orig_md5": "d08838de69f0cf0b35a69eabddbb99df",
        "final_md5": "c577409f649da80d41b31dcd74d8fa69",
    },
    {
        "key": "FinderCoreIcon",
        "name": "FinderIcon.icns (CoreTypes)",
        "path": "/System/Library/CoreServices/CoreTypes.bundle/Contents/Resources/FinderIcon.icns",
        "backup": "FinderIcon.icns.tiger-orig",
        "mode": "644",
        "orig_md5": "897bbc1640fae39e2a41e78cc5f5bce2",
        "final_md5": "026dbb713ddceae8d2d7e0a801e01d5b",
    },
    {
        "key": "HomeFolderIcon",
        "name": "HomeFolderIcon.icns (CoreTypes)",
        "path": "/System/Library/CoreServices/CoreTypes.bundle/Contents/Resources/HomeFolderIcon.icns",
        "backup": "HomeFolderIcon.icns.tiger-orig",
        "mode": "644",
        "orig_md5": "9e0c9233915d12158194c4c51211ffd1",
        "final_md5": "c4e420d78798d227cd94f60fb60977eb",
    },
    # Spotlight selected status item + popup header: Puma blue pinstripes.
    *[
        {
            "key": name,
            "name": name,
            "path": "/System/Library/CoreServices/Search.bundle/Contents/Resources/" + name,
            "backup": name + ".tiger-orig",
            "mode": "644",
            "orig_md5": orig,
            "final_md5": final,
        }
        for name, orig, final in [
            ("MDSearchWidget_Pressed-1.tiff", "e50af95b3de9f7036568a80c4063307f", "4368c007503115746b9560b2db1add53"),
            ("MDSearchWidget_Pressed-6.tiff", "766ae89a7cc2fc40915bcf77b6cc567f", "a16e4712b9810e1fa34763fcec3d414c"),
            ("MD0-0-Left-1.tiff", "2fd50ee271af23053f2fa8c892c017c6", "ab4fb9720d24143258e4b7143ca624c3"),
            ("MD0-0-Middle-1.tiff", "2fd50ee271af23053f2fa8c892c017c6", "ab4fb9720d24143258e4b7143ca624c3"),
            ("MD0-0-Right-1.tiff", "2fd50ee271af23053f2fa8c892c017c6", "ab4fb9720d24143258e4b7143ca624c3"),
            ("MD0-0-Left-6.tiff", "ee4e4d2d756b01cb299da4adbd301d6b", "75616a4c2065b28900fd7462a38ca589"),
            ("MD0-0-Middle-6.tiff", "ee4e4d2d756b01cb299da4adbd301d6b", "75616a4c2065b28900fd7462a38ca589"),
            ("MD0-0-Right-6.tiff", "ee4e4d2d756b01cb299da4adbd301d6b", "75616a4c2065b28900fd7462a38ca589"),
            ("MDSearchBar-1.tiff", "3aec592dedc180201dff8016a894ab52", "e1dada401a69ed03b344ed9516ce93b0"),
            ("MDSearchBar-6.tiff", "403db92e1e6bf6240657dc292a282d5b", "6aa541a64f256793b98b0e9d63d9bb12"),
        ]
    ],
]

PROFILES = {
    "jaguar": {
        "key": "jaguar",
        "name": "Jaguar 10.2",
        "targets": TARGETS_JAGUAR,
        "bundles": [CLOCK_BUNDLE, DOCK_BUNDLE],
        "fetch_bundles": [DOCK_BUNDLE],
        "required_assets": [
            "PUMA_EXTRAS",
            "PUMA_FONT",
            "PUMA_CLOCK_BUNDLE",
            "PUMA_PREF_PANES",
            "PUMA_DOCK_RESOURCES",
            "PUMA_FINDER_LOCALIZED",
            "PUMA_FINDER_TOOLBAR",
            "PUMA_FINDER_COMPUTER",
        ],
        "font_rendering_patch": True,
    },
    "tiger": {
        "key": "tiger",
        "name": "Tiger 10.4",
        "targets": TARGETS_TIGER,
        "bundles": [CLOCK_BUNDLE_TIGER, DOCK_BUNDLE_TIGER],
        "fetch_bundles": [DOCK_BUNDLE_TIGER],
        # PUMA_FONT intentionally omitted: Puma's 10.1 LucidaGrande is not
        # ATS-compatible on Tiger 10.4.11 and caused fallback/slowness/Clock loss.
        "required_assets": ["PUMA_EXTRAS", "PUMA_CLOCK_BUNDLE"],
        "font_rendering_patch": False,
    },
}

# Tiger 10.4.11 has two security-updated system builds whose __text is
# byte-identical but whose Mach-O header metadata (and thus MD5s) differs.
# Variant 1 is the earlier security update (VM snapshot), variant 2 is the
# Combo/2007-007 fully-updated build (real PowerBook G4).  Detection via
# AppKit MD5 selects the right orig/final MD5s for deploy/verify/revert.
TIGER_VARIANTS = {
    "fc21c17e608a4e81d9fc995e9340b76e": {
        "AppKit": ("fc21c17e608a4e81d9fc995e9340b76e", "1ef1c8bdce512eb502fe02f250305c5e"),
        "HIToolbox": ("b5ef577a795a6989822ff13f308caf1f", "d81bd900320d0a282fa9310ea27292eb"),
        "HIServices": ("72767d454338161b416698ff3d23b94e", "72767d454338161b416698ff3d23b94e"),
    },
    "3a0b176dd3e8cea67364f9b3248088d0": {
        "AppKit": ("3a0b176dd3e8cea67364f9b3248088d0", "213599672ee898320f9e176d67fa20ac"),
        "HIToolbox": ("a9a2b40c1e24a7ffbfc8fb2043f776fd", "7c8ad4850b1b5b79964337c370a58510"),
        "HIServices": ("6308e2380053a5f1d45144565b76ffc4", "6308e2380053a5f1d45144565b76ffc4"),
    },
}


def apply_tiger_variant(remote: "Remote", cfg: dict[str, str]) -> str:
    """Select Tiger orig/final MD5s matching the guest's system build."""
    profile = get_profile(cfg)
    if profile["key"] != "tiger":
        return ""
    backup_dir = cfg.get("BACKUP_DIR", "/var/backups")
    out = remote.sudo_sh(
        f"md5 -q /System/Library/Frameworks/AppKit.framework/Versions/C/AppKit "
        f"{backup_dir}/AppKit.tiger-orig 2>/dev/null || true\n",
        timeout=60,
    )
    variant = None
    for h in out.decode("utf-8", "replace").split():
        if h in TIGER_VARIANTS:
            variant = TIGER_VARIANTS[h]
            break
    if variant is None:
        raise SystemExit(
            "Unknown Tiger 10.4.11 AppKit build (MD5s: "
            + " ".join(out.decode().split())
            + "); patch tools must be ported to this system version."
        )
    for t in profile["targets"]:
        if t["key"] in variant:
            orig, final = variant[t["key"]]
            t["orig_md5"] = orig
            t["final_md5"] = final
    print(f"Tiger variant: AppKit {out.decode().split()[0]}")
    return out.decode().split()[0]


PROFILE_ALIASES = {
    "jaguar": "jaguar",
    "10.2": "jaguar",
    "10.2.8": "jaguar",
    "tiger": "tiger",
    "10.4": "tiger",
    "10.4.11": "tiger",
}

# Backward-compatible aliases for code that imports the Jaguar tables.
TARGETS = TARGETS_JAGUAR
CLOCK_BUNDLE_DEFAULT = CLOCK_BUNDLE

FONT_CACHES = [
    "/System/Library/Fonts/.coveredCharCache",
    "/System/Library/Fonts/.default.fcache",
    "/Library/Fonts/.default.fcache",
]


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def md5_file(path: str | os.PathLike[str]) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def get_profile(target: str | dict[str, str]) -> dict:
    if isinstance(target, dict):
        target = target.get("TARGET_OS", "jaguar")
    name = PROFILE_ALIASES.get(str(target).strip().lower())
    if not name:
        raise SystemExit(
            f"Unsupported target {target!r}; choose one of: "
            + ", ".join(sorted(set(PROFILE_ALIASES.values())))
        )
    return PROFILES[name]


def load_config(path: str | os.PathLike[str] | None = None) -> dict[str, str]:
    cfg: dict[str, str] = {}
    cfg_path = Path(path) if path else ROOT / "scripts" / "vm.local"
    if cfg_path.exists():
        for raw in cfg_path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            cfg[key] = val
    env_keys = (
        "TARGET_OS",
        "TARGET_HOST",
        "TARGET_USER",
        "TARGET_PORT",
        "TARGET_SSH_PASS",
        "TARGET_SSH_OPTS",
        "PUMA_HOST",
        "PUMA_USER",
        "PUMA_PORT",
        "PUMA_SSH_PASS",
        "PUMA_SSH_OPTS",
        "PUMA_DIR",
        "PUMA_EXTRAS",
        "PUMA_FONT",
        "PUMA_CLOCK_BUNDLE",
        "PUMA_PREF_PANES",
        "PUMA_DOCK_RESOURCES",
        "PUMA_FINDER_LOCALIZED",
        "PUMA_FINDER_TOOLBAR",
        "PUMA_FINDER_COMPUTER",
        "FONT_RENDERING_PATCH",
        "BUILD_DIR",
        "BACKUP_DIR",
        "WAIT_SSH_TIMEOUT",
    )
    for key in env_keys:
        if key in os.environ:
            cfg[key] = os.environ[key]
    # Legacy config aliases from the older Jaguar-only scripts.
    legacy = {
        "JAGUAR_TARGET": "TARGET_HOST",
        "JAGUAR_SUDO_PASS": "TARGET_SSH_PASS",
        "JAGUAR_SSH_OPTS": "TARGET_SSH_OPTS",
    }
    for old, new in legacy.items():
        if new not in cfg and old in cfg:
            cfg[new] = cfg[old]

    puma_dir = Path(cfg.get("PUMA_DIR", str(DEFAULT_PUMA_DIR)))
    cfg.setdefault("PUMA_DIR", str(puma_dir))
    cfg.setdefault("PUMA_EXTRAS", str(puma_dir / "Extras.rsrc"))
    cfg.setdefault("PUMA_FONT", str(puma_dir / "LucidaGrande.dfont"))
    cfg.setdefault("PUMA_CLOCK_BUNDLE", str(puma_dir / "Clock.menu"))
    cfg.setdefault("PUMA_PREF_PANES", str(puma_dir / "PreferencePanes"))
    cfg.setdefault("PUMA_DOCK_RESOURCES", str(puma_dir / "DockResources"))
    cfg.setdefault("PUMA_FINDER_LOCALIZED", str(puma_dir / "FinderLocalized.rsrc"))
    cfg.setdefault("PUMA_FINDER_TOOLBAR", str(puma_dir / "FinderToolbar.plist"))
    cfg.setdefault("PUMA_FINDER_COMPUTER", str(puma_dir / "FinderComputer.icns"))
    cfg.setdefault("PUMA_FINDER_ICNS", str(puma_dir / "Finder.icns"))
    cfg.setdefault("PUMA_FIND_ICNS", str(puma_dir / "find.icns"))
    cfg.setdefault("PUMA_HOME_ICNS", str(puma_dir / "home.icns"))
    cfg.setdefault("TARGET_PORT", "22")
    cfg.setdefault("FONT_RENDERING_PATCH", "1")
    cfg.setdefault("BACKUP_DIR", "/var/backups")
    cfg.setdefault("WAIT_SSH_TIMEOUT", "720")
    cfg.setdefault("TARGET_SSH_OPTS", "")
    return cfg


def font_rendering_patch_enabled(cfg: dict[str, str]) -> bool:
    value = str(cfg.get("FONT_RENDERING_PATCH", "1")).strip().lower()
    return value not in ("0", "false", "no", "off", "disabled")


# --- First-boot CPU storm mitigation (Tiger) ---------------------------------
# Replacing system frameworks and rebooting immediately afterwards can peg
# the guest for minutes on the first boot: mds processes the fsevents
# backlog from every replaced file while dyld regenerates its shared cache
# and loginwindow starts (observed 1-min load 7-9, ~99% sys, WindowServer
# spinning during the login phase, SSH banner timeouts).  Steady-state
# reboots of the same installed files do not peg.  Mitigation: pause
# Spotlight indexing before install, regenerate the dyld shared cache
# during install where the tool exists, re-enable indexing only after the
# post-boot MD5 verification, and health-check the load average.
# mdutil is absent on Jaguar, hence the `|| true` guards throughout.
# PRE_REBOOT_SETTLE (default 30s) also gives the HFS+ journal / metadata
# backlog from the mass file replacements time to drain while the guest is
# idle before shutdown -r now; see deploy.py/revert.py.
SPOTLIGHT_DISABLE_LINES = ["mdutil -i off / >/dev/null 2>&1 || true"]
SPOTLIGHT_ENABLE_CMD = "mdutil -i on / >/dev/null 2>&1 || true\n"
DYLD_PRECACHE_LINES = [
    "# Regenerate the dyld shared cache now (where the tool exists) so the",
    "# first boot after replacing frameworks does not pay regeneration",
    "# during loginwindow startup.",
    'for U in /usr/bin/update_dyld_shared_cache /usr/libexec/update_dyld_shared_cache; do if [ -x "$U" ]; then "$U" >/dev/null 2>&1 || true; break; fi; done',
]


def reenable_spotlight(remote: "Remote") -> None:
    """Best-effort: turn Spotlight indexing back on after deploy/revert."""
    try:
        remote.sudo_sh(SPOTLIGHT_ENABLE_CMD, timeout=60)
    except BaseException:
        pass


def post_boot_health_check(remote: "Remote", label: str = "deploy") -> None:
    """Sample the 1-min load average twice; warn if the guest is pegged."""
    load1 = None
    for _ in range(2):
        time.sleep(45)
        try:
            proc = remote.run("uptime", timeout=60)
        except Exception:
            continue
        m = re.search(rb"load averages?:\s*([0-9.]+)", proc.stdout or b"")
        if m:
            load1 = float(m.group(1))
            print(f"Post-{label} 1-min load average: {load1}")
    if load1 is not None and load1 >= 3.5:
        print(
            f"WARNING: guest is still pegged after {label} boot "
            f"(1-min load {load1}). Spotlight was re-enabled; if load "
            "does not decay within a few minutes, restart SystemUIServer "
            "and Dock (killall SystemUIServer Dock) or wait for mds to "
            "finish indexing the replaced files."
        )


def target_final_md5(t: dict[str, str], cfg: dict[str, str] | None = None) -> str:
    """Expected installed MD5 for a target in the current deploy mode."""
    if t.get("key") == "CoreGraphics" and cfg is not None:
        if not font_rendering_patch_enabled(cfg):
            return t["orig_md5"]
    return t["final_md5"]


def validate_remote_config(cfg: dict[str, str]) -> None:
    """Fail before touching the guest if required connection settings are absent."""
    missing: list[str] = []
    if not cfg.get("TARGET_HOST"):
        missing.append("TARGET_HOST")
    if not cfg.get("TARGET_SSH_PASS"):
        missing.append("TARGET_SSH_PASS")
    if missing:
        raise SystemExit(
            "Missing required remote configuration: "
            + ", ".join(missing)
            + ".\nPass target, host/IP and SSH password on the command line."
        )


def validate_deploy_assets(cfg: dict[str, str], profile: dict | None = None) -> None:
    """Fail before contacting the guest if required Puma asset paths are absent."""
    profile = profile or get_profile(cfg)
    keys = profile["required_assets"]
    missing: list[str] = []
    for key in keys:
        if not cfg.get(key):
            missing.append(key)
    if missing:
        raise SystemExit(
            "Missing required Puma asset configuration: "
            + ", ".join(missing)
            + f".\nRun scripts/fetch_puma.py <puma-ip> <ssh-password> first "
            f"or set paths under {cfg.get('PUMA_DIR')}."
        )
    kind_by_key = {
        "PUMA_EXTRAS": "file",
        "PUMA_FONT": "file",
        "PUMA_CLOCK_BUNDLE": "dir",
        "PUMA_PREF_PANES": "dir",
        "PUMA_DOCK_RESOURCES": "dir",
        "PUMA_FINDER_LOCALIZED": "file",
        "PUMA_FINDER_TOOLBAR": "file",
        "PUMA_FINDER_COMPUTER": "file",
    }
    for key in keys:
        p = Path(cfg[key])
        kind = kind_by_key.get(key, "file")
        if kind == "file" and not p.is_file():
            raise SystemExit(
                f"{key} does not point to a file: {p}\n"
                "Run scripts/fetch_puma.py <puma-ip> <ssh-password> first."
            )
        if kind == "dir" and not p.is_dir():
            raise SystemExit(
                f"{key} does not point to a directory: {p}\n"
                "Run scripts/fetch_puma.py <puma-ip> <ssh-password> first."
            )


def _legacy_ssh_options() -> list[str]:
    return [
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "PreferredAuthentications=password",
        "-o", "PubkeyAuthentication=no",
        "-o", "KexAlgorithms=+diffie-hellman-group1-sha1,diffie-hellman-group-exchange-sha1",
        "-o", "HostKeyAlgorithms=+ssh-rsa",
        "-o", "Ciphers=+aes128-cbc,3des-cbc",
        "-o", "MACs=+hmac-sha1",
        "-o", "ConnectTimeout=10",
    ]


def split_user_host(value: str) -> tuple[str | None, str]:
    """Split an optional ``user@`` prefix from a host[:port] authority."""
    if "@" in value:
        user, _, host = value.rpartition("@")
        return (user or None), host
    return None, value


class SSHClient:
    """Password-authenticated SSH runner using sshpass -e."""

    def __init__(
        self,
        host: str,
        user: str = "",
        password: str = "",
        port: int | str = 22,
        ssh_opts: str = "",
    ):
        if not host:
            raise SystemExit("No SSH host configured")
        host_user, host = split_user_host(host)
        user = user or host_user or ""
        if not user:
            raise SystemExit(
                f"No SSH user for host {host!r}: specify user@host "
                "(e.g. user@192.168.1.10) or pass --user / TARGET_USER"
            )
        sshpass = shutil.which("sshpass")
        if not sshpass:
            raise SystemExit(
                "sshpass is required for password SSH authentication "
                "(e.g. install sshpass with Homebrew)"
            )
        opts = _legacy_ssh_options()
        if ssh_opts:
            opts.extend(shlex.split(ssh_opts))
        self.ssh_prefix = [
            sshpass,
            "-e",
            "ssh",
            *opts,
            "-p",
            str(port or 22),
            f"{user}@{host}",
        ]
        self.password = password
        self.env = os.environ.copy()
        if password:
            self.env["SSHPASS"] = password

    def run(
        self,
        remote_cmd: str,
        *,
        data: bytes | None = None,
        timeout: int | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        proc = None
        for attempt in range(3):
            proc = subprocess.run(
                [*self.ssh_prefix, remote_cmd],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
                env=self.env,
            )
            if (
                proc.returncode == 255
                and b"Permission denied" in proc.stderr
                and attempt < 2
            ):
                time.sleep(1.5)
                continue
            return proc
        return proc

    def check(
        self,
        remote_cmd: str,
        *,
        data: bytes | None = None,
        timeout: int | None = None,
    ) -> bytes:
        proc = self.run(remote_cmd, data=data, timeout=timeout)
        if proc.returncode != 0:
            sys.stderr.write(f"Remote command failed (rc={proc.returncode}): {remote_cmd}\n")
            sys.stderr.write(proc.stderr.decode("utf-8", "replace"))
            raise SystemExit(proc.returncode or 1)
        return proc.stdout

    def run_sh(self, script: str, *, timeout: int | None = None) -> bytes:
        """Run a POSIX sh script on the guest via stdin (avoids tcsh syntax)."""
        return self.check("sh", data=script.encode(), timeout=timeout)

    def sudo_sh(self, script: str, *, timeout: int | None = None) -> bytes:
        """Run a shell script as root on the guest."""
        payload = (self.password + "\n" + script).encode()
        return self.check("sudo -K; sudo -S sh", data=payload, timeout=timeout)


class Remote(SSHClient):
    """Target VM helper bound to a deploy config/profile."""

    def __init__(self, cfg: dict[str, str], config_path: str | None = None):
        self.cfg = cfg
        self.config_path = config_path
        super().__init__(
            cfg.get("TARGET_HOST", ""),
            cfg.get("TARGET_USER", ""),
            cfg.get("TARGET_SSH_PASS", ""),
            cfg.get("TARGET_PORT", "22"),
            cfg.get("TARGET_SSH_OPTS", ""),
        )
        self.sudo_pass = cfg.get("TARGET_SSH_PASS", "")

    def wait_up(self) -> None:
        timeout = int(self.cfg.get("WAIT_SSH_TIMEOUT", "720"))
        deadline = time.time() + timeout
        last_err = b""
        time.sleep(2)
        while time.time() < deadline:
            try:
                proc = self.run("echo UP", timeout=15)
                if proc.returncode == 0 and b"UP" in proc.stdout:
                    return
                last_err = proc.stderr
            except subprocess.TimeoutExpired:
                pass
            time.sleep(3)
        raise SystemExit(
            f"Guest did not come back within {timeout}s. Last SSH error:\n"
            + last_err.decode("utf-8", "replace")
        )

    def reboot_and_wait(self) -> None:
        # Graceful 1-minute shutdown notice: gives launchd/daemons (and the
        # HFS+ journal under QEMU emulated IDE) time to flush after mass
        # system-file replacements.  `shutdown -r now` kills mapped daemons
        # abruptly and correlated with intermittent first-boot-after-deploy
        # hangs / sys-CPU storms on Tiger 10.4.11.
        # Run shutdown in the background with all stdio redirected: the
        # foreground shutdown command blocks until reboot (so the SSH command
        # timed out after 15s), and the old wait_up() then reconnected while
        # the machine was still in the 60s notice window, reporting "back up"
        # before it ever went down (real Mac never appeared to reboot in
        # revert.py/deploy.py).
        payload = (
            self.sudo_pass
            + "\nsync\n(/sbin/shutdown -r +1 </dev/null >/dev/null 2>&1 &)\n"
        ).encode()
        try:
            self.run("sudo -K; sudo -S sh", data=payload, timeout=20)
        except subprocess.TimeoutExpired:
            pass
        print("Waiting for guest to reboot...")
        # First wait for SSH to actually go away (the +1 notice can take a
        # minute), then wait for it to come back.
        down_timeout = int(self.cfg.get("WAIT_DOWN_TIMEOUT", "180"))
        deadline = time.time() + down_timeout
        went_down = False
        while time.time() < deadline:
            time.sleep(2)
            try:
                proc = self.run("echo UP", timeout=10)
                if proc.returncode != 0 or b"UP" not in proc.stdout:
                    went_down = True
                    break
            except subprocess.TimeoutExpired:
                went_down = True
                break
        if not went_down:
            raise SystemExit(
                "Guest did not go down for reboot within "
                f"{down_timeout}s; reboot it manually and verify."
            )
        self.wait_up()
        print("Guest is back up.")

    def fetch_pristine_originals(self, dest_dir: Path, profile: dict | None = None) -> None:
        """Fetch backup-or-current originals from the guest into dest_dir."""
        profile = profile or get_profile(self.cfg)
        fetch_dir = "/tmp/puma-on-jaguar-fetch"
        script_lines = [
            "set -e",
            f"rm -rf {fetch_dir}",
            f"mkdir -p {fetch_dir}",
            "chmod 755 " + fetch_dir,
        ]
        backup_dir = self.cfg.get("BACKUP_DIR", "/var/backups")
        for t in profile["targets"]:
            bpath = f"{backup_dir}/{t['backup']}"
            tpath = t["path"]
            script_lines += [
                f"if [ -f '{bpath}' ]; then src='{bpath}'; else src='{tpath}'; fi",
                f"cp \"$src\" '{fetch_dir}/{t['key']}'",
                f"chmod 644 '{fetch_dir}/{t['key']}'",
            ]
        self.sudo_sh("\n".join(script_lines) + "\n")
        try:
            tar_bytes = self.check(f"tar -C {fetch_dir} -cf - .")
            dest_dir.mkdir(parents=True, exist_ok=True)
            with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as tf:
                for member in tf.getmembers():
                    name = Path(member.name).name
                    if not name or name in (".", ".."):
                        continue
                    src = tf.extractfile(member)
                    if src is None:
                        continue
                    (dest_dir / name).write_bytes(src.read())
        finally:
            self.sudo_sh(f"rm -rf {fetch_dir}\n")
        for t in profile["targets"]:
            path = dest_dir / t["key"]
            if not path.exists():
                raise SystemExit(f"Missing fetched original {path}")
            got = md5_file(path)
            if got != t["orig_md5"]:
                raise SystemExit(
                    f"Guest original for {t['name']} has MD5 {got}, expected "
                    f"{t['orig_md5']}.  Is the guest already patched without a backup?"
                )

        for bundle in profile.get("fetch_bundles", []):
            key = bundle["key"]
            base = Path(bundle["path"]).name
            bundle_fetch = f"/tmp/puma-on-jaguar-fetch-{key.lower()}"
            backup_dir = self.cfg.get("BACKUP_DIR", "/var/backups")
            script = "\n".join(
                [
                    "set -e",
                    f"rm -rf {bundle_fetch}",
                    f"mkdir -p {bundle_fetch}",
                    "chmod 755 " + bundle_fetch,
                    f"B='{backup_dir}/{bundle['backup']}'",
                    f"T='{bundle['path']}'",
                    f"if [ -f \"$B\" ]; then tar -xf \"$B\" -C {bundle_fetch}; "
                    f"else cp -R \"$T\" {bundle_fetch}/{base}; fi",
                    f"tar -C {bundle_fetch} -cf - {base}",
                ]
            ) + "\n"
            try:
                tar_bytes = self.sudo_sh(script)
            finally:
                self.sudo_sh(f"rm -rf {bundle_fetch}\n")
            out_dir = dest_dir / key
            if out_dir.exists():
                shutil.rmtree(out_dir)
            dest_dir.mkdir(parents=True, exist_ok=True)
            with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as tf:
                for member in tf.getmembers():
                    name = member.name.lstrip("./")
                    if name == base:
                        continue
                    if not name.startswith(base + "/"):
                        continue
                    rel = name[len(base) + 1 :]
                    if not rel:
                        continue
                    out = out_dir / rel
                    if member.isdir():
                        out.mkdir(parents=True, exist_ok=True)
                    elif member.isfile():
                        out.parent.mkdir(parents=True, exist_ok=True)
                        src = tf.extractfile(member)
                        if src is None:
                            continue
                        out.write_bytes(src.read())
                        out.chmod(member.mode & 0o777)
            if not out_dir.is_dir():
                raise SystemExit(f"Missing fetched original {bundle['name']}")
            for rel, expected in bundle["orig_files"].items():
                path = out_dir / rel
                if not path.is_file():
                    raise SystemExit(f"Missing fetched original {bundle['name']}/{rel}")
                got = md5_file(path)
                if got != expected:
                    raise SystemExit(
                        f"Guest original for {bundle['name']}/{rel} has MD5 {got}, "
                        f"expected {expected}.  Is the guest already patched without a backup?"
                    )

    def verify_installed(
        self,
        which: str,
        cfg: dict[str, str] | None = None,
        profile: dict | None = None,
    ) -> None:
        cfg = cfg or self.cfg
        profile = profile or get_profile(cfg)
        lines = ["set -e"]
        for t in profile["targets"]:
            if which == "orig":
                expected = t["orig_md5"]
            else:
                expected = target_final_md5(t, cfg)
            lines.append(
                f"got=$(md5 -q '{t['path']}'); "
                f"[ \"$got\" = '{expected}' ] || "
                f"{{ echo 'MD5 mismatch for {t['name']}: ' \"$got\"; exit 1; }}"
            )
        for bundle in profile.get("bundles", []):
            files = bundle["orig_files"] if which == "orig" else bundle["final_files"]
            lines.append(f"T='{bundle['path']}'")
            for rel, expected in files.items():
                lines.append(
                    f"got=$(md5 -q \"$T/{rel}\"); "
                    f"[ \"$got\" = '{expected}' ] || "
                    f"{{ echo 'MD5 mismatch for {bundle['name']}/{rel}: ' \"$got\"; exit 1; }}"
                )
            if which == "orig":
                for extra in bundle.get("orig_absent", []):
                    lines.append(
                        f"[ ! -e \"$T/{extra}\" ] || "
                        f"{{ echo 'Unexpected {bundle['name']}/{extra} after revert'; exit 1; }}"
                    )
        lines.append("echo OK")
        out = self.sudo_sh("\n".join(lines) + "\n")
        if b"OK" not in out:
            raise SystemExit("Remote verification did not report OK")


def upload_stage(
    remote: SSHClient,
    stage_dir: Path,
    cfg: dict[str, str],
    profile: dict | None = None,
) -> None:
    profile = profile or get_profile(cfg)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for t in profile["targets"]:
            p = stage_dir / t["key"]
            data = p.read_bytes()
            info = tarfile.TarInfo(t["key"])
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
        for bundle in profile.get("bundles", []):
            bundle_dir = stage_dir / bundle["key"]
            if not bundle_dir.is_dir():
                raise SystemExit(f"Missing staged bundle directory {bundle_dir}")
            root_info = tarfile.TarInfo(bundle["key"])
            root_info.type = tarfile.DIRTYPE
            root_info.mode = 0o755
            tf.addfile(root_info)
            executable = "/" + bundle.get("executable", "\0")
            for dirpath, dirnames, filenames in os.walk(bundle_dir):
                dirnames.sort()
                filenames.sort()
                for d in dirnames:
                    p = Path(dirpath) / d
                    rel = p.relative_to(stage_dir).as_posix()
                    info = tarfile.TarInfo(rel)
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    tf.addfile(info)
                for f in filenames:
                    p = Path(dirpath) / f
                    rel = p.relative_to(stage_dir).as_posix()
                    data = p.read_bytes()
                    info = tarfile.TarInfo(rel)
                    info.size = len(data)
                    info.mode = 0o755 if rel.endswith(executable) else 0o644
                    tf.addfile(info, io.BytesIO(data))
    remote_stage = "/tmp/puma-on-jaguar-stage"
    remote.check(f"rm -rf {remote_stage}")
    remote.check(f"mkdir -p {remote_stage}")
    remote.check(f"tar -C {remote_stage} -xf -", data=buf.getvalue())
    remote_stage_check = []
    for t in profile["targets"]:
        expected = target_final_md5(t, cfg)
        remote_stage_check.append(
            f"got=$(md5 -q '{remote_stage}/{t['key']}'); "
            f"[ \"$got\" = '{expected}' ] || "
            f"{{ echo 'Staged MD5 mismatch for {t['name']}'; exit 1; }}"
        )
    for bundle in profile.get("bundles", []):
        for rel, expected in bundle["final_files"].items():
            remote_stage_check.append(
                f"got=$(md5 -q '{remote_stage}/{bundle['key']}/{rel}'); "
                f"[ \"$got\" = '{expected}' ] || "
                f"{{ echo 'Staged MD5 mismatch for {bundle['name']}/{rel}'; exit 1; }}"
            )
    remote.run_sh("\n".join(["set -e", *remote_stage_check]) + "\n")


def print_version_banner(action: str) -> None:
    print(f"Puma-on-Jaguar {action}")
