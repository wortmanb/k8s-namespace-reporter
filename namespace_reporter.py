#!/usr/bin/env python3
"""
Kubernetes Namespace Resource Reporter

CLI tool that provides detailed resource usage breakdown by namespace.
Shows CPU/memory requests and limits, object counts, and identifies
heavy namespaces for capacity planning.

Usage:
    namespace-reporter                    # Summary view
    namespace-reporter --all              # Include empty/system namespaces
    namespace-reporter detail <namespace> # Detailed view of specific namespace
    namespace-reporter top                # Top namespaces by resource usage
    namespace-reporter objects            # Object counts by namespace
    namespace-reporter --json             # JSON output for scripting
    namespace-reporter --markdown         # Markdown report
    namespace-reporter --watch            # Continuous monitoring
"""

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional


# ANSI color codes
class Colors:
    RED = '\033[91m'
    YELLOW = '\033[93m'
    GREEN = '\033[92m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    MAGENTA = '\033[95m'
    BOLD = '\033[1m'
    DIM = '\033[2m'
    RESET = '\033[0m'


def supports_color() -> bool:
    """Check if terminal supports colors."""
    import os
    if os.environ.get('NO_COLOR'):
        return False
    if not hasattr(sys.stdout, 'isatty'):
        return False
    return sys.stdout.isatty()


USE_COLOR = supports_color()


def c(text: str, color: str) -> str:
    """Apply color if supported."""
    if USE_COLOR:
        return f"{color}{text}{Colors.RESET}"
    return text


@dataclass
class Resources:
    """CPU and memory resource values."""
    cpu_requests: float = 0.0      # In millicores
    cpu_limits: float = 0.0        # In millicores
    memory_requests: int = 0       # In bytes
    memory_limits: int = 0         # In bytes
    
    def __add__(self, other: 'Resources') -> 'Resources':
        return Resources(
            cpu_requests=self.cpu_requests + other.cpu_requests,
            cpu_limits=self.cpu_limits + other.cpu_limits,
            memory_requests=self.memory_requests + other.memory_requests,
            memory_limits=self.memory_limits + other.memory_limits
        )


@dataclass
class NamespaceInfo:
    """Information about a Kubernetes namespace."""
    name: str
    resources: Resources = field(default_factory=Resources)
    pod_count: int = 0
    running_pods: int = 0
    pending_pods: int = 0
    failed_pods: int = 0
    deployment_count: int = 0
    service_count: int = 0
    configmap_count: int = 0
    secret_count: int = 0
    pvc_count: int = 0
    ingress_count: int = 0
    cronjob_count: int = 0
    job_count: int = 0
    labels: dict = field(default_factory=dict)
    annotations: dict = field(default_factory=dict)
    status: str = "Active"
    age: str = ""


def run_kubectl(args: list[str], timeout: int = 30) -> tuple[bool, str]:
    """Run kubectl command and return (success, output)."""
    try:
        result = subprocess.run(
            ['kubectl'] + args,
            capture_output=True,
            text=True,
            timeout=timeout
        )
        if result.returncode == 0:
            return True, result.stdout
        return False, result.stderr
    except subprocess.TimeoutExpired:
        return False, "Command timed out"
    except FileNotFoundError:
        return False, "kubectl not found"
    except Exception as e:
        return False, str(e)


def parse_cpu(value: str) -> float:
    """Parse CPU value to millicores."""
    if not value or value == '0':
        return 0.0
    value = value.strip()
    if value.endswith('m'):
        return float(value[:-1])
    elif value.endswith('n'):
        return float(value[:-1]) / 1_000_000
    else:
        # Cores to millicores
        return float(value) * 1000


def parse_memory(value: str) -> int:
    """Parse memory value to bytes."""
    if not value or value == '0':
        return 0
    value = value.strip()
    multipliers = {
        'Ki': 1024,
        'Mi': 1024 ** 2,
        'Gi': 1024 ** 3,
        'Ti': 1024 ** 4,
        'K': 1000,
        'M': 1000 ** 2,
        'G': 1000 ** 3,
        'T': 1000 ** 4,
    }
    for suffix, mult in multipliers.items():
        if value.endswith(suffix):
            return int(float(value[:-len(suffix)]) * mult)
    # Assume bytes
    return int(float(value))


def format_cpu(millicores: float) -> str:
    """Format CPU millicores for display."""
    if millicores >= 1000:
        return f"{millicores / 1000:.1f}"
    return f"{millicores:.0f}m"


def format_memory(bytes_val: int) -> str:
    """Format memory bytes for display."""
    if bytes_val == 0:
        return "0"
    if bytes_val >= 1024 ** 3:
        return f"{bytes_val / (1024 ** 3):.1f}Gi"
    if bytes_val >= 1024 ** 2:
        return f"{bytes_val / (1024 ** 2):.0f}Mi"
    if bytes_val >= 1024:
        return f"{bytes_val / 1024:.0f}Ki"
    return f"{bytes_val}B"


def get_namespaces() -> list[str]:
    """Get list of all namespaces."""
    success, output = run_kubectl(['get', 'namespaces', '-o', 'json'])
    if not success:
        return []
    
    try:
        data = json.loads(output)
        return [item['metadata']['name'] for item in data.get('items', [])]
    except json.JSONDecodeError:
        return []


def get_namespace_details(name: str) -> Optional[dict]:
    """Get namespace metadata."""
    success, output = run_kubectl(['get', 'namespace', name, '-o', 'json'])
    if not success:
        return None
    
    try:
        return json.loads(output)
    except json.JSONDecodeError:
        return None


def get_pods_in_namespace(namespace: str) -> list[dict]:
    """Get all pods in a namespace."""
    success, output = run_kubectl(['get', 'pods', '-n', namespace, '-o', 'json'])
    if not success:
        return []
    
    try:
        data = json.loads(output)
        return data.get('items', [])
    except json.JSONDecodeError:
        return []


def count_objects(namespace: str, kind: str) -> int:
    """Count objects of a specific kind in a namespace."""
    success, output = run_kubectl(['get', kind, '-n', namespace, '-o', 'json'])
    if not success:
        return 0
    
    try:
        data = json.loads(output)
        return len(data.get('items', []))
    except json.JSONDecodeError:
        return 0


def calculate_pod_resources(pod: dict) -> Resources:
    """Calculate total resources for a pod."""
    resources = Resources()
    
    spec = pod.get('spec', {})
    containers = spec.get('containers', [])
    init_containers = spec.get('initContainers', [])
    
    # Container resources sum together
    for container in containers:
        res = container.get('resources', {})
        requests = res.get('requests', {})
        limits = res.get('limits', {})
        
        resources.cpu_requests += parse_cpu(requests.get('cpu', '0'))
        resources.cpu_limits += parse_cpu(limits.get('cpu', '0'))
        resources.memory_requests += parse_memory(requests.get('memory', '0'))
        resources.memory_limits += parse_memory(limits.get('memory', '0'))
    
    # Init container resources: take max (they don't run concurrently)
    init_cpu_req = 0.0
    init_cpu_lim = 0.0
    init_mem_req = 0
    init_mem_lim = 0
    
    for container in init_containers:
        res = container.get('resources', {})
        requests = res.get('requests', {})
        limits = res.get('limits', {})
        
        init_cpu_req = max(init_cpu_req, parse_cpu(requests.get('cpu', '0')))
        init_cpu_lim = max(init_cpu_lim, parse_cpu(limits.get('cpu', '0')))
        init_mem_req = max(init_mem_req, parse_memory(requests.get('memory', '0')))
        init_mem_lim = max(init_mem_lim, parse_memory(limits.get('memory', '0')))
    
    # Take max of container vs init container resources
    resources.cpu_requests = max(resources.cpu_requests, init_cpu_req)
    resources.cpu_limits = max(resources.cpu_limits, init_cpu_lim)
    resources.memory_requests = max(resources.memory_requests, init_mem_req)
    resources.memory_limits = max(resources.memory_limits, init_mem_lim)
    
    return resources


def analyze_namespace(namespace: str) -> NamespaceInfo:
    """Analyze a single namespace."""
    info = NamespaceInfo(name=namespace)
    
    # Get namespace metadata
    ns_details = get_namespace_details(namespace)
    if ns_details:
        metadata = ns_details.get('metadata', {})
        info.labels = metadata.get('labels', {})
        info.annotations = metadata.get('annotations', {})
        info.status = ns_details.get('status', {}).get('phase', 'Active')
        
        # Calculate age
        creation = metadata.get('creationTimestamp', '')
        if creation:
            try:
                created = datetime.fromisoformat(creation.replace('Z', '+00:00'))
                delta = datetime.now(created.tzinfo) - created
                days = delta.days
                if days >= 365:
                    info.age = f"{days // 365}y"
                elif days >= 30:
                    info.age = f"{days // 30}mo"
                elif days >= 1:
                    info.age = f"{days}d"
                else:
                    hours = delta.seconds // 3600
                    info.age = f"{hours}h"
            except:
                pass
    
    # Get pods and calculate resources
    pods = get_pods_in_namespace(namespace)
    info.pod_count = len(pods)
    
    for pod in pods:
        phase = pod.get('status', {}).get('phase', '')
        if phase == 'Running':
            info.running_pods += 1
        elif phase == 'Pending':
            info.pending_pods += 1
        elif phase == 'Failed':
            info.failed_pods += 1
        
        # Only count resources for running pods
        if phase == 'Running':
            info.resources = info.resources + calculate_pod_resources(pod)
    
    # Count other objects in parallel
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {
            executor.submit(count_objects, namespace, 'deployments'): 'deployment_count',
            executor.submit(count_objects, namespace, 'services'): 'service_count',
            executor.submit(count_objects, namespace, 'configmaps'): 'configmap_count',
            executor.submit(count_objects, namespace, 'secrets'): 'secret_count',
            executor.submit(count_objects, namespace, 'pvc'): 'pvc_count',
            executor.submit(count_objects, namespace, 'ingress'): 'ingress_count',
            executor.submit(count_objects, namespace, 'cronjobs'): 'cronjob_count',
            executor.submit(count_objects, namespace, 'jobs'): 'job_count',
        }
        
        for future in as_completed(futures):
            attr = futures[future]
            try:
                setattr(info, attr, future.result())
            except:
                pass
    
    return info


def analyze_all_namespaces(include_empty: bool = False, include_system: bool = False) -> list[NamespaceInfo]:
    """Analyze all namespaces."""
    namespaces = get_namespaces()
    if not namespaces:
        return []
    
    system_namespaces = {'kube-system', 'kube-public', 'kube-node-lease', 'default'}
    
    results = []
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(analyze_namespace, ns): ns for ns in namespaces}
        
        for future in as_completed(futures):
            try:
                info = future.result()
                
                # Filter system namespaces
                if not include_system and info.name in system_namespaces:
                    continue
                
                # Filter empty namespaces
                if not include_empty and info.pod_count == 0:
                    continue
                
                results.append(info)
            except:
                pass
    
    return sorted(results, key=lambda x: x.name)


