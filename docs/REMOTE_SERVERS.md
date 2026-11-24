# Remote servers — rigorous findings, access, and safe-use rules

Surveyed 2026-11-23 → 2026-11-24. This is the single reference for the three SSH
access paths to the on-prem machines and for what was actually found on them.

Passwords are deliberately **not** recorded here (this file is tracked by git).
Credentials stay with the owner; the gitignored `ssh.json` at the repo root is the
local credential store. The doc records only *auth type* per path.

## 1. Method and evidence standard

- **Access is strictly read-only.** Every remote command was a read: `ls`, `find`,
  `cat`, `head`, `grep`, `sed` (key names only), `whoami`, `hostname`, `pwd`, `uname`,
  `git remote|branch|log -1`, `ss -ltn`, `systemctl list-units`, `nvidia-smi --query`,
  `tmux list-sessions`, plus TCP/ICMP reachability checks. Nothing was created,
  edited, deleted, started or stopped on any remote host.
- Evidence is tagged **[observed]** (command output captured during the survey),
  **[doc]** (read from a file on the host, not independently executed), or
  **[inferred]** (conclusion from observed facts). Environment variable **values
  were not read** — only key names, via `sed -n 's/^\([A-Z_][A-Z0-9_]*\)=.*/\1/p'`.
- To re-verify, run one batched read per host using the rules in §3. Do not paste
  credentials into tracked files or into chat.

## 2. Server reference (three access paths)

| Address | Hostname | User | Auth | Role |
|---|---|---|---|---|
| `192.168.55.22` | `svr2-bigbeast` | `miraz` | password | **HSS** — production AI/LLM microservices. |
| `192.168.55.23` | `megabeast` | `muja` | SSH key `~/.ssh/id_ed25519`, config in `~/.ssh/config` | GPU box; `~/auto-annotate` vLLM servers this repo calls. |
| `192.168.55.23` | `megabeast` | `miraz` | password | Same physical GPU box, different account; `~/ai-research` (vehicle-detector) and `~/annotaion`. |

`megabeast` GPU ownership rule (from `docs/verification/RUNBOOK.md`, **[doc]**):
**GPUs 0 and 5 belong to `miraz` — never touch them.** 1–4 are ours. Observed
2026-11-24 **[observed]**: GPU 0 = 13,820 MiB and GPU 1 = 15,520 MiB used, GPU 2 =
6,554 MiB, GPUs 3/4/5 ≈ 2 MiB (of 20,475 MiB each) — so GPU 0 is actively loaded and
must be left alone regardless of the ownership rule.

## 3. Connection rules (learned the hard way)

- **Port 22 has a per-connection rate limit** (~7 connections, then all attempts
  silently time out until the port idles for *minutes*). **[doc]** in
  `docs/verification/RUNBOOK.md` §1, confirmed during this survey: a retry loop
  produced `AUTH_FAILED`/`EOFError`/banner timeouts even with correct credentials.
  **One connection per operation; batch all reads into a single command. Never
  poll or retry in a loop** — each attempt refreshes the block. HTTP ports
  (`:9013`, `:9412`, nginx `:80`) are unaffected.
- From Windows there is no `sshpass`/`plink`. `paramiko` was installed isolated
  under `C:\Users\Hasan\AppData\Local\Temp\opencode\pylibs`, with one-shot runner
  scripts beside it (`ssh_once.py` key/password modes, `ssh_jump_run.py`). These
  are local tooling only; nothing was written to a remote host. Delete on request.
- Both hosts sit behind a routed/VPN path (~150 ms ping); direct SSH is flaky.
  `.22:22` was reachable from `.23` when direct access stalled **[observed]**, so
  a jump via `.23` is a fallback — at the cost of two rate-limited connections.

## 4. Findings — `192.168.55.22` (HSS, `miraz`)

### 4.1 Verified runtime state **[observed]**

