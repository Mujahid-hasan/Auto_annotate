# External services - discovered contracts

Discovery date: 2026-12-09, on branch `feat/whole-frame-auto-annotation`.
Every value below is copied from source code, a config file, a running process, or a
real HTTP response. Nothing is guessed. Where a service could not be reached, the
entry says **PENDING** and names the blocker instead of filling in a plausible value.

Method:

- 8090 dashboard: live HTTP probes from this Windows machine (`curl.exe`), its served
  frontend (`/` and `/static/vd-app.js`), and its server source read over read-only SSH
  (`ssh 192.168.55.23`, user `muja`; app runs as `miraz` from `/home/miraz/ai-research`).
- 9090 detector: code search on this machine, the Label Studio registration database
  (`label_studio.sqlite3`, opened read-only), and a live TCP/HTTP probe.
- VLM: the existing call path in `scripts/annotation/vlm.py`, the repo config/docs, and
  a live HTTP probe.

> 8090 is the owner's service. It was only read and called; nothing was edited,
> restarted or stopped, and no box was kept or written. The one state change was
> opening a generation for the discovery session (`POST /api/open`,
> `telehandler/RB3`) so that SAM calls had a frame to work on.

## Summary

| Service | Role in the experiment | Base URL | State at discovery |
|---|---|---|---|
| Detector ML backend (YOLO ONNX, DirectML) | `detect` stage (Task 2.2) | `http://localhost:9090` (from the Label Studio registration, not from code) | **DOWN** - connection refused, code not present on this machine |
| SAM3 dashboard | `tighten` + `find_all` stages (Task 2.3) | `http://192.168.55.23:8090` | **UP** - verified live |
| VLM (Qwen3-VL) | `verify` stage / A0 control (Task 2.4) | `http://192.168.55.23:9013/v1/chat/completions` | **DOWN** - connection failed |

---

## 1. SAM3 dashboard - port 8090

**Purpose:** the owner's vehicle-detector web app. For this experiment it provides
SAM3 box tightening (`POST /api/sam`) and SAM3 concept search (`POST /api/find_all`).

**Where the code lives:** host `192.168.55.23` (`megabeast`), user `miraz`,
`/home/miraz/ai-research`, package `src/vehicledet/`. The web app is
`src/vehicledet/web/annotate_server.py` (Flask; the live response header says
`Server: Werkzeug/3.1.8 Python/3.12.3` and `GET /openapi.json` returns `404`, so
the route table was read from the source). SAM weights:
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

Without it:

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
Mapping a local gold image to a server frame is an open question for Task 2.3.

### Endpoints

| Method | Path | Request | Response (shape) | Timeout | Source |
|---|---|---|---|---|---|
| GET | `/api/models` | - | `sam{enabled,ready,family,weights,path,device}`, `concept{...}`, `hint{...}`, `gpus[]` | client-chosen | `annotate_server.py:2064` |
| GET | `/api/state` | - | current frame: `image_idx`, `image_key`, `image_name`, `src_w`, `src_h`, `find_all`, `find_conf`, `find_floor`, `sam{...}` | client-chosen | `annotate_server.py:1712` |
| POST | `/api/sam` | `{image_idx, image_key, points, box, window}` or `{check:{focus,k,fk}, points, box, window}` | `{masks:[{box, area, hint, polygons}], window, cached, encode_ms, decode_ms, total_ms, grew, model}` | client-chosen; observed 1.66 s cold, 0.39 s cached | `annotate_server.py:1851` |
| POST | `/api/find_all` | `{image_idx, image_key, area, text, exemplar, req}` or `{check, area, text, exemplar, req}` | `{found:[{box, score, hint}], already_boxed, text, floor, defaults, used, tiles, ms}` | client-chosen; observed 12.1 s cold (model load), 0.64 s warm | `annotate_server.py:1926` |
| GET | `/api/find_progress?req=a,b` | - | `{req: {tiles, done, phase}}` for searches in flight | client-chosen | `annotate_server.py:1913` (read from source; not called live) |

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

### Live request/response pairs

All calls below used `X-Annotator: discovery-subagent` and an explicit timeout.

**`GET /api/models`** (trimmed to the fields that matter; three model-catalog
entries and six GPU entries omitted):

```
$ curl.exe -s -H "X-Annotator: discovery-subagent" http://192.168.55.23:8090/api/models
{"sam":{"cached_windows":1,"decodes":3,"device":"cuda:4","device_req":"cuda:4",
 "enabled":true,"encodes":1,"error":null,"family":"sam3","loading":false,
 "path":"/home/miraz/ai-research/models/sam/sam3.pt","ready":true,"weights":"sam3.pt"},
 "concept":{"conf":0.2,"device":"cuda:3","device_req":"auto","enabled":true,
 "error":null,"loading":false,"path":"/home/miraz/ai-research/models/sam/sam3.pt",
 "ready":true,"runs":3,"weights":"sam3.pt"},
 "sam_can_enable":true,"concept_can_enable":true,
 "hint":{"can_enable":true,"enabled":true,"focus":"telehandler","in_force":"run_001",
 "min":0.8,"runs":["run_001","run_002","run_003","run_004"],"selected":"auto"},
 "n_gpus":6}
```

At the first probe (before any SAM3 call) `concept.ready` was `false`; it became
`true` with `runs: 3` after the calls below. `sam.device` and `sam.device_req` are
both `cuda:4`.

**`GET /api/state`** (trimmed to the fields a client uses):