def print_summary(namespaces: list[NamespaceInfo], show_all: bool = False):
    """Print summary view to terminal."""
    if not namespaces:
        print(c("No namespaces found or no active pods", Colors.YELLOW))
        return
    
    # Calculate totals
    total_pods = sum(ns.pod_count for ns in namespaces)
    total_running = sum(ns.running_pods for ns in namespaces)
    total_cpu_req = sum(ns.resources.cpu_requests for ns in namespaces)
    total_mem_req = sum(ns.resources.memory_requests for ns in namespaces)
    
    # Header
    print(c("Namespace Resource Report", Colors.BOLD))
    print("=" * 70)
    print()
    
    # Cluster overview
    print(c("Cluster Overview:", Colors.BOLD))
    print(f"  Namespaces: {len(namespaces)} | Pods: {total_running}/{total_pods} running")
    print(f"  CPU Requests: {format_cpu(total_cpu_req)} | Memory Requests: {format_memory(total_mem_req)}")
    print()
    
    # Per-namespace breakdown
    print(c("Per-Namespace Breakdown:", Colors.BOLD))
    print("-" * 70)
    
    # Sort by resource usage (memory requests)
    sorted_ns = sorted(namespaces, key=lambda x: x.resources.memory_requests, reverse=True)
    
    for ns in sorted_ns:
        # Calculate percentages
        cpu_pct = (ns.resources.cpu_requests / total_cpu_req * 100) if total_cpu_req > 0 else 0
        mem_pct = (ns.resources.memory_requests / total_mem_req * 100) if total_mem_req > 0 else 0
        
        # Status indicator
        if ns.failed_pods > 0:
            status = c("⚠", Colors.RED)
        elif ns.pending_pods > 0:
            status = c("⏳", Colors.YELLOW)
        else:
            status = c("✓", Colors.GREEN)
        
        print(f"\n  {status} {c(ns.name, Colors.CYAN)}")
        print(f"    Pods: {ns.running_pods}/{ns.pod_count} running")
        
        if ns.resources.cpu_requests > 0 or ns.resources.memory_requests > 0:
            print(f"    CPU:    {format_cpu(ns.resources.cpu_requests):>8} ({cpu_pct:5.1f}%)")
            print(f"    Memory: {format_memory(ns.resources.memory_requests):>8} ({mem_pct:5.1f}%)")
        
        # Object counts on one line
        objects = []
        if ns.deployment_count > 0:
            objects.append(f"{ns.deployment_count} deploy")
        if ns.service_count > 0:
            objects.append(f"{ns.service_count} svc")
        if ns.pvc_count > 0:
            objects.append(f"{ns.pvc_count} pvc")
        if ns.configmap_count > 0:
            objects.append(f"{ns.configmap_count} cm")
        if ns.secret_count > 0:
            objects.append(f"{ns.secret_count} secret")
        if ns.ingress_count > 0:
            objects.append(f"{ns.ingress_count} ing")
        if ns.cronjob_count > 0:
            objects.append(f"{ns.cronjob_count} cj")
        
        if objects:
            print(f"    Objects: {', '.join(objects)}")
    
    print()
    print("=" * 70)
    print(f"Summary: {len(namespaces)} namespaces | {total_pods} pods | "
          f"CPU: {format_cpu(total_cpu_req)} | Memory: {format_memory(total_mem_req)}")