- Git (repo `~/flask-ai-server`): remote `origin`; branch `miraz/people-detection`;
  HEAD `7fdbb93f` (2026-07-29) "Merge origin/development into miraz/people-detection".
- Listening TCP: `0.0.0.0:5000` and `127.0.0.1:11434` (Ollama).
  Ports `9013`, `9412`, `11435`, `11436` were **not** listening at survey time.
- Running services: `tai_server.service` ("Tracking AI Server (tai_server: people +
  v4 site-detection pipelines)"), `farai-server.service` ("FARAI Flask LLM Vision
  Server"), `ollama.service`, `containerd.service`.
- The v4 model directory contains ten `.pt` files **[observed]**: `concrete_mixer_truck`,
  `cone`, `dozer`, `drum_roller`, `dump_truck`, `excavator`, `front_end_loader`,
  `light_vehicle`, `person`, `truck`.
- `.env` key names only **[observed]**: `PORT`, `AI_DEVICE`, `DJANGO_URL`,
  `PIPELINE_DJANGO_TOKEN`, `PEOPLE_DJANGO_TOKEN`, `QUEUE_HIGH_WATER`,
  `QUEUE_LOW_WATER`, `PEOPLE_WORKERS`, `PIPELINE_WORKERS`, `PERSON_LABEL_ID`,
  `MODEL_NAME`, `YOLO_CONF`, `PERSON_MIN_CONF`, `MAX_BOX_ASPECT`, `VERIFY_BACKEND`,
  `VLM_API`, `OLLAMA_URL`, `VLM_MODEL`, `VLM_TIMEOUT`, `VLM_RETRIES`, `VLM_ON_FAIL`,
  `VLM_CONCURRENCY`, `VLM_NUM_CTX`, `VLM_KEEP_ALIVE`, `VLM_THINK`, `V4_USE_FP16`.

### 4.2 Architecture **[doc — `~/flask-ai-server/CLAUDE.md`, full architecture doc]**

One Flask app (`app.py`) → durable per-pipeline JSON queues (`workers.py`, always
`202`, recovered on restart) → `handler.py:run_job()` → lazily loaded `engines/` by
file path (boot does not import torch). Status updates at download / process /
upload / complete; temp files under `/tmp/flask/<uuid>/`, deleted in `finally`.

Only two endpoints remain **[doc]**, both POST with `{image_id, status_id,
camera_id, project_id}`:

- `POST /ai/pipeline` — **v4 multi-model site detection** (`ai-pipeline-v4/runner.py`):
  per-class binary YOLOv11 weights, `tilekit` tiling (clamped edge tiles, no
  zero-padding; `V4_TILE_SIZE=640`, `V4_TILE_OVERLAP=0.25`, `V4_FULL_PASS=0`), then a
  verifier — confidence calibration → per-class sanity rules → WBF (IoU ≥ 0.30) →
  cross-class arbitration → final NMS (IoU ≥ 0.40). Annotations are `model="v4-multi"`.
- `POST /ai/people` — **people detection** (`ai-pipeline-people/detect.py`):
  YOLOv8l + YOLO11x ensemble → IOS-NMS → size/confidence/aspect gates → VLM verify
  via Ollama (`gemma4:26b`, fails closed) → final IOS merge; own `PEOPLE_DJANGO_TOKEN`.

`~/flask-llm-server` (**FARAI**) **[doc]** runs LLM-vision analysis via Ollama →
AI Notes / EPPM Reports; endpoints `/llm`, `/batch-llm`, `/batch-progress/<id>`,
`/llm/summarize`, `/health`; rate-limited per `(project, camera)`, durable JSON queue.
`~/tilekit` is the in-house tiling library. Related pipelines also present:
`object-detection-pipeline/`, `people-detection/`, `ai-test/site-detection/classifier/`.

### 4.3 Doc-vs-reality discrepancies **[observed vs doc]** — important

