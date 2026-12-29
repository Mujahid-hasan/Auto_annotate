# 02 — Model choice: best-fit coding model for one GPU on `megabeast` (192.168.55.23)

**Date:** 2026-12-29. **Inputs:** `docs/local-llm/01-inventory.md` (the only hardware/runtime source; **zero SSH connections used in this task** — no re-inventory was run). **Use case:** coding only; 1–3 concurrent users (assumed per task brief; no local user-count measurement exists — **[not recorded]**).
**Evidence tags:** **[observed]** = measured in the inventory; **[doc]** = read from a repo doc or a fetched model card/repo metadata; **[inferred]** = arithmetic from tagged inputs, not a measurement; **[not recorded]** = not in any fetched source. No model was loaded, benchmarked or served in this task, so every speed/quality-in-practice claim is **[not recorded]** unless a cited source says otherwise.

---

## Answer first — the single recommendation

**Switch. Do not keep the current model on one GPU.**

Serve exactly this, on **one** GPU:

| Item | Exact value |
|---|---|
| Repo | `QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ` |
| Quantization / files | AWQ 4-bit; `model-00001-of-00006.safetensors` … `model-00006-of-00006.safetensors` (shard sum 16,809,457,184 B = 15.66 GiB [doc, HF API `usedStorage`]) |
| Runtime | vLLM 0.12.0 in `/home/muja/auto-annotate/venv` [observed in inventory] — already installed, no new runtime needed |
| GPU | 1 × ours-owned RTX 4000 Ada (GPU 3 was freest at inventory: 19,689 MiB free; re-check free VRAM before launch; never GPU 0/5, `miraz`-owned [doc]) |
| Port / served name | `9412` (existing coder port) / `qwen3-coder` |
| Launch flags | see box below |

```bash
CUDA_VISIBLE_DEVICES=<freest-ours-GPU> PYTORCH_ALLOC_CONF=expandable_segments:True \
vllm serve QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ \
  --served-model-name qwen3-coder \
  --tensor-parallel-size 1 \
  --quantization awq_marlin \
  --max-model-len 32768 \
  --max-num-seqs 4 \
  --kv-cache-dtype fp8_e5m3 \
  --gpu-memory-utilization 0.95 \
  --host 0.0.0.0 --port 9412
```

*Rule:* `serve-fix` must confirm every flag exists in the installed `vllm serve --help` (0.12.0) before launching — the serving facts below come from current Context7 docs, which may be newer than 0.12.0 (see §5). `--enable-expert-parallel` is **omitted for TP=1**; the quantizer's README requires it even at TP=2 [doc], so if the 0.12.0 startup demands it, add it — that is a launch correction, not a model change. `--disable-custom-all-reduce` is **not** carried over: inventory records it was needed for TP=2 on sm_89 [doc], and TP=1 has no tensor-parallel collectives.

**Why this one, in one line:** it is the largest credible coding model whose *measured file size* (15.66 GiB) leaves real KV-cache room on a 19.23 GiB-free card — 15.66 + 1.50 GiB FP8 KV @32k = 17.16 GiB, a **[inferred]** lower bound before activations/CUDA graphs — while the current 32B AWQ does not fit at all (§2 verdict).

**Honest caveats attached to this recommendation (they are part of it, not footnotes):**
- The quantizer's own README warns this model *"suffers from significant loss under 4-bit quantization"* [doc, fetched QuantTrio README]. `serve-fix` must run a real coding smoke test and record the result; quality in practice on this host is **[not recorded]**.
- That README's example command names a *different* repo (`tclf90/Qwen3-Coder-30B-A3B-Instruct-AWQ`), TP=4 and `vllm==0.10.0` [doc] — source discrepancy recorded here, not silently smoothed over. The QuantTrio repo itself exists, is AWQ-tagged, and its file table says `16GB` [doc].
- Weights + KV is a **lower bound**. Activations, CUDA graphs and the observed 454 MiB/GPU unaccounted gap [observed] come on top; only a real single-GPU load (serve-fix) verifies fit.

