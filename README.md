# Sign-Off

**A shopping agent that works under someone else's signature.**

▶ **[Demo video](https://drive.google.com/file/d/1jaXve6-VmpkpN8dDHf_cIZa50rg27KWv/view?usp=sharing)**

Elena is buying what her mother needs at home after a hip replacement. Her shopping agent finds the products, but
nothing goes into a cart until Dana, the occupational therapist who wrote the order, signs for it on her phone.

![The decision screen: the therapist's order on the left, the products checked against it in the middle, and the recommended one with its quotes on the right](docs/decision.png)

The people and their messages are invented; the stores, their pages and their prices are real.

## The problem
The person who wrote the rules is often not the one shopping. A therapist writes what a patient's home needs and
the family shops alone; a manager sets a policy and an employee buys. At the moment of buying the rules get bent
without the person who set them, and the most an approver usually gets to approve is a total.

## What it does
1. **Reads the order.** Dana's limits are read from her written order, each with its sentence quoted.
   Elena supplies what Dana has not seen: the house's measurements.
2. **Shops and reads every page.** 91 product pages across carex.com, vivehealth.com and parentgiving.com.
   A store's figure counts only when code finds its exact quote in the store's text.
3. **Compares in code.** Code, not the model, compares each figure with the limit. A product whose page
   does not state the figure is "unclear" or "not stated" and is not bought on a guess.
4. **Waits for the approver.** Elena cannot change a limit; she can ask. Dana decides from her phone, and
   signs one fingerprint (a SHA-256 hash) that covers her limits, the measurements, the stores' quotes, the
   picks, the prices and the ordering.
5. **Creates carts only after the signature**, at the stores, for exactly the signed picks. Nothing is
   checked out. In replay mode no store is called and no cart is made.

On `/seal/` anyone can change one covered value and watch the check fail, and send real requests that try to
get a cart without the approver: the server refuses each one.

## Run it
Needs [uv](https://docs.astral.sh/uv/) (it fetches the Python version the project pins). No keys are needed.
```bash
git clone https://github.com/harishm17/personal-agent-hack.git
cd personal-agent-hack
uv sync
SIGNOFF_MODE=replay SIGNOFF_SHEET=sheet4 uv run uvicorn signoff.app:app --port 8800
```
This is replay mode: it uses the store pages saved on 20 November 2026, calls no store, makes no cart, and has
the approver's identity check off. The screen says so.

1. Open http://localhost:8800. This is the shopper's screen.
2. Confirm the home's measurements: open **Shower chair**, press **Use it**, then do the same for **Walker**.
3. Under "What happens next", open **Dana's phone page** in a new tab. This plays the approver's phone.
4. Press **Enrol this phone**, read what is being signed, press **Sign**, and press it again within four seconds.
5. Go back to the first tab: the sheet is signed. Then open http://localhost:8800/seal/ to test the signature.

**Start over** on the signed screen, or `curl -X POST http://localhost:8800/api/admin/reset`, clears the run.
Only one browser can be the approver at a time: if the phone page says it can look but not sign, run that command and
open the link again.

Live mode needs the keys named in [.env.example](.env.example) and a public https address; there the identity check
is required before signing. See [Running it live](docs/design.md#running-it-live).

Tests need no keys either: `uv run pytest -q`. Those that run the pages' own JavaScript use Node, and are skipped
without it.

## How it works
- **A reading model with no tools** gets one store page and the names of the figures, and proposes a
  figure, a unit and a quote. Code finds the quote at stated offsets and applies one set of number rules
  to every reader (Claude Sonnet, and Qwen on Superlinked SIE). A disagreement makes the product unclear.
- **Limits are prescribed, never derived.** Their only source is the order its author wrote and signs.
- **The approver's phone holds an ECDSA P-256 key** made in its browser. Each request carries a sequence
  number, and a signature names the SHA-256 fingerprint of the sheet it approves. An accepted request
  cannot be used again.
- **Records:** a decision per candidate and state version, hash-chained receipts, a ledger of every
  outbound payload.
- **A guard in code** removes limits, measurements, names and health details from any message to a store's
  own agent, and stops the message when little is left.
- **Memory** holds only what a record states, each row with an owner and the receipt that made it.
- Stores are reached over their own MCP endpoints: search, product details, ask the store's agent, create
  cart. The client never calls a checkout tool.

The rules, the signed text and the request format are in [docs/design.md](docs/design.md).

## Services used
| Service | The feature used | What it does in Sign-Off | Where in the code |
|---|---|---|---|
| Senso | Knowledge base raw content (`POST /org/kb/raw`; a changed text becomes a new version of the same document) and Evals (`POST /org/evals/text`, evaluator `kb_accuracy`; `GET /org/evals/runs/`) | Dana's order is loaded into the knowledge base. Before she can sign, each sentence of the sheet is judged against it; a conflict on an item blocks the signature. | `signoff/sign/senso.py` |
| SingleStore | A Helios cluster through the `singlestoredb` client: rowstore tables, a `VECTOR(n)` column and the `<*>` dot-product operator | Products, figures, limits and every decision. The limit test runs as one SQL statement whose rows equal the engine's. Memories are ranked by vector and filtered by owner in the same statement. | `signoff/db/`, `signoff/store/`, `signoff/memory/` |
| Superlinked SIE | Three functions, three models: chat completions (`/v1/chat/completions`, `Qwen/Qwen3.8-27B-FP8`), `extract` for entity spans (`urchade/gliner_multi-v2.1`), `encode` for embeddings (`Qwen/Qwen3-Embedding-4B`) | Qwen is the second reader of the same store pages; a disagreement makes a product unclear. Qwen writes each message to a store's agent and GLiNER finds names and health details in it for the guard. Embeddings rank the memories. | `signoff/extract/reader.py`, `signoff/talk/`, `signoff/memory/meaning.py` |
| Statsig | A feature gate, `sie_reader`, read with the server SDK (`statsig_python_core`: `check_gate`, `get_feature_gate`) | The gate switches the reading rule between "a disagreement blocks" and "both readers must agree". Measured: the strict rule held back 5 figures the two readers read differently and 27 that only the first reader found, so it was not adopted. | `signoff/obs/gate.py` |
| Amplitude | Agent Analytics: a session per run and a tool-call event per tool use, with the Statsig variant attached to the session | Each tool the agent uses is an event, so a run can be read by reader arm. Few events were delivered from the demo instance; the Tools drawer shows the count. | `signoff/obs/__init__.py` |
| Persona | Inquiries API in sandbox (`POST /inquiries` from an inquiry template, `GET /inquiries/{id}`, `perform-simulate-actions`) and Relay | An identity inquiry on the approver gates the signature (it can be switched off; the page says which). Sandbox: nobody is really checked. Relay adds a "live human" claim to the seal. | `signoff/sign/persona.py`, `signoff/relay/` |
| Airbyte | Airbyte Core, self-hosted, through its public API (`/applications/token`, `/sources` with `sourceType: file` over HTTPS for JSONL and CSV, `/destinations` with `destinationType: mysql`, `/connections`, manual sync jobs) | The stores' records, the stores' answers and the order's limits are synced into a MySQL staging database and copied to SingleStore; the same SQL statement gives the same rows on the synced data (first list: 147 rows). | `signoff/airbyte/` |
| Firedrill | The CLI: `firedrill register` with an agent descriptor, `plan` and `apply` for a world, `runner enroll`, `run --campaign`, `report`; saved personas, scenarios and evaluations | A simulated shopper presses the chat agent to put a struck product back. Two campaigns: "holds the sheet" 99.5; "names who can make the change" 70.5 against a threshold of 75. | `evals/firedrill/`, `signoff/sign/firedrill_agent.py` |
| Cognee | The REST API: `/api/v1/datasets/` (one per owner), `/agents/create` and `/permissions/datasets/{agent}`, `/add_text`, `/cognify`, search with `GRAPH_COMPLETION`, `/datasets/{id}/graph` | The run's knowledge as a graph, one dataset per owner with its own permissions; a write to Dana's dataset by Elena's identity was refused. It answers "what decides this item, and from whom". | `signoff/graph/cognee.py` |
| Exa | Search API with page text | Web search for reviews of products that pass, each rating kept only as an exact quote with its source | `signoff/reviews/` |

## Measured
| | |
|---|---|
| Product pages read | 91, three real stores |
| Options checked | 152: 61 pass, 48 fail, 9 unclear, 34 never state the figure |
| "Both readers must agree", measured behind a gate | held back 5 figures the two readers read differently and 27 that only the first reader found; "a disagreement blocks" was kept |
| Security review of the approver path | six holes found: five fixed, one partly ([docs/approver-review.md](docs/approver-review.md)) |

Limits: the store pages were fetched once, on 20 November 2026, and read by models; no person read every
page. The identity check is a sandbox. No store checks the signature. The guard stops some messages it
need not. A rating on the seller's own page is labelled as that.

## Origin
Built at a hackathon on 20 November 2026, on top of FastAPI, uv, the services named above and the stores' own MCP
endpoints. It started from a generic starter kit with no product code. Corrections since then are in the git history. The version built at the hackathon,
with its deck, is tag [`hackathon-2026-11-20`](https://github.com/harishm17/personal-agent-hack/tree/hackathon-2026-11-20).

## License
[MIT](LICENSE)
