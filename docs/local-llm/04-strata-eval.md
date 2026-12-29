# 04 — Strata evaluation: alternative server stack for `megabeast` (192.168.55.23)

**Stage:** 4 (`strata-eval`). **Date:** 2026-12-29. **Role:** researcher — evidence-bound evaluation from primary docs/repo sources only.
**Inputs:** `docs/local-llm/01-inventory.md`, `02-model-choice.md`, `03-setup-proof.md` (megabeast constraints + current vLLM service) and the Strata primary sources in §2.
**Budget for this stage:** **0 SSH connections, 0 installs, 0 remote writes** [observed — no SSH was opened; all Strata evidence is HTTPS fetches of `github.com/niko1221/strata`]. Nothing was installed or run.
**Evidence tags:** **[observed]** = measured in a recorded local command in stages 1–3; **[doc]** = read in a cited repo doc (local or Strata upstream); **[inferred]** = arithmetic from tagged inputs, rule stated, not a measurement; **[estimate]** = transferred/approximate figure, stated as such; **[not recorded]** = absent from the fetched sources — never silently reconstructed.
**Reporting rules (CLAUDE.md):** every number names its source artifact and rule; every table has a title, column definitions, a denominator, and a total row; *Decision* (kept/trial/rejected for a first trial) and *Correctness* (ran/produced output on megabeast) are separate columns, never merged; unmatched/unrun is never written as "rejected" or "wrong".

---

## Answer first — the single recommendation

**Trial-alongside-on-spare-GPU.** Do not adopt Strata as the server stack yet, do not replace the working vLLM service, and do not restrict Strata to a PC-only judgement — the evidence supports one bounded trial next to the incumbent.

