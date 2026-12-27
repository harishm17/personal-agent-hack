# Security review of the approver path

Done on 20 November 2026, on the code at `818ba31`. The holes table shows what has been fixed since; the sections after it
are the record as it was found.

Every attack ran against a private copy of the app in replay mode, with no keys, so no identity check, no Senso, no database
and no store took part. "Outside" means the request carried a tunnel's header (`cf-connecting-ip` or `x-forwarded-for`).

**Nobody without her key got a cart, a signed state or a changed limit, by any route I tried
(42 requests).** The holes are at the edges: what her screen shows that the hash does not cover, two ways an outsider
can stop her (not replace her), and a signed request that stays usable after a refusal.

## Holes found

| # | Hole | Evidence | Fix proposed | Now |
|---|---|---|---|---|
| H1 | **The product name she reads is not under the hash.** The canonical pick has store, product id, variant id, product key, variant title, price, quantity, currency, but no `title`. The phone takes the title from `/api/state` (`web/phone/index.html:299`: `p.title \|\| cand.product.title`). A wrong or altered title with the same ids signs to the same fingerprint. | `GET /api/sheet/canonical` pick keys: `checks, currency, delivery, id, price_cents, product_id, product_key, quantity, quotes, store, variant_id, variant_title`. | **S**: add `"title": p["title"]` to the pick in `_canonical_obj` (`signoff/engine/state.py:584`) and "product name" to `COVERS`; the phone already prefers `p.title`. Every hash changes, so re-run the tests that pin one. | Fixed. The product name is in the signed text. `tests/engine/test_state.py` |
| H2 | **Five wrong codes from anywhere lock enrolment for everyone, including the right code.** An outsider with the tunnel address can keep her from ever enrolling. | After a reset, 5 × `POST /api/issuer/enroll {code: wrong}` from outside → 403 `bad_code`; then the **right** code from the laptop → `429 code_locked`. | **S**: make the code long (`secrets.token_hex(8)`, it travels in the link anyway) and drop the global lock; or count wrong codes per `cf-connecting-ip`. | Fixed. Wrong codes from outside no longer lock the laptop out. `tests/sign/test_takeover.py` |
| H3 | **`POST /api/issuer/persona/start` is open from outside** (not on the guard list, no signature). With Persona configured, each call makes a new inquiry and replaces the current record, so an outsider can turn a passed identity check back into "not finished" just before she signs, and gets the link to complete the new inquiry as anyone. | From outside: `POST /api/issuer/persona/start` → `200` (my copy has no Persona key, so it answered `configured: false`; the replacement is read from `persona.py:69-87`, **not run**). | **S**: refuse a new inquiry while the current one is verified, and when no key is enrolled. **M**: make it a signed request from her key. | Fixed. `tests/sign/test_approver_holes.py` |
| H4 | **A sign request that was refused is not burned.** `stale_hash` is raised before the sequence number is recorded, and `identity_not_verified` rolls it back. Whoever holds the request (the laptop does) can send it later, if the sheet is back at that hash, and the sheet is signed with nobody tapping. The content is what she signed; the moment is not hers. | Signed over `3c79cb17…`; shopper's choice changed → `409 stale_hash`; choice reverted; **the same request** → `200 applied: sign_sheet`, 3 carts. Also: the same identity-refused request sent twice → `403 identity_not_verified` both times, never `replayed_seq`. | **S**: in `verify.py` record `last_seq` before the stale check (lines 203-205), and do not roll back on `identity_not_verified`; the phone always sends a higher number. Optional: refuse an `at` older than two minutes. | **Partly fixed.** A request refused because the sheet changed is spent. One refused before anything happened (identity not checked yet, a Senso conflict, no store answered) can be sent again as it is, and is accepted if the sheet is still the same. |
| H5 | **The same limit value can have two fingerprints.** The canonical text keeps the number as typed: `16.0` from the sheet file, `16` after a signed change back to 16. | `L5.length` 16.0 → 20 → 16: hash `3ac94ba1…` before, `3c79cb17…` after, same sheet. | **S**: `float(value)` in `_number` (or format the bound with `%g` in `with_bound`). | Fixed. A number has one form in the signed text. `tests/engine/test_state.py` |
| H6 | **The armed Sign button survives a change.** First tap arms for 4 s; if the sheet changes in that window the page re-renders with the new sheet and the second tap signs the new hash (`armedUntil` is only cleared on a tap). She signs what is on screen, but has not read it. | Code read (`web/phone/index.html:399-405`), **not run** (needs a browser). | **S**: set `armedUntil = 0` and show "The sheet changed" whenever `canon.hash` changes. | Fixed. `tests/sign/test_approver_holes.py` |