- The README **[doc]** says `dump_truck.pt` and `drum_roller.pt` are "not on disk"
  and that `person.pt` is "present but never loaded". **All three files exist now**
  **[observed]**. The README appears stale; do not assume those classes are inactive
  without checking the live `DISABLED_CLASSES`/`available_classes()` behaviour.
- The README/doc refers to `flask-ai-server` as the service; the running unit is
  **`tai_server.service`**, with `farai-server.service` for FARAI **[observed]**.
  Use the live unit names for any service work.
- The README's CPU/GPU requirements split and CI names (`dltool-ci`, `ai-perth-1`)
  were not independently verified; treat as **[doc]** only.

**Not verified:** live inference correctness, queue contents, `.env` values,
Django connectivity, or whether the disabled-class switch still matches the doc.

## 5. Findings — `192.168.55.23` as `muja` (GPU box servers)

### 5.1 Verified runtime state **[observed]**

- `~/auto-annotate` is **not a git repository** (`fatal: not a git repository`).
- Listening TCP: only `127.0.0.1:11434` (Ollama). **Neither `9013` nor `9412` was
  listening** — both vLLM servers were down at survey time.
- `tmux`: session `auto-annotate` exists with a single `0: bash` window; no
  `verification` or `coding` windows. Consistent with both servers being stopped.
- GPU memory: 0 = 13,820 MiB, 1 = 15,520 MiB, 2 = 6,554 MiB, 3/4/5 ≈ 2 MiB.

### 5.2 Launchers **[doc — scripts read on host]**

- `launch_vl_only.sh` — Qwen3-VL-30B-A3B-AWQ verification server; defaults
  `GPUS=0,1`, `PORT=9013`, `MAXLEN=4096`, `NAME=qwen3-vl-verification`, `UTIL=0.85`,
  `MAXSEQS=32`, `LOG=/tmp/vllm_verification.log`; tmux session/window
  `auto-annotate:verification`. Flags: `awq_marlin`, `--disable-custom-all-reduce`
  (required on Ada sm_89), NCCL P2P/IB disabled, `--limit-mm-per-prompt '{"video":0}'`.
  **Traps:** the defaults take miraz's GPU 0 and use the wrong 4096 window; always
  pass `GPUS=1,2 MAXLEN=65536` (see `HANDOFF-ANNOTATION.md` §7–8).
- `launch_coder_only.sh` **[observed grep]** — defaults
  `MODEL=Qwen/Qwen2.5-Coder-32B-Instruct-AWQ`, `GPUS=2,3`, `PORT=9412`,
  `MAXLEN=8192`, `NAME=qwen2.5-coder`, window `coding`.
- `scripts/`: `verify_crops.py`, `setup_vllm.sh`, `launch_coding_server.sh`,
  `launch_verification_server.sh`; plus `dataset/CLAUDE.md`, `EXPERIMENT.md`,
  `QUICKSTART.md`, `diag2.sh`, `w22_sampler.sh`, venv, vLLM upgrade/downgrade scripts.

This is the server side of the **local** VLM-verification experiment: endpoint
`http://192.168.55.23:9013/v1`, model `qwen3-vl-verification`, coder at `:9412`.

**Not verified:** model load success, health endpoints, or GPU-1/2 capacity under load.

## 6. Findings — `192.168.55.23` as `miraz` (vehicle-detector + annotation handbook)

### 6.1 Verified runtime state **[observed]**

- Git (repo `~/ai-research`): remote `origin`; branch `vehicle-detector`; HEAD
  `495df0e` (2026-10-28) "setup.sh / restart.sh: the app as a systemd user service".
- Listening TCP: `0.0.0.0:5000`, `0.0.0.0:8090`, `127.0.0.1:11434` (Ollama).
- `config/config.yaml` **[observed]**: `project_name: vehicle-detector`,
  `focus_vehicle: excavator`, `seed: 1337`; top-level sections `paths`, `compute`,
  `training`, `annotate`, `logging`, `includes`.