def print_top(namespaces: list[NamespaceInfo], limit: int = 10):
    """Print top namespaces by resource usage."""
    if not namespaces:
        print(c("No namespaces found", Colors.YELLOW))
        return
    
    # Calculate totals
    total_cpu = sum(ns.resources.cpu_requests for ns in namespaces)
    total_mem = sum(ns.resources.memory_requests for ns in namespaces)
    
    print(c("Top Namespaces by Resource Usage", Colors.BOLD))
    print("=" * 70)
    
    # Top by memory
    print(c("\nBy Memory Requests:", Colors.BOLD))
    by_mem = sorted(namespaces, key=lambda x: x.resources.memory_requests, reverse=True)[:limit]
    for i, ns in enumerate(by_mem, 1):
        pct = (ns.resources.memory_requests / total_mem * 100) if total_mem > 0 else 0
        bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
        print(f"  {i:2}. {ns.name:30} {format_memory(ns.resources.memory_requests):>10} [{bar}] {pct:5.1f}%")
    
    # Top by CPU
    print(c("\nBy CPU Requests:", Colors.BOLD))
    by_cpu = sorted(namespaces, key=lambda x: x.resources.cpu_requests, reverse=True)[:limit]
    for i, ns in enumerate(by_cpu, 1):
        pct = (ns.resources.cpu_requests / total_cpu * 100) if total_cpu > 0 else 0
        bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
        print(f"  {i:2}. {ns.name:30} {format_cpu(ns.resources.cpu_requests):>10} [{bar}] {pct:5.1f}%")
    
    # Top by pod count
    print(c("\nBy Pod Count:", Colors.BOLD))
    total_pods = sum(ns.pod_count for ns in namespaces)
    by_pods = sorted(namespaces, key=lambda x: x.pod_count, reverse=True)[:limit]
    for i, ns in enumerate(by_pods, 1):
        pct = (ns.pod_count / total_pods * 100) if total_pods > 0 else 0
        bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
        print(f"  {i:2}. {ns.name:30} {ns.pod_count:>10} [{bar}] {pct:5.1f}%")


