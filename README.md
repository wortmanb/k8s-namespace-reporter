# Kubernetes Namespace Resource Reporter

CLI tool that provides detailed resource usage breakdown by namespace. Shows CPU/memory requests and limits, object counts, and identifies heavy namespaces for capacity planning.

## Features

- **📊 Namespace-Level View:** Resource breakdown per namespace (CPU, memory, object counts)
- **🔝 Top Consumers:** Identify which namespaces use the most resources
- **📦 Object Counts:** Deployments, services, configmaps, secrets, PVCs, ingresses, cronjobs, jobs
- **👁️ Watch Mode:** Continuous monitoring with auto-refresh
- **📋 Multiple Output Formats:** Terminal (colorized), JSON (scriptable), Markdown (reports)
- **🚦 CI/CD Friendly:** Exit codes (0=healthy, 1=issues, 3=error)
- **⚙️ Zero Dependencies:** Pure Python stdlib, wraps `kubectl` CLI

## Installation

```bash
./install.sh
```

This creates a `namespace-reporter` symlink in `~/bin/`.

## Usage

### Summary View (Default)
```bash
namespace-reporter
```

Shows all namespaces with active pods, sorted by resource usage:
```
Namespace Resource Report
======================================================================

Cluster Overview:
  Namespaces: 14 | Pods: 89/99 running
  CPU Requests: 6.1 | Memory Requests: 5.4Gi

Per-Namespace Breakdown:
----------------------------------------------------------------------

  ✓ prometheus
    Pods: 5/5 running
    CPU:      1.2 (19.7%)
    Memory:  1.5Gi (27.8%)
    Objects: 2 deploy, 3 svc, 5 cm, 2 secret, 2 pvc

  ✓ argocd
    Pods: 6/6 running
    CPU:      850m (13.9%)
    Memory:  768Mi (13.9%)
    Objects: 4 deploy, 4 svc, 3 cm, 4 secret, 1 ing
```

### Detailed Namespace View
```bash
namespace-reporter detail prometheus
```

Deep dive into a specific namespace:
```
Namespace: prometheus
======================================================================
  Status: Active
  Age: 3mo

Labels:
  kubernetes.io/metadata.name: prometheus

Resource Requests/Limits:
  CPU:         1.2 /      2.0
  Memory:    1.5Gi /    3.0Gi

Pods:
  Total: 5
  Running: 5

Object Counts:
  Deployments:     2
  Services:        3
  ConfigMaps:      5
  Secrets:         2
  PVCs:            2
  ...

Pod Details:
  ● alertmanager-0                                    Running
  ● prometheus-server-0                               Running (2 restarts)
  ...
```

### Top Resource Consumers
```bash
namespace-reporter top
```

Shows top namespaces by resource usage with visual bars:
```
Top Namespaces by Resource Usage
======================================================================

By Memory Requests:
   1. prometheus                    1.5Gi [████████████░░░░░░░░]  27.8%
   2. elasticsearch                 1.2Gi [██████████░░░░░░░░░░]  22.2%
   3. argocd                       768Mi [██████░░░░░░░░░░░░░░]  13.9%
   ...

By CPU Requests:
   1. prometheus                      1.2 [████████████░░░░░░░░]  19.7%
   2. metallb-system                  1.0 [████████░░░░░░░░░░░░]  16.4%
   ...

By Pod Count:
   1. velero                           15 [████████████████░░░░]  15.2%
   2. kube-system                      12 [████████████░░░░░░░░]  12.1%
   ...
```

### Object Counts Table
```bash
namespace-reporter objects
```

Shows object counts in a table format:
```
Object Counts by Namespace
==========================================================================================
Namespace                  Deploy    Svc     CM    Sec    PVC    Ing     CJ    Job
------------------------------------------------------------------------------------------
prometheus                      2      3      5      2      2      1      0      0
argocd                          4      4      3      4      0      1      0      0
velero                          1      1      1      2      0      0      2     30
...
------------------------------------------------------------------------------------------
TOTAL                          25     45     89     67     19      5      8     42
```

### Watch Mode
```bash
namespace-reporter --watch
namespace-reporter --watch --interval 60
```

Continuous monitoring with configurable refresh interval.

### JSON Output
```bash
namespace-reporter --json
```

Machine-readable output for scripting and automation:
```json
{
  "timestamp": "2026-03-27T03:15:00",
  "namespace_count": 14,
  "total_pods": 99,
  "total_cpu_requests_millicores": 6100,
  "total_memory_requests_bytes": 5800000000,
  "namespaces": [
    {
      "name": "prometheus",
      "status": "Active",
      "pods": {"total": 5, "running": 5, "pending": 0, "failed": 0},
      "resources": {
        "cpu_requests_millicores": 1200,
        "memory_requests_bytes": 1610612736
      },
      "objects": {
        "deployments": 2,
        "services": 3,
        ...
      }
    }
  ]
}
```

### Markdown Report
```bash
namespace-reporter --markdown > report.md
```

Documentation-ready markdown format.

## Options

| Flag | Description |
|------|-------------|
| `-a, --all` | Include empty namespaces |
| `-s, --system` | Include system namespaces (kube-system, etc.) |
| `--json` | JSON output |
| `--markdown` | Markdown output |
| `-w, --watch` | Continuous monitoring mode |
| `--interval N` | Watch interval in seconds (default: 30) |
| `-n, --top-n N` | Number of top namespaces to show (default: 10) |

## Commands

| Command | Description |
|---------|-------------|
| `summary` | Default: namespace overview sorted by resource usage |
| `detail <ns>` | Detailed view of specific namespace |
| `top` | Top namespaces by resource consumption |
| `objects` | Object counts table |

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | All namespaces healthy |
| 1 | Some namespaces have issues (pending/failed pods) |
| 3 | Error (kubectl not found, etc.) |

## Use Cases

### Morning Health Check
```bash
namespace-reporter
```
Quick overview of cluster resource distribution.

### Capacity Planning
```bash
namespace-reporter top --top-n 20
```
Identify resource-heavy namespaces for optimization.

### Pre-Deployment Check
```bash
namespace-reporter detail my-namespace
```
Verify namespace state before deploying.

### CI/CD Integration
```bash
namespace-reporter --json | jq '.namespaces[] | select(.pods.failed > 0)'
```
Automated health validation in pipelines.

### Documentation
```bash
namespace-reporter --markdown > cluster-report.md
```
Generate reports for documentation or audits.

## Requirements

- Python 3.8+
- kubectl configured with cluster access
- No external Python packages required

## License

MIT