| Item | Exact value (trial design under this recommendation) |
|---|---|
| Stack | Strata Terminal (native install, no administrator rights) [doc, §3] |
| First candidate | `Qwen3.6-35B-A3B`, Unsloth `UD-Q4_K_XL`, selector `--family qwen36 --model UD-Q4_K_XL` [doc, MODELS.md §Qwen3.6-35B-A3B] |
| GPU | 1 × spare ours-owned RTX 4000 Ada (GPUs 1–4), re-measured free at trial time; **never GPU 0/5** (`miraz`) and **not GPU 3** (current vLLM) [observed constraints, §1] |
| Settings | `--context 32k --parallel 2 --vision off --access local --port 18080` (port must be verified free in the trial's first operation — **[not recorded]** at eval time) |
| Access | Loopback `127.0.0.1` + SSH tunnel, same pattern already proved for vLLM in `03-setup-proof.md` §6 [doc decision §6] |
| Incumbent | Current vLLM `qwen3-coder` on GPU 3 **keeps running untouched** during the trial [doc decision §5] |

*Decision vs correctness:* the **decision** above is "trial first, on one spare GPU, loopback only". The **correctness** of Strata on megabeast — any model actually loading, answering, tool-calling or streaming on this host — is **[not recorded]**: 0 of the Strata candidates in §4 has run on this host. The trial's acceptance evidence is specified in §8; until it passes, Strata is an unproved alternative, and vLLM remains the production coder.

**Why not the other three options** (exactly one recommendation is made; the rejects are recorded here, not hidden):

- *Adopt-on-server now* — rejected on evidence: 0 runs on megabeast, no outside security audit ("Strata has not had an outside security audit yet" [doc, SECURITY.md]), a custom engine (cleanroom rules forbid llama.cpp/ggml code reuse [doc, AGENTS.md]), and unstated multi-user fairness **[not recorded]** (§6, §10).
- *PC-only* — rejected on evidence: the blockers above are trial-answerable on spare hardware (install needs no admin rights; Ada/Linux support is documented including an explicit `sm_89` measurement [doc, §3]), and megabeast's idle spare GPUs + 184 GiB RAM [observed, 01 §2] are exactly the hybrid-mode resources Strata is designed around [doc, MODELS.md §Qwen3.6]. Nothing in the fetched docs limits Qwen3.6-on-NVIDIA to a desktop.
- *Skip* — rejected on evidence: Strata lists a purpose-built OpenCode adapter whose check sends "one prompt and one tool call the way that app does" [doc, TERMINAL_LAUNCH.md §Connect], which is precisely the unproved property of the current vLLM service in `03-setup-proof.md` (5/5 non-streaming chat requests [observed]; tool-calling/streaming in OpenCode are **not recorded** there). Skipping would leave that gap untested against its strongest documented alternative.

---

## 1. Megabeast constraints the evaluation is bound by

*Column definitions:* `Value` = the number used in every fit/undo calculation below; `Source` = the recorded artifact it came from. Denominator = 1 host, 6 GPUs.

| Constraint | Value | Source |
|---|---|---|
| GPU model / VRAM per card | 6 × NVIDIA RTX 4000 Ada Generation, **20,475 MiB** each (= 19.995 GiB [inferred: 20475/1024]) | [observed] `01-inventory.md` Table 2b |
| GPU ownership | GPUs **1–4 ours**; GPUs **0, 5 `miraz`'s — never touch** | [doc] `01` §2 (`docs/REMOTE_SERVERS.md` §2) |
| Driver / OS | Driver **595.112.07**, Ubuntu 24.04.5 LTS, kernel `6.8.0-155-generic` | [observed] `01` §2 |
| RAM | **184 GiB** total; 147 GiB available at inventory | [observed] `01` Table 2a |
| Disk free on `/` | 311G at inventory [observed]; **295G avail at vLLM serve time** (after the ~16G AWQ download) | [observed] `03-setup-proof.md` §1 |
| Current coder service | vLLM **0.12.0** (venv), `QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ`, served name `qwen3-coder`, **TP=1 on GPU 3**, `127.0.0.1:9412`, `--max-model-len 32768`, `--max-num-seqs 4`, FP8 KV (`fp8_e4m3`) | [observed] `03` §3 |
| Current service load lines | Weights loaded 15.7349 GiB; KV pool 2.21 GiB = **48,208 tokens**; max concurrency at 32,768 tok/req = **1.47×**; GPU 3 at 19,667 MiB used on `:9014/status` | [observed] `03` §3 |
| Spare-GPU picture at last checks | GPU 1: 736 MiB used; GPU 2: 4,280 MiB; GPU 4: 4,866 MiB (unchanged across all `03` checks); what occupies GPUs 2/4 is **[not recorded]** | [observed] `03` §1, §6 |
| Runtimes already present | Docker 29.9.3, `nvidia-container-toolkit` on PATH, Ollama 0.23.2 (loopback only), vLLM 0.12.0 in `~/auto-annotate/venv`; no standalone llama.cpp | [observed] `01` Table 3a |
| **Total** | **1 host; trial ceiling = 20,475 MiB on one spare ours-owned GPU; GPU 3 is occupied by the incumbent** | [inferred] from rows above |

*Access rule binding any next stage* [doc, CLAUDE.md]: at most **one SSH connection per operation**, batched, serialised, no retries/polling; prefer HTTP `:9014/status` for GPU state. The exact commands in §8 are written to that rule.

---

## 2. Primary sources fetched (denominator = 12 Strata documents)

*Column definitions:* `Document` = path in `github.com/niko1221/strata` (`main`); `Version stated in doc` = the release the doc itself names. All URLs are `https://raw.githubusercontent.com/niko1221/strata/main/…` unless shown expanded. Fetch date for every row: 2026-12-29 [observed, this stage].

| # | Document | Version stated in doc | What it was used for |
|---|---|---|---|
| 1 | `README.md` | App 0.2.44 (installer file names) | Model-heading catalog, hardware table, install split |
| 2 | `AGENTS.md` | "Version 0.2.44, engine 0.1.96" | Three-part architecture, agent install sequence, cleanroom rules |
| 3 | `docs/TERMINAL_LAUNCH.md` | (Terminal behaviour, current tree) | `strata launch`/`connect` flags, parallel-fit table, access modes, `--check` semantics |
| 4 | `docs/MODELS.md` | (current tree) | Per-family sizes, RAM planning figures, fit rules |
| 5 | `docs/AI_REFERENCE.md` | "Last reviewed: 7 November 2026 against the 0.2.44 release tree" | Family/selector/quant index, API table, evidence rules |
| 6 | `docs/INSTALL.md` | 0.2.44 | Privileges, driver floor, storage paths, Docker/source alternatives |
| 7 | `.github/SECURITY.md` | (current tree) | Piped-installer trust limit, API-key/host/origin checks, owner channel, "no outside audit yet" |
| 8 | `docs/QWEN36.md` | Measurements on engine 0.1.45 | Qwen3.6 slot cost, hybrid-mode rules and limits |
| 9 | `docs/QWEN4_35B.md` | Engine/package notes to 0.2.34 | Qwen4 pack sizes, KV-per-token, `sm_89` measurement, §14 GSQ sizes/VRAM |
| 10 | `docs/MULTI_GPU.md` | (current tree) | Main/Helper/Off roles, layer split, two-models caveat |
| 11 | `docs/DOCKER.md` | Images `0.2.20-*`, engine 0.1.66 measurements | Container alternative: size, root-inside-container, whole-RAM planning |
| 12 | `docs/CAPABILITIES.md` | Built from release **v0.2.38** packages (App/Terminal 0.2.38, engines 0.1.90) | NVIDIA-Linux "packaged + supported" rows for Flash-Next and Qwen3.6 |
| **Total** | **12 primary documents** | — | **Version skew recorded:** row 12 is one release behind rows 1–6; where they overlap, the 0.2.44 docs govern and the skew is flagged (§3) |

Repository scale at fetch time [observed, GitHub repo page 2026-12-29]: public, MIT licence, 71.1k stars, 8.0k forks, 13,111 commits on `main`, 1.9k open issues, 742 open pull requests. These are popularity/activity counts only — they are **not** a correctness or audit signal, and no weight is placed on them in the recommendation.

---

## 3. Install method, privileges, downloads — and Ada/sm_89 Linux support

### 3.1 Install methods (denominator = 4 documented routes)

*Column definitions:* `Privileges` = administrator/root need as documented; `Downloads before first answer` = installer + engine + model, as documented (sizes **[not recorded]** where the docs give none — the `--plan` output is the arbiter, §8); `Fit for this trial` = this evaluation's decision, kept separate from the documented facts.

| Route | Privileges [doc] | Downloads before first answer [doc] | Source | Fit for this trial (decision) |
|---|---|---|---|---|
| **A. Terminal native** (`install.sh` → `strata launch`) | **No administrator rights**; unpacks into the home folder, puts `strata` on PATH (normally `~/.local/bin/strata`) | Terminal archive (SHA-256 checked, signed-feed checked) + the engine package for the card, fetched/test-started at first `strata launch` + the model (tens of GB) | INSTALL.md §The Terminal; TERMINAL_LAUNCH.md §Install; SECURITY.md §How far to trust | **Chosen route for the trial** — per-user install under `muja`, no system change, reversible with `strata launch --stop` |
| B. Docker (`ghcr.io/niko1221/strata:0.2.20-cuda13`) | Host: Docker + NVIDIA Container Toolkit (both present [observed, 01]); **container runs as root inside**; do not set a memory limit — it "plans from the whole computer's RAM" | Image measured on disk **1.32 GB** (download **713 MB**, compressed layers) on the 0.2.16 images + model on first start | DOCKER.md §Which image, §Known limits | Rejected for the trial: root-inside-container + whole-RAM planning is the wrong shape on a shared server; `--gpus all` examples must be restricted to one spare GPU by hand |
| C. Desktop app (AppImage) | Linux: make executable, open; `--appimage-extract-and-run` if FUSE unavailable; Windows/macOS installers need no admin for your user | AppImage carries **no engine** (Windows/Linux): engine downloaded on first start; then model | INSTALL.md §The app; AGENTS.md | Rejected: GUI app on a headless shared server; the Terminal is the documented agent/server path |
| D. Build from source (`setup.sh` / CUDA build) | Developer path; needs a CUDA toolkit build (Dockerfile.src accepts `--build-arg CUDA_ARCHITECTURES=89` for one card [doc, DOCKER.md §Build it yourself]) | Toolchain + engine build + model | AGENTS.md; DOCKER.md | Rejected for the trial: build burden buys nothing the release packages do not already provide for sm_89 |
| **Total** | **4 routes** | — | — | **1 chosen (A), 3 rejected with reasons above** |

*Installer-trust limit* [doc, SECURITY.md §How far to trust]: the one-line install's checksum comes from the same release as the archive and the feed-verifying public key arrives inside that archive, so "for the first install all trust rests on HTTPS and on the `Niko1221/Strata` GitHub release itself"; later updates verify against the key already on the PC (signed Ed25519 feed, SHA-256 per package, test-start before switch). The same section advises saving the script, reading it, then running it from the file — the trial commands in §8 follow that advice instead of piping blind. **"Strata has not had an outside security audit yet"** [doc, SECURITY.md] — recorded as a maturity risk (§10), mitigated for the trial by loopback-only access and no MCP servers enabled (§6).

### 3.2 Engine support for RTX 4000 Ada (sm_89) on Linux — answer: supported, with named measurements

- README §Hardware lists **"NVIDIA GeForce RTX 20 / 30 / 40 / 50 series · Windows & Linux"** [doc]. RTX 4000 Ada Generation is an RTX 40-series card [observed class, 01 Table 2b].
- INSTALL.md §What you need: **"CUDA 13 packages require NVIDIA driver 580 or newer"**; megabeast runs driver **595.112.07** [observed] — the floor is met with margin.
- CAPABILITIES.md (v0.2.38 packages — skew flagged in §2): for both Qwen3.8-Flash-Next and Qwen3.6-35B-A3B, the **NVIDIA-on-Linux** row is `Packaged: cuda-cuda12, cuda-cuda13` / `Supported: supported` [doc]. AI_REFERENCE.md (0.2.44) agrees: Qwen3.6 hardware includes "NVIDIA on Linux" [doc].
- **Explicit sm_89 evidence:** QWEN4_35B.md §13 (DFlash2 opt-in) states defaults were "measured best across `sm_120`, **`sm_89`**, and 12 GB `sm_86`" and that both NVIDIA Qwen4 engine programs run the pack on "`sm_75+`"; §14 states "The NVIDIA tables (**sm_86 / 89 / 120**) were tuned on IQ3_S and apply to the q4_lite build" [doc]. This proves an Ada (sm_89) execution path exists and is measured — for the **Qwen4/DFlash2** surface specifically. A measured Ada run of the **Qwen3.6** family is **[not recorded]** in the fetched docs: its published NVIDIA numbers are RTX 3060 12 GB (hybrid) and RTX A4000 16 GB [doc, MODELS.md §Qwen3.6-35B-A3B decode table; QWEN36.md §History], i.e. bracketing card classes, not this card.
- Docker path corroboration [doc, DOCKER.md §History]: live serving of `Qwen3.6-35B-A3B-UD-Q4_K_XL` on an RTX A4000 (driver 580.178.04) — ready in 89 s, `401` without key, chat + `connect opencode` passed, clean stop. Other-hardware evidence; transfer to megabeast is **[estimate]** until the trial runs.

### 3.3 CPU/RAM/disk fit of the install itself

Megabeast: AMD EPYC 7702P, 128 logical CPUs, 184 GiB RAM, 295G free on `/` at serve time [observed]. Strata's prebuilt x86-64 engines require **AVX2 + FMA + F16C** (Haswell/Zen-or-newer class) [doc, INSTALL.md §Older CPUs] — far below this host. Model downloads dominate disk use and are budgeted per candidate in §4; the Terminal/engine download sizes for the native route are **[not recorded]** in the fetched docs (only the Docker image size in route B above is published), so the trial gates on `--plan` output before any download (§8).

---

## 4. Model fit vs one 20,475 MiB GPU

**How Strata "fits" differs from vLLM and must not be read with vLLM rules.** In vLLM (stage 2/3), weights must reside in VRAM and KV is carved from what remains [observed, 03 §3]. In Strata's MoE modes the routed experts are **split across VRAM, host RAM, and sometimes SSD**: e.g. Qwen3.6's engine "keeps every expert it can on the graphics card and computes the rest on the CPU", with a large host expert arena on 12/16 GB cards [doc, MODELS.md §Qwen3.6-35B-A3B]; Flash-Next keeps shard-1 experts in RAM by design [doc, MODELS.md §Will it fit]. Therefore:

- `File size ≤ 20,475 MiB` is **neither necessary nor sufficient** for a Strata fit verdict. The documented verdict inputs are: dense weights + draft layer + KV/session slots + prompt buffers + a VRAM reserve on the card, with the remaining experts in RAM/SSD [doc, QWEN36.md §Several requests; MULTI_GPU.md §How the split works].
- `RAM setup plans for` is a *planning* figure for system RAM, explicitly "not a promise that every machine with that much RAM runs the size comfortably" [doc, MODELS.md §Qwen3.6-35B-A3B]. Megabeast's 184 GiB [observed] is far above every candidate's planning figure below; free RAM *after* other tenants at trial time is **[not recorded]** and must be re-checked.
- Where a doc gives a per-slot KV cost, slot arithmetic is shown; where it does not, the slot count is marked **[not recorded]** rather than interpolated silently. One interpolation is used and labelled: the general "fit to your card" parallel table (12 GB→1, **20 GB→2**, 24 GB→3, 32 GB+→4) [doc, TERMINAL_LAUNCH.md §The screens, step 6] is a *launch-default* table, not a per-family guarantee.

**Table 4 — Candidate fit and first-trial decision** (denominator = **7 rows**: 6 Strata candidates shortlisted below + 1 incumbent baseline).

*Column definitions:* `File/download` = documented download/file sizes (GB as printed by Strata; Strata uses GB loosely, not audited to GiB here); `VRAM basis` = the documented placement rule for one card; `Fits 1×20,475 MiB?` = startable on one spare GPU under that rule [doc basis]; `Context / parallel (doc)` = documented values only; `Decision` = this evaluation's first-trial choice; `Correctness on megabeast` = ran/answered here — separate from Decision, always.

| # | Candidate (exact Strata selector) | File / download [doc] | VRAM basis (1 card) | Fits 1×20,475 MiB? | Context / parallel (doc) | Decision | Correctness on megabeast |
|---|---|---|---|---|---|---|---|
| 1 | **Qwen3.6-35B-A3B `UD-Q4_K_XL`** `--family qwen36 --model UD-Q4_K_XL` | File **22.9 GB**; RAM planned **32 GB**; vision reader +0.9 GB if on | **Hybrid mandatory** (file > card): experts split VRAM/RAM; slot = **1.5 GB @32K + 0.07 GB recurrent = 1.57 GB/slot** [QWEN36.md] → 2 slots = 3.14 GB [inferred] taken from expert room | **Yes (hybrid)** — documented on 12/16 GB cards (16 GB: 2 slots @32K; 12 GB: none @32K) [doc, QWEN36.md table]; exact 20 GB slot count **[not recorded]** — engine refuses an unfit count with numbers [doc] | Context 32k default tested for connect configs [doc, TERMINAL_LAUNCH.md §Connect]; parallel max 8 [doc, QWEN36.md §Limits] | **TRIAL — first candidate** | **Not run — [not recorded]** (0/1) |
| 2 | Qwen4-35B-A3B `GSQ-RCO-IQ3_XXS` `--family qwen4-35b-a3b --model GSQ-RCO-IQ3_XXS` | Shard-1 file **15.54 GB** **+ PLE/ngram Q8_0 table 21.76 GB** + vision 0.9 GB → **≈38.2 GB** combined [inferred sum, QWEN4_35B.md §14/§10] | All-experts-in-VRAM measured on R9700 32 GB: **15,170 MiB no-MTP / 15,932 MiB MTP** [doc, §14] → 20,475−15,932 = **4,543 MiB left** before KV/draft/buffers on that (AMD) basis [inferred; Ada transfer = estimate] | **Yes, plausibly** — KV is tiny: int8 **10,560 B/token = 0.32 GiB @32K** [doc, §5]; but Ada placement **[not recorded]** | Native to 1M cells with KV-resident serving [doc, §4/§6 measurements on V100]; NVIDIA parallel default = fitted, max 8 [doc, §0/§6] | Reject for *first* trial (second candidate): PLE-shard download accounting + experimental-arch churn (§10) | **Not run — [not recorded]** (0/1) |
| 3 | Qwen4-35B-A3B Strata `Compact` (`.strata` pack) | **11.49 GB**, "made for 12 GiB graphics card"; every pack "starts on a 6 GiB graphics card" [doc, README §Qwen4-35B-A3B] | Hybrid engine placement (experts that do not fit stay in host RAM) [doc, QWEN4_35B.md §0] | **Yes** by documented targeting | Main-route `--batch N` up to 8, MTP on solo [doc, §6]; exact `--model` launch label for the tiers **[not recorded]** in fetched docs | Reject for *first* trial: launch-label uncertainty + same arch churn as #2 | **Not run — [not recorded]** (0/1) |
| 4 | Qwen3.8-Flash-Next `Coder` `IQ1_M` `--family coder --model IQ1_M` | Shard-1 **29.6 GB** [doc, MODELS.md §Coder]; total download for Coder **[not recorded]** (sister ISTA sizes: 66–76 GB [doc] — not transferable, marked as such) | Experts-in-RAM design (32 GB RAM class + "enough GPU memory" [doc, §Coder]); shard-2 lookup on SSD for full sizes | **Yes (hybrid/RAM-led)**, GPU size needed **[not recorded]** for Coder specifically | General fit table: 20 GB→2 parallel [doc, TERMINAL_LAUNCH step 6]; family slot cost **[not recorded]** | Reject for *first* trial: largest unquantified download; pruned model "weaker outside code" [doc, §Coder] | **Not run — [not recorded]** (0/1) |
| 5 | Inkling-2-Mini `SQ-15` `--family inkling-2-mini --model SQ-15` | File **14.3 GB**, typical hardware "16 GB GPU, 24 GB Mac, or 12 GB hybrid"; + vision 0.64 GB + DFlash2 0.55 GB [doc, MODELS.md §Inkling-2-Mini] | Dedicated `strata-inkling` engine; DFlash2 drafter on every device [doc] | **Yes** by documented typical hardware | Parallel: family runs "up to 64" requests, fitted at launch with plain-words refusal if slots do not fit [doc, TERMINAL_LAUNCH.md flags]; @32K slot cost **[not recorded]** in fetched docs | Reject for *first* trial: coding/OpenCode-specific evidence **[not recorded]** in fetched docs | **Not run — [not recorded]** (0/1) |
| 6 | Ornith-1.5-35B-A3B `Q4_K_M` `--family ornith --model Q4_K_M` | File **21.7 GB**; RAM planned **21.7 GB** [doc, MODELS.md §Ornith-1.5-35B-A3B] | Same arch/engine path as Qwen3.6 [doc]; on RTX 3090 24 GB only **1.65 GiB** of weights stayed on card [doc] — RAM-led placement | **Yes (hybrid)** by the Qwen3.6 path | Same flags/parallel claims as Qwen3.6 [doc]; 20 GB slot count **[not recorded]** | Reject for *first* trial: **duplicate/overlap of #1** (same architecture, same engine path [doc]) with no documented coding advantage | **Not run — [not recorded]** (0/1) |
| 7 | **Baseline:** QuantTrio Qwen3-Coder-30B-A3B AWQ on vLLM 0.12.0 (GPU 3) | Shards 16,809,457,184 B = 15.66 GiB on disk [observed, 03 §1]; loads 15.7349 GiB VRAM [observed, 03 §3] | All weights in VRAM (vLLM rule); KV pool 2.21 GiB / 48,208 tokens [observed] | **Yes — measured** | 32,768 max len; 1.47× concurrency @32K; `--max-num-seqs 4` [observed, 03 §3] | **Keep running** (incumbent; trial runs beside it) | **Ran: 5/5 chat requests HTTP 200** [observed, 03 Table C]; OpenCode tool/streaming **[not recorded]** in 03 |
| **Total** | **7 rows** | — | — | **7/7 startable on one 20,475 MiB card under their documented rules (6 by doc basis, 1 measured); 0/6 Strata rows measured on megabeast** | — | **1 trial (#1), 1 keep (#7), 5 reject-for-first-trial (#2–#6)** | **Strata correctness on this host: 0 runs / 6 candidates; baseline chat correctness: 5/5** |

*Disk check for the trial candidate [inferred]:* 22.9 GB (vision off) against 295G free at serve time [observed, 03 §1] leaves ≈272G before the Terminal/engine downloads, whose native sizes are **[not recorded]** — hence the `--plan` gate in §8 (abort/re-evaluate if the plan's download total is unexpectedly large; the trial-design gate value is stated in §8, it is not a Strata doc figure).

*Excluded without a row (denominator note):* the full README catalog also lists DeepSeek-V4.1-Flash-1214 (96.71 GiB+ packs), Mistral 5 NemoChonk Nano (35.53–47.22 GiB), Ling 3.2 Air SQ-96 (80.88 GiB), Tencent Hy4-Flash (62.0 GB file **+** 67.6 GB Engram SSD shard), Meta Muse-Glimmer 1.5 30B (10.23–12.52 GiB ISTA packs), and the larger Flash-Next/Unsloth/NVFP4/Gyro packs [doc, README.md §Models; MODELS.md]. Exclusion rule for this eval: no row unless the fetched docs give a ≤24 GB-class typical-hardware/hybrid fit **and** a coding/OpenCode-relevant surface; Muse-Glimmer's fetched README entry gives sizes but no coding-specific evidence, so it is excluded by that stated rule — **[not recorded]** would be needed to include it, and including it would not change the single first-trial candidate.

*Speed evidence (other hardware, not transferable as a megabeast claim):* Qwen3.6 `UD-Q4_K_XL` decode measured 117.8 tok/s on Radeon AI PRO R9700 32 GB and 59.7 tok/s on RTX 3060 12 GB hybrid [doc, MODELS.md §Qwen3.6 decode table]; batch aggregate on RTX 3060 hybrid at 4 requests = 99.3 tok/s vs llama.cpp 63.0 on the same file [doc, QWEN36.md §History]. All are **[doc, other hardware]**; speed on a 20,475 MiB Ada card is **[not recorded]**.

---

## 5. Multi-GPU roles, and coexistence with the current vLLM (vs replacement)

### 5.1 Roles [doc, MULTI_GPU.md]

| Role | What it does | Relevance here |
|---|---|---|
| Main | Last split stage: output head, draft layer, verify window. Exactly one per split. | Trial uses a **single** card, so no split is formed |
| Helper | Holds a share of layers + expert cache in a split | Not used in the trial |
| Off | Card untouched by Strata | **Required state for GPUs 0, 3, 5 (and the other spares) during the trial** |

Mechanics that matter: a split is **pipeline (layer) parallelism, not tensor parallelism** — layers are cut into contiguous ranges, each card also keeps a copy of the dense weights by default (trimmed per-stage by default per §"Turning a default off"), plus ~2 GB estimated buffers per extra card [doc, MULTI_GPU.md]. Cards under 4 GB are not listed; ≤8 GB cards start Off beside bigger ones [doc]. On the command line: `--gpu 0,1` or `--gpu-roles 1=main,0=helper` (cards not named are Off) [doc, MULTI_GPU.md §Using it; TERMINAL_LAUNCH.md §The screens]. **Mixed makes are never split** (one engine = one make) [doc].

### 5.2 Coexistence with vLLM on GPU 3 — the trial shape

*Decision:* coexist, do not replace. The two services are independent processes on **different GPUs and different ports** (vLLM `127.0.0.1:9412` [observed]; Strata trial `127.0.0.1:18080`, §8). Strata is pinned to one spare card with `--gpu <N>`; it never forms a split in this configuration, so MULTI_GPU's split costs do not arise.

*What could still interfere* (each item is a trial check in §8, not a doc guarantee):

- GPU enumeration: Strata must be verified (plan output + `:9014/status` after launch) to place memory only on the chosen spare GPU. The proof pattern is the one `03` used: GPUs 0/5 (and here also GPU 3) byte-identical before/after [observed method, 03 §6].
- CPU/RAM contention: hybrid Strata modes use a host expert arena + CPU pool [doc]; megabeast also runs miraz apps and other tenants [observed, 01 §4]. Free RAM/CPU headroom at trial time is **[not recorded]**.
- "Two models on two cards" inside Strata is documented as measured only on AMD; for NVIDIA the docs state the same app code drives it "but two models on two NVIDIA cards were not run" [doc, MULTI_GPU.md §Two models]. That is a *different* configuration from vLLM+Strata coexistence (separate engines/processes): coexistence itself is **[not recorded]** upstream and is exactly what the trial proves or refutes.
- Port collision: Strata's default port is 8080 [doc, AI_REFERENCE.md]; the trial's 18080 must be verified free (no listener recorded at eval time on megabeast for 18080 — **[not recorded]**, check in operation 1 of §8).

### 5.3 Replacement — rejected for now

Replacement would retire a service with measured serving (weights loaded, 48,208-token KV pool, 5/5 chat HTTP 200 [observed, 03]) in favour of a stack with 0 runs on this host. Strata's own semantics also make replacement disruptive: starting different choices on a serving model requires `--restart` (answers in progress stop) or a different port [doc, TERMINAL_LAUNCH.md §Launching while a model is serving]. Replacement can be reconsidered only after the §8 trial records tool-call/streaming parity in a real OpenCode session; that decision belongs to the owner after the trial stage, not to this eval.

---

## 6. Access and security on a shared server: `--access lan` + key vs local + SSH tunnel

### 6.1 What Strata provides [doc, SECURITY.md; TERMINAL_LAUNCH.md §The screens step 9]

| Mode | Reachability | Authentication [doc] |
|---|---|---|
| `local` (default) | `127.0.0.1` only | None needed; Host check still applies when no key is set (known names only, else 403) |
| `lan` | LAN address | Strata makes an API key (`--access lan`); key required on `/v1/*` **and** on state-disclosing endpoints (`/status`, `/metrics`, `/settings`, `/mcp`, `/props`, `/slots`, `/api/requests`, `/config`) and every POST; constant-time comparison |
| `cloudflare` / `tailscale` | Public tunnel / tailnet | Key recommended; warning stronger on Cloudflare; `--no-api-key` still starts the server (warns, never refuses) |

Additional documented properties: CORS is **off** unless origins are listed (then `/v1/*` only); browser-Origin POSTs to `/v1/*` without a key get 403 unless trusted; settings/load/unload/MCP changes are accepted only as JSON from Strata's own page or trusted origins; MCP tools are **opt-in** (only servers placed in the run config) and "run with your user's rights" — i.e. the service owner's rights [doc, SECURITY.md §What the server exposes]. The desktop "Share with other devices" path uses a separate key-protected listener answering only model endpoints [doc, SECURITY.md §The desktop app and the Terminal].

### 6.2 Multi-user shape — the unstated parts

- **One owner process per installation** starts/ends the engine; on Linux the control channel is a private Unix socket "in a folder only you can open" [doc, SECURITY.md]. Consequence: launch/stop/preset/key operations (`strata launch --stop`, `--show-key`, `--restart`) are exercised by the installing user (`muja` in the trial); other team members are *consumers* of the HTTP API, not co-operators. That matches a single-operator service model; it is **not** a per-user control plane.
- **One shared API key** is the documented LAN credential ("The key clients must send" [doc, TERMINAL_LAUNCH.md flags]). No per-user keys, quotas, or usage attribution are documented — fairness/identity among 1–3 concurrent users on shared parallel slots is **[not recorded]**. (The current vLLM service has the same shape in practice: one endpoint, `--max-num-seqs 4`, 1.47× concurrency at 32K [observed, 03 §3] — but vLLM's 03 doc at least records the pool size; Strata slot counts here are doc-planned, §4.)
- Anyone holding the LAN key reaches the model endpoints; key distribution/revocation per person is **[not recorded]**.

### 6.3 Decision for the trial: `local` + SSH tunnel (same pattern as the incumbent)

Loopback bind inherits per-user SSH authentication, creates **no new secret to distribute or leak**, and is the access path already proved end-to-end for vLLM in `03` §6 (tunnel test: health/models/chat all HTTP 200 through `ssh -L`) [observed]. The LAN+key mode remains available later if tunnel UX fails for a user, with the documented key protections above — but on a shared host with `miraz` co-tenant services also listening on LAN ports [observed, 01 §4a], widening exposure before the tool-call proof exists buys risk without buying evidence. Trial rule: **`--access local` only; no MCP servers added to the run config; no `--no-api-key` LAN variant.**

---

## 7. What `strata connect opencode --check` proves — and does not prove

[doc, TERMINAL_LAUNCH.md §Connect your apps: `strata connect`] `strata connect opencode` prints the OpenCode file/environment with address, key, model and context filled in; `--write` writes it after a backup; **`--check` sends one prompt and one tool call the way that app does**. With `--output json` the result object carries `checks` (per-check `name`, `ok`, `detail`, `seconds`) and `ok` is **true only when both checks passed**; exit code 0 = both worked, 1 = a check failed or the server was unreachable.

| Proved by a passing `--check` (this server, this model/context, this day) | Explicitly **not** proved |
|---|---|
| The named server address/port/key/model/context configuration is accepted by the server as OpenCode will present it [doc] | Sustained streaming behaviour in a live OpenCode session — whether the check's transport streams is **[not recorded]** in the fetched docs; a live session must observe it (§8) |
| One prompt round-trip succeeds in OpenCode's format [doc] | Multi-turn agent loops (repeated tool calls, edits, shell slots over a long session) — **[not recorded]** |
| One tool call round-trips "the way that app does" [doc] | Coding quality vs the incumbent AWQ model — **[not recorded]** on this host for either stack beyond 03's smoke shapes |
| (Negative form) a failing check names which of the two checks failed, or unreachability [doc] | Concurrency/fairness under 2–3 simultaneous OpenCode sessions, context beyond the checked size, or speed/tok-s on Ada — all **[not recorded]** |

Two scope notes from the same doc: "Each configuration was tested against a Strata server **at 32K context**" [doc] — matching the trial's `--context 32k`; and AI_REFERENCE.md warns: "Do not mistake printed configuration or an older tested version for a successful check of the current setup" [doc]. The monitor's Connect view keeps the same separation as this eval's rules: a **Vendor tested** column (version the maker tested) vs a **This server** column (Not checked / Passed / Failed) [doc, TERMINAL_LAUNCH.md §After the start]. Accordingly §8 records the `--check --output json` artifact itself, not a verbal "it connected".

---

## 8. Recommendation restated, with the exact first commands for the next stage

**Recommendation (exactly one): trial-alongside-on-spare-GPU** — Strata Terminal native install under `muja`, first candidate `Qwen3.6-35B-A3B UD-Q4_K_XL` (`--family qwen36 --model UD-Q4_K_XL`), `--context 32k --parallel 2 --vision off --access local --port 18080`, pinned to the freest spare ours-owned GPU measured at trial time, vLLM on GPU 3 untouched. **Nothing in this section was run in this stage** (0 SSH, 0 installs).

*Stage accounting for the next stage (pre-registration):* each numbered operation = **at most one SSH connection** from the Windows client; HTTP `:9014/status` checks cost 0 SSH. GPU numbers below are `nvidia-smi` indices as recorded in 01/03. `<FREEST-OURS>` = the spare GPU (1, 2 or 4) with the most free MiB at operation-1 measurement — never 0, 3 or 5.

```bash
# --- Operation 0 (no SSH): baseline snapshot from this machine ---
# GET http://192.168.55.23:9014/status  -> record used-MiB per GPU.
# Gate: GPU3 shows the incumbent loaded; note GPUs 0/5 baselines for the after-check.

# --- Operation 1 (1 SSH, read-only + fetch script only; no install yet) ---
ssh muja@192.168.55.23   # BatchMode=yes, ConnectionAttempts=1; one batched read script
nvidia-smi --query-gpu=index,memory.total,memory.used,memory.free --format=csv
df -h / ; free -h ; ss -ltnp | grep -E ':(18080|9412|8080)\b'   # port 18080 must be free
curl -fsSLO https://github.com/Niko1221/Strata/releases/latest/download/install.sh
less install.sh        # read before executing (SECURITY.md advice); confirm: home-folder
                       # unpack, SHA-256 + signed-feed check, PATH only, no admin, no GPU touch
# Gate: script matches its documented behaviour (§3.1). If not -> stop here, report.

# --- Operation 2 (1 SSH): install the inspected script, pin the version in the record ---
sh install.sh
~/.local/bin/strata --version        # record exact version string in the trial log
# Gate: version succeeds on this host; record it (docs describe 0.2.44; latest may differ).

# --- Operation 3 (1 SSH): plan only — nothing downloads, nothing is served ---
~/.local/bin/strata launch --plan --family qwen36 --model UD-Q4_K_XL
# then re-plan with the trial flags (all documented strata launch flags [doc, TERMINAL_LAUNCH.md §Flags];
# if this build's --plan rejects any flag, record the rejection + `strata launch --help` output and
# fall back to the minimal plan above — do not guess a substitute flag):
~/.local/bin/strata launch --plan --family qwen36 --model UD-Q4_K_XL \
  --context 32k --parallel 2 --vision off --gpu <FREEST-OURS> --access local --port 18080
# Gates (all must hold, else stop and report to owner):
#  (a) plan names GPU <FREEST-OURS> only — never 0, 3, 5;
#  (b) download total is of the documented order (model 22.9 GB + engine [not recorded]);
#      trial-design abort threshold: plan download > 100 GB -> stop, re-evaluate
#      (this threshold is this eval's trial rule, not a Strata doc figure);
#  (c) fit label is not "does not fit" for 1 card at 32k/parallel 2.

# --- Operation 4 (1 SSH, long-lived): launch + status ---
~/.local/bin/strata launch --family qwen36 --model UD-Q4_K_XL --context 32k \
  --parallel 2 --vision off --gpu <FREEST-OURS> --access local --port 18080 \
  --yes --no-tui
~/.local/bin/strata launch --status
# (server keeps running after the command returns [doc, AGENTS.md step 3])
# Then (no SSH): GET :9014/status again.
# Gate: only GPU <FREEST-OURS> rose; GPUs 0, 3, 5 unchanged vs operation 0.

# --- Operation 5 (1 SSH): the tool-call proof artifact ---
~/.local/bin/strata connect opencode --check --url http://127.0.0.1:18080 --output json
# Gate: "ok": true (both checks) and exit code 0 [doc, §7]. Record the JSON verbatim.
# If ok=false: record which check failed; do not widen access to "fix" it.

# --- Operation 6 (1 SSH tunnel from the client, then client-side config print) ---
ssh -o BatchMode=yes -o ConnectionAttempts=1 -o ExitOnForwardFailure=yes \
    -N -L 18080:127.0.0.1:18080 muja@192.168.55.23
~/.local/bin/strata connect opencode --url http://127.0.0.1:18080   # print only; --write
# is a separate, owner-visible step (it backs up what it replaces [doc]) — not in the trial op.

# --- Rollback (1 SSH, any time): stop only the trial service ---
~/.local/bin/strata launch --stop
# then (no SSH): GET :9014/status -> spare GPU freed; GPU3 incumbent still serving.
```

*What the next stage owes beyond `--check` before any adoption decision:* (1) a real OpenCode session over the tunnel recording streaming + a multi-step tool loop (the property §7 says `--check` does not prove); (2) a same-prompt coding smoke comparison against the incumbent, with the measurement rule stated as in `03` §5; (3) a 2-session concurrency observation at `--parallel 2` (2026-12-29 host state; slot behaviour on 20,475 MiB is **[not recorded]** until then); (4) the `--plan` + `--check` JSON artifacts saved with the trial report. If (1) fails, the trial stops — Strata stays a PC-side curiosity and vLLM remains the coder; that outcome is a *correctness* result, not a reason to widen LAN exposure.

---

## 9. Comparison: current vLLM vs the Strata trial candidate

*Column definitions:* `Criterion` = the decision-relevant property; each stack cell is tagged [observed]/[doc]/[not recorded] with its artifact. Denominator = **10 criteria × 2 stacks = 20 cells**. *Decision* and *correctness* are reported in the last two rows separately, never merged.

| # | Criterion | Current: vLLM 0.12.0, `qwen3-coder` AWQ, GPU 3 | Alternative: Strata Terminal, Qwen3.6 `UD-Q4_K_XL`, 1 spare GPU |
|---|---|---|---|
| 1 | Status on megabeast | **Serving now** (tmux `qwen3-coder`, loopback 9412) [observed, 03 §3/§7] | **0 runs** [not recorded] — trial (§8) would be the first |
| 2 | Model / quant | QuantTrio Qwen3-Coder-30B-A3B AWQ 4-bit, 15.66 GiB shards [observed, 03 §1] | Qwen3.6-35B-A3B Unsloth UD-Q4_K_XL GGUF+MTP, 22.9 GB file [doc, MODELS.md] |
| 3 | VRAM accounting (20,475 MiB) | Weights 15.7349 GiB in VRAM + KV pool 2.21 GiB / 48,208 tok [observed, 03 §3] | Hybrid: dense+slots on card, experts VRAM/RAM split; 2 slots @32K ≈ 3.14 GB [doc+inferred, §4] |
| 4 | Context / concurrency (measured) | 32,768 len; 1.47× @32K; `--max-num-seqs 4` [observed, 03 §3] | 32k planned; parallel 2 planned, max 8 [doc]; on-host slot count **[not recorded]** |
| 5 | Throughput (measured, stated rule) | 55.157 tok/s loopback coding (320 tok / 5.802 s wall, end-to-end) [observed, 03 §5] | **[not recorded]** on Ada/this host (other-hardware figures §4 only) |
| 6 | Install footprint / privileges | Already installed (venv + HF cache); no new install to keep serving [observed, 01/03] | No-admin home install + engine + 22.9 GB model; native sizes **[not recorded]**, `--plan` gates (§8) |
| 7 | Access / security | Loopback + SSH tunnel; no token exists [observed, 03 §6] | Loopback + SSH tunnel planned (same pattern); LAN mode = 1 shared key, documented endpoint key checks [doc, §6] |
| 8 | OpenCode tool-calling proof | **[not recorded]** in 03 (chat-only, non-streaming) [observed absence, 03 Table C] | `--check` = 1 prompt + 1 tool call, OpenCode-shaped, `ok`=both [doc, §7] — on-host result **[not recorded]** until §8 op 5 |
| 9 | Model selectability | One served model; change = relaunch with new launcher/GPU edit [observed, 03 §7] | Presets + per-port launches; switching a serving model = `--restart` (answers stop) or a new port [doc, TERMINAL_LAUNCH.md] |
| 10 | Maturity / audit | vLLM 0.12.0 release line, already running here [observed]; upstream audit status out of scope for 01–03 | Custom cleanroom engine; signed-update feed; **no outside security audit yet** [doc, SECURITY.md] |
| **Total** | **10 criteria** | **Measured on host: rows 1–7, 9(partial); not recorded: rows 8, 10-scope** | **Documented: rows 2–4, 6–10; measured on host: 0/10** |

*Decision (separate from correctness):* **keep vLLM as the production coder; run Strata as a loopback trial on a spare GPU** (§8). *Correctness:* vLLM correctness on this host = serving + 5/5 chat HTTP 200 [observed, 03]; Strata correctness on this host = **[not recorded]** (0 runs). Neither statement substitutes for the other.

---

## 10. Risks and unknowns carried into the trial

1. **Custom engine, fast-moving surface.** Strata forbids llama.cpp/ggml-derived code (cleanroom checks in its own CI) [doc, AGENTS.md]; Qwen4's engine routing changed by owner decision in Dec 2026 (main-engine move, `STRATA_QWEN4_ON_MAIN` retired) [doc, QWEN4_35B.md §0] — churn is documented, and the trial candidate (#1) avoids the newest arch, but upstream change risk remains. The v0.2.38-vs-0.2.44 skew inside Strata's own docs (§2) is a small concrete example.
2. **No outside security audit; first-install trust rests on the GitHub release** [doc, SECURITY.md]. Mitigations in §8: read the saved installer, loopback-only, no MCP servers, no LAN key distribution during the trial.
3. **Single-operator control plane + one shared LAN key (if LAN is ever enabled); per-user fairness/identity [not recorded]** [doc, §6.2]. On a shared server this is an operational-design question the trial must surface, not assume away.
4. **Hybrid-mode numerics:** on cards that do not hold every expert, Qwen3.6 text "can differ a little" between solo and batched runs (CPU/GPU rounding differs by placement) [doc, QWEN36.md §Several requests]. For agentic tool use this means run-to-run variance under load is a documented possibility, not a defect claim — the trial's live-session observation (§8) should look for it.
5. **Exact 20,475 MiB slot count for Qwen3.6 [not recorded]** (documented brackets: 16 GB→2 slots @32K, 12 GB→0 @32K [doc]; general fit table 20 GB→2 [doc]). The engine's refusal-with-numbers behaviour [doc] makes a wrong guess fail loudly at launch rather than silently degrade — but a refusal at `--parallel 2` would send the trial to `--parallel 1` + 32k (still a valid tool-call proof), recorded as a trial correction.
6. **Native download sizes [not recorded]** (Terminal archive, engine package); Docker's published image size (route B, §3.1) does not transfer to the native route. Disk headroom is ample for the model (272G remaining after 22.9 GB [inferred]) but the `--plan` gate (§8) is what converts "[not recorded]" into a number before any download.
7. **Streaming and multi-step agent behaviour in OpenCode [not recorded]** for Strata from fetched docs (§7); equally **[not recorded]** for the incumbent in 03. The sibling `agentic-proof` workstream owns the vLLM-side proof; §8's live-session requirement owns the Strata-side equivalent. Neither is claimed here.
8. **Coexistence contention** (CPU pool, RAM arena, page cache pressure on 184 GiB shared with co-tenants) — **[not recorded]**; operation-0/1 re-measurement is the control [observed method, 01/03].

---

## 11. Stage accounting

Stage 4 (`strata-eval`) of the local-LLM goal. **Inputs:** 3 local docs (01, 02, 03) + 12 Strata primary documents (§2) + 1 repository-state fetch (stars/commits, §2). **Output:** this file (1 doc), 0 remote changes. **Candidates considered:** 7 rows (§4). **Removed from first-trial consideration:** 5 of 6 Strata candidates — split by reason, measurability from saved/fetched data stated per split:

| Removal reason (this eval's rule) | Count | Rows | Measurable from fetched data? |
|---|---:|---|---|
| Duplicate/overlap (same arch + engine path as #1) | 1 | #6 Ornith | Yes — MODELS.md states same arch/path [doc] |
| Wrong fit for one 20,475 MiB card | **0** | — | Yes — §4: all 6 are hybrid/targeted-startable by doc basis; none removed on fit |
| Wrong object for a *first* trial (evidence/download/label ambiguity, §4 per-row) | 4 | #2, #3, #4, #5 | Yes for the stated reason per row (doc-cited); the *consequence* (would #2 work instead?) is **[not recorded]** |
| Unclassifiable from saved data | 0 | — | — |
| **Total removed / kept** | **5 removed, 1 trial (#1), 1 incumbent kept (#7)** | **7 rows** | — |

**SSH connections used by this stage: 0. Installs: 0. Remote writes: none.** Local writes: this file only. No secret values appear in this document; no API key was created (no LAN listener was started, §6.3).

*Repository-rules note for the owner:* CLAUDE.md's reporting rules are applied above (denominators, totals, decision≠correctness, [not recorded] where absent). Per the squad brief, a review of this evaluation should be arranged by the owner once — this worker does not launch reviewers.

## Sources

- Local (stages 1–3, all 2026-12-29): `docs/local-llm/01-inventory.md` (Tables 2a/2b/3a/4a, §5–§6), `02-model-choice.md` (Answer first, §1–§4), `03-setup-proof.md` (§1, §3, §5 Table C, §6, §7).
- Strata upstream (fetched 2026-12-29, `main`): `README.md` (§Models, §Install, §Hardware, §Tools), `AGENTS.md` (versions, install sequence, cleanroom rules), `docs/TERMINAL_LAUNCH.md` (flags, parallel-fit steps, `--check` semantics, launching-while-serving), `docs/MODELS.md` (Pick by memory, Qwen3.8-Flash-Next/Coder, Qwen3.6-35B-A3B, Ornith, Inkling sections), `docs/AI_REFERENCE.md` (0.2.44 review note, family/quant index, API + connect table), `docs/INSTALL.md` (What you need, The app, The Terminal, Older CPUs), `.github/SECURITY.md` (server exposure, owner channel, signed updates, `curl|sh` trust, audit status), `docs/QWEN36.md` (slot costs, hybrid table, limits, history measurements), `docs/QWEN4_35B.md` (§0 engine decisions, §4–§6 KV/parallel, §13 `sm_89`, §14 GSQ sizes/VRAM), `docs/MULTI_GPU.md` (roles, split mechanics, two-models caveat), `docs/DOCKER.md` (image table/sizes, root-inside-container, Qwen3.6-on-A4000 history), `docs/CAPABILITIES.md` (v0.2.38 NVIDIA-Linux rows — skew flagged §2). Base: `https://github.com/niko1221/strata` (case-insensitive redirect to `Niko1221/Strata`).
- Arithmetic in §4/§9 was recomputed from the tagged inputs above with the rules stated inline (e.g. 20,475/1024 = 19.995 GiB; 15.54+21.76+0.9 = 38.2 GB; 2×1.57 = 3.14 GB; 20,475−15,932 = 4,543 MiB) — **[inferred]**, not new measurements.