def print_detail(namespace_name: str):
    """Print detailed view of a specific namespace."""
    info = analyze_namespace(namespace_name)
    
    print(c(f"Namespace: {info.name}", Colors.BOLD))
    print("=" * 70)
    
    # Status and age
    status_color = Colors.GREEN if info.status == "Active" else Colors.RED
    print(f"  Status: {c(info.status, status_color)}")
    if info.age:
        print(f"  Age: {info.age}")
    
    # Labels
    if info.labels:
        print(c("\nLabels:", Colors.BOLD))
        for k, v in info.labels.items():
            print(f"  {k}: {v}")
    
    # Resources
    print(c("\nResource Requests/Limits:", Colors.BOLD))
    print(f"  CPU:    {format_cpu(info.resources.cpu_requests):>8} / {format_cpu(info.resources.cpu_limits):>8}")
    print(f"  Memory: {format_memory(info.resources.memory_requests):>8} / {format_memory(info.resources.memory_limits):>8}")
    
    # Pods
    print(c("\nPods:", Colors.BOLD))
    print(f"  Total: {info.pod_count}")
    print(f"  Running: {c(str(info.running_pods), Colors.GREEN)}")
    if info.pending_pods > 0:
        print(f"  Pending: {c(str(info.pending_pods), Colors.YELLOW)}")
    if info.failed_pods > 0:
        print(f"  Failed: {c(str(info.failed_pods), Colors.RED)}")
    
    # Objects
    print(c("\nObject Counts:", Colors.BOLD))
    print(f"  Deployments:  {info.deployment_count:>4}")
    print(f"  Services:     {info.service_count:>4}")
    print(f"  ConfigMaps:   {info.configmap_count:>4}")
    print(f"  Secrets:      {info.secret_count:>4}")
    print(f"  PVCs:         {info.pvc_count:>4}")
    print(f"  Ingresses:    {info.ingress_count:>4}")
    print(f"  CronJobs:     {info.cronjob_count:>4}")
    print(f"  Jobs:         {info.job_count:>4}")
    
    # Get pod details
    print(c("\nPod Details:", Colors.BOLD))
    pods = get_pods_in_namespace(namespace_name)
    for pod in pods:
        name = pod.get('metadata', {}).get('name', 'unknown')
        phase = pod.get('status', {}).get('phase', 'Unknown')
        
        # Get restart count
        restarts = 0
        for cs in pod.get('status', {}).get('containerStatuses', []):
            restarts += cs.get('restartCount', 0)
        
        # Status color
        if phase == 'Running':
            status = c("●", Colors.GREEN)
        elif phase == 'Pending':
            status = c("○", Colors.YELLOW)
        else:
            status = c("✗", Colors.RED)
        
        restart_str = f" ({restarts} restarts)" if restarts > 0 else ""
        print(f"  {status} {name[:50]:<50} {phase}{restart_str}")