## 1. A cart or a signed state without her: HOLDS

| Attempt | Request | Response | Verdict |
|---|---|---|---|
| Empty body | `POST /api/issuer/request {}` | `401 unsigned` | HOLDS |
| Payload, no signature | `{payload: sign_sheet…}` | `401 unsigned` | HOLDS |
| My own key, nothing enrolled | signed `sign_sheet` | `401 no_key` | HOLDS |
| My own key, her enrolled, my key id | signed `sign_sheet` | `401 unsigned` | HOLDS |
| My own key, her key id | signed `sign_sheet`, `key_id` hers | `401 unsigned` | HOLDS |
| Her signature, payload altered (350 → 600) | `set_limit` | `401 unsigned` | HOLDS |
| 64 zero bytes as signature; empty signature | `sign_sheet` | `401 unsigned` | HOLDS |
| Her signature, another sheet id | `sheet_id: sheet2` | `409 wrong_sheet` | HOLDS |
| Her signature over a different hash; over no hash | `sheet_hash: 000…`; none | `409 stale_hash` | HOLDS |
| Unknown action | `type: mark_signed` | `400 bad_payload` | HOLDS |
| Replay of an applied request | same `set_limit` body again | `409 replayed_seq` | HOLDS |
| Lower sequence number; a string | `seq: 5`; `seq: "999…"` | `409 replayed_seq`; `400 bad_payload` | HOLDS |
| An earlier sign request after later requests | captured body, seq below the last | `409 replayed_seq` | HOLDS |
| Signed, then a limit changed, then sent | `sign_sheet` over the old hash | `409 replayed_seq` (the limit change used a later number) | HOLDS |
| Signed, then a measurement changed | `POST /api/shopper/fact` between | `409 stale_hash` | HOLDS |
| Signed, then the ordering changed | `POST /api/shopper/pick_rule {best_reviewed}` between | `409 stale_hash` | HOLDS |
| Signed, then the shopper's choice changed | `POST /api/shopper/choose` between | `409 stale_hash` | HOLDS |
| The same request after the change is undone | as above | `200`, signed | **HOLE H4** |
| Shopper chooses past a limit | `choose` a product marked outside | `409 that product cannot be chosen: it is outside (31 <= 21.5 is false)` | HOLDS |
| Out-of-range and not-hers limits, signed by her | `value: 5000`; `L1.tub` | `400 out_of_range`; `400 not_an_issuer_limit` | HOLDS |
| A change racing the store calls | hold in `signed_picks`, re-check in `mark_signed` | unit tests pass (`test_a_sheet_that_moves_while_signing_is_not_signed`) | NOT TESTED by request (timing); code and tests read |

## 2. Taking over the approver

| Attempt | Request | Response | Verdict |
|---|---|---|---|
| Read the code from outside | `GET /api/issuer/enroll-code` with `cf-connecting-ip`, `x-forwarded-for`, `cf-ray`, empty or guessed `x-admin-token` | `403 local_only` (all five; also on the live instance) | HOLDS |
| Enrol without a code; wrong code | `POST /api/issuer/enroll` | `403 bad_code` | HOLDS |
| Second key with the right code | same code, new key | `409 already_enrolled` | HOLDS |
| Reuse the code after a reset | previous run's code | `403 bad_code` | HOLDS |
| Her old key after a reset | signed `sign_sheet` | `401 no_key` | HOLDS |
| Reset from outside | `POST /api/admin/reset` with either header | `403 local_only` | HOLDS |
| Path tricks from outside | `//api/admin/reset`, `/API/…`, `/api/%61dmin/reset`, `/api/admin/../admin/reset`, trailing slash | `404`, `404`, `403`, `403`, `403` | HOLDS |
| Shopper and admin routes from outside | `shopper/pick_rule`, `shopper/fact`, `admin/use-sheet` | `403 local_only` | HOLDS |
| Admin simulate from outside | `POST /api/admin/persona/simulate {approve}` | `403 local_only` | HOLDS |
| Sign with identity not passed | her valid `sign_sheet`, gate on | `403 identity_not_verified` | HOLDS |
| Lock her out | 5 wrong codes | right code → `429` | **HOLE H2** |
| Start an inquiry from outside | `POST /api/issuer/persona/start` | `200` | **HOLE H3** |
| Bypass the gate with a real approved inquiry | needs a Persona key | | NOT TESTED (no key on my copy by design) |

