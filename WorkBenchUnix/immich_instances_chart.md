# Which Immich is which

Markdown table version, for `glow`, VS Code or GitHub. `RUNBOOK_immich_v3_upgrade.md` has the plain-text one for `less` and `vi`.

As of 2026-12-24, after wbu and cwhu were upgraded. "pv3" is `pre-v3-clone` in VirtualBox on cwh: the former test clone
`immich-v3-test`, put back to its `clean v2.7.5` snapshot. It is normally switched off, and can be deleted after about a
week of trouble-free v3 (around 2026-12-31).

| What | **wbu** (real, live) | **cwhu** (warm backup) | **pv3** (v2.7.5, kept off) |
|---|---|---|---|
| **Immich version** | v3.4.3 | v3.4.3 | v2.7.5 |
| **Runs on** | wbu itself | VirtualBox VM on cwh | VirtualBox VM on cwh |
| **Immich web page** | `http://workbenchunix:2283` | `http://chatworkhorseunix:2283` | `http://chatworkhorse:2284` |
| **Public address** | `https://workbenchunix.tailb73767.ts.net` | none | none |
| **iPhone/iPad app server URL** | either wbu address above | `http://chatworkhorseunix:2283` | no, the 4.0.1 app needs v3 |
| **Login** | the usual one | the same | the same |
| **Tagger** (on fd) | `tag.immich` | - | - |
| **Album builder** | `http://fd.ldmathes.cc:5046` | - | - |
| **Photo search** | `http://fd.ldmathes.cc:5045` | - | - |
| **Image Maint** | `http://fd.ldmathes.cc:5047` | - | - |
| **New photos and edits** | made here | copied from wbu at 04:00 | none, library as of 2026-12-23 04:00 |
| **If you change something** | **it's real** | lost at the next 04:00 copy | only this copy changes |
| **SSH** | `wbu` | `cwhu` | on fd: `pv3` (alias for `ssh -p 2222 dhm@chatworkhorse`); on wbu: `ssh -p 2222 -i ~/.ssh/id_ed25519_cwhu dhm@chatworkhorse` |

Easy to mix up: `chatworkhorseunix:2283` is the warm backup, `chatworkhorse:2284` is the old v2.7.5 copy.