---

## 1. Constraints (denominator = the single target GPU)

*Column definitions:* `Value` = the number used in every fit calculation below; `Source` = where it was measured/read. No matching/gold adjudication applies to hardware facts.

| Constraint | Value | Source |
|---|---|---|
| Card total | 20,475 MiB = 19.995 GiB | [observed] inventory Table 2b |
| Freest ours-owned GPU free VRAM (GPU 3) | 19,689 MiB = 19.23 GiB | [observed] inventory Table 2b |
| Other ours-owned candidate free VRAM (GPU 1) | 19,285 MiB = 18.83 GiB | [observed] inventory Table 2b |
| GPUs excluded (miraz) | GPU 0, GPU 5 | [doc] inventory §2 |
| Unaccounted VRAM per GPU (total − used − free) | 454 MiB | [observed] inventory Table 2b |
| RAM / disk free | 184 GiB RAM; 311G free on `/` | [observed] inventory §2 |
| Runtimes present | vLLM 0.12.0 (venv), Ollama 0.23.2 (loopback only), Docker 29.9.3; no standalone llama.cpp/LM Studio | [observed] inventory Table 3a |
| **Total** | **1 target GPU class; planning ceiling = 19.23 GiB free (GPU 3 at inventory time)** | **[inferred]** choice of ceiling; serve-fix must re-measure free VRAM at launch |

Answers below are checked against **both** ceilings where it matters: a candidate that only fits the 19.995 GiB card total but not the 19.23 GiB free figure is marked accordingly.

---

## 2. Single-GPU-fit verdict for the current "35B" — direct answer

**There is no current 35B coder, and the model that *is* configured does not fit one GPU.**

1. **What is actually configured** [observed]: `launch_coder_only.sh` defaults to `Qwen/Qwen2.5-Coder-32B-Instruct-AWQ`, TP=2 on GPUs 2,3, port 9412, `MAXLEN=8192`. No "35B" string appears in the launcher or repo docs (inventory §5). Whether any 35B weights sit in the 35G HF cache is **[not recorded]** (inventory §5b query defect).
2. **No `Qwen3-Coder-35B-A3B` exists in Qwen's official HF listing** [doc]: the author search (`author=Qwen&search=Coder`) fetched for this task returns, among others, `Qwen3-Coder-30B-A3B-Instruct`, `Qwen3-Coder-480B-A35B-Instruct` (480B total / 35B *active* — a different thing), `Qwen3-Coder-Next` (79.67B total, BF16 file 159,364,791,099 B = 148.4 GiB [doc, HF API] — excluded), and the Qwen2.5-Coder sizes. No 35B-total Coder repo is in that list. The task-named `Qwen3-Coder-30B-A3B-Instruct-2507` repo also returned HTTP 401 from the HF API [observed fetch] — the servable official repos are `Qwen/Qwen3-Coder-30B-A3B-Instruct` and `…-FP8` [doc]. Do not put `-2507` in a launch command.
3. **The actual current model (32B AWQ) does not fit one GPU for serving** [inferred lower bound + doc measurement]: official AWQ file size 19,329,137,099 B = **18.00 GiB** [doc, HF API `totalFileSize`]; repo docs record **18.16 GiB** of weights in VRAM [doc via inventory §6] — the 0.16 GiB gap is *not reconciled* here (file bytes vs loaded-VRAM accounting is **[not recorded]**). Even using the smaller 18.00 GiB: 18.00 + 2.00 GiB BF16 KV at the launcher's own 8192 context = **20.00 GiB ≥ 19.995 GiB card total**, before activations, CUDA graphs or the 454 MiB unaccounted gap. Repo docs record exactly this failure: `TP=1 OOMs — ValueError: No available memory for the cache blocks` [doc via inventory §6]. Current model on one GPU: **NO**.
4. **Hypothetical 35B-total model** [inferred bounds only, arch unknown]: at Q4_K_M's 4.8944 bpw [doc, llama.cpp quantize table via Context7] weights alone would be 35×10⁹ × 4.8944 / 8 / 2³⁰ = **19.94 GiB** → NO. At a nominal 4.0000 bpw they would be 16.30 GiB → weights-only fit, but no such model was found to serve. Verdict for the hypothetical: **not servable as named; do not plan around it.**

