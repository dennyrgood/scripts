# Head start for Immich v4

Written 2026-12-24, the day wbu and cwhu went from v2.7.5 to v3.4.3. What we did, what surprised us, and what v4 needs.
The step-by-step commands are in `RUNBOOK_immich_v3_upgrade.md`; copy that file and change the versions.

**When:** after the 50k tagging job, and once v4 has had a few more releases (v4.0.1 was 3 days old when this was written).
**Sooner if** the phone app stops working again, or a security problem in v3 is announced. Immich does not patch old
versions, and the login page is public.

## How it went

| Step | Time |
|---|---|
| Rehearsal on a clone, fixing and testing scripts | one night, most of the work |
| Download v3 (wbu) | 38 seconds, 6 GB on `/` |
| Backup, verified on wbu and FleetNAS | 2 min 21 s, 3.2 GB |
| wbu from starting v3 to healthy | 30 seconds |
| wbu down in total | about 3 minutes |
| cwhu, same day | about 30 seconds down |

Nothing was lost: all counts identical on both machines. We never had to go back, so **Part F (rollback) is still unrehearsed**.

## What forced the upgrade

The iPhone app updated itself to 4.0.1 and stopped working with v2.7.5. App 4.0.0 had still worked.
App 4.0.1 works with v3.4.3. Before v4, turn off automatic updates for the Immich app, or check that it supports both versions.

## What surprised us

1. **The backup failed on its first real run.** Its folder was in a place only root can write, and `--check` didn't test that.
   Fixed. Lesson: do the practice backup on another day.
2. **Scripts broke in ways the release notes only hint at:**
   - v3 no longer lists an album's photos in `GET /albums/{id}`. The scripts now use search with `albumIds`.
   - v3 no longer has `ownerId` on albums. The owner is in the album's user list.
   - v3 search also returns the hidden video halves of live photos. Always send `visibility: timeline`.
   - v2 could skip photos in big albums when dates are equal. The scripts now compare with Immich's own count.
3. **Programs that run all the time keep the old code** until restarted: Image Maint and photo search on fd. (The album builder was retired 2026-12-28.)
4. **cwhu's disk:** v3 prepared a 4.2 GB search model for its processor, on top of the 4 GB download. `/` went to 80%.
5. **The first search is slow** (28 s on wbu, 44 s on cwhu) while the model loads. After that it is fast.
6. **Uploaded photos seem to be missing** when they are old: the timeline sorts by date taken, not by upload.
7. **"Schema drift" warnings at the first start** were only about map data still loading. `docker exec immich_server
   immich-admin schema-check` was clean a few minutes later.

## What v4 changes, as far as we know

Read https://immich.app/blog/v4-migration and the release notes again first; this is from 2026-12-23.

| Change | Our state |
|---|---|
| Photo edits use `PATCH` instead of `PUT` | Done: tagger, undo, album builder, `trip_publish.py` and `update_immich_descriptions.py` choose by server version. Tested only against a stand-in v4 server |
| Album photos through search `albumIds` | Works on v4 but deprecated. The new style is `filter` + `cursor`, which v3.4.3 also accepts. Needed before v5 at the latest |
| Postgres 14 to 19 (recommended by Immich) | **Not started. The biggest difference from the v3 upgrade.** See below |
| VectorChord 0.4 or newer required | OK, we have 0.4.3 |

**Postgres 19.** Immich's way is to stop everything, then change the database image in `docker-compose.yml` to
`ghcr.io/immich-app/postgres:19-vectorchord1.5.0-upgrade`, which converts the database folder. To work out in the rehearsal:

- [ ] Can v4 run on Postgres 14 first, with Postgres 19 on another day? Two small steps are easier to undo than one big one.
- [ ] Does the backup made before it still restore? The old folder needs the old image, so save `docker-compose.yml` along with
      `.env`. The backup script already saves the whole `immich-app` folder.
- [ ] **cwhu's nightly copy only compares `IMMICH_VERSION`, not the Postgres version.** A Postgres 19 dump may not load into 14.
      Add the database image to the check in `restore_from_wbu.sh` first, or change both machines on the same day.
- [ ] `restore_from_wbu.sh` wipes the database folder and starts empty. Check that this works with the new image.

## Rehearsal recipe (VirtualBox on cwh)

A clone of cwhu is a complete Immich with all photos. It needs about 290 GB on `F:`. It can't test wbu's graphics card.

1. After the 04:00 copy: shut down cwhu with `C:\repos\scripts\ChatWorkHorse\TakeDown_VM.ps1`. Wait for **Powered Off**.
2. Right-click cwhu, **Clone** (Expert mode shows it). Path `F:\`, **new MAC addresses for all adapters**, **Full clone**.
   Don't put "ChatWorkhorseUnix" in the name: cwh's monitor looks for that.
3. **Before its first start:** clone's Settings, Network: **NAT**, and untick **Virtual Cable Connected**. Start cwhu again.
4. Start the clone in a normal window, log in on its screen and type:

       sudo systemctl disable --now cron tailscaled nut-monitor

5. Devices, Network, **Connect Network Adapter**. Then on the clone:

       cd ~/repos/scripts && git pull
       cd ChatWorkhorseUnix
       sudo ./isolate_test_clone.sh --check
       sudo ./isolate_test_clone.sh

   The new name is `NEW_NAME` near the top of that script; change it from `immich-v3-test` first.
   **Never run `tailscale logout` on a clone** before this: it could log out the real cwhu.
6. Port forwarding on the clone's NAT adapter: host 2222 to 22, host 2284 to 2283. Delete the old clone first, or use other ports.
7. Shut down, set 8 GB memory and 4 processors, and **take a snapshot** before upgrading. Restoring it is how you start over.
8. Upgrade the clone, then compare `immich_counts.sh` before and after.

**Pointing the tools at the clone:** copy the script, change `BASE` to `http://chatworkhorse:2284` and `PORT` to an unused one,
and add a red bar to the page. **The live API keys also work on the clone, so the address is all that protects the real library.**
Stop and delete the copies afterwards.

**Test:** Image Maint (`VERSION=v4.x.x Immich/image_maint/test_immich.sh` first), photo search, tagger with saving on, the dry runs of `person_albums.py` and `share_albums.py`,
`export_archive.py`, loading a fresh dump into an empty database, trip maps, the family login, and the phone app.

**Also rehearse going back** (Part F) this time, on the clone.

## On the day

Same order as v3: checks, download, counts, backup, change version, checks, decide. Then cwhu, the same day or later.
Graphics card: test search, a face and a photo, and look at `nvidia-smi`. On v3.4.3 it used about 4.7 of 6 GB with all models loaded.

## Still open from v3

- [x] 25 Dec: the first nightly copy of a v3 database to cwhu: worked, 3 minutes, counts match
- [x] Remove the v2 images: done on wbu and cwhu, 24 Dec
- [ ] Delete `pre-v3-clone` and the `pv3` alias, around 31 Dec
- [ ] The pre-upgrade backup, 3.2 GB on wbu and FleetNAS: **keep until 23 Jan 2027 at least.** Its `undo-data.tar.zst` now has the
      only copy of the undo data from the December photo cleanups (`~/sideways_review` was deleted 24 Dec)
