# Upgrade Immich v2.7.5 -> v3.4.3 on wbu, then cwhu

Written 2026-12-24, after a rehearsal on a clone of cwhu.
**Status 2026-12-24 11:34: wbu upgraded to v3.4.3.** Parts A-C done, D1-D4 passed. Backup:
`/mnt/immich-data/immich/pre-upgrade/v2.7.5_2026-12-24_113121`, also on FleetNAS. D5 passed too, and v3 is kept.
**cwhu upgraded to v3.4.3 the same day (E3).** Still open: check the first v3 nightly copy on cwhu (25 Dec, 04:00), then E4 after about a week.
Work from top to bottom. Every command is meant to be pasted one line at a time.
"wbu" and "cwhu" in a heading say which machine to be on.

## The day at a glance

| When | What | Immich |
|---|---|---|
| Any day before | Part A: get ready, download v3 | keeps running |
| 08:00 | Part B: backup | down from here |
| after that | Part C: upgrade wbu (34 seconds on the clone) | back up |
| next hour or so | Part D: checks | up |
| before 23:00 the same day | Part E: keep v3, or Part F: go back | |
| days later, when wbu has settled | cwhu upgraded too (E3); until then it skips its nightly copy | |

**Why 08:00:** the nightly jobs run 23:30-06:30, so a morning start with a decision by 23:00 means no job has to be paused.
**Do not pick** the 18th or 19th (07:00 exports).

**Rule for the day:** from the backup until you decide to keep v3, nobody tags, edits, uploads or deletes. Going back
loses everything done after the backup. That includes phones (auto-backup), family, the album builder and other Claude sessions.

---

## Which Immich is which

As of 2026-12-24, after wbu and cwhu were upgraded. "pv3" is `pre-v3-clone` in VirtualBox on cwh: the former test clone
`immich-v3-test`, put back to its `clean v2.7.5` snapshot. It is normally switched off, and can be deleted after about a
week of trouble-free v3 (around 2026-12-31).

```
┌─────────────┬─────────────────────┬───────────────────┬────────────────────┐
│             │ wbu                 │ cwhu              │ pv3                │
│             │ REAL, LIVE          │ warm backup       │ v2.7.5, kept OFF   │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ Version     │ v3.4.3              │ v3.4.3            │ v2.7.5             │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ Runs on     │ wbu itself          │ VM on cwh         │ VM on cwh          │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ Web page    │ workbenchunix:2283  │ chatworkhorseunix │ chatworkhorse:2284 │
│             │                     │ :2283             │                    │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ Public      │ yes, see below      │ none              │ none               │
│ address     │                     │                   │                    │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ Phone app   │ same as web page    │ same as web page  │ no, the 4.0.1 app  │
│             │ or public address   │                   │ needs v3           │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ Login       │ the usual one       │ the same          │ the same           │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ Tagger      │ tag.immich          │ -                 │ -                  │
│ (on fd)     │                     │                   │                    │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ Album       │ fd.ldmathes.cc:5046 │ -                 │ -                  │
│ builder     │                     │                   │                    │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ Photo       │ fd.ldmathes.cc:5045 │ -                 │ -                  │
│ search      │                     │                   │                    │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ New photos  │ made here           │ copied from wbu   │ none, photos as of │
│ and edits   │                     │ at 04:00          │ 2026-12-23 04:00   │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ If you      │ IT'S REAL           │ lost at the next  │ only this copy     │
│ change it   │                     │ 04:00 copy        │ changes            │
├─────────────┼─────────────────────┼───────────────────┼────────────────────┤
│ SSH         │ wbu                 │ cwhu              │ pv3 (on fd)        │
└─────────────┴─────────────────────┴───────────────────┴────────────────────┘
```

To copy and paste:

    wbu web page     http://workbenchunix:2283
    wbu public       https://workbenchunix.tailb73767.ts.net
    cwhu web page    http://chatworkhorseunix:2283
    pv3 web page     http://chatworkhorse:2284

    Album builder    http://fd.ldmathes.cc:5046
    Photo search     http://fd.ldmathes.cc:5045

SSH to pv3, when it is running. On fd, `pv3` is an alias for the first line; on wbu use the second:

    ssh -p 2222 dhm@chatworkhorse
    ssh -p 2222 -i ~/.ssh/id_ed25519_cwhu dhm@chatworkhorse

Easy to mix up: `chatworkhorseunix:2283` is the warm backup, `chatworkhorse:2284` is the old v2.7.5 copy.

---

## Part A. Before the day (wbu)

**A1. Restart the album builder on fd**, so it runs the code that works on v3. On fd:

    launchctl kickstart -k gui/$(id -u)/com.dennis.album-builder

**A2. Check the disk.** The new version needs about 10 GB on `/`. Want 15 GB or more in the "Avail" column:

    df -h /