*Decision vs correctness:* the "keep" decision is rejected on physical fit (correctness of any served output was never tested single-GPU; TP=2 serving is currently **down** [observed, inventory §4]).

---

## 3. VRAM math rules (used for every number in §4)

| Quantity | Rule | Source |
|---|---|---|
| Weight GiB (measured files) | file bytes / 2³⁰, from HF API `totalFileSize` / `usedStorage` or single-file sizes | [doc] HF API responses fetched 2026-12-29 |
| Weight GiB (derived quants) | params × bpw / 8 / 2³⁰; bpw: Q4_K_M 4.8944, Q5_K_M 5.7036, Q8_0 8.5008 | [doc] llama.cpp `tools/quantize` table via Context7 **[estimate]** wherever used |
| KV cache per token (BF16) | 2 (K+V) × layers × KV-heads × head_dim × 2 B | [inferred] from each model's fetched `config.json` (dims in §4 notes) |
| KV cache FP8 | half of BF16 (1 B/elem) | [inferred] |
| DeepSeek MLA KV per token | 27 layers × (kv_lora_rank 512 + qk_rope 64) × 2 B = 31,104 B | [inferred] from fetched `config.json` **[estimate]** — MLA stores the compressed latent, not per-head K/V |
| Fit test | weights + KV ≤ 19.23 GiB (GPU 3 free) **and** ≤ 19.995 GiB (card total); activations/CUDA graphs/driver **excluded** → every total is a **lower bound** | [inferred] |

