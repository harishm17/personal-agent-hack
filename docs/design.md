# Design

How Sign-Off decides what may be bought, and what the approver's signature covers. The code is in
`signoff/engine/rules.py`, `signoff/engine/state.py` and `signoff/sign/`. If this page and the code differ, the code is right.

## Who can change what
- **The approver** owns the limits and the strikes. Both change only through a request signed by the key on the approver's phone.
- **The shopper** owns the measurements of the home, the ordering among products that pass, and the choice between them. The
  shopper can ask for a limit to move; an ask is a record and changes nothing.
- **The agent** can look things up and record an ask. It has no tool that changes a limit, lifts a strike or makes a cart.

## Rules decided in code, never by a model
- A figure counts only if its quote is found in the store's own text at the stated offsets.
- Every comparison is made in code, in the limit's own unit. A figure whose unit is missing or different is "unclear". A page
  that never gives the figure is "not stated". Neither passes.
- When a page gives several values for a figure, each one is tested. For a spread ("5 to 5.5 in") both ends must pass. For a
  range the user can set, the setting that best meets the limit is tested.
- When the two readers report different values for a figure, the product is unclear.
- The pick is the first product, in the sheet's ordering, among those that pass every limit and are not struck, unless the
  shopper chose another product that passes. The orderings are: cheapest, cheapest that states a delivery time, best reviewed,
  best value (cheapest within 0.3 stars of the best rated) and most popular.
- A preference is shown beside a product and never changes whether it passes.
- A strike removes the product, not one listing of it, so it cannot come back under another variant.
- In live mode a cart is created only after a valid signature over the current sheet. `signoff/store/ucp.py` holds the list of
  store calls the client may make, and no checkout call is on it.

## The signed text
`GET /api/sheet/canonical` returns the exact text that is signed: JSON with sorted keys and no spaces, in which a number has
one form (16 and 16.0 are both written 16). It holds:
- each limit, with its name, wording, value, unit and who set it;
- the measurements, and whether each was confirmed;
- the strikes and their reasons;
- each pick's product name, variant, quantity, price and currency, the sums that were checked, and the store's quotes for the
  figures and the delivery time;
- the ordering and the total.

The fingerprint is the SHA-256 of that text. The short code on the laptop, the phone and `/seal/` is its first twelve
hexadecimal characters, in groups of four. The phone fetches the text, computes the fingerprint itself, draws the review from the
same text, and refuses to sign when its fingerprint differs from the server's.

`_canonical_obj` in `signoff/engine/state.py` builds the text, and `COVERS` beside it is the list shown to people. Change both
together.

## A signed request
The phone's browser makes an ECDSA P-256 key pair. The private key cannot be exported and stays in that browser's storage.
Browsers allow this only on https or on localhost.

`POST /api/issuer/request` takes `{payload, sig, key_id}`:
- `payload` is a JSON string with `type`, `sheet_id`, `seq`, and what the type needs. The types are `set_limit`, `strike`,
  `unstrike`, `sign_sheet`, `decline_ask` and `persona_start`.
- `sig` is the signature (raw r||s, base64url) over the UTF-8 bytes of `payload`.

| Refusal | Meaning |
|---|---|
| `unsigned` | No signature, or not one made by the enrolled key |
| `no_key` | No approver is enrolled on this server |
| `bad_payload` | Signed, but not a request the server knows |
| `replayed_seq` | The sequence number is not higher than the last one |
| `wrong_sheet` | The request is for another sheet |
| `measurements_not_confirmed` | The shopper has not confirmed every measurement |
| `stale_hash` | The sheet changed after it was shown |

A request is spent once its signature and number hold, whether it is then accepted or refused. The exception is a sign request that
is refused before anything is signed for a reason that can clear by itself, such as an identity check that is not finished: it can
be sent again as it is. Requests leave a receipt in a hash-chained log. [approver-review.md](approver-review.md) records how this
path was attacked and what it does not protect against.

`scripts/signer.py` makes the same signed requests from the command line, for testing without a phone.

## Running it live
Live mode needs the keys in `.env.example` and a public https address, because the stores fetch the agent's profile from
`PUBLIC_URL/profile/agent-v1.json` and the approver's phone needs https. A tunnel is enough:
```bash
cloudflared tunnel --url http://127.0.0.1:8800
```
Put the address it prints in `.env` as `PUBLIC_URL` and start the app again, without `SIGNOFF_MODE=replay`.

A request that arrives through a tunnel cannot reset the app, act as the shopper or read the enrolment code. The app knows a tunnel by
the headers it adds (`cf-connecting-ip`, `x-forwarded-for`), so do not expose the port through a plain port forward. Setting
`SIGNOFF_ADMIN_TOKEN` lets your own scripts through with the `X-Admin-Token` header.

## Notes on the services (as seen in November 2026)
- A store publishes its MCP endpoint in `/.well-known/ucp`. Stores cache the agent's profile, so a changed profile needs a new file name.
- Prices are in cents, and the reply to `create_cart` has the cart at the top level.
- Senso gave no verdict on claims about another brand, so it judges only the sheet's own sentences. The stores' sentences are checked by
  finding the quote in code. Its verdicts were steadier with sentences that begin "Our order requires".
- Senso can answer 202 "queued" when busy; the result is then read from `/org/evals/runs/{id}`.
- Exa returned an empty title for some pages.