```
$ curl.exe -s -H "X-Annotator: discovery-subagent" http://192.168.55.23:8090/api/state
{"user":"discovery-subagent","gen":"telehandler/RB3","focus":"telehandler",
 "version":"RB3","image_idx":0,"image_key":"210018ee429b",
 "image_name":"20260204_041034__2075421.jpg","src_w":7571,"src_h":2619,
 "find_all":true,"find_conf":0.2,"find_floor":0.1,"mode":"validate"}
sam: {"enabled":true,"family":"sam3","weights":"sam3.pt",
 "path":"/home/miraz/ai-research/models/sam/sam3.pt","device":"cuda:4","ready":true}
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
mask box `[1132, 1323, 1553, 1597]` is tighter than the input box. Repeating the same
request was `HTTP 200` in 0.389 s with `cached: true`, `encode_ms: 0.0`,
`decode_ms: 22.3`, `total_ms: 79.2`.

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
that score. The first `find_all` of the session took 12147.7 ms and returned
`found: []` on frame 0 (one box, already present); the difference is the cold model
load - `/api/models` showed the concept model not ready before it.

`GET /api/check/frame?focus=telehandler&k=<url-encoded box key>` was used to obtain
`fk`; it returned `fk: "dc4a8cad39f6"`, `w: 15224`, `h: 5583`, `g: "RB3"` and the
frame's three boxes (source `annotate_server.py:2761`).

---

## 2. Detector ML backend - port 9090

**Purpose:** the YOLO ONNX detector (DirectML) used by the `detect` stage (Task 2.2)
and, through it, the detector anchors of `track`.

**Where the code lives:** **not found on this machine.** What is known:

- Label Studio's database registers it. Read-only query of
  `C:\Users\Hasan\AppData\Local\label-studio\label-studio\label_studio.sqlite3`,
  table `ml_mlbackend`, row id 7:

  | column | value |
  |---|---|
  | `id` | 7 |
  | `url` | `http://localhost:9090` |
  | `title` | `default` |
  | `model_version` | `yolo` |
  | `project_id` | 9 |
  | `is_interactive` | 0 |
  | `auto_update` | 1 |
  | `auth_method` | `NONE` |
  | `timeout` | 100.0 |
  | `created_at` / `updated_at` | `2026-06-14 01:19:27.907684` / `2026-07-10 10:58:04.376137` |

- Label Studio's `.env` (`C:\Users\Hasan\AppData\Local\label-studio\label-studio\.env`)
  sets `LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT=D:/Study/Project/Label Studio`, but that
  directory does not exist any more (checked 2026-12-09).
- The project context note says the backend was started with `_wsgi.py --port 9090`
  (YOLO ONNX, DirectML). A recursive search found no `_wsgi.py` on C:, D:, E: or G:,
  and no `start_ls.bat` on C: or E:.

**Base URL:** `http://localhost:9090` - from the Label Studio registration above (and
"port 9090" in the plan, line 32). This is the only verified address fact.

**Endpoints:** **PENDING - unknown.** No route table, startup code or running process
was available, so no method, path, payload, response schema or client timeout is
recorded here. Do not implement `DetectorClient` against a guessed contract.

**Live smoke call:** PENDING.

```
$ curl.exe -s -m 5 http://127.0.0.1:9090/
curl: (7) Failed to connect to 127.0.0.1 port 9090 after 2032 ms: Could not connect to server
$ curl.exe -s -m 5 http://127.0.0.1:9090/openapi.json
curl: (7) Failed to connect to 127.0.0.1 port 9090 after 2019 ms: Could not connect to server
```

**What could not be verified:** everything about the API surface - routes, request and
response fields, class names/ids, score field, how an image is sent (file, base64,
path), and the service's own timeout. The Label Studio row's `timeout: 100.0` is
Label Studio's client timeout for its own calls, not necessarily this experiment's.

**Owner action needed:** restore the ML backend project (its old root is
`D:\Study\Project\Label Studio` per the LS `.env`) and start it so it listens on
`http://localhost:9090`; then re-run discovery. If the entry point is still the one
noted in the project context, the command is `python _wsgi.py --port 9090` - but that
file is absent, so this is a pointer, not a verified command.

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
- `call_vlm(..., timeout=900, retries=2, retry_backoff=0.5)` - `vlm.py:169-190`.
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

(from `.planning/HANDOFF.json:180`; `QUICKSTART.md:34` shows the same launcher). Then
check `http://192.168.55.23:9013/v1/models` and re-run this discovery.

---

## Consumers - which task uses which contract

| Later task | Client | Service | Contract status |
|---|---|---|---|
| 2.2 Detector client | `DetectorClient.detect(image_path) -> list[Box]` | 9090 | **BLOCKED** - no verified endpoint; see §2 |
| 2.3 SAM3 client | `tighten(image_path, box, cls)`, `find_all(image_path, concept)` | 8090 `POST /api/sam`, `POST /api/find_all` | verified live (§1); the client must send `X-Annotator`, address a frame the server has open, and apply its own confidence filter |
| 2.4 VLM verifier client | `scripts/annotation/experiment/services/vlm_client.py` on top of `call_vlm` | 9013 `POST /v1/chat/completions` | request/path/timeout verified from code; live response PENDING (§3) |

Stage mapping: `tighten` -> `/api/sam`; `find_all` -> `/api/find_all`;
`verify` -> VLM; `detect` and `track`'s anchor -> the 9090 detector.
