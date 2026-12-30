#!/usr/bin/env python3
"""Rewrite old name spellings in existing descriptions so they match Immich's people names.

DRY RUN by default: prints counts and before/after samples, writes nothing to Immich.
--apply performs the PUTs. Each change is re-checked against the live description first
(skipped if it changed since the scan) and logged to the same save log the viewer uses,
so `immich_undo.py` can undo it.

Rules are applied in order, whole-word, case-sensitive. Edit RULES to suit.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import immich_viewer as v  # noqa: E402  (reuses its session, put_description and log_save)

RULES = [
    # typos confirmed by the user 2026-12-18 (from the typos review)
    (r"\bGarvy\b", "Garvey"), (r"\bOllivia\b", "Olivia"), (r"\bPeppe\b", "Pepe"),
    (r"\bMicheal\b", "Michael"), (r"\bWiliiam\b", "William"), (r"\bStehen\b", "Stephen"),
    (r"\bSareah\b", "Sarah"), (r"\bVick?ie\b|\bViki\b", "Vicki"), (r"\bMcLeaf\b", "McCleaf"),
    (r"\bRoberty\b", "Robert"), (r"\bRicard\b", "Richard"), (r"\bMarha\b", "Martha"), (r"\bBower's\b", "Bowers'"),
    # redundant short label with a typo'd capital I, directly before the matching full name: drop the label
    (r"\bB[Ii]lly\s+(?=William(?: \(Billy\))? Ray Mathes II)", ""),
    (r"\bB[Ii]ll\s+(?=William(?: \(Bill\))? Ray Mathes\b)", ""),
    (r"(?i)\bBilly\s+Wil+i?a?m\s+Ray\s+Mathes(?:\s+II)?\b", "William (Billy) Ray Mathes II"),
    (r"(?i)\bBill\s+Wil+i?a?m\s+Ray\s+Mathes(?:\s+Sr)?\b(?!\s+II\b)", "William (Bill) Ray Mathes"),
    (r"\bWilliam Ray Mathes II(?=[A-Z])", "William (Billy) Ray Mathes II "),
    (r"\bBilly\s+William\s+Ray\s+Sr\b", "William (Bill) Ray Mathes"),
    (r"\bBilly\s+William\s+Ray\s+II\b", "William (Billy) Ray Mathes II"),
    (r"\bBill\s+William\s+Ray\s+Sr\b", "William (Bill) Ray Mathes"),
    (r"\bWilliam\s+Ray\s+Mathe\s+II\b", "William (Billy) Ray Mathes II"),
    (r"\bWilliam\s+(?:Ray\s+)?Mathes\s+II\b", "William (Billy) Ray Mathes II"),
    (r"\bWilliam\s+(?:Ray\s+)?Mathes\s+Sr\b", "William (Bill) Ray Mathes"),
    (r"\bBilly\s+Mathes\b", "William (Billy) Ray Mathes II"),
    (r"\bBill\s+Mathes\b", "William (Bill) Ray Mathes"),
    # "(Bill) ... II" mixes father and son; II is the son, Billy (user 2026-12-22). The rule above used to
    # write it by leaving a trailing II behind.
    (r"\bWilliam \(Bill\) Ray Mathes II\b", "William (Billy) Ray Mathes II"),
    # the father: one written form, his Immich name, no "Sr" (user 2026-12-22)
    (r"\bWilliam \(Bill\) Ray Mathes,?\s+Sr\b\.?", "William (Bill) Ray Mathes"),
    # the same full name twice in a row collapses to one
    (r"(William \((?:Bill|Billy)\) Ray Mathes(?: II)?)(?:\s+\1\b)+", r"\1"),
    # trailing short label repeating the name just written
    (r"(William \(Billy\) Ray Mathes II)\s+Billy\b", r"\1"),
    (r"(William \(Bill\) Ray Mathes)\s+Bill\b", r"\1"),
    (r"\bWilliam\s+Ray\s+Mathes\s+Bill\b", "William (Bill) Ray Mathes"),
    (r"(?i)\b(?:Bill|William|Willaim)\s+burns\b", "William (Bill) Burns"),
    (r"\bBIlly\s+Keefer\b", "Billy Keefer"),
    (r"\bJoquain\b", "Joaquim"),
    # Martha's mother is Rebekah Sirkis, not the later Rebecca (user 2026-12-22); "Sirkus" was a typo.
    # Different person from Bekah too. Plain "Rebecca" is left alone.
    (r"\bRebecca\s+Sirk[iu]s\b", "Rebekah Sirkis"),
    # there is no Laura or Lauren Sirkis: both are Laurel (user 2026-12-22; the filenames say Laurel)
    (r"\bLaur(?:a|en)\s+Sirkis\b", "Laurel Sirkis"),
    # Betty: one written form, "Betty Jean Manning Mathes" (user 2026-12-22; Immich person renamed to match)
    (r"(?i)\bBetty\s+Jean\s+(?:Mathes|Manning)\b(?!\s+Mathes\b)", "Betty Jean Manning Mathes"),
    # Esther: one written form, her Immich name (user 2026-12-22). Bare "Esther" (e.g. "made by Esther",
    # "Mary Esther") and "Grandma Zimmerman" / "Zimmermans" (her parents) are left alone.
    (r"\bEsther\s+(?:E\.?\s+)?(?:Zimmerman\s+Manning|Manning\s+Zimmerman)\b", "Esther Zimmerman Manning"),
    (r"\bEsther\s+(?:Zimmerman|Manning)\b(?!\s+(?:Manning|Zimmerman)\b)", "Esther Zimmerman Manning"),
    # bare "Esther" / "Grandma Esther" is her too (user 2026-12-22), except "Mary Esther", "made by Esther"
    # (not in the photo) and "Zimmermans - Esther mother and father" (her parents)
    (r"(?:\bGrandma\s+)?(?<!Mary )(?<!made by )(?<!Zimmermans - )\bEsther\b(?!\s+(?:Zimmerman|Manning|mother)\b)", "Esther Zimmerman Manning"),
]
SEARCH_TERMS = ["Ben", "Amy", "Hodge", "Jerry", "Betty", "Dustin", "Bryant", "Michael", "Robbie", "Lindsey", "Carol", "Amos", "Ricard", "Garvy", "Ollivia", "Peppe", "Micheal", "Wiliiam", "Stehen", "Sareah", "Vickie", "Viki", "McLeaf", "Roberty", "Marha", "Bower's", "Sarah", "Tim", "Janet", "Janice", "Helen", "Bill", "Billy", "William", "Wiliam", "Willian", "Willaim", "Mathes", "Burns", "Joquain", "Richard", "Martha", "Chris", "Sirkis", "Sirkus", "Esther"]


# Short names -> Immich's full name (confirmed by the user 2026-12-18).
SHORT_RULES = [
    # Hodge is Graeme (Graeme Hodge); Immich's person is just "Graeme"
    (r"\bGraeme\s+Hodge\b|\bHodge\s+Graeme\b|\bHodge\b", "Graeme"),
    (r"(?i)\bJerry\b(?!\s+(?:Lee|Stambaugh|Freedman)\b)(?!')", "Jerry Lee"),
    (r"(?i)\bBetty\s+Jean\b(?!\s+(?:Mathes|Manning)\b)(?!')", "Betty Jean Manning Mathes"),
    (r"\bBetty\b(?!\s+Jean)(?!')", "Betty Jean Manning Mathes"),
    (r"(?i)\bDustin\b(?!\s+Mathes\b)", "Dustin Mathes"),
    (r"(?i)\bBryant\b(?!\s+Mathes\b)", "Bryant Mathes"),
    (r"(?i)\bLindsey\b(?!\s+Stambaugh\b)", "Lindsey Stambaugh"),
    (r"(?i)\bCarol\s+Ann\b(?!\s+Bowers\b)", "Carol Ann Bowers"),
    (r"\bAmos\b(?!\s+Mathes\b)", "Amos Mathes"),
    (r"\bJanice\s+Janis\b", "Janice"),                  # Janis = the same Janice, mis-spelled
    (r"(?i)\bsarah\b(?!\s+joy\b)", "Sarah Joy"),
    (r"(?<!Aunt )\b[Jj]anet\b(?!\s+McCleaf)", "Aunt Janet"),
    # her real name is Janis Heath (user 2026-12-30; Immich person renamed to match)
    (r"\b(?:Aunt\s+)?Janice(?:\s+Heath)?\b|(?<!Aunt )\bJanis\s+Heath\b", "Aunt Janis Heath"),
    (r"\bHelen\b(?!\s+Bowers)", "Helen Bowers"),
    # Richard / Martha / Chris -> the full Immich names (user renamed them 2026-12-19).
    # Martha Swartz is a different, one-off Martha; "Chris Mathes" etc. already full.
    (r"\bRichard\b(?!\s+Jacobs\b)(?!')", "Richard Jacobs"),
    (r"\bMartha\b(?!\s+(?:Jacobs|Swartz)\b)(?!')", "Martha Jacobs"),
    (r"\bChris\b(?!\s+Mathes\b)(?!')", "Chris Mathes"),
]


HOLD_JANICE = False


def rewrite(text, date=""):
    for pat, rep in RULES:
        text = re.sub(pat, rep, text)
    for pat, rep in SHORT_RULES:
        if "Jani" in rep and HOLD_JANICE:
            continue
        text = re.sub(pat, rep, text)
    text = re.sub(r"(Sarah Joy)(?:\s+Sarah Joy)+", r"\1", text)
    text = re.sub(r"\bGraeme(?:\s+Graeme)+\b", "Graeme", text)
    # nephews Michael / Robbie: only in the old photos (a later Michael or Robbie may be someone else)
    if date and date < "2005-01-01":
        text = re.sub(r"(?i)\bMichael\b(?!\s+(?:Mathes|Gardner)\b)", "Michael Mathes", text)
        text = re.sub(r"(?i)\bRobbie\b(?!\s+Mathes\b)", "Robbie Mathes", text)
    # Ben: Ben Breech in the 1998 photos, Ben Gayman later (Immich recognition agrees)
    if date:
        text = re.sub(r"(?i)\bBen\b(?!\s+(?:Gayman|Breech)\b)", "Ben Breech" if date < "2005-01-01" else "Ben Gayman", text)
        # Amy: Amy Diehl from 1996 on; older "amy" photos are a child Amy / Amy Yates, left alone
        if date >= "1996-01-01":
            text = re.sub(r"(?i)\bAmy\b(?!\s+(?:Diehl|Beth|Yates)\b)", "Amy Diehl", text)
    # Tim: Tim R before 2010, Tim McCausland from 2010 on (user's rule)
    if date:
        who = "Tim R" if date < "2010-01-01" else "Tim McCausland"
        text = re.sub(r"\bTim\b(?!\s+(?:R\b|McCausland))", who, text)
    return text


def find_candidates():
    found = {}
    for term in SEARCH_TERMS:
        page = 1
        while page:
            r = v.S.post(f"{v.BASE}/search/metadata", json={"description": term, "visibility": "timeline", "withExif": True, "size": 500,
                                                           "page": page}, timeout=60)
            r.raise_for_status()
            a = r.json()["assets"]
            for it in a["items"]:
                found[it["id"]] = it
            page = int(a["nextPage"]) if a.get("nextPage") else 0
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="really write (default: dry run)")
    ap.add_argument("--hold-janice", action="store_true", help="skip the Janice rule (until Immich is renamed)")
    ap.add_argument("--samples", type=int, default=12)
    args = ap.parse_args()

    global HOLD_JANICE
    HOLD_JANICE = args.hold_janice
    items = find_candidates()
    changes = []
    for aid, it in items.items():
        old = v.description(it)
        new = rewrite(old, it.get("fileCreatedAt", "")[:10])
        if new != old:
            changes.append((aid, it.get("originalFileName", ""), old, new))
    print(f"{len(items)} photos matched a search term; {len(changes)} would change.")
    for aid, fn, old, new in changes[:args.samples]:
        print(f"  {fn}\n    - {old}\n    + {new}")
    left = re.compile(r"(?<!\()\bBilly?\b(?!\)| Keefer)|\bWilliam\b(?! \()")
    leftovers = [rewrite(v.description(it), it.get("fileCreatedAt", "")[:10]) for it in items.values() if left.search(rewrite(v.description(it), it.get("fileCreatedAt", "")[:10]))]
    print(f"\n{len(leftovers)} still mention Bill/Billy/William after the rules (left alone), e.g.:")
    for t in leftovers[:8]:
        print("   ", t)
    if not args.apply:
        print("\nDry run: nothing written. Re-run with --apply to write.")
        return
    done = skipped = 0
    for aid, fn, old, new in changes:
        cur = v.description(v.get(f"/assets/{aid}").json())
        if cur != old:
            skipped += 1
            print(f"skip {fn}: changed since scan")
            continue
        v.put_description(aid, new)
        v.log_save(aid, fn, old, new)
        done += 1
    print(f"wrote {done}, skipped {skipped}. Undo with immich_undo.py.")


if __name__ == "__main__":
    main()
