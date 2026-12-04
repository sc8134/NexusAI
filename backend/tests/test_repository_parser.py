"""
Tests for repository parser service.
"""
import tempfile
from pathlib import Path

import pytest

from services.repository_parser import get_repository_parser, Language, ParsedSymbol, SymbolKind


class TestPythonParser:
    """Test Python code parsing."""

    @pytest.fixture
    def parser(self):
        return get_repository_parser()

    def test_parse_class(self, parser):
        """Test parsing a simple class with method."""
        code = """
class MyClass:
    def my_method(self):
        return 42
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(code)
            temp_path = Path(f.name)

        try:
            result = parser.parse_file(temp_path, code)
            # Parser finds class and nested method
            assert len(result.symbols) == 2  # class + method
            
            class_symbol = next(s for s in result.symbols if s.kind == SymbolKind.CLASS)
            assert class_symbol.name == "MyClass"
            assert class_symbol.qualified_name == "MyClass"
            
            method_symbol = next(s for s in result.symbols if s.kind == SymbolKind.FUNCTION)
            assert method_symbol.name == "my_method"
            assert method_symbol.qualified_name == "MyClass.my_method"
        finally:
            temp_path.unlink()

    def test_parse_async_function(self, parser):
        """Test parsing async function at module level."""
        code = """
async def async_func():
    await do_something()
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(code)
            temp_path = Path(f.name)

        try:
            result = parser.parse_file(temp_path, code)
            assert len(result.symbols) == 1
            
            func_symbol = result.symbols[0]
            assert func_symbol.kind == SymbolKind.FUNCTION
            assert func_symbol.name == "async_func"
            assert func_symbol.is_async is True
        finally:
            temp_path.unlink()

    def test_parse_decorated_function(self, parser):
        """Test parsing decorated function at module level."""
        code = """
@property
def my_property():
    return 42
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(code)
            temp_path = Path(f.name)

        try:
            result = parser.parse_file(temp_path, code)
            assert len(result.symbols) == 1
            
            func_symbol = result.symbols[0]
            assert func_symbol.kind == SymbolKind.FUNCTION
            assert func_symbol.name == "my_property"
            assert len(func_symbol.decorators) == 1
            assert "property" in func_symbol.decorators[0]
        finally:
            temp_path.unlink()


class TestTypeScriptParser:
    """Test TypeScript/JavaScript code parsing."""

    @pytest.fixture
    def parser(self):
        return get_repository_parser()

    def test_parse_class(self, parser):
        """Test parsing a TypeScript class."""
        code = """
export class MyClass {
    myMethod(): number {
        return 42;
    }
}
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(code)
            temp_path = Path(f.name)

        try:
            result = parser.parse_file(temp_path, code)
            assert len(result.symbols) == 2  # class + method
            
            class_symbol = next(s for s in result.symbols if s.kind == SymbolKind.CLASS)
            assert class_symbol.name == "MyClass"
            assert class_symbol.qualified_name == "MyClass"
            
            method_symbol = next(s for s in result.symbols if s.kind == SymbolKind.METHOD)
            assert method_symbol.name == "myMethod"
            assert method_symbol.qualified_name == "MyClass.myMethod"
        finally:
            temp_path.unlink()

    def test_parse_interface(self, parser):
        """Test parsing TypeScript interface."""
        code = """
export interface MyInterface {
    name: string;
    value: number;
}
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(code)
            temp_path = Path(f.name)

        try:
            result = parser.parse_file(temp_path, code)
            assert len(result.symbols) == 1
            
            interface_symbol = result.symbols[0]
            assert interface_symbol.kind == SymbolKind.INTERFACE
            assert interface_symbol.name == "MyInterface"
        finally:
            temp_path.unlink()

    def test_parse_async_function(self, parser):
        """Test parsing async function in TypeScript."""
        code = """
export async function fetchData(): Promise<void> {
    await doSomething();
}
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(code)
            temp_path = Path(f.name)

        try:
            result = parser.parse_file(temp_path, code)
            assert len(result.symbols) == 1
            
            func_symbol = result.symbols[0]
            assert func_symbol.kind == SymbolKind.FUNCTION
            assert func_symbol.name == "fetchData"
            assert func_symbol.is_async is True
        finally:
            temp_path.unlink()


class TestLanguageDetection:
    """Test language detection from file extension."""

    @pytest.fixture
    def parser(self):
        return get_repository_parser()

    def test_detect_python(self, parser):
        assert parser.detect_language(Path("test.py")) == Language.PYTHON
        assert parser.detect_language(Path("test.pyw")) == Language.PYTHON
        assert parser.detect_language(Path("test.pyi")) == Language.PYTHON

    def test_detect_typescript(self, parser):
        assert parser.detect_language(Path("test.ts")) == Language.TYPESCRIPT
        assert parser.detect_language(Path("test.tsx")) == Language.TYPESCRIPT
        assert parser.detect_language(Path("test.js")) == Language.TYPESCRIPT
        assert parser.detect_language(Path("test.jsx")) == Language.TYPESCRIPT

    def test_detect_other(self, parser):
        assert parser.detect_language(Path("test.txt")) == Language.OTHER
        assert parser.detect_language(Path("test.md")) == Language.OTHER


class TestRepositoryParsing:
    """Test full repository parsing."""

    @pytest.fixture
    def parser(self):
        return get_repository_parser()

    def test_parse_repository_with_multiple_files(self, parser):
        """Test parsing a repository with multiple files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_path = Path(tmpdir)
            
            # Create Python file
            (repo_path / "main.py").write_text("""
class MainClass:
    def run(self):
        pass

def helper():
    pass
""")
            
            # Create TypeScript file
            (repo_path / "component.ts").write_text("""
export class Component {
    render(): void {}
}
""")
            
            # Create README (should be parsed but with Language.OTHER)
            (repo_path / "README.md").write_text("# Test Repo")
            
            results = parser.parse_repository(repo_path)
            
            # Should find 3 files (Python + TypeScript + Markdown)
            # Markdown is parsed but with Language.OTHER and no symbols
            assert len(results) == 3
            
            # Check Python file
            py_file = next(r for r in results if r.relative_path == "main.py")
            assert py_file.language == Language.PYTHON
            # Parser finds class, method, and module-level function
            assert len(py_file.symbols) == 3  # class + method + module-level function
            
            # Check TypeScript file
            ts_file = next(r for r in results if r.relative_path == "component.ts")
            assert ts_file.language == Language.TYPESCRIPT
            # TypeScript parser finds class + method
            assert len(ts_file.symbols) >= 1

    def test_parse_repository_excludes_node_modules(self, parser):
        """Test that node_modules is excluded."""
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_path = Path(tmpdir)
            
            (repo_path / "main.py").write_text("def main(): pass")
            node_modules_dir = repo_path / "node_modules" / "package"
            node_modules_dir.mkdir(parents=True)
            (node_modules_dir / "index.js").write_text("export default {}")
            
            results = parser.parse_repository(repo_path)
            
            # Should only find main.py, not node_modules
            assert len(results) == 1
            assert results[0].relative_path == "main.py"

    def test_parse_repository_excludes_git(self, parser):
        """Test that .git is excluded."""
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_path = Path(tmpdir)
            
            (repo_path / "main.py").write_text("def main(): pass")
            git_dir = repo_path / ".git"
            git_dir.mkdir(parents=True)
            (git_dir / "config").write_text("[core]")
            
            results = parser.parse_repository(repo_path)
            
            assert len(results) == 1
            assert results[0].relative_path == "main.py"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])