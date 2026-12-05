# NEXUS AI Studio & Training Pipeline — System Specification & Architecture Document

**Design System:** Obsidian Telemetry (`#0c141e` Surface, `#00d2ff` Cyan Accent, Space Grotesk / Monospace typography)  
**Version:** v3.4-PROD (Enterprise High-Density Orchestration Cockpit)  
**Target Environment:** Distributed GPU Cluster / Multi-Tenant HPC AI Training

---

## Executive Summary & System Topology

The **NEXUS AI Studio** suite is an industrial operator console designed for managing distributed machine learning workflows, large-scale VLM (Vision-Language Model) auto-annotation pipelines, real-time GPU cluster telemetry, multi-tenant scheduling queues, and model benchmark registries.

### Primary Production Screens Overview

| Screen Title | Archetype | Core Responsibilities |
| :--- | :--- | :--- |
| **1. NEXUS AI Studio & Training Pipeline** | Real-Time Telemetry Cockpit | Model hyperparameter monitoring, DDP loss curves, tokens/sec throughput, live SSE log streaming terminal with interactive pause/resume. |
| **2. Cluster Telemetry & Node Engine** | Infrastructure & Fabric Monitor | SXM5/NVLink topology, NVML hardware health, per-node GPU power/thermal envelopes, PCIe Gen5 bandwidth saturation. |
| **3. Job Queue & Quota Manager** | Scheduler & Governance Console | DRF (Dominant Resource Fairness) queue, tenant GPU quotas (Research, Vision, NLP, Alignment), preemption matrix, SIGTERM grace windows. |
| **4. Model Benchmarks & Artifact Registry** | Evaluation & Model Lineage | Multi-benchmark score matrix (MMLU, HumanEval, GSM8K, Wilson 95%), checkpoint registry, interactive export engine (.csv, .tex, .tar.gz, .zip). |
| **5. CLI Orchestrator & Run Launcher** | Command Generator & Job Dispatcher | Parameter flag configurator, distributed launcher (`torchrun`, Slurm, DeepSpeed), multi-seed matrix dry-run auditor. |

---

## Global Navigation Architecture & Routing Matrix

All screens feature a persistent, low-latency sidebar navigation frame with live status indicators and real-time state synchronization:

```
[NEXUS // OPS v3.4-PROD]
├── 󰒋 Studio & Training        (Active status, live loss delta, SSE stream)
├── 󰢮 Cluster Telemetry       (Badge: 4 GPU | NVLink Fabric status: SYNCED)
├── 󰘚 Job Queue & Quotas      (Badge: 9 QUEUE | DRF Scheduler: RUNNING)
├── 󰒍 Registry & Benchmarks   (Badge: 4 CKPT | Export Engine: READY)
└── 󰞷 CLI Orchestrator        (Badge: RUNNER | Generator: ACTIVE)
```

---

## Detailed Screen Specifications

### 1. NEXUS AI Studio & Training Pipeline (High-Density Cockpit)
* **Top Header & Telemetry Strips:**
  * Node ID: `PROD-LOCAL-01`
  * Active Service Port: `vLLM :9013 ONLINE`
  * Global Inference Throughput: `4,892 tok/s` (SSE Stream)
  * Confidence Validator: `Wilson Conf: 98.4%` (CI $\alpha=0.05$)
  * Primary Trigger: `Launch Run [F5]`
* **Main Instrumentation Cockpit:**
  * **Loss & Convergence Graphs:** Real-time step loss curve with dual-axis validation loss and gradient norm spike detector.
  * **GPU Allocation Grid:** VRAM memory heatmaps (8x H100 SXM5 80GB), SM clock frequencies, memory bandwidth utilization ($3.35\text{ TB/s}$).
  * **Annotation Engine:** Real-time Wilson score filter for automated synthetic dataset annotation.
* **Live SSE Log Stream Terminal Pane:**
  * Auto-scrolling interactive terminal with JSONL log parser.
  * Controls: `Pause / Resume Stream`, `Filter Level (INFO / WARN / CRIT)`, `Clear Buffer`, `Sync S3 Snapshot`.
  * Remote Destination: `s3://nexus-artifacts-v3/logs/run-4109.jsonl`.

---

### 2. Cluster Telemetry & Node Engine
* **NVLink & Fabric Topology:**
  * NVSwitch mesh interconnect bandwidth monitoring ($900\text{ GB/s}$ bi-directional per GPU).
  * InfiniBand HDR / NDR 400G RoCEv2 network latency tracker ($p50: 1.8\mu s$, $p95: 4.2\mu s$).