- `annotaion/assets/manifest.json` **[observed]** is a per-class index with `slug`,
  `source`, `reference`, `crops[]` (`file`, `src`, `box_px`), `context`, and
  `n_instances` (e.g. `Moxy` → `moxy`, `n_instances: 854`).

### 6.2 What it is **[doc — `~/ai-research/CLAUDE.md`, README.md, `docs/README.md`]**

**`vehicle-detector`**: a two-layer **detect → per-class binary classify** pipeline
for heavy/construction vehicles, with perspective-aware slicing, a multi-user
browser review server, and a reward/punish retraining loop; **13 classes**, one
focus vehicle at a time via `focus_vehicle`.

- Single entry point `app.py`; server on port `8090` by default (re-execs as
  `app.py serve`), pages `/`, `/annotate`, `/check`, `/status`, `/data`, `/tools`,
  `/classes`, `/fetch`, `/exports`, `/models`, `/settings`, `/pipeline/` (dashboard),
  `/combined/<tag>/`. Multi-user review with per-frame leases and per-user undo.
- Pipeline order: detect → ratio filter → pre-merge (geometric dedup) → merge tile
  splits → classify → resolve conflicts. Heterogeneous detector ensemble
  (yolov8 / yolo11 / yolo26 / rtdetr) fused by WBF; classifier run numbers are
  **per class**. Boxes are xyxy absolute pixels everywhere.
- `apiround/client.py` is the only module that talks to Django (JWT from
  `/v2/token/`, `organisation` from the camera row, project-timezone day windows);
  `api-round` runs one camera + date range end to end.
- Author/discovery docs: `CLAUDE.md` (~105 KB working notes), `README.md`,
  `DATA_MAP.md` (authoritative store per dataset), `REVIEW_GUIDE.md`, and `docs/`
  guides `00-pipeline-overview.md`, `01-repo-layout.md`, `02-train-focus.md`,
  `03-train-combined.md`, `04-detector-chain.md`, `05-review.md`, `06-inference.md`,
  `07-operations.md`, `08-api-round.md`, `09-detection-pipeline.md`, `history/`.
- **`~/annotaion/`** (sic) is the human-facing material: `InSite-Annotation-Handbook.html`,
  `dataLabellingCLasses.docx/.pdf`, "How to Annotate and Save Project Camera Reviews"
  PDF, UI screenshots, and `assets/reference/` + `assets/context/` class images
  (bobcat, excavator, telehandler, drum roller, franna, moxy, water truck, haul truck,
  utility vehicle, front end loader, light vehicle, person, cone, bus, crane, grader,
  drill rig, scissor lift, elevated work platform).

**Not verified:** pipeline correctness, review state, dataset counts, or the
`n_instances` figures — those are read from the repo's own docs/manifests, not recomputed.

## 7. Cross-server synthesis **[inferred]**

The wider system has three layers across these two machines:

1. **`vehicle-detector`** (`miraz@.23`) owns the human review loop, training data and
   the detector/classifier chain — it is the source of ground truth and expertise.
2. **HSS microservices** (`miraz@.22`) serve production inference: v4 site detection
   and people detection over backend images, plus FARAI LLM notes/reports.
3. **VLM verification** (`muja@.23`) is the on-prem GPU service used by *this local
   repo* to test whether a self-hosted VLM can replace human crop verification.

The local experiment therefore consumes boxes/labels originating in layer 1 and
shares the same physical GPU box as layer 3, while layer 2 is the production
deployment target. Do not conflate the three accounts or their data stores.

## 8. Related local pointers

- `docs/verification/RUNBOOK.md` §1 — SSH and GPU rules.
- `HANDOFF-ANNOTATION.md` §7–8 — endpoint, launch command, and the two launcher traps.
- `README.md` — "Machine rules that bite" and "Start here".
