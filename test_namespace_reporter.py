#!/usr/bin/env python3
"""Test suite for namespace_reporter.py"""

import json
import unittest
from unittest.mock import patch, MagicMock
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from namespace_reporter import (
    parse_cpu, parse_memory, format_cpu, format_memory,
    Resources, NamespaceInfo, calculate_pod_resources
)


class TestResourceParsing(unittest.TestCase):
    """Test CPU and memory parsing."""
    
    def test_parse_cpu_millicores(self):
        """Test parsing CPU in millicores."""
        self.assertEqual(parse_cpu('100m'), 100.0)
        self.assertEqual(parse_cpu('500m'), 500.0)
        self.assertEqual(parse_cpu('1000m'), 1000.0)
    
    def test_parse_cpu_cores(self):
        """Test parsing CPU in cores."""
        self.assertEqual(parse_cpu('1'), 1000.0)
        self.assertEqual(parse_cpu('2'), 2000.0)
        self.assertEqual(parse_cpu('0.5'), 500.0)
        self.assertEqual(parse_cpu('1.5'), 1500.0)
    
    def test_parse_cpu_nanocores(self):
        """Test parsing CPU in nanocores."""
        self.assertEqual(parse_cpu('1000000000n'), 1000.0)  # 1 core
        self.assertAlmostEqual(parse_cpu('500000000n'), 500.0, places=1)  # 500m
    
    def test_parse_cpu_zero(self):
        """Test parsing zero CPU."""
        self.assertEqual(parse_cpu('0'), 0.0)
        self.assertEqual(parse_cpu(''), 0.0)
        self.assertEqual(parse_cpu(None), 0.0)
    
    def test_parse_memory_bytes(self):
        """Test parsing memory in various units."""
        # Ki (kibibytes)
        self.assertEqual(parse_memory('1Ki'), 1024)
        self.assertEqual(parse_memory('100Ki'), 102400)
        
        # Mi (mebibytes)
        self.assertEqual(parse_memory('1Mi'), 1024 ** 2)
        self.assertEqual(parse_memory('512Mi'), 512 * 1024 ** 2)
        
        # Gi (gibibytes)
        self.assertEqual(parse_memory('1Gi'), 1024 ** 3)
        self.assertEqual(parse_memory('2Gi'), 2 * 1024 ** 3)
        
        # Ti (tebibytes)
        self.assertEqual(parse_memory('1Ti'), 1024 ** 4)
    
    def test_parse_memory_decimal(self):
        """Test parsing memory with decimal units."""
        # K (kilobytes)
        self.assertEqual(parse_memory('1K'), 1000)
        self.assertEqual(parse_memory('100K'), 100000)
        
        # M (megabytes)
        self.assertEqual(parse_memory('1M'), 1000000)
        
        # G (gigabytes)
        self.assertEqual(parse_memory('1G'), 1000000000)
    
    def test_parse_memory_zero(self):
        """Test parsing zero memory."""
        self.assertEqual(parse_memory('0'), 0)
        self.assertEqual(parse_memory(''), 0)
        self.assertEqual(parse_memory(None), 0)


class TestFormatting(unittest.TestCase):
    """Test resource formatting."""
    
    def test_format_cpu_millicores(self):
        """Test formatting CPU under 1 core."""
        self.assertEqual(format_cpu(100), '100m')
        self.assertEqual(format_cpu(500), '500m')
        self.assertEqual(format_cpu(999), '999m')
    
    def test_format_cpu_cores(self):
        """Test formatting CPU as cores."""
        self.assertEqual(format_cpu(1000), '1.0')
        self.assertEqual(format_cpu(1500), '1.5')
        self.assertEqual(format_cpu(2000), '2.0')
    
    def test_format_memory(self):
        """Test formatting memory values."""
        self.assertEqual(format_memory(0), '0')
        self.assertEqual(format_memory(512), '512B')
        self.assertEqual(format_memory(1024), '1Ki')
        self.assertEqual(format_memory(1024 ** 2), '1Mi')
        self.assertEqual(format_memory(1024 ** 3), '1.0Gi')
        self.assertEqual(format_memory(2 * 1024 ** 3), '2.0Gi')
    
    def test_format_memory_fractional(self):
        """Test formatting fractional memory values."""
        # 1.5 Gi
        self.assertEqual(format_memory(int(1.5 * 1024 ** 3)), '1.5Gi')


