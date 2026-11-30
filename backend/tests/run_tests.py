#!/usr/bin/env python
"""
Test runner script for NexusAI backend.

Runs all tests with coverage reporting.
"""
import sys
import subprocess
from pathlib import Path


def run_tests():
    """Run all tests with pytest."""
    test_dir = Path(__file__).parent
    
    # Run tests with coverage
    cmd = [
        "python", "-m", "pytest",
        str(test_dir),
        "-v",
        "--tb=short",
        "--cov=services",
        "--cov=workers",
        "--cov=api.routes.search",
        "--cov-report=term-missing",
        "--cov-report=html:htmlcov",
        "-x",  # Stop on first failure
    ]
    
    print(f"Running tests from: {test_dir}")
    print(f"Command: {' '.join(cmd)}")
    
    result = subprocess.run(cmd, cwd=test_dir.parent)
    return result.returncode


def run_specific_test(test_file: str):
    """Run a specific test file."""
    test_dir = Path(__file__).parent
    
    cmd = [
        "python", "-m", "pytest",
        str(test_dir / test_file),
        "-v",
        "--tb=short",
    ]
    
    print(f"Running: {test_file}")
    result = subprocess.run(cmd, cwd=test_dir.parent)
    return result.returncode


if __name__ == "__main__":
    if len(sys.argv) > 1:
        # Run specific test file
        exit(run_specific_test(sys.argv[1]))
    else:
        # Run all tests
        exit(run_tests())