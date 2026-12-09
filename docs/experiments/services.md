# External services - discovered contracts

Discovery date: 2026-12-09, on branch `feat/whole-frame-auto-annotation`.
Every value below is copied from source code, a config file, a running process, or a
real HTTP response. Nothing is guessed. Where a service could not be reached, the
entry says **PENDING** and names the blocker instead of filling in a plausible value.

Method:

- 8090 dashboard: live HTTP probes from this Windows machine (`curl.exe`), its served
  frontend (`/` and `/static/vd-app.js`), and its server source read over read-only SSH
  (`ssh 192.168.55.23`, user `muja`; app runs as `miraz` from `/home/miraz/ai-research`).
- SAM3 8091 instance (ours): live HTTP probes from this Windows machine
  (`curl.exe`) and its README read over read-only SSH (`ssh 192.168.55.23`, user
  `muja`; `/home/muja/sam3-ours`).
- Detector: the old 9090 ML backend was searched for on this machine (code, the
  Label Studio registration database read-only) and probed (down, §2 history);
  our replacement service was probed live on `192.168.55.23:8092`
  (`GET /health`, `POST /detect` with a real gold-frame tile).
- VLM: the existing call path in `scripts/annotation/vlm.py`, the repo config/docs, and
  a live HTTP probe.

> 8090 is the owner's service. It was only read and called; nothing was edited,
> restarted or stopped, and no box was kept or written. The one state change was
> opening a generation for the discovery session (`POST /api/open`,
> `telehandler/RB3`) so that SAM calls had a frame to work on.

## Summary

| Service | Role in the experiment | Base URL | State at discovery |
|---|---|---|---|
| Detector (YOLO11l, ours) | `detect` stage (Task 2.2) | `http://192.168.55.23:8092` | **UP** - verified live |
| SAM3 (ours) | `tighten` + `find_all` stages (Task 2.3) | `http://192.168.55.23:8091` | **UP** - verified live; holds no gold frame (§1b) |
| VLM (Qwen3-VL) | `verify` stage / A0 control (Task 2.4) | `http://192.168.55.23:9013/v1/chat/completions` | **DOWN** - connection failed |

§1 documents the 8090 dashboard discovery (miraz's service) and is kept as history:
the experiment's SAM3 target is our own instance on 8091 (§1b, ADR
`docs/adr/0004-sam3-own-instance.md`).

---

## 1. SAM3 dashboard - port 8090

**Purpose:** the owner's vehicle-detector web app. For this experiment it provides
SAM3 box tightening (`POST /api/sam`) and SAM3 concept search (`POST /api/find_all`).

**Where the code lives:** host `192.168.55.23` (`megabeast`), user `miraz`,
`/home/miraz/ai-research`, package `src/vehicledet/`. The web app is
`src/vehicledet/web/annotate_server.py` (Flask; the live response header says
`Server: Werkzeug/3.1.8 Python/3.12.3` and `GET /openapi.json` returns `404`, so
the route table was read from the source). Source read at git HEAD
`fecf0e3441438f83ab389db5490fdd1bcab1d377` (2026-12-09 20:06:42 +1100); the working
tree was dirty (`M models/detectors/chain.json` plus untracked classifier runs) and
the running process's exact commit was not verified, so **line numbers are from that
HEAD and drift - function names are the stable reference**. SAM weights:
`/home/miraz/ai-research/models/sam/sam3.pt` (from the live `GET /api/models`).

**Base URL:** `http://192.168.55.23:8090`.
Established by: the plan's service table
(`docs/superpowers/plans/2026-12-09-whole-frame-auto-annotation-experiment.md:27-34`)
and a live `GET /` returning `HTTP 200` (dated 2026-12-09).

**Identity - required on every `/api` call:** send the header
`X-Annotator: <name>` (the server also accepts `?u=<name>`). Names are 1-32 chars,
the first alphanumeric, then letters, digits, space, `.`, `_`, `-`. Source:
`_user()` in `annotate_server.py:261-266`; the frontend sends it at
`static/vd-app.js:232`
(`headers: {'Content-Type': 'application/json', 'X-Annotator': user()}`).

Without it (headers trimmed):

```
$ curl.exe -s -i http://192.168.55.23:8090/api/state
HTTP/1.1 401 UNAUTHORIZED
Content-Type: application/json

{"error":"tell the server who you are (name: letters, digits, space . _ -, up to 32)"}
```

**Frame addressing:** `POST /api/sam` and `POST /api/find_all` work on a frame the
server already has open, named either by the annotate session's
`image_idx` + `image_key` (from `GET /api/state`) or by a check reference
`check: {focus, k, fk}`. The server verifies both against its current position and
refuses with `409` if they moved (`_check_stamp`, `annotate_server.py:539-556`;
`_frame_ref`, `:1829-1850`). No image-upload call appears in the served frontend, so
a local file cannot be sent through the routes documented here - the smoke calls
below used the server's own `telehandler/RB3` frames, including the frame named
`20260907_010840__3391786.jpg`, which is also one of the gold-set frame names.
Mapping a local gold image to a server frame is an open question for Task 2.3 - see
"Local image -> server frame" below.

### Local image -> server frame (Task 2.3)

`tighten(image_path, box, cls)` / `find_all(image_path, concept)` as written in the
plan cannot be implemented against these routes: the server has no upload route and
addresses only frames it already holds. What was established read-only:

- The frame named `20260907_010840__3391786.jpg` (a gold-set frame) is on the
  server. The local file
  under `Datasets/telehandler_all_all_20261107_122637/.../p46_c37_2026-09-07_2026-09-09/`
  is 15224x5583 (PIL); `GET /api/frames` lists
  `{"i":17494,...,"n":3,"name":"20260907_010840__3391786.jpg"}`; and
  `GET /api/check/frame?focus=telehandler&k=<box key>` returned `fk: "dc4a8cad39f6"`,
  `w: 15224`, `h: 5583`, `g: "RB3"`.
- How the find_all smoke call above addressed it, exactly:
  1. `GET /api/check/checks?focus=telehandler&src=inf` returned 7 box keys (the
     check queue in this session), one of them
     `inf|telehandler|RB3|p46_c37_..._3391786.jpg.json|4444.00,2477.00,4524.00,2567.00#0`;
  2. `GET /api/check/frame?focus=telehandler&k=<url-encoded key>` resolved that key
     to its frame (`fk`, `w`, `h`, boxes);
  3. `POST /api/find_all` with `check: {focus, k, fk}`.

- What that proves: basename and dimensions match for this frame, and a check
  reference addresses it without touching the session.
- What it does not prove: a general mapping. `/api/frames` rows carry `i` and
  `name` but no frame key; no route resolves a basename to `image_key`; the check
  listing exposed 7 keys only (with `src=inf`); and a frame with no boxes has no
  `k` from which to build a check reference.

Consequence: Task 2.3 is **partially blocked**. The owner must decide between:

1. the client takes a server frame reference (`image_idx` + `image_key`, or
   `check: {focus, k, fk}`) instead of a local path - simplest, no writes;
2. the client maps basename -> `/api/frames` row and navigates the session
   (`POST /api/nav {image: i}`) to obtain `image_key` - mutates session position
   and takes a frame lease (not tested);
3. the owner adds an upload/inference route for local files - nothing like it
   exists in the route table today.

The generation/class the runner should use (here `telehandler/RB3`) is also an owner
choice.

### Endpoints

| Method | Path | Request | Response (shape) | Timeout | Source |
|---|---|---|---|---|---|
| GET | `/api/models` | - | `sam{enabled,ready,family,weights,path,device}`, `concept{...}`, `hint{...}`, `gpus[]` | rec. 5 s connect / 15 s read | `annotate_server.py:2064` |
| GET | `/api/state` | - | current frame: `image_idx`, `image_key`, `image_name`, `src_w`, `src_h`, `find_all`, `find_conf`, `find_floor`, `sam{...}` | rec. 5 s connect / 15 s read | `annotate_server.py:1712` |
| POST | `/api/sam` | `{image_idx, image_key, points, box, window}` or `{check:{focus,k,fk}, points, box, window}` | `{masks:[{box, area, hint, polygons}], window, cached, encode_ms, decode_ms, total_ms, grew, model}` | rec. 5 s connect / 30 s read; observed handler 1664.8 ms cold, 79.2 ms cached | `annotate_server.py:1851` |
| POST | `/api/find_all` | `{image_idx, image_key, area, text, exemplar, req}` or `{check, area, text, exemplar, req}` | `{found:[{box, score, hint}], already_boxed, text, floor, defaults, used, tiles, ms}` | rec. 5 s connect / 60 s read; observed handler 12147.7 ms cold (model load), 321.0-873.1 ms warm | `annotate_server.py:1926` |
| GET | `/api/find_progress?req=a,b` | - | `{req: {tiles, done, phase}}` for searches in flight | rec. 5 s connect / 10 s read | `annotate_server.py:1913` (read from source; not called live) |

The "rec." timeouts are recommendations for the clients in Tasks 2.2-2.4, not
server-enforced values - the server documents no timeout of its own, and the cold
`find_all` alone exceeded 12 s.

Field semantics read from the handlers:

- `/api/sam`: `box` is `[x1, y1, x2, y2]` in frame pixels; `points` is
  `[[x, y, label]]` with `label` 1 = positive, 0 = negative (default 1);
  `window` is an optional search window `[x1, y1, x2, y2]` (`null` = the model
  chooses). `masks[].hint` is the classifier score added when a hint model is
  configured. The call writes nothing.
- `/api/find_all`: `area` is `[x1, y1, x2, y2]`; `text` is capped at 80 chars and
  defaults to the class display name; `exemplar` is an optional box; `req` is an
  optional page request id used only for `/api/find_progress`. The search runs down
  to the config **floor** (`annotate.find_all.floor`, default 0.1), not to the
  page's confidence slider - the caller filters. `found[].score` is the SAM3
  concept score, `found[].hint` the classifier score. Already-present boxes are
  returned only in the `already_boxed` count. The call writes nothing.

### Error cases

From the route source (`_refused` handler `:274-276`, `_crash` `:279-289`,
`_check_stamp` `:539-556`, `_frame_ref` `:1829-1850`, `api_sam` `:1851-1908`,
`api_find_all` `:1926-1968`) and observed replies. All are JSON `{"error": ...}`;
Task 2.3 should map 400/401/409/500 to `ServiceError` with URL and status.