Stated context lengths: **8192** (current launcher `MAXLEN` [observed]) and **32768** (planning length for coding; Qwen3-Coder's own card advises reducing to 32,768 on OOM [doc]). FP8 KV is shown only where it changes the verdict.

---

## 4. Comparison table (denominator = 10 candidate rows)

*Column definitions:* `Weights` = measured file GiB unless marked *(est.)*; `KV` = GiB for **one** sequence at the stated length (vLLM pools KV across sequences — Context7 §5 — so multiply by live sequences for concurrency headroom); `Total (lower bound)` = weights + KV, activations excluded; `Fits 1 GPU?` = physical fit only, **not** a quality judgement; `Decision` = this task's keep/switch choice per row. Quality/speed columns are deliberately separate: every entry there is sourced or "not recorded".

| # | Candidate (exact repo / quant / runtime) | Params / active | Weights [GiB] | KV @8192 BF16 [GiB] | KV @32768 BF16 [GiB] | Total lower bound @32768 [GiB] | Fits 1 GPU @32768? | Coding-quality evidence | Speed on this host | Decision |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|
| 1 | **CURRENT** `Qwen/Qwen2.5-Coder-32B-Instruct-AWQ` (AWQ 4-bit, vLLM) | 32.76B / 32.76B dense | 18.00 [doc] (18.16 VRAM [doc]) | 2.00 | 8.00 | 26.00 (FP8 KV: 22.00) | **No** — fails @8192 already (§2) | Vendor README: "matching GPT-4o" coding claim, 2024 context [doc]; numeric scores **not recorded** in fetched card text | **not recorded** (TP=1 OOM [doc]; TP=2 currently down [observed]) | Reject for 1 GPU |
| 2 | `Qwen/Qwen2.5-Coder-32B-Instruct-GGUF` Q5_K_M (llama.cpp/Ollama) | 32.76B dense | 21.66 [doc] | 2.00 | 8.00 | 29.66 | **No** — weights alone > card | same base model as #1; GGUF numeric scores **not recorded** | **not recorded** | Reject |
| 3 | `Qwen/Qwen2.5-Coder-32B-Instruct-GGUF` Q4_K_M (llama.cpp/Ollama) | 32.76B dense | 18.49 [doc] | 2.00 | 8.00 | 26.49 | **No** — 0.74 GiB left vs GPU3-free after weights, < KV @8192 | **not recorded** | **not recorded** | Reject |
| 4 | `Qwen/Qwen3-Coder-30B-A3B-Instruct` BF16 (vLLM) | 30.53B / 3.3B active [doc] | 56.87 [doc] | 0.75 | 3.00 | 59.87 | **No** | Card: agentic-coding strength, 262,144 native context [doc]; 30B numeric benchmark **not recorded** in fetched text | **not recorded** | Reject (size) |
| 5 | `Qwen/Qwen3-Coder-30B-A3B-Instruct-FP8` (official FP8, vLLM) | 30.53B / 3.3B | 29.04 [doc] | 0.75 | 3.00 (FP8 KV 1.50) | 32.04 | **No** — weights alone > card | **not recorded** | **not recorded** | Reject (size) |
| 6 | **`QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ`** (AWQ 4-bit, vLLM) ⭐ | 30.53B / 3.3B | **15.66** [doc] | 0.75 | 3.00 (FP8 KV **1.50**) | **17.16 w/ FP8 KV** (18.66 BF16 KV) | **Yes** — ≤19.23 both ways; FP8 KV leaves ~2.07 GiB for activations/graphs vs GPU3-free **[inferred]** | Quantizer warns "significant loss under 4-bit" [doc]; base-card claims as #4 | **not recorded** — MoE reads 3.3B active params/token [doc] is an architecture fact, **not** a measured speed | **RECOMMENDED — the one switch target** |
| 7 | `Qwen/Qwen2.5-Coder-14B-Instruct-AWQ` (AWQ 4-bit, vLLM) | 14.77B dense | 9.29 [doc] | 1.50 | 6.00 (FP8 KV 3.00) | 15.29 (12.29 w/ FP8 KV) | **Yes**, comfortably | Numeric scores **not recorded** in fetched sources | **not recorded** | Reject — fits, but smaller/older dense model chosen over #6; kept as documented fallback shape (§6) |
| 8 | `Qwen/Qwen2.5-Coder-14B-Instruct-GGUF` Q5_K_M (llama.cpp/Ollama) | 14.77B dense | 9.79 [doc] | 1.50 | 6.00 | 15.79 | **Yes** | **not recorded** | **not recorded** | Reject — runtime not standalone-installed [observed]; Ollama path needs ctx override (§5) |
| 9 | `Qwen/Qwen2.5-Coder-7B-Instruct` BF16 (vLLM) | 7.62B dense | 14.19 [doc] | 0.44 | 1.75 | 15.94 | **Yes** (weights) | **not recorded** | **not recorded** | Reject — fits on size only; far smaller model for a primary coding endpoint |
| 10 | `deepseek-ai/DeepSeek-Coder-V2-Lite-Instruct` GGUF Q4_K_M *(est.)* (llama.cpp) | 15.71B / MoE, 6 of 64 experts+2 shared per token [doc config] | **9.0 est.** [inferred: 15.71B × 4.8944 bpw] — no fetched GGUF file size | 0.24 (MLA) | 0.95 (MLA) | ~9.9 est. | **Yes** (estimated weights+KV) | **not recorded**; 2024 model, custom-code arch (`auto_map` in fetched config [doc]) | **not recorded** | Reject — estimate-grade evidence + custom-code serving risk; not needed when #6/#7 are measured fits |
| **Total** | **10 candidate rows evaluated** | — | — | — | — | — | **5 fit @32k lower bound (#6–#10, #10 estimated), 4 measured-fit (#6–#9), 5 do not fit (#1–#5)** | **0 locally measured quality scores; 0 locally measured speeds** | **all "not recorded"** | **1 recommended (#6)** |

*Config dims behind KV math [doc, fetched `config.json` files]:* 32B — 64 layers, 8 KV heads, head_dim 128 (hidden 5120); 14B — 48 layers, 8 KV heads, 128; 7B — 28 layers, 4 KV heads, 128; 30B-A3B — 48 layers, 4 KV heads, head_dim 128, 128 experts / 8 per token; DeepSeek-V2-Lite — 27 layers, `kv_lora_rank` 512, `qk_rope_head_dim` 64. Context ceilings [doc]: Qwen2.5-Coder cards state full 131,072 via YaRN beyond the 32,768 `config.json` length (GGUF metadata likewise says 131072); Qwen3-Coder-30B card states 262,144 native. Planning length here stays 32,768 because KV, not the card ceiling, is the binding constraint.

*Excluded without a row (denominator note):* `Qwen3-Coder-480B-A35B-Instruct` and `Qwen/Qwen3-Coder-Next` (79.67B total, 148.4 GiB BF16 [doc]) — no quant of either is a single-20 GiB-GPU candidate; the "-35B A3B" name covered in §2 does not exist as a repo [doc].

*Concurrency reading [inferred, vLLM pool model §5]:* row 6 with FP8 KV @32k needs 1.50 GiB per full-length sequence; a ~2.5 GiB KV pool **[estimate]** holds ~54,600 tokens total ≈ one 32k request plus partial others, or three ~16k requests. That matches the assumed 1–3 users; it does **not** support 3 simultaneous full-32k requests. `serve-fix` must read vLLM's actual startup line (`GPU KV cache size: … tokens, Maximum concurrency …`) and record it — Context7 troubleshooting doc [doc].

---

## 5. Runtime facts used (Context7, fetched for this task)

*Column definitions:* `Fact` = the serving behaviour relied on above; `Applies to` = which rows; `Source` = Context7 library + doc. **Version caveat:** Context7 returned current upstream docs; the box runs vLLM **0.12.0** and Ollama **0.23.2** [observed]. Treat flag *existence* as verify-on-box (`--help`), per QuantTrio's own `vllm==0.10.0` example [doc].

| Fact | Applies to | Source |
|---|---|---|
| vLLM sizes KV from the memory budget (`--gpu-memory-utilization` × total) **minus weights, activations and CUDA-graph memory**; startup refuses to run if the remainder cannot hold one request at `--max-model-len` ("No available memory for the cache blocks" = weights already fill the budget) | #1, #4–#7, #9 | Context7 `/vllm-project/vllm` — troubleshooting + optimization docs |
| Lowering `--max-model-len` does not add KV memory; it shrinks the one-request minimum so the server can start | #6 launch settings | Context7 `/vllm-project/vllm` — troubleshooting doc |
| Ollama binds `127.0.0.1:11434` by default; `OLLAMA_HOST` changes the bind | #2, #3, #8, #10 (why inventory's Ollama cannot serve LAN users as-is) | Context7 `/ollama/ollama` — FAQ |
| Ollama default context by VRAM: <24 GiB → 4k; override via `OLLAMA_CONTEXT_LENGTH`; coding/agent tasks "should be set to at least 64000 tokens" per Ollama docs | #2, #3, #8, #10 (all would need explicit ctx ≥32k, well above the <24 GiB default) | Context7 `/ollama/ollama` — context-length doc |
| llama.cpp serves GGUF via `llama-server -m … -c <ctx> -ngl <layers> --host … --port …`; KV quantizable via `-ctk/-ctv` (e.g. `q8_0`, default f16) | #2, #3, #8, #10 | Context7 `/ggml-org/llama.cpp` — `common/arg.cpp` |
| GGUF bpw table (8B reference): Q4_K_M 4.8944, Q5_K_M 5.7036, Q8_0 8.5008 bpw | derived estimates (#10, §2 hypothetical) | Context7 `/ggml-org/llama.cpp` — `tools/quantize` README |

Runtime decision rule [inferred from above + inventory]: vLLM is already installed with a working AWQ launch pattern on this host (`awq_marlin`, TP flags, expandable segments [doc via inventory §6]) and its KV-pool model is exactly what the flags above control; Ollama is present but loopback-bound with a 4k default context on this VRAM class; standalone llama.cpp is **not installed** [observed]. Hence **vLLM for row 6**.

---

## 6. Recommendation restated, with the verification the next stage owes

**Recommendation (exactly one): switch the coder endpoint to `QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ` (AWQ 4-bit) served by the installed vLLM 0.12.0 at TP=1 on one ours-owned GPU, port 9412, `--max-model-len 32768`, `--kv-cache-dtype fp8_e5m3`, `--max-num-seqs 4`, `--gpu-memory-utilization 0.95`, `--host 0.0.0.0` (full command in Answer first).**

`serve-fix` acceptance evidence owed (none of this is recorded yet): (1) `vllm serve --help` on the box confirming each flag in 0.12.0; (2) a real TP=1 load on the chosen GPU with the startup KV-pool/concurrency line recorded; (3) a LAN `/v1/models` + chat-completion smoke test recording latency at 1 and 3 concurrent requests (speed is **[not recorded]** until then); (4) a coding-quality smoke prompt, given the quantizer's 4-bit-loss warning. If (2) fails on KV minimum, the documented in-model lever is lowering `--max-model-len` (Context7 [doc]) — not silently raising it. If (4) is unacceptable, that is a new decision for the owner; this document does not pre-authorize a second model.

**Stage accounting:** stage 2 (model-choice) of the local-LLM goal. Input: inventory (1 doc). Output: this doc. Removed from consideration: 9 of 10 candidate rows (5 measured non-fits, 4 measured/estimated fits rejected on evidence/runtime grounds above) — split: duplicate/overlap removals 0, wrong-size (does not fit) removals 5 measured (#1–#5), unclassifiable-from-saved-data removals 0; quality-based removals: none, because no local quality measurement exists **[not recorded]** — rows stand/reject on fit + sourced evidence only. SSH connections used by this stage: **0**. Remote writes: none. Local writes: this file only.

## Sources

- Hardware/runtime/launchers: `docs/local-llm/01-inventory.md` (Tables 2b, 3a, 5a, §6) — itself one SSH connection + HTTP probes, 2026-12-29.
- HF API model metadata (file sizes, params, siblings), fetched 2026-12-29: `Qwen/Qwen2.5-Coder-32B-Instruct{,-AWQ,-GGUF}`, `Qwen/Qwen2.5-Coder-14B-Instruct{,-AWQ,-GGUF}`, `Qwen/Qwen2.5-Coder-7B-Instruct`, `Qwen/Qwen3-Coder-30B-A3B-Instruct{,-FP8}`, `QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ`, `deepseek-ai/DeepSeek-Coder-V2-Lite-Instruct`, `Qwen/Qwen3-Coder-Next`, author search `author=Qwen&search=Coder`.
- Model cards / configs fetched 2026-12-29: Qwen2.5-Coder-32B & Qwen3-Coder-30B-A3B READMEs + `config.json` (32B/14B/7B/30B-A3B/DeepSeek-V2-Lite), QuantTrio AWQ README, Qwen3-Coder blog (qwenlm.github.io) — qualitative flagship claims only; no numeric benchmark table was present in the fetched text, hence "not recorded" above.
- Runtime behaviour: Context7 — `/vllm-project/vllm`, `/ollama/ollama`, `/ggml-org/llama.cpp` (see §5 table; upstream-current docs vs box versions 0.12.0/0.23.2 flagged there).
