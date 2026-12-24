# Which Immich is which

Markdown table version, for `glow`, VS Code or GitHub. `RUNBOOK_immich_v3_upgrade.md` has the plain-text one for `less` and `vi`.

As of 2026-12-24, after wbu and cwhu were upgraded. "ivt" is the test clone, `immich-v3-test`.

| What | **wbu** (real, live) | **cwhu** (warm backup) | **ivt** (test clone) |
|---|---|---|---|
| **Immich version** | v3.4.3 | v3.4.3 | v3.4.3 |
| **Runs on** | wbu itself | VirtualBox VM on cwh | VirtualBox VM on cwh |
| **Immich web page** | `http://workbenchunix:2283` | `http://chatworkhorseunix:2283` | `http://chatworkhorse:2284` |
| **Public address** | `https://workbenchunix.tailb73767.ts.net` | none | none |
| **iPhone/iPad app server URL** | either wbu address above | `http://chatworkhorseunix:2283` | `http://chatworkhorse:2284` |
| **Login** | the usual one | the same | the same |
| **Tagger** (on fd) | `tag.immich` | - | `~/immich-v3-test-tagger/tag-v3` |
| **Album builder** | `http://fd.ldmathes.cc:5046` | - | on fd: `~/immich-v3-test-builder/build-v3`, then `http://127.0.0.1:5047` |
| **Photo search** | `http://fd.ldmathes.cc:5045` | - | on fd: `~/immich-v3-test-search/search-v3`, then `http://127.0.0.1:5048` |
| **New photos and edits** | made here | copied from wbu at 04:00 | none since the clone was made |
| **If you change something** | **it's real** | lost at the next 04:00 copy | only the test copy changes |
| **SSH** | `wbu` | `cwhu` | on fd: `ivt` (alias for `ssh -p 2222 dhm@chatworkhorse`); on wbu: `ssh -p 2222 -i ~/.ssh/id_ed25519_cwhu dhm@chatworkhorse` |

Easy to mix up: `chatworkhorseunix:2283` is the warm backup, `chatworkhorse:2284` is the test clone.