def print_objects(namespaces: list[NamespaceInfo]):
    """Print object counts by namespace."""
    if not namespaces:
        print(c("No namespaces found", Colors.YELLOW))
        return
    
    print(c("Object Counts by Namespace", Colors.BOLD))
    print("=" * 90)
    
    # Header
    header = f"{'Namespace':<25} {'Deploy':>6} {'Svc':>5} {'CM':>5} {'Sec':>5} {'PVC':>5} {'Ing':>5} {'CJ':>5} {'Job':>5}"
    print(c(header, Colors.DIM))
    print("-" * 90)
    
    # Data rows
    sorted_ns = sorted(namespaces, key=lambda x: x.deployment_count + x.service_count, reverse=True)
    
    totals = {'deploy': 0, 'svc': 0, 'cm': 0, 'sec': 0, 'pvc': 0, 'ing': 0, 'cj': 0, 'job': 0}
    
    for ns in sorted_ns:
        row = f"{ns.name:<25} {ns.deployment_count:>6} {ns.service_count:>5} {ns.configmap_count:>5} {ns.secret_count:>5} {ns.pvc_count:>5} {ns.ingress_count:>5} {ns.cronjob_count:>5} {ns.job_count:>5}"
        print(row)
        
        totals['deploy'] += ns.deployment_count
        totals['svc'] += ns.service_count
        totals['cm'] += ns.configmap_count
        totals['sec'] += ns.secret_count
        totals['pvc'] += ns.pvc_count
        totals['ing'] += ns.ingress_count
        totals['cj'] += ns.cronjob_count
        totals['job'] += ns.job_count
    
    print("-" * 90)
    total_row = f"{'TOTAL':<25} {totals['deploy']:>6} {totals['svc']:>5} {totals['cm']:>5} {totals['sec']:>5} {totals['pvc']:>5} {totals['ing']:>5} {totals['cj']:>5} {totals['job']:>5}"
    print(c(total_row, Colors.BOLD))