| Status | When | Message / body |
|---|---|---|
| 401 | missing or invalid `X-Annotator` | `tell the server who you are (name: letters, digits, space . _ -, up to 32)` (observed) |
| 409 | `image_idx` missing or not the server's current position | `that was drawn on an unnamed frame, but you are on image N - nothing was written` / `that was drawn on image N, but you are on image M - ...` (observed) |
| 409 | `image_key` no longer matches the frame on screen | `that was drawn on a picture that is no longer this frame's - nothing was written (wait for it to load)` |
| 409 | check reference stale | `that box changed since the list was read` / `that frame changed since it was shown: reload` |
| 400 | empty SAM prompt | `give SAM a click or a box` |
| 400 | bad prompt types | `points are [x, y, label], box is [x1, y1, x2, y2]` |
| 400 | SAM disabled | `SAM is off - turn it on in ⚙ Assist models` |
| 400 | find-all disabled | `find-all is off - turn on the Proposer in ⚙ models (it needs a SAM 3 checkpoint in models/sam/)` |
| 400 | bad / oversized area | `area must be [x1, y1, x2, y2]`, or the finder's own message when the area is too big |
| 409 | the SAM service itself failed | the service's dict, e.g. `error: "outside"` (the frontend special-cases `outside`) |
| 405 | wrong method | `The method is not allowed for the requested URL.` (observed on `GET /api/check/packet`) |
| 500 | unhandled server error | `server error: <Type>: <message>` |

A malformed JSON body is **not** rejected as 400: `_body()` returns `{}` when the
JSON does not parse (`:268-269`), so the call continues without `image_idx` and
ends in the 409 "unnamed frame" error above (observed during discovery with a
PowerShell-mangled body). Send real JSON - on PowerShell 5.1 write the body to a
file and use `curl.exe --data-binary "@file"`.

### Live request/response pairs

All calls below used `X-Annotator: discovery-subagent` and an explicit timeout.

**`GET /api/models`** (trimmed: `focus`, `note`, `sam_catalog`, `sam_last`
omitted; every remaining value is from one served reply):

```
$ curl.exe -s -H "X-Annotator: discovery-subagent" http://192.168.55.23:8090/api/models
{"concept":{"conf":0.2,"device":"cuda:3","device_req":"auto","enabled":true,
 "error":null,"loading":false,"path":"/home/miraz/ai-research/models/sam/sam3.pt",
 "ready":true,"runs":3,"weights":"sam3.pt"},
 "concept_can_enable":true,
 "gpus":[{"device":"cuda:0","free_mb":20016,"name":"NVIDIA RTX 4000 Ada Generation","physical":0,"total_mb":20475},
         {"device":"cuda:1","free_mb":20016,"name":"NVIDIA RTX 4000 Ada Generation","physical":1,"total_mb":20475},
         {"device":"cuda:2","free_mb":20016,"name":"NVIDIA RTX 4000 Ada Generation","physical":2,"total_mb":20475},
         {"device":"cuda:3","free_mb":15603,"name":"NVIDIA RTX 4000 Ada Generation","physical":3,"total_mb":20475},
         {"device":"cuda:4","free_mb":17265,"name":"NVIDIA RTX 4000 Ada Generation","physical":4,"total_mb":20475},
         {"device":"cuda:5","free_mb":19741,"name":"NVIDIA RTX 4000 Ada Generation","physical":5,"total_mb":20475}],
 "hint":{"auto_resolves_to":"run_001","can_enable":true,"enabled":true,"error":null,
 "focus":"telehandler","in_force":"run_001","min":0.8,
 "runs":["run_001","run_002","run_003","run_004"],"selected":"auto"},
 "sam":{"cached_windows":1,"decodes":3,"device":"cuda:4","device_req":"cuda:4",
 "enabled":true,"encodes":1,"error":null,"family":"sam3","loading":false,
 "path":"/home/miraz/ai-research/models/sam/sam3.pt","ready":true,"weights":"sam3.pt"},
 "sam_can_enable":true}
```

At the first probe (before any SAM3 call) `concept.ready` was `false`; it became
`true` with `runs: 3` after the calls below. `sam.device` and `sam.device_req` are
both `cuda:4`.

**`GET /api/state`** (trimmed to the fields a client uses - the real reply has many
more, e.g. `boxes`, `grid`, `stats`; `sam` is a nested field of the same object):

```
$ curl.exe -s -H "X-Annotator: discovery-subagent" http://192.168.55.23:8090/api/state
{"user":"discovery-subagent","gen":"telehandler/RB3","focus":"telehandler",
 "version":"RB3","image_idx":0,"image_key":"210018ee429b",
 "image_name":"20260204_041034__2075421.jpg","src_w":7571,"src_h":2619,
 "find_all":true,"find_conf":0.2,"find_floor":0.1,"mode":"validate",
 "sam":{"enabled":true,"family":"sam3","weights":"sam3.pt",
 "path":"/home/miraz/ai-research/models/sam/sam3.pt","device":"cuda:4","ready":true}}
```

**`POST /api/sam`** - box prompt on the frame above:

```json
{"image_idx": 0, "image_key": "210018ee429b", "points": [],
 "box": [1128.6, 1321.6, 1556.3, 1604.7], "window": null}
```

```
$ curl.exe -s -H "X-Annotator: discovery-subagent" -H "Content-Type: application/json" \
    --data-binary "@sam_box_req.json" http://192.168.55.23:8090/api/sam
HTTP 200
{"cached":false,"decode_ms":375.2,"encode_ms":659.2,"grew":false,
 "masks":[{"area":49943,"box":[1132,1323,1553,1597],"hint":0.9997,
 "polygons":[[[1537,1332],[1521,1323], ... ]]}],
 "model":"sam3.pt","total_ms":1664.8,"window":[768,1024,1792,2048]}
```

`masks[].polygons` was truncated (it is a long list of polygon points). The returned
mask box `[1132, 1323, 1553, 1597]` is tighter than the input box. A repeated request
returned `cached: true`, `encode_ms: 0.0`, `decode_ms: 22.3`, `total_ms: 79.2`; a
further repeat was `HTTP 200` in 0.389 s.

**`POST /api/find_all`** - concept search on the frame named
`20260907_010840__3391786.jpg` (also a gold-set frame name; 15224x5583), using the
check reference to address it:

```json
{"check": {"focus": "telehandler",
           "k": "inf|telehandler|RB3|p46_c37_2026-09-07_2026-09-09__20260907_010840__3391786.jpg.json|4444.00,2477.00,4524.00,2567.00#0",
           "fk": "dc4a8cad39f6"},
 "area": [11300, 2700, 12500, 3400], "text": "telehandler", "req": "disc-sub-2"}
```

```
$ curl.exe -s -H "X-Annotator: discovery-subagent" -H "Content-Type: application/json" \
    --data-binary "@find_all_req2.json" http://192.168.55.23:8090/api/find_all
HTTP 200
{"already_boxed":1,"defaults":{"clf":0.8,"sam":0.2},"floor":0.1,
 "found":[{"box":[12348.2,3183.6,12577.2,3223.4],"hint":0.0136,"score":0.1995}],
 "ms":321.0,"text":"telehandler","tiles":1,"used":"\"telehandler\""}
```

Notes from the real output: `used` is the phrase SAM3 actually searched, quotes
included; the found box can extend slightly past `area` on the right
(12577.2 > 12500 - observed, cause not investigated); `score` 0.1995 is below the
page's default `find_conf` 0.2, so a caller that wants it must filter at or below
that score. `ms` values observed in this session: 12147.7 (first call, `found: []`
on frame 0 - the concept model was still loading, `/api/models` showed
`concept.ready: false` before it), 873.1, and 321.0. The 0.641 s in the endpoint
table is curl's end-to-end time for that last call: the handler's `ms` measures
only the handler, while curl also includes connection and transfer to the remote
host. Both are real and measure different spans.

`GET /api/check/frame?focus=telehandler&k=<url-encoded box key>` was used to obtain
`fk`; it returned `fk: "dc4a8cad39f6"`, `w: 15224`, `h: 5583`, `g: "RB3"` and the
frame's three boxes (source `annotate_server.py:2761`).

---

## 1b. SAM3 - our own instance, port 8091

**Purpose:** the SAM3 service for the `tighten` stage (Task 2.3) and the future
`find_all` stage (Task 3.4). This is the experiment's SAM3 target; §1 (8090) is
kept as the discovery history.

**Where the code lives:** our own deployment on `192.168.55.23`,
`/home/muja/sam3-ours`, run by user `muja`. Its README says it is the same
vehicledet web app code as the 8090 dashboard, copied read-only from
`/home/miraz/ai-research`, on GPU `cuda:0` (physical GPUs 0-2 visible,
`start.sh` exports `CUDA_VISIBLE_DEVICES=0,1,2`). It is independent of 8090's
process, tree and state. Started with `start.sh`; its health check is
`curl -H 'X-Annotator: me' http://127.0.0.1:8091/api/models`.

**Base URL:** `http://192.168.55.23:8091`.

**State at discovery (2026-12-09):** UP. `GET /api/models` reports
`sam.ready: true`, `sam.device: cuda:0`, `weights: sam3.pt`; `concept.ready`
was `false` before the first find-all and `true` after it. The only generation
is the smoke one, `bobcat/ours_v1`, with 2 copied frames:
`20260205_001024__2078298.jpg` (7571x2619, key `72ec84897bcc`) and
`20260205_043124__2079859.jpg` (7571x2619, key `791f5839d624`). Neither is a
gold-set frame.

**Identity:** the same `X-Annotator` header as §1 (same app code); without it
the reply is `401` with the same message.

**Frame addressing - resolved for Task 2.3.** The routes are those of §1
(`POST /api/sam`, `POST /api/find_all`, `GET /api/state`, `GET /api/frames`,
`POST /api/nav`), and there is still no upload route. What resolves the
"Local image -> server frame" question:

- `GET /api/state` names the current frame: `image_idx`, `image_key`,
  `image_name`, `src_w`, `src_h` (and `ahead`, the frames after it with their
  `idx`/`key`/`w`/`h`).