class TestResources(unittest.TestCase):
    """Test Resources dataclass."""
    
    def test_resources_addition(self):
        """Test adding resources together."""
        r1 = Resources(cpu_requests=100, memory_requests=1024)
        r2 = Resources(cpu_requests=200, memory_requests=2048)
        r3 = r1 + r2
        
        self.assertEqual(r3.cpu_requests, 300)
        self.assertEqual(r3.memory_requests, 3072)
    
    def test_resources_defaults(self):
        """Test default resource values."""
        r = Resources()
        self.assertEqual(r.cpu_requests, 0.0)
        self.assertEqual(r.cpu_limits, 0.0)
        self.assertEqual(r.memory_requests, 0)
        self.assertEqual(r.memory_limits, 0)


class TestPodResourceCalculation(unittest.TestCase):
    """Test pod resource calculation."""
    
    def test_single_container(self):
        """Test resource calculation for single container pod."""
        pod = {
            'spec': {
                'containers': [{
                    'resources': {
                        'requests': {'cpu': '100m', 'memory': '128Mi'},
                        'limits': {'cpu': '200m', 'memory': '256Mi'}
                    }
                }]
            }
        }
        
        resources = calculate_pod_resources(pod)
        
        self.assertEqual(resources.cpu_requests, 100)
        self.assertEqual(resources.cpu_limits, 200)
        self.assertEqual(resources.memory_requests, 128 * 1024 ** 2)
        self.assertEqual(resources.memory_limits, 256 * 1024 ** 2)
    
    def test_multiple_containers(self):
        """Test resource calculation for multi-container pod."""
        pod = {
            'spec': {
                'containers': [
                    {
                        'resources': {
                            'requests': {'cpu': '100m', 'memory': '128Mi'},
                            'limits': {'cpu': '200m', 'memory': '256Mi'}
                        }
                    },
                    {
                        'resources': {
                            'requests': {'cpu': '50m', 'memory': '64Mi'},
                            'limits': {'cpu': '100m', 'memory': '128Mi'}
                        }
                    }
                ]
            }
        }
        
        resources = calculate_pod_resources(pod)
        
        # Containers sum together
        self.assertEqual(resources.cpu_requests, 150)
        self.assertEqual(resources.cpu_limits, 300)
        self.assertEqual(resources.memory_requests, 192 * 1024 ** 2)
        self.assertEqual(resources.memory_limits, 384 * 1024 ** 2)
    
    def test_init_containers(self):
        """Test resource calculation with init containers."""
        pod = {
            'spec': {
                'containers': [{
                    'resources': {
                        'requests': {'cpu': '100m', 'memory': '128Mi'}
                    }
                }],
                'initContainers': [
                    {
                        'resources': {
                            'requests': {'cpu': '50m', 'memory': '64Mi'}
                        }
                    },
                    {
                        'resources': {
                            'requests': {'cpu': '200m', 'memory': '256Mi'}
                        }
                    }
                ]
            }
        }
        
        resources = calculate_pod_resources(pod)
        
        # Init containers take max (not sum) - but we take max of container vs init
        # Container: 100m/128Mi, Init max: 200m/256Mi
        # Result should be max(100, 200)=200m and max(128, 256)=256Mi
        self.assertEqual(resources.cpu_requests, 200)
        self.assertEqual(resources.memory_requests, 256 * 1024 ** 2)
    
    def test_no_resources(self):
        """Test pod with no resource specifications."""
        pod = {
            'spec': {
                'containers': [{'name': 'main'}]
            }
        }
        
        resources = calculate_pod_resources(pod)
        
        self.assertEqual(resources.cpu_requests, 0)
        self.assertEqual(resources.memory_requests, 0)


class TestNamespaceInfo(unittest.TestCase):
    """Test NamespaceInfo dataclass."""
    
    def test_defaults(self):
        """Test default NamespaceInfo values."""
        info = NamespaceInfo(name='test')
        
        self.assertEqual(info.name, 'test')
        self.assertEqual(info.pod_count, 0)
        self.assertEqual(info.running_pods, 0)
        self.assertEqual(info.status, 'Active')
        self.assertIsInstance(info.resources, Resources)


class TestEdgeCases(unittest.TestCase):
    """Test edge cases and error handling."""
    
    def test_parse_cpu_with_whitespace(self):
        """Test parsing CPU with whitespace."""
        self.assertEqual(parse_cpu('  100m  '), 100.0)
        self.assertEqual(parse_cpu(' 1 '), 1000.0)
    
    def test_parse_memory_with_whitespace(self):
        """Test parsing memory with whitespace."""
        self.assertEqual(parse_memory('  128Mi  '), 128 * 1024 ** 2)
    
    def test_format_memory_small_values(self):
        """Test formatting small memory values."""
        self.assertEqual(format_memory(100), '100B')
        self.assertEqual(format_memory(1023), '1023B')


if __name__ == '__main__':
    unittest.main(verbosity=2)
