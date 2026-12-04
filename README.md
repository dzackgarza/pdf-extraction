# PDF Extraction

Remote-first PDF-to-Markdown extraction using [MinerU](https://github.com/opendatalab/MinerU) on Kaggle GPUs.

## Quick Start

### Option 1: Local MinerU (Recommended for Small PDFs)

If you have a GPU locally, run MinerU directly:

```bash
# Install uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# Create project with MinerU
mkdir pdf-work && cd pdf-work
uv init
uv add "mineru[pipeline]"

# Extract a PDF locally
uv run mineru -p /path/to/document.pdf -o output_dir -b pipeline -f true -t false
```

**Requirements:**

- NVIDIA GPU with 8GB+ VRAM (16GB+ recommended)
- Python 3.10-3.12
- ~10GB disk space for models

### Option 2: Kaggle GPU (Free, No Local GPU Required)

Use this repo to run MinerU on Kaggle's free GPUs:

```bash
# Install uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# Clone and set up the project
git clone https://github.com/dzackgarza/pdf-extraction.git
cd pdf-extraction

# Install dependencies
uv sync

# Extract a single PDF (GPU-accelerated on Kaggle)
uv run pdf-mineru --pdf /absolute/path/to/document.pdf
```

Output markdown is placed next to the original PDF. Remote Kaggle resources are automatically cleaned up after successful extraction.

## Requirements

### For Local MinerU

- **NVIDIA GPU** with CUDA support (8GB+ VRAM recommended)
- **Python 3.10-3.12**
- **[`uv`](https://github.com/astral-sh/uv)** package manager

### For Kaggle Workflow

- **Kaggle account** with API credentials configured (`~/.kaggle/kaggle.json` or env vars)
- **[`uv`](https://github.com/astral-sh/uv)** package manager

## Installation

### Install uv

[`uv`](https://github.com/astral-sh/uv) is a fast Python package manager. Install it once:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Set Up the Project

```bash
# Clone the repository
git clone https://github.com/dzackgarza/pdf-extraction.git
cd pdf-extraction

# Install dependencies (creates .venv automatically)
uv sync
```

### Run Commands

Always use `uv run` — no need to activate the virtual environment:

```bash
uv run pdf-mineru --pdf /path/to/file.pdf
uv run pdf-status /path/to/job-directory
```

### Configure Kaggle API

1. Create a Kaggle account at https://www.kaggle.com
2. Go to Account → API → Create New Token
3. Download `kaggle.json` and place it at `~/.kaggle/kaggle.json`
4. Set permissions: `chmod 600 ~/.kaggle/kaggle.json`

Or set environment variables:

```bash
export KAGGLE_USERNAME=your-username
export KAGGLE_KEY=your-api-key
```

## Workflows

### 1. Local MinerU Extraction (Direct)

For users with local GPU, or an explicitly selected local CPU extraction:

```bash
# Create a new project with MinerU
mkdir pdf-work && cd pdf-work
uv init
uv add "mineru[pipeline]"

# Basic extraction (formula parsing enabled, tables disabled)
uv run mineru -p /path/to/document.pdf -o output_dir -b pipeline -f true -t false

# With table parsing enabled
uv run mineru -p /path/to/document.pdf -o output_dir -b pipeline -f true -t true

# Explicit CPU extraction, independent of Kaggle
uv run mineru -p /path/to/document.pdf -o output_dir -b pipeline -d cpu -f true -t false
```

**Key MinerU options:**

- `-p` / `--pdf`: Input PDF path
- `-o` / `--output`: Output directory
- `-b` / `--backend`: Backend (`pipeline` or `ocr`)
- `-f` / `--formula`: Enable formula parsing (`true`/`false`)
- `-t` / `--table`: Enable table parsing (`true`/`false`)
- `-l` / `--lang`: OCR language (default: `en`)
- `-d` / `--device`: Device (`cuda` or `cpu`)

### 2. Kaggle GPU Extraction (This Repo)

Uses the Kaggle script (`src/pdf_extraction/mineru/kaggle.py`) to run MinerU remotely:

```bash
uv run pdf-mineru --pdf /path/to/document.pdf
```

**What happens:**

1. PDF is split into batches if >200 pages
2. Each batch is uploaded to Kaggle as a private dataset
3. A GPU notebook runs MinerU on each batch (up to 2 parallel)
4. Results are downloaded, merged, and saved as `<document>.md`
5. Remote Kaggle kernels and datasets are deleted automatically
6. Local job artifacts are cleaned up (use `--save-artifacts` to keep)

**CLI Options:**

```bash
pdf-mineru --pdf /path/to/document.pdf \
  --table \
  --no-formula \
  --batch-size 100 \
  --max-parallel 4 \
  --save-artifacts
```

| Option             | Default    | Description                       |
| ------------------ | ---------- | --------------------------------- |
| `--enable-gpu`     | `true`     | Required; `--no-enable-gpu` is rejected |
| `--table`          | `false`    | Enable table parsing              |
| `--formula`        | `true`     | Enable formula parsing            |
| `--batch-size`     | `200`      | Pages per batch                   |
| `--max-parallel`   | `2`        | Parallel GPU sessions             |
| `--save-artifacts` | `false`    | Keep local job directories        |
| `--backend`        | `pipeline` | MinerU backend                    |
| `--method`         | `auto`     | Parse method (`auto`/`txt`/`ocr`) |
| `--device`         | `cuda`     | CUDA only (`cuda` or `cuda:N`)    |
| `--accelerator`    | `P100`     | Kaggle GPU machine shape          |

### 3. Prepare-Only Mode (Manual Control)

Prepare the Kaggle bundle without submitting:

```bash
just kaggle-prepare-pdf /path/to/document.pdf your-kaggle-username
```

This creates a job directory with:

- `input-dataset/` - PDF and dataset metadata
- `kernel/` - Notebook and kernel metadata
- `manifest.json` - Job configuration
- `status.json` - Current state

Use this to inspect the bundle before submission. Prepared submissions (including
batch submission) require GPU metadata, a CUDA device and the generated CUDA
preflight. Regenerate legacy bundles lacking that preflight rather than submitting
them. The preflight checks CUDA in the same Python environment used by MinerU.

### 4. Manual Step-by-Step Workflow

For full control over the extraction lifecycle:

```bash
# 1. Prepare the job
just kaggle-prepare-pdf /path/to/document.pdf your-username

# 2. Submit to Kaggle
just kaggle-submit /path/to/job-directory

# 3. Poll for completion
just kaggle-poll /path/to/job-directory --interval 30

# 4. Download outputs
just kaggle-download /path/to/job-directory

# 5. Check status anytime
just kaggle-job-status /path/to/job-directory
```

### 5. Batch Processing

For multiple PDFs or when parallel batching is needed:

```bash
# Check batch status
just kaggle-batch-status /path/to/job1 /path/to/job2 /path/to/job3

# Merge completed extractions
just kaggle-merge-single /path/to/job1 /path/to/job2 --output merged.md
```

### 6. Mistral OCR (Alternative/Comparison)

Use Mistral's OCR API for comparison or when Kaggle is unavailable:

```bash
just mistral-ocr-pdf /path/to/document.pdf
```

Requires `MISTRAL_API_KEY` in your environment.

## Job Directory Structure

After extraction, job directories (in `outputs/kaggle-jobs/`) contain:

```
job-directory/
├── manifest.json          # Canonical state: paths, refs, summary
├── status.json            # Current phase and Kaggle status
├── events.jsonl           # Timestamped event log
├── downloads/
│   ├── notebook.log       # Kaggle notebook execution log
│   ├── mineru-summary.json  # MinerU run summary
│   └── mineru-output.zip    # Raw extraction bundle
└── extracted/             # Unpacked extraction (markdown + assets)
```

**Key files for debugging:**

1. `status.json` - Check `phase` and `kernel_status`
2. `events.jsonl` - Timeline of what happened
3. `downloads/*.log` - Full notebook output
4. `downloads/mineru-summary.json` - MinerU-specific errors

The Kaggle notebook pins the cu126 PyTorch 2.7 wheels because they still include
sm_60 kernels for P100 GPUs. MinerU is pinned below version 3, which replaced the
`mineru -p -o -b` command used by the notebook.

## Debugging Failed Jobs

`pdf-mineru` automatically displays the complete available Kaggle notebook
stdout/stderr on a terminal kernel failure or unsuccessful MinerU run (including
when the kernel itself completes). No verbose flag or manual log download is
required. The raw session log remains in `downloads/<kernel-slug>.log`, and the
failure reason and output are recorded in the failed job's `status.json` and
`events.jsonl`. Failed batch jobs retain these artifacts too. Already submitted batches are
collected, but no pending batch is submitted after a failure. If Kaggle supplies
no execution output, the failure still reports its original reason and explicitly
identifies the unavailable log. Failed jobs exit nonzero; investigate and fix
the GPU failure before explicitly retrying. Neither `pdf-mineru` nor the
prepared submission commands accept CPU execution. For CPU extraction, run the
separate local MinerU command above; no Kaggle job falls back to CPU.

```bash
# Quick status check
just kaggle-job-status /path/to/job-directory

# Refresh status from Kaggle
just kaggle-status /path/to/job-directory --refresh

# View as JSON
just kaggle-status /path/to/job-directory --json
```

**Common failure points:**

- **Dataset creation failed** - Check Kaggle API auth
- **Kernel stuck in "running"** - May need manual deletion
- **MinerU exit code != 0** - Check `mineru-summary.json` for error
- **No output files** - MinerU ran but produced nothing (corrupt PDF?)

**Cleanup orphaned resources:**

```bash
# List your Kaggle kernels
just kaggle-list-kernels

# Delete a specific kernel
just kaggle-delete-kernel your-username/kernel-slug

# Clean all local job directories
just kaggle-cleanup-local
```

## Architecture

### Local MinerU Flow

```
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  Your GPU   │────▶│  MinerU CLI  │────▶│  Markdown   │
│  (cuda)     │     │  (pipeline)  │     │  + Assets   │
└─────────────┘     └──────────────┘     └─────────────┘
```

### Kaggle Workflow

```
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  Local CLI  │────▶│  Kaggle API  │────▶│  GPU Kernel │
│  (pdf-mineru)│    │  (submit)    │     │  (MinerU)   │
└─────────────┘     └──────────────┘     └─────────────┘
       ▲                    │                    │
       │                    ▼                    ▼
       │            ┌──────────────┐     ┌─────────────┐
       │            │  Poll Status │     │  Generate   │
       │            └──────────────┘     │  Markdown   │
       │                                 └─────────────┘
       │                                        │
       └────────────────────────────────────────┘
                          Download
```

**Key components:**

| File                                  | Purpose                                       |
| ------------------------------------- | --------------------------------------------- |
| `src/pdf_extraction/cli/mineru.py`    | Main entry point (`pdf-mineru` CLI)           |
| `src/pdf_extraction/mineru/kaggle.py` | Kaggle API orchestration, notebook generation |
| `src/pdf_extraction/state_machine.py` | Job state tracking                            |
| `src/pdf_extraction/models.py`        | Pydantic data models                          |
| `pyproject.toml`                      | Package dependencies and entry points         |
| `justfile`                            | Recipe wrappers for CLI commands              |

### The Kaggle Script

The main Kaggle orchestration script is at `src/pdf_extraction/mineru/kaggle.py`. It:

1. **Prepares** a Kaggle notebook with MinerU installation and execution code
2. **Uploads** the PDF as a private Kaggle dataset
3. **Submits** the notebook to run on Kaggle GPU
4. **Polls** for completion
5. **Downloads** the extraction results
6. **Cleans up** remote resources

To run it directly (without the CLI wrapper):

```bash
python src/pdf_extraction/cli/mineru.py --pdf /path/to/document.pdf
```

Or after installation:

```bash
pdf-mineru --pdf /path/to/document.pdf
```

## Running Long-Running Jobs on Remote Servers

For large-scale extractions (hundreds of PDFs or multi-gigabyte documents), run this tool on a remote server with persistent connectivity. This section covers setting up secure access and managing long-running sessions.

### Overview

```
┌──────────────┐     ┌─────────────────┐     ┌──────────────┐
│  Your Local  │────▶│  cloudflared    │────▶│  Remote      │
│  Machine     │     │  Tunnel         │     │  Server      │
│              │     │  (SSH)          │     │  (tmux)      │
└──────────────┘     └─────────────────┘     └──────────────┘
                                              │
                                              ▼
                                       ┌──────────────┐
                                       │  Kaggle API  │
                                       │  (extract)   │
                                       └──────────────┘
```

**Why this setup:**

- **cloudflared**: Zero-trust SSH tunnel without opening firewall ports
- **tmux/screen**: Sessions survive SSH disconnects and network issues
- **Remote server**: Dedicated machine for uninterrupted extraction jobs

### Step 1: Set Up Cloudflare Tunnel for SSH

#### Prerequisites

- Cloudflare account (free tier sufficient)
- Domain managed by Cloudflare
- Remote server with outbound internet access

#### On Your Remote Server

```bash
# Install cloudflared (Linux)
curl -L --output cloudflared.deb https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
sudo dpkg -i cloudflared.deb && rm cloudflared.deb

# Authenticate with Cloudflare
cloudflared tunnel login

# Create a tunnel (replace with your tunnel name)
cloudflared tunnel create pdf-extraction-server

# Configure the tunnel
cat > ~/.cloudflared/pdf-extraction-server.yml <<EOF
tunnel: pdf-extraction-server
credentials-file: /home/youruser/.cloudflared/pdf-extraction-server.json

ingress:
  - hostname: pdf.yourdomain.com
    service: ssh://localhost:22
  - service: http_status:404
EOF

# Run the tunnel (test first)
cloudflared tunnel run pdf-extraction-server
```

#### Create a Systemd Service (Recommended)

```bash
# Create service file
sudo tee /etc/systemd/system/cloudflared-pdf-tunnel.service <<EOF
[Unit]
Description=Cloudflare Tunnel for PDF Extraction SSH
After=network.target

[Service]
Type=simple
User=youruser
ExecStart=/usr/bin/cloudflared tunnel run pdf-extraction-server
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

# Enable and start
sudo systemctl daemon-reload
sudo systemctl enable cloudflared-pdf-tunnel
sudo systemctl start cloudflared-pdf-tunnel
sudo systemctl status cloudflared-pdf-tunnel
```

#### Configure DNS

In Cloudflare Dashboard → DNS → Add Record:

- **Type:** CNAME
- **Name:** pdf (or your subdomain)
- **Target:** pdf-extraction-server.cfargotunnel.com
- **Proxy:** Enabled (orange cloud)

### Step 2: Connect via SSH

From your local machine:

```bash
# Connect through the tunnel
ssh -o "ProxyCommand cloudflared access ssh --hostname %h" youruser@pdf.yourdomain.com

# Or add to ~/.ssh/config for convenience
cat >> ~/.ssh/config <<EOF

Host pdf-server
    HostName pdf.yourdomain.com
    User youruser
    ProxyCommand cloudflared access ssh --hostname %h
    ServerAliveInterval 60
    ServerAliveCountMax 3
EOF

# Now connect simply with
ssh pdf-server
```

### Step 3: Set Up tmux for Session Management

#### Install tmux (if not present)

```bash
# Ubuntu/Debian
sudo apt install tmux

# CentOS/RHEL
sudo yum install tmux

# macOS
brew install tmux
```

#### Basic tmux Workflow

```bash
# Start a new session
tmux new -s extraction

# Inside tmux, run your extraction
pdf-mineru --pdf /data/large-book.pdf --save-artifacts

# Detach from session (leaves it running)
# Press Ctrl+b, then d

# Reattach to session later
tmux attach -t extraction

# List all sessions
tmux ls

# Kill a session when done
tmux kill-session -t extraction
```

#### tmux Configuration (Optional)

```bash
# Add to ~/.tmux.conf for better UX
cat >> ~/.tmux.conf <<EOF
# Use Ctrl+a instead of Ctrl+b
set -g prefix C-a
bind C-a send-prefix

# Mouse support
set -g mouse on

# Better window navigation
bind n new-window
bind c new-window
bind x kill-pane

# Status bar with session info
set -g status-left '[#S] '
set -g status-right '%H:%M %d-%b-%y'
EOF

# Reload config
tmux source-file ~/.tmux.conf
```

### Step 4: Run Batch Extractions

Create a batch script for processing multiple PDFs:

```bash
# Create extraction queue
cat > extract-batch.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

# PDFs to process (one per line)
PDFS=(
    "/data/books/vakil-book.pdf"
    "/data/papers/sterk-text.pdf"
    "/data/papers/another-paper.pdf"
)

for pdf in "${PDFS[@]}"; do
    echo "Processing: $pdf"
    pdf-mineru --pdf "$pdf" --save-artifacts
    echo "Completed: $pdf"
done

echo "All extractions complete!"
EOF

chmod +x extract-batch.sh
```

Run in tmux:

```bash
# Start session and run batch
tmux new -s batch-extraction
./extract-batch.sh

# Detach: Ctrl+b, d
# Reattach later: tmux attach -t batch-extraction
```

### Step 5: Monitor Progress

#### Check Job Status

```bash
# From anywhere, SSH in and check
ssh pdf-server 'tmux list-sessions'
ssh pdf-server 'tmux capture-pane -pt extraction'

# Or check extraction status directly
ssh pdf-server 'just kaggle-batch-status /outputs/kaggle-jobs/*'
```

#### Set Up Notifications (Optional)

```bash
# Add to your batch script for email notifications
send_notification() {
    local subject="$1"
    local message="$2"
    echo "$message" | mail -s "$subject" your@email.com
}

# Or use webhook (e.g., Discord, Slack)
webhook_notify() {
    local message="$1"
    curl -X POST "$WEBHOOK_URL" \
         -H "Content-Type: application/json" \
         -d "{\"content\": \"$message\"}"
}
```

### Troubleshooting

**Tunnel won't connect:**

```bash
# Check tunnel status
cloudflared tunnel list
systemctl status cloudflared-pdf-tunnel
journalctl -u cloudflared-pdf-tunnel -n 50
```

**tmux session lost:**

```bash
# List orphaned sessions
tmux ls

# Force reattach (if session seems stuck)
tmux attach -t extraction || tmux new -s extraction
```

**SSH disconnects frequently:**

```bash
# Add to ~/.ssh/config
Host pdf-server
    ServerAliveInterval 30
    ServerAliveCountMax 5
    TCPKeepAlive yes
```

### Best Practices

1. **Always use tmux/screen** - Never run long jobs in raw SSH sessions
2. **Save artifacts** - Use `--save-artifacts` to preserve job directories for debugging
3. **Monitor disk space** - Large extractions can fill disks quickly
4. **Rate limit submissions** - Don't overwhelm Kaggle API with parallel jobs
5. **Log everything** - Redirect output to log files for audit trails

```bash
# Example: Run with full logging
pdf-mineru --pdf /data/book.pdf --save-artifacts 2>&1 | tee extraction-$(date +%Y%m%d%H%M%S).log
```

## Performance Benchmarks

**Peters-Sterk text (491 pages) on Kaggle P100:**

- **Throughput:** ~24 pages/min (full book, ~21 min total)
- **Small batches (5-10 pages):** ~3-4 pages/min (setup overhead dominates)
- **Parallel batching:** 2 concurrent GPU sessions by default

**Note:** Successful extraction ≠ clean output. Math notation may require manual correction (e.g., `^{!}` transposes).

## License

MIT