- `GET /api/frames` lists every frame of the open generation:
  `{"current":0,"n_images":2,"rows":[{"i":0,"name":"...","...} ...]}` - the
  name -> index map.
- `POST /api/nav {"image": N}` moves the session to image `N` (the server
  numbers images from 1) and returns the new state.
- `/api/sam` and `/api/find_all` verify `image_idx` and `image_key` against the
  session's CURRENT position (`_check_stamp`; a mismatch is a 409). So a frame
  that is not current cannot be used even though `state.ahead` carries its
  key - it has to be navigated to first.

The client (`scripts/annotation/experiment/services/sam3.py`) therefore
addresses the current frame directly, navigates by name to a frame the
generation holds, and raises `ServiceError` naming the frame and the server
when the generation does not hold it. The local file is used for its name
only - the server owns the pixels, so a same-named different picture cannot be
detected (the `GET /api/image/<idx>.jpg?g=<gen>&k=<key>` route could
content-match one day; it was not needed).

**Still blocked:** the smoke generation holds no gold frame, so tightening a
gold frame is not possible today - the client raises the error above and its
live test skips after finding the frame absent from the generation's frame list
(only that absence is a skip; HTTP, auth, transport and contract errors fail).
The owner can put gold frames into a generation on 8091 or add an upload route.

### Endpoints

The route table, request fields and error table are those of §1 - it is the
same app code, and the same calls were re-checked here (`/api/models`,
`/api/state`, `/api/frames`, `/api/nav` both ways, `/api/sam` cold and cached,
`/api/find_all`). One observed difference: our instance has the classifier
`hint` off, so `masks[]` and `found[]` entries carry no `hint` field - a client
must not require it.

### Live request/response pairs (recorded from 8091)

All calls used `X-Annotator: experiment-dev`. Long fields are trimmed where
noted; everything else is one served reply.

**`GET /api/models`** (trimmed: `gpus`, `sam_catalog`, `sam_last`, `note`):

```
{"concept":{"conf":0.2,"device":"cuda:0","device_req":"cuda:0","enabled":true,
 "error":null,"loading":false,"path":"/home/muja/sam3-ours/models/sam/sam3.pt",
 "ready":true,"runs":1,"weights":"sam3.pt"},
 "concept_can_enable":true,"focus":null,
 "hint":{"can_enable":true,"enabled":false,"min":0.8},
 "sam":{"cached_windows":1,"decodes":1,"device":"cuda:0","device_req":"cuda:0",
 "enabled":true,"encodes":1,"error":null,"family":"sam3","loading":false,
 "path":"/home/muja/sam3-ours/models/sam/sam3.pt","ready":true,"weights":"sam3.pt"},
 "sam_can_enable":true}
```

**`GET /api/state`** (trimmed to the fields a client uses - the real reply also
has `boxes`, `grid`, `stats`, `sam`, flags, ...):

```
$ curl.exe -s -H "X-Annotator: experiment-dev" http://192.168.55.23:8091/api/state
{"ahead":[{"h":2619,"idx":1,"key":"791f5839d624","w":7571,"grid":{...}}],
 "done":false,"gen":"bobcat/ours_v1","focus":"bobcat","version":"ours_v1",
 "image_idx":0,"image_key":"72ec84897bcc",
 "image_name":"20260205_001024__2078298.jpg",
 "src_w":7571,"src_h":2619,"user":"experiment-dev", ...}
```

Without an open generation `GET /api/state` is `400 {"error":"open a generation
first"}`; without `X-Annotator` it is `401`.

**`POST /api/sam`** - box prompt on frame 0:

```json
{"image_idx": 0, "image_key": "72ec84897bcc", "points": [],
 "box": [1850, 500, 2200, 750], "window": null}
```

```
HTTP 200
{"cached":true,"decode_ms":23.2,"encode_ms":0.0,"grew":false,
 "masks":[{"area":15772,"box":[1910,560,2170,699],"score":0.7556,"touches":[],
           "polygons":[[[2160,579],[2139,563], ... ]]}],
 "model":"sam3.pt","total_ms":35.3,"window":[1536,0,2560,1024]}
```

`polygons` truncated (a long point list). The first, uncached call was
`{"encode_ms":671.9,"decode_ms":326.6,"total_ms":1015.4,...}` with the same
mask box. The returned box `[1910,560,2170,699]` is inside the prompt box.

**`POST /api/find_all`** - concept search over the whole frame:

```json
{"image_idx": 0, "image_key": "72ec84897bcc",
 "area": [0, 0, 7571, 2619], "text": "excavator"}
```

```
HTTP 200
{"already_boxed":5,"defaults":{"clf":0.8,"sam":0.2},"floor":0.1,
 "found":[{"box":[3273.1,1884.2,3843.5,2555.0],"score":0.9741},
          {"box":[2349.8,944.2,2554.2,1404.4],"score":0.961},
          {"box":[3153.4,1881.4,3472.5,2284.2],"score":0.9331}, ... 41 entries ...],
 "ms":7068.7,"text":"excavator","tiles":27,"used":"\u201cexcavator\u201d"}
```