**A3. Download v3 without switching to it.** Immich keeps running on v2.7.5:

    cd ~/immich-app
    IMMICH_VERSION=v3.4.3 docker compose pull

Afterwards `/` will be near 90% full, and the health monitor mails above 85%. Expected; Part E fixes it.

**A4. Check it is still v2.7.5.** Should print `"major":2`:

    curl -s localhost:2283/api/server/version; echo

**A5. Recommended: one practice run of the backup**, on another day, between 08:00 and 23:00. Immich is down while it runs and
comes back by itself. It proves the backup works and shows how long it takes. It has never been run for real yet.

    ~/repos/scripts/WorkBenchUnix/backup_immich_pre_upgrade.sh

It must end with `DONE. Backup verified on wbu and FleetNAS`.

**A6. Make sure cwhu has the version check** (2026-12-24). Without it, the 04:00 copy loads a v3 database into v2.7.5.
On **cwhu**; the last line must print a number above 0:

    cd ~/repos/scripts && git pull
    grep -c 'Warm-sync SKIPPED' ChatWorkhorseUnix/restore_from_wbu.sh

---

## Part B. Backup (wbu, 08:00)

**B1. Stop all editing.** Close the tagger and the album builder page. Turn off photo backup on the phones.

**B2. See if the photo copy on FleetNAS is current:**

    cd ~/repos/scripts/WorkBenchUnix
    ./backup_immich_pre_upgrade.sh --check

If it reports photo differences, copy them and check again:

    ./backup_immich_images_to_fleetnas.sh
    ./backup_immich_pre_upgrade.sh --check

STOP if it still reports differences or prints `FAILED`.

**B3. Record the counts:**

    ./immich_counts.sh | tee ~/immich-before.txt

**B4. Back up and leave Immich stopped.** The health monitor and Uptime Kuma will report Immich down. Expected.

    ./backup_immich_pre_upgrade.sh --leave-stopped

It must end with `DONE` and `Immich is STOPPED, as asked`.
STOP if it says `FAILED`: it starts v2.7.5 again by itself, and nothing has been upgraded.

---

## Part C. Upgrade (wbu)

**C1. Change the version number**, keeping a copy of the old file:

    cd ~/immich-app
    cp -p .env .env.v2.7.5
    sed -i '/^IMMICH_VERSION=/s/v2.7.5/v3.4.3/' .env
    grep ^IMMICH_VERSION .env

Must print `IMMICH_VERSION=v3.4.3`.

**C2. Start v3.** It converts the database by itself. Do not interrupt it:

    docker compose up -d

**C3. Watch it come up.** Wait for `healthy` on all four, then Ctrl-C. Machine learning can take a few minutes:

    watch docker ps

**C4. Check the version.** Should print `"major":3,"minor":4,"patch":3`:

    curl -s localhost:2283/api/server/version; echo

If it does not answer after 10 minutes, look here, then go to Part F:

    docker logs --tail 40 immich_server

---

## Part D. Checks (wbu)

**D1. Counts.** No output means identical, which is what the clone gave:

    cd ~/repos/scripts/WorkBenchUnix
    ./immich_counts.sh | diff ~/immich-before.txt -

**D2. Errors in the log.** Should print nothing:

    docker logs immich_server 2>&1 | grep -E 'ERROR|FATAL'

**D3. The GPU. This is the one part the clone could not test.** First search for `beach` in Immich, in the "Context"
(smart) search. It should show beach photos. Then, straight away:

    docker logs immich_machine_learning 2>&1 | grep -A1 'providers to'
    nvidia-smi

Good: the log names `nv_tensorrt_rtx` (what v3.4.3 used on wbu) or `CUDAExecutionProvider`, and nvidia-smi shows well over 1000 MiB in use.
If it is only using the CPU, Immich still works but slowly, and it writes about 8 GB of model copies to `/`. Run
`df -h /`. If less than 5 GB is free, stop machine learning until it is sorted out:

    docker stop immich_machine_learning

**D4. Your scripts, as dry runs.** Each should finish without an error:

    cd ~/repos/scripts/Immich && python3 share_albums.py --dry-run
    ~/repos/scripts/WorkBenchUnix/person_albums.py --dry-run | tail -3

**D5. By hand, looking only, no edits yet:**

- [ ] Web page: timeline, an album, People, a video that plays
- [ ] Public address: https://workbenchunix.tailb73767.ts.net opens and logs in
- [ ] A trip map opens and shows its photos
- [ ] Phone app opens and shows photos. If not, update the app, then log out and in
- [ ] The family login sees the albums
- [ ] Album builder on fd (port 5046) loads
- [ ] Tagger opens with `tag.immich --no-save`

**D6. Decide before 23:00.** All good: Part E. Something is broken and can't be fixed today: Part F.

---

## Part E. Keep v3 (before 23:00)

From here you can edit again, and going back would lose those edits.

**E1. Turn phone backup on again**, and tell the family it is done.