* **Per-Node Hardware Telemetry:**
  * GPU Temperature Envelope ($42^\circ\text{C} - 68^\circ\text{C}$ threshold alarms).
  * Power Draw vs. TDP ($700\text{W}$ cap per SXM5 socket, live cluster burn rate).
  * Memory ECC error counters (Single-bit corrected vs. Double-bit fatal checks).

---

### 3. Job Queue & Quota Manager
* **Resource Pool & Schedulability Overview:**
  * Active Cluster Utilization: $28 / 32\text{ H100}$ ($87.5\%$ allocated across 4 nodes).
  * Dispatch SLA: $99.4\%$ compliance, hourly cluster burn rate: $\$184.20/\text{hr}$ (Forecast: $\$4,420.80/\text{day}$).
  * Schedulers: DRF (Dominant Resource Fairness) + Slurm/K8s unified priority queue.
* **Multi-Tenant Reservation Matrix:**
  * **Research Core:** 16x H100 Reserved (14 in use, 68% monthly budget burn, burst headroom +4).
  * **Autonomous Vision:** 8x H100 Reserved (8 in use, Tier 0 Critical, zero-preempt lock).
  * **NLP Foundation:** 8x H100 Reserved (6 in use, Tier 1 High, burst headroom +2).
  * **Evaluation & Alignment:** 4x H100 Reserved (0 in use / Idle, Tier 2 Preemptible).
* **Workload Queue Table & Controls:**
  * Filter states: `All Workloads (15)`, `Running (6)`, `Queued (9)`, `Preempted (2)`, `Completed (142)`.
  * Actions per job: Priority Bump (`↑ Bump`), Checkpoint Snapshot, Preempt Yield, Instant Resume.
  * Governance policies: Graceful SIGTERM 60-second S3 memory dump, Dynamic Fair-Share rebalance.

---

### 4. Model Benchmarks & Artifact Registry
* **Evaluation Matrix:**
  * Multi-dimensional scoring comparing baseline, fine-tuned checkpoints, and quantized candidates across MMLU, GSM8K, HumanEval, and MT-Bench.
  * Wilson confidence lower-bound intervals for statistical rigor.
* **Checkpoint Artifact Lineage:**
  * Checkpoint storage tags (`step_4200.pt`, LoRA adapter weights, FP8 tensorrt-llm engines).
  * Automated checksum verifications (SHA-256) and artifact sizing ($14.2\text{ GB}$ to $68.4\text{ GB}$).
* **Integrated Export Engine Modal:**
  * Direct export capabilities: Raw CSV, LaTeX paper table formatting (`booktabs`), and packaged archives (`.tar.gz` and `.zip`).
  * Live download triggers via client-side Blob generation with SHA-256 integrity verification.
  * Recent download history cache with clear history action and copy-to-clipboard code snippets.

---

### 5. CLI Orchestrator & Run Launcher
* **Interactive CLI Builder:**
  * Argument configuration panels for base model (`llama3-70b`, `qwen2.5-coder`, `mistral-nemo`), sequence length, micro-batch size, gradient accumulation steps, and DeepSpeed ZeRO-3 / FSDP configs.
* **One-Click Command Generator:**
  * Auto-generates exact shell commands with environment flags (`CUDA_VISIBLE_DEVICES`, `NCCL_DEBUG=INFO`, `torchrun --nproc_per_node=8`).
  * Multi-seed exploration matrix with validation dry-run checks and syntax validation.

---

## Design System & Token Architecture

The entire suite adheres strictly to the **Obsidian Telemetry** design system:

* **Color Palette:**
  * `Surface Base`: `#0c141e` (Deep obsidian dark)
  * `Surface Container Low`: `#141c26`
  * `Surface Container Bright`: `#323a45`
  * `Accent Cyan / Primary`: `#00d2ff` (Glows, active pills, real-time indicators)
  * `Status Running / Success`: `#00e676` (Neon Emerald)
  * `Status Queued / Standby`: `#ffb300` (Amber)
  * `Status Preempted / Warn`: `#ff5252` (Crimson)
* **Typography:**
  * Display & UI: **Space Grotesk**
  * Metrics, Hashes, Code & Telemetry: **JetBrains Mono / Monospace**
* **Density & Ergonomics:**
  * Compact tabular layout optimized for $1920\times1080$ and $2560\times1440$ operations displays without extraneous padding.
  * High-contrast border dividers (`#1f2937` / `#2d3748`) with optical glow separators.