`found` truncated (41 entries, scores down to 0.1). The first call after model
load took 12.2 s and returned `found: []`; warm calls took 0.26-7.1 s. `used`
is the phrase actually searched, quotes included. The search runs to the floor
(0.1), not the page's `find_conf` (0.2), so the caller filters.

**`POST /api/nav`**:

```json
{"image": 2}
```

```
HTTP 200
{"ahead":[],"done":false,"gen":"bobcat/ours_v1","image_idx":1,
 "image_key":"791f5839d624","image_name":"20260205_043124__2079859.jpg",
 "src_w":7571,"src_h":2619,...}
```

(trimmed). Navigating back with `{"image": 1}` returned frame 0 with the same
key `72ec84897bcc`.

**Timeout:** the client uses one 60 s urllib timeout for connect and every
read. The slowest observed call is the cold find-all (12.2 s); the 8090
discovery recommends 60 s for find-all reads, and a SAM call is ~1 s cold.

---


## 2. Detector service - port 8092 (ours)

**Purpose:** the YOLO11l detector used by the `detect` stage (Task 2.2) and, through
it, the detector anchors of `track`.

**Where the code lives:** our own deployment on `192.168.55.23`,
`/home/muja/detector-ours`. `GET /health` reports the served model as
`yolo11_det.pt` with `model_path`
`/home/muja/sam3-ours/models/detectors/runs/combined_v5/yolo11_det.pt` (YOLO11l,
`combined_v5`); the checkpoint sha256 is
`bf28909c2c7e83eb1d37ab63cdeb404b5d6b842e5b570179926a8f7a78dce13e`
(computed with `sha256sum` over the checkpoint file on `192.168.55.23` via SSH,
2026-12-09).

**Base URL:** `http://192.168.55.23:8092` - verified live (2026-12-09).

**History:** the old Label Studio-registered ML backend on `http://localhost:9090`
(row id 7 of `ml_mlbackend`, `model_version: yolo`, project 9) is gone: at discovery
it refused connections and its code (`_wsgi.py`) was not on this machine. It is not
part of this experiment any more - the 8092 service below is our own and replaces it.

### Endpoints

| Method | Path | Request | Response | Timeout |
|---|---|---|---|---|
| GET | `/health` | - | `{status, model, model_path, classes[12], canonical_map, conf, imgsz, device}` | rec. 5 s connect / 10 s read |
| POST | `/detect` | multipart: file field `file` (or `image`); optional form `conf`, `imgsz` | `{boxes[], classes_raw[], conf, image_wh, imgsz, model, ms}` | rec. 5 s connect / 30 s read; observed handler 63.4-105.4 ms warm |

The 12 raw `classes` from `/health`: `excavator`, `bobcat`, `utility_vehicle`,
`light_vehicle`, `truck`, `water_truck`, `forklift`, `scissor_lift`, `telehandler`,
`concrete_mixer_truck`, `front_end_loader`, `person`. `canonical_map` keeps three:
`concrete_mixer_truck -> mixer`, `person -> person`, `telehandler -> telehandler`.

Field semantics (from live replies):