def output_json(namespaces: list[NamespaceInfo]):
    """Output JSON format."""
    data = {
        'timestamp': datetime.now().isoformat(),
        'namespace_count': len(namespaces),
        'total_pods': sum(ns.pod_count for ns in namespaces),
        'total_cpu_requests_millicores': sum(ns.resources.cpu_requests for ns in namespaces),
        'total_memory_requests_bytes': sum(ns.resources.memory_requests for ns in namespaces),
        'namespaces': []
    }
    
    for ns in namespaces:
        ns_data = {
            'name': ns.name,
            'status': ns.status,
            'age': ns.age,
            'pods': {
                'total': ns.pod_count,
                'running': ns.running_pods,
                'pending': ns.pending_pods,
                'failed': ns.failed_pods
            },
            'resources': {
                'cpu_requests_millicores': ns.resources.cpu_requests,
                'cpu_limits_millicores': ns.resources.cpu_limits,
                'memory_requests_bytes': ns.resources.memory_requests,
                'memory_limits_bytes': ns.resources.memory_limits
            },
            'objects': {
                'deployments': ns.deployment_count,
                'services': ns.service_count,
                'configmaps': ns.configmap_count,
                'secrets': ns.secret_count,
                'pvcs': ns.pvc_count,
                'ingresses': ns.ingress_count,
                'cronjobs': ns.cronjob_count,
                'jobs': ns.job_count
            }
        }
        data['namespaces'].append(ns_data)
    
    print(json.dumps(data, indent=2))