**E2. Leave cwhu on v2.7.5 while wbu settles.** At 04:00 cwhu sees that the versions differ and skips the copy. It keeps
running with its last good copy from before the upgrade. Every morning both nightly emails say so:

    WorkBenchUnix nightly ... - CWHU copy skipped, Immich versions differ
    ChatWorkhorseUnix nightly ... - copy from WBU skipped, Immich versions differ

A more serious problem takes over the subject line; the skip is then still in the list at the top of the email.
**While it skips, cwhu gets no new photos or edits.** The nightly FleetNAS backups carry on. Aim for days, not weeks.

**E3. When wbu has settled, upgrade cwhu.** On **cwhu**:

    cd ~/immich-app
    cp -p .env .env.v2.7.5
    sed -i '/^IMMICH_VERSION=/s/v2.7.5/v3.4.3/' .env
    grep ^IMMICH_VERSION .env
    docker compose pull
    docker compose up -d
    curl -s localhost:2283/api/server/version; echo

Give it a minute before the last line; it should print `"major":3`. If machine learning on cwhu stays `unhealthy`, that is
the known VirtualBox problem: `sudo reboot` cwhu. The next 04:00 copy brings it up to date by itself.

The morning after, on **cwhu**:

    cd ~/.cache/cwhu-warm-sync
    tail -3 $(ls -t sync_log_* | head -1)

Should end with `Warm-sync complete`, with no `WARNING` about restore errors.

**E4. About a week after both machines are on v3**, free the space on both machines. This removes only the old program versions, not photos.
Look first, then remove. On **wbu**:

    docker images | grep immich
    docker rmi ghcr.io/immich-app/immich-server:v2.7.5
    docker rmi ghcr.io/immich-app/immich-server:v2
    docker rmi ghcr.io/immich-app/immich-machine-learning:v2.7.5-cuda
    docker rmi ghcr.io/immich-app/immich-machine-learning:v2-cuda

On **cwhu** the same, with `v2.7.5` and `v2` instead of `v2.7.5-cuda` and `v2-cuda`.
Keep the backup folder until you are sure; it is on wbu and FleetNAS.

---

## Part F. Go back to v2.7.5 (wbu)

Do this if Part D fails. Immich cannot downgrade a database, so this puts back the database folder from B4. **Everything done in Immich since B4 is
lost.** Photos uploaded since then stay on the disk, but Immich v2.7.5 won't list them. The individual steps are standard,
but this whole sequence has not been rehearsed.

**F1. Stop v3 and set its database aside** (moved, not deleted):

    cd ~/immich-app
    docker compose down
    cd /mnt/immich-data/immich
    sudo mv postgres postgres.v3
    sudo mkdir postgres

**F2. Go to the newest backup and check it.** `pwd` must show the folder from B4; the second check must print nothing:

    cd $(ls -td /mnt/immich-data/immich/pre-upgrade/v2* | head -1)
    pwd
    sha256sum -c --quiet SHA256SUMS

**F3. Put the database folder back:**

    P=/mnt/immich-data/immich/postgres
    zstdcat postgres-data.tar.zst | sudo tar -xpf - --numeric-owner -C $P
    sudo ls -ld $P

The last line must start with `drwx------` and must not be owned by root (it shows `dnsmasq`, which is right here).

**F4. Start v2.7.5:**

    cd ~/immich-app
    cp -p .env.v2.7.5 .env
    docker compose up -d
    curl -s localhost:2283/api/server/version; echo

Wait a minute before the last line. It should print `"major":2`.

**F5. Check the counts.** No output means everything is back:

    cd ~/repos/scripts/WorkBenchUnix
    ./immich_counts.sh | diff ~/immich-before.txt -

**F6. If cwhu was already upgraded**, set it back too; until then it skips its nightly copy. Its nightly copy then reloads the v2 database by itself; until
then Immich on cwhu does not work. On **cwhu**:

    cd ~/immich-app
    docker compose down
    cp -p .env.v2.7.5 .env
    docker compose pull

**F7. Leave `postgres.v3` alone** until v2.7.5 has run well for a few days. Then it can be deleted.

**If F3 or F4 fails**, there is a second way back: the full database dump `immich-dump.sql.zst` in the same folder. Stop there and
ask Claude to restore from it. Don't try things on the only copy; FleetNAS has another in `/volume1/immich/pre-upgrade/`.

---

## Good to know

- The clone test gave: identical counts, 34 seconds until healthy, all scripts working. The GPU version and phone app were not part of it.
- v3.4.3 needs no change to `docker-compose.yml`, and uses the same database image as v2.7.5.
- About 20 old one-off scripts (such as `create_albums_2024.py`, `japan_html8.py`) will not work on v3.
- Leave `pre-v3-clone` (was `immich-v3-test`) in VirtualBox, switched off, until v3 has run well for a week. Then delete it
  with all its files (about 290 GB) and remove the `pv3` alias on fd.