- `/detect` `boxes` is filtered to the three canonical classes. Each entry:
  `class` (canonical), `box_xyxy` (`[x1, y1, x2, y2]`, pixels of the uploaded image,
  floats), `score`, `class_raw` (the service's raw name).
- `classes_raw` is every raw detection as an object `{class, box_xyxy, score}` -
  including the classes dropped from `boxes`.
- `image_wh` is the uploaded image's `[width, height]`; `ms` is the handler time.

### Live request/response pairs

**`GET /health`** (full reply, wrapped):

```
$ curl.exe -s http://192.168.55.23:8092/health
HTTP 200
{"canonical_map":{"concrete_mixer_truck":"mixer","person":"person",
                  "telehandler":"telehandler"},
 "classes":["excavator","bobcat","utility_vehicle","light_vehicle","truck",
            "water_truck","forklift","scissor_lift","telehandler",
            "concrete_mixer_truck","front_end_loader","person"],
 "conf":0.25,"device":"cuda:0","imgsz":640,"model":"yolo11_det.pt",
 "model_path":"/home/muja/sam3-ours/models/detectors/runs/combined_v5/yolo11_det.pt",
 "status":"ok"}
```

**`POST /detect`** - one 1024x1024 JPEG tile cut around a gold-set `mixer` box
(`[3429.1, 378.7, 3647.5, 557.3]` of `2025-12-11T04-33-57Z_1642301.jpeg`), uploaded as
multipart field `file`:

```
HTTP 200
{"boxes":[{"box_xyxy":[402.78,418.0,623.15,602.35],"class":"mixer",
           "class_raw":"concrete_mixer_truck","score":0.9293},
          {"box_xyxy":[24.07,376.7,45.27,428.63],"class":"person",
           "class_raw":"person","score":0.7293},
          {"box_xyxy":[742.25,830.4,777.94,931.38],"class":"person",
           "class_raw":"person","score":0.7241},
          ... 5 more person boxes ...],
 "classes_raw":[{"box_xyxy":[402.78,418.0,623.15,602.35],
                 "class":"concrete_mixer_truck","score":0.9293},
                {"box_xyxy":[460.14,278.85,558.12,344.56],
                 "class":"excavator","score":0.8342},
                {"box_xyxy":[809.79,541.11,1024.0,635.24],
                 "class":"utility_vehicle","score":0.797},
                {"box_xyxy":[24.07,376.7,45.27,428.63],"class":"person",
                 "score":0.7293},
                ... 6 more person entries ...],
 "conf":0.25,"image_wh":[1024,1024],"imgsz":640,"model":"yolo11_det.pt",
 "ms":63.4}
```

Notes from the real replies: the gold box's `class_raw` is `concrete_mixer_truck` but
`boxes[].class` is `mixer`; `excavator` and `utility_vehicle` appear only in
`classes_raw`. Sending a whole gold frame (7571x2619) returned `boxes: []` - at
`imgsz` 640 the detector sees little of a very wide frame - which is why the `detect`
stage tiles before calling.

### Error cases

| Status | When | Body |
|---|---|---|
| 400 | no file part | `{"error":"multipart file field 'file' (or 'image') required"}` |
| 500 | unhandled server error | the client maps it to `ServiceError` with the URL and status |

`DetectorClient` (`scripts/annotation/experiment/services/detector.py`) maps an HTTP
error, a timeout, and a connection still down after one retry to `ServiceError`. Only
connection errors are retried, once; timeouts and HTTP errors never are.

### Timeout recommendation

Detection is fast when warm - measured 63.4 ms on a 1024 tile and 100.5 ms on a full
frame - and about 2.3 s on a cold first call. The client defaults to a 30 s socket
timeout: urllib applies ONE timeout to the connect and to every read, so the
5 s-connect / 30 s-read split above is a recommendation, not something the client can
enforce; 30 s is the slowest recommended read, and a connect on the LAN is far below
it. The live test also uses 30 s.

---

## 3. VLM verifier - port 9013

**Purpose:** the vision-language verifier used by the `verify` stage and the A0
control arm. Task 2.4 wraps the existing call path, it does not replace it.

**Where the code lives:** client side in this repo -
`scripts/annotation/vlm.py` (shared helpers, `call_vlm`). Consumers:
`scripts/annotation/propose.py:178` and `scripts/annotation/verify.py:265`.
Server side: the vLLM launcher `/home/muja/auto-annotate/launch_vl_only.sh` on
`192.168.55.23` (documented in `docs/REMOTE_SERVERS.md` §5.2 and
`QUICKSTART.md:31-34`).

**Base URL / model / timeout - all from code, not guessed:**

- `SERVER = os.environ.get("VLM_SERVER", "http://192.168.55.23:9013/v1/chat/completions")`
  - `scripts/annotation/vlm.py:28-29`
- `MODEL = os.environ.get("VLM_MODEL", "qwen3-vl-verification")` - `vlm.py:30`
- `call_vlm(..., timeout=900, retries=2, retry_backoff=0.5)` - `vlm.py:169-191`.
  Only transient connection errors are retried; an HTTP error is raised.
- The same server URL and model name appear in `configs/classes.yaml:64-66` and
  `QUICKSTART.md:74`.

### Endpoint

| Method | Path | Request | Response | Timeout | Source |
|---|---|---|---|---|---|
| POST | `/v1/chat/completions` (OpenAI-compatible) | `{model, temperature, max_tokens, messages:[{role, content:[{type:"image_url", image_url:{url:"data:image/jpeg;base64,..."}}, {type:"text", text: prompt}]}]}` | **PENDING** - the client reads `choices[0].message.content`, `choices[0].finish_reason`, `usage.prompt_tokens` | 900 s (2 retries on connection errors only) | `vlm.py:169-191`; consumers `propose.py:186-194`, `verify.py:271` |

Request body example, exactly as `call_vlm` builds it (`vlm.py:171-177`):

```json
{"model": "qwen3-vl-verification", "temperature": 0.0, "max_tokens": 2048,
 "messages": [{"role": "user", "content": [
   {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,<jpeg bytes, trimmed>"}},
   {"type": "text", "text": "<prompt>"}]}]}
```

**Live smoke call:** PENDING - the server is not listening.

```
$ curl.exe -s -m 8 -o NUL -w "%{http_code}" http://192.168.55.23:9013/v1/models
000        (no connection - the server is not listening)
```

**What could not be verified:** a live response body, the model actually loaded, and
the real `max_model_len`. No response example is written here on purpose - the only
response fields I can vouch for are the three the client reads, listed above.

**Owner action needed:** on `192.168.55.23`, with GPUs 1,2 free:

```
GPUS=1,2 PORT=9013 MAXLEN=65536 bash ~/auto-annotate/launch_vl_only.sh
```

(from `.planning/HANDOFF.json:180`; `docs/REMOTE_SERVERS.md` §5.2 explicitly warns
that the launcher defaults - GPU 0 and `MAXLEN=4096` - are wrong and says to always
pass `GPUS=1,2 MAXLEN=65536`. `QUICKSTART.md:34` shows the same launcher with
`MAXLEN=8192`, an older value - use 65536.) Then check
`http://192.168.55.23:9013/v1/models` and re-run this discovery.

---

## Consumers - which task uses which contract

| Later task | Client | Service | Contract status |
|---|---|---|---|
| 2.2 Detector client | `DetectorClient.detect(image_path) -> list[Box]` | 8092 `POST /detect` | **VERIFIED LIVE** - contract and examples in §2; client in `scripts/annotation/experiment/services/detector.py` |
| 2.3 SAM3 client | `Sam3Client.tighten(image_path, box, cls)`, `find_all(image_path, concept, min_score=0.0)` | 8091 `POST /api/sam`, `POST /api/find_all` | **CLIENT DONE; GOLD-FRAME RUNS BLOCKED** - our own instance (§1b) verified live; a local `image_path` is resolved by file name against the open generation (current frame read from state, another held frame navigated to, absent frame -> `ServiceError`). The smoke generation holds no gold frame, so gold-frame runs need the owner (§1b). The client sends `X-Annotator` and filters find-all results by `min_score`. |
| 2.4 VLM verifier client | `scripts/annotation/experiment/services/vlm_client.py` on top of `call_vlm` | 9013 `POST /v1/chat/completions` | request/path/timeout verified from code; live response PENDING (§3) |

Stage mapping: `tighten` -> `/api/sam`; `find_all` -> `/api/find_all`;
`verify` -> VLM; `detect` and `track`'s anchor -> the 8092 detector.

## How to re-run discovery

On Windows PowerShell 5.1, put JSON bodies in files and pass
`curl.exe --data-binary "@file"` - `-d '<json>'` loses the quotes and the server
then sees an empty body (see "Error cases").

```powershell
# 8091 SAM3 (ours) - X-Annotator required. Open the smoke generation for your
# own session first (the only state change; a generation must be open before
# /api/state, /api/frames or SAM calls):
#   curl.exe -s -H "X-Annotator: discovery" -H "Content-Type: application/json" `
#     --data-binary "@open_ours.json" http://192.168.55.23:8091/api/open
# with open_ours.json = {"focus":"bobcat","version":"ours_v1"}
curl.exe -s -H "X-Annotator: discovery" http://192.168.55.23:8091/api/models
curl.exe -s -H "X-Annotator: discovery" http://192.168.55.23:8091/api/state
curl.exe -s -H "X-Annotator: discovery" http://192.168.55.23:8091/api/frames
# move to frame 2 and back (image numbers start at 1):
curl.exe -s -H "X-Annotator: discovery" -H "Content-Type: application/json" `
  --data-binary "@nav2.json" http://192.168.55.23:8091/api/nav
curl.exe -s -H "X-Annotator: discovery" -H "Content-Type: application/json" `
  --data-binary "@sam_box_ours.json" http://192.168.55.23:8091/api/sam
curl.exe -s -H "X-Annotator: discovery" -H "Content-Type: application/json" `
  --data-binary "@find_all_ours.json" http://192.168.55.23:8091/api/find_all

# 8090 - X-Annotator required. The only state change is opening a generation
# for your own session, needed before /api/state or SAM calls:
#   curl.exe -s -H "X-Annotator: discovery" -H "Content-Type: application/json" `
#     --data-binary "@open_req.json" http://192.168.55.23:8090/api/open
# with open_req.json = {"focus":"telehandler","version":"RB3"}
curl.exe -s -H "X-Annotator: discovery" http://192.168.55.23:8090/api/models
curl.exe -s -H "X-Annotator: discovery" http://192.168.55.23:8090/api/state
curl.exe -s -H "X-Annotator: discovery" -H "Content-Type: application/json" `
  --data-binary "@sam_box_req.json" http://192.168.55.23:8090/api/sam
curl.exe -s -H "X-Annotator: discovery" -H "Content-Type: application/json" `
  --data-binary "@find_all_req2.json" http://192.168.55.23:8090/api/find_all

# 8092 detector (ours) - health, then one multipart detect of any image
curl.exe -s http://192.168.55.23:8092/health
curl.exe -s -F "file=@frame.jpg" http://192.168.55.23:8092/detect

# VLM 9013 - fills the PENDING response example once vLLM runs
curl.exe -s -m 8 http://192.168.55.23:9013/v1/models
```

`sam_box_req.json`:

```json
{"image_idx": 0, "image_key": "210018ee429b", "points": [], "box": [1128.6, 1321.6, 1556.3, 1604.7], "window": null}
```

`find_all_req2.json` (requires `telehandler/RB3` to be open, or the `check` form):

```json
{"check": {"focus": "telehandler",
           "k": "inf|telehandler|RB3|p46_c37_2026-09-07_2026-09-09__20260907_010840__3391786.jpg.json|4444.00,2477.00,4524.00,2567.00#0",
           "fk": "dc4a8cad39f6"},
 "area": [11300, 2700, 12500, 3400], "text": "telehandler", "req": "disc-sub-2"}
```

`open_ours.json`, `nav2.json`, `sam_box_ours.json`, `find_all_ours.json` (for §1b;
the frame's `image_idx`/`image_key` come from `GET /api/state`):

```json
{"focus": "bobcat", "version": "ours_v1"}

{"image": 2}

{"image_idx": 0, "image_key": "72ec84897bcc", "points": [],
 "box": [1850, 500, 2200, 750], "window": null}

{"image_idx": 0, "image_key": "72ec84897bcc",
 "area": [0, 0, 7571, 2619], "text": "excavator"}
```