def output_markdown(namespaces: list[NamespaceInfo]):
    """Output Markdown format."""
    total_pods = sum(ns.pod_count for ns in namespaces)
    total_cpu = sum(ns.resources.cpu_requests for ns in namespaces)
    total_mem = sum(ns.resources.memory_requests for ns in namespaces)
    
    print("# Kubernetes Namespace Resource Report")
    print()
    print(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    print("## Summary")
    print()
    print(f"- **Namespaces:** {len(namespaces)}")
    print(f"- **Total Pods:** {total_pods}")
    print(f"- **CPU Requests:** {format_cpu(total_cpu)}")
    print(f"- **Memory Requests:** {format_memory(total_mem)}")
    print()
    print("## Namespace Breakdown")
    print()
    print("| Namespace | Pods | CPU Req | Mem Req | Deploys | Services |")
    print("|-----------|------|---------|---------|---------|----------|")
    
    sorted_ns = sorted(namespaces, key=lambda x: x.resources.memory_requests, reverse=True)
    for ns in sorted_ns:
        print(f"| {ns.name} | {ns.running_pods}/{ns.pod_count} | {format_cpu(ns.resources.cpu_requests)} | {format_memory(ns.resources.memory_requests)} | {ns.deployment_count} | {ns.service_count} |")
    
    print()
    print("## Top Resource Consumers")
    print()
    print("### By Memory")
    print()
    by_mem = sorted(namespaces, key=lambda x: x.resources.memory_requests, reverse=True)[:5]
    for i, ns in enumerate(by_mem, 1):
        pct = (ns.resources.memory_requests / total_mem * 100) if total_mem > 0 else 0
        print(f"{i}. **{ns.name}** - {format_memory(ns.resources.memory_requests)} ({pct:.1f}%)")
    
    print()
    print("### By CPU")
    print()
    by_cpu = sorted(namespaces, key=lambda x: x.resources.cpu_requests, reverse=True)[:5]
    for i, ns in enumerate(by_cpu, 1):
        pct = (ns.resources.cpu_requests / total_cpu * 100) if total_cpu > 0 else 0
        print(f"{i}. **{ns.name}** - {format_cpu(ns.resources.cpu_requests)} ({pct:.1f}%)")


def watch_mode(include_all: bool = False, include_system: bool = False, interval: int = 30):
    """Continuous monitoring mode."""
    try:
        while True:
            # Clear screen
            print("\033[2J\033[H", end="")
            print(c(f"Namespace Reporter - Watch Mode (Ctrl+C to exit) - {datetime.now().strftime('%H:%M:%S')}", Colors.DIM))
            print()
            
            namespaces = analyze_all_namespaces(include_empty=include_all, include_system=include_system)
            print_summary(namespaces, show_all=include_all)
            
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nExiting watch mode.")


def main():
    parser = argparse.ArgumentParser(
        description="Kubernetes Namespace Resource Reporter",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  namespace-reporter                    # Summary of all namespaces
  namespace-reporter --all              # Include empty/system namespaces
  namespace-reporter detail prometheus  # Detailed view of prometheus namespace
  namespace-reporter top                # Top namespaces by resource usage
  namespace-reporter objects            # Object counts by namespace
  namespace-reporter --json             # JSON output for scripting
  namespace-reporter --markdown         # Markdown report
  namespace-reporter --watch            # Continuous monitoring
        """
    )
    
    parser.add_argument('command', nargs='?', default='summary',
                        choices=['summary', 'detail', 'top', 'objects'],
                        help='Command to run (default: summary)')
    parser.add_argument('namespace', nargs='?',
                        help='Namespace name (for detail command)')
    parser.add_argument('-a', '--all', action='store_true',
                        help='Include empty namespaces')
    parser.add_argument('-s', '--system', action='store_true',
                        help='Include system namespaces')
    parser.add_argument('--json', action='store_true',
                        help='Output as JSON')
    parser.add_argument('--markdown', action='store_true',
                        help='Output as Markdown')
    parser.add_argument('-w', '--watch', action='store_true',
                        help='Continuous monitoring mode')
    parser.add_argument('--interval', type=int, default=30,
                        help='Watch interval in seconds (default: 30)')
    parser.add_argument('-n', '--top-n', type=int, default=10,
                        help='Number of top namespaces to show (default: 10)')
    
    args = parser.parse_args()
    
    # Check kubectl availability
    success, _ = run_kubectl(['version', '--client', '-o', 'json'], timeout=5)
    if not success:
        print(c("Error: kubectl not found or not configured", Colors.RED), file=sys.stderr)
        sys.exit(3)
    
    # Watch mode
    if args.watch:
        watch_mode(include_all=args.all, include_system=args.system, interval=args.interval)
        return
    
    # Detail command
    if args.command == 'detail':
        if not args.namespace:
            print(c("Error: namespace name required for detail command", Colors.RED), file=sys.stderr)
            sys.exit(1)
        print_detail(args.namespace)
        return
    
    # Get namespace data
    namespaces = analyze_all_namespaces(include_empty=args.all, include_system=args.system)
    
    if not namespaces:
        print(c("No namespaces found (or all empty/system)", Colors.YELLOW), file=sys.stderr)
        sys.exit(0)
    
    # Output based on format
    if args.json:
        output_json(namespaces)
    elif args.markdown:
        output_markdown(namespaces)
    elif args.command == 'top':
        print_top(namespaces, limit=args.top_n)
    elif args.command == 'objects':
        print_objects(namespaces)
    else:
        print_summary(namespaces, show_all=args.all)
    
    # Exit code: 1 if any namespace has issues
    has_issues = any(ns.failed_pods > 0 or ns.pending_pods > 0 for ns in namespaces)
    sys.exit(1 if has_issues else 0)


if __name__ == '__main__':
    main()
