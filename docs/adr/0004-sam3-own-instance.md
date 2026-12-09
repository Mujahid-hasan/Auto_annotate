# SAM3 From Our Own 8091 Instance

**Status:** accepted · decided by the owner on 2026-12-09

## Context

The experiment's SAM3 stages (`tighten`, `find_all`) need `POST /api/sam` and
`POST /api/find_all` from the vehicledet web app. During discovery the only
running copy was the owner's dashboard on `192.168.55.23:8090`, run by miraz from
`/home/miraz/ai-research` - a shared service whose sessions, GPU and files are
not ours. A second copy of the same app code now runs as our own deployment,
`/home/muja/sam3-ours` on `192.168.55.23:8091` (user muja, GPU `cuda:0`), with
its own models, data and state.

## Decision

The experiment sources SAM3 from our own instance at
`http://192.168.55.23:8091`. The 8090 dashboard is not used, edited or restarted
by this experiment; it stays documented in `docs/experiments/services.md` §1 as
discovery history.

## Consequences

- Our calls cannot disturb another user's annotation session, and nobody
  else's calls disturb ours: sessions, journals and generation locks live under
  `/home/muja/sam3-ours`.
- The contract is the same app code, so the documented 8090 route semantics
  carry over; the 8091 specifics are recorded in `services.md` §1b.
- The instance holds only what we put in its generations - currently the
  two-frame `bobcat/ours_v1` smoke set. There is no upload route, so frames must
  already be on the server; tightening a gold frame is blocked until the owner
  adds gold frames to a generation or an upload route.
- The GPU is pinned to physical 0-2 (`cuda:0`), separate from the 8090 process
  on GPUs 3-5; we never touch GPU 3-5 or `/home/miraz`.
- The service is ours to keep running (`start.sh` / `stop.sh`).