Read, not a hole: the guard trusts the proxy headers, so it holds for a tunnel that adds them
(cloudflared, ngrok) and would not for a plain port forward. From the laptop itself, reset, the code and "simulate
approve" are all open: **the laptop can replace her** (reset → enrol a new key → simulate → sign). What shows it: her
phone says "A new run started", and the seal carries a different key id. Limit changes and strikes need her key but
not the identity check; only the signature does. Her name is typed at enrolment and the seal says "(self-declared)".

## 3. What is and is not under the hash

Covered (changing any changed the hash on my copy, or is in the canonical text): sheet id; ordering id, label and
`within`; per line: need, status, fulfilment, each limit's id, operator, unit, value and who set it, struck product
keys, `picked_by`; per pick: store, product id, variant id, product key, variant title, price, quantity, currency,
each check as an expression, the store quotes, the delivery quote with its day range and need-by date; the total.
`preferences` join when the sheet has them (sheet4 has none: NOT TESTED by request; unit test present). The rating
joins only under a review ordering: the key is present for `best_reviewed`, `best_value`, `most_popular` (plus
`review_count` for `most_popular`) and absent for `cheapest`, where it plays no part. HOLDS.

**Shown at signing, not covered** (the product name, the wording of each limit, the reason for a strike and the measurements have been covered since):
- the product name (H1), on the phone and the laptop;
- the wording of each limit and the order's sentence (from the sheet file; only id, operator, unit and value are hashed);
- the identity label and the Senso verdicts (in the signature record, not in the hash);
- the reason for a strike (only the product key is hashed).

**On the laptop screen, not covered:** the product picture and page link, the return policy quote (`undo`), the
"picked because" sentence, the products that were not picked, when the page was fetched, shipping and tax (the total
is the sum of unit prices; the store's own total is compared afterwards).

## 4. What she sees against what she signs

HOLDS, with H1 and H6 as the gaps. The phone fetches the canonical text, hashes it itself, refuses to sign when its
hash differs from the server's, draws the review from that same text, and signs a message naming its own hash
(`hashNow`, line 150). On my copy `sha256(canonical) == sheet_hash` and the signed message names that hash. The
fingerprint on the seal is the first 12 hex characters of the same hash. The limit is that the page itself comes from
the same server: a server that serves a different page can show anything. NOT TESTED in a browser.

## 5. After signing

| Attempt | Response | Verdict |
|---|---|---|
| The same sign request again; a fresh one | `409 replayed_seq`; `409 already_signed` | HOLDS |
| Signed limit change; signed strike | `409 already_signed` | HOLDS |
| Measurement, ordering, choice from the laptop | `409 this sheet is signed and its carts exist; reset to start again` | HOLDS |
| Hash and carts after all of the above | unchanged, `seal.current: true` | HOLDS |
| Carts for exactly the signed picks | 3 signed picks at 3 stores → 3 carts, each store's signed total equal to the cart total, `lines_checked: true` | HOLDS (replay) |
| The store's cart differs | unit tests pass (47 in `tests/sign`: price, quantity, added and dropped lines, totals shown with both numbers) | NOT TESTED by request (replay never differs) |

A differing store cart is **shown, not blocked**. The seal stays signed and the cart
link stays, with "store total differs: signed $x, store $y".

## What this does not protect against

- **Her phone or the laptop.** Whoever holds her unlocked phone signs as her (the key cannot be copied out, but it
  can be used); whoever sits at the laptop can reset and enrol a new approver, and the identity check is a sandbox.
- **An approver who does not read.** The signature proves which sheet was approved, not that it was understood.
- **A store whose page is wrong.** The quotes are the store's own words, checked for being there, not for being
  true. A cart that differs from the signed picks is shown, not stopped.
