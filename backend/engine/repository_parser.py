"""
Repository code parser using tree-sitter for multi-language support.

Parses source code into structured symbols (classes, functions, variables, etc.)
and extracts relationships between them.
"""
import logging
import os
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from uuid import uuid4

from core.config import settings
from core.logging import get_logger
from models.repository import (
    Repository,
    RepositoryFile,
    CodeSymbol,
    SymbolReference,
    Language,
    SymbolKind,
    ReferenceKind,
)
from engine.chunker import TokenCounter

logger = get_logger(__name__)


@dataclass
class ParsedSymbol:
    """A symbol parsed from source code."""
    name: str
    qualified_name: str
    kind: SymbolKind
    signature: Optional[str]
    docstring: Optional[str]
    start_line: int
    end_line: int
    start_column: int
    end_column: int
    visibility: Optional[str]
    is_async: bool
    is_static: bool
    is_abstract: bool
    decorators: list[str]
    type_annotation: Optional[str]
    metadata: dict = field(default_factory=dict)
    children: list["ParsedSymbol"] = field(default_factory=list)


@dataclass
class ParsedReference:
    """A reference/relationship between symbols."""
    source_name: str
    source_qualified_name: str
    target_name: str
    target_qualified_name: Optional[str]
    kind: ReferenceKind
    line: int
    column: int
    context: Optional[str]


@dataclass
class ParsedFile:
    """A parsed source file."""
    path: str
    relative_path: str
    language: Language
    content: str
    symbols: list[ParsedSymbol] = field(default_factory=list)
    references: list[ParsedReference] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    exports: list[str] = field(default_factory=list)


class LanguageParser(ABC):
    """Abstract base class for language-specific parsers."""

    @property
    @abstractmethod
    def language(self) -> Language:
        pass

    @property
    @abstractmethod
    def file_extensions(self) -> list[str]:
        pass

    @abstractmethod
    def parse(self, file_path: Path, content: str) -> ParsedFile:
        pass

    def _detect_language(self, file_path: Path) -> Language:
        """Detect language from file extension."""
        ext = file_path.suffix.lower()
        for lang in Language:
            if lang.value in self.file_extensions or ext in self.file_extensions:
                return lang
        return Language.OTHER


class PythonParser(LanguageParser):
    """Python code parser using tree-sitter."""

    @property
    def language(self) -> Language:
        return Language.PYTHON

    @property
    def file_extensions(self) -> list[str]:
        return [".py", ".pyw", ".pyi"]

    def parse(self, file_path: Path, content: str) -> ParsedFile:
        try:
            import tree_sitter_python as tspython
            from tree_sitter import Language as TSLanguage, Parser
        except ImportError:
            logger.warning("tree_sitter_python not available, using fallback parser")
            return self._fallback_parse(file_path, content)

        py_language = TSLanguage(tspython.language())
        parser = Parser(py_language)
        tree = parser.parse(content.encode())

        parsed_file = ParsedFile(
            path=str(file_path),
            relative_path=str(file_path),
            language=Language.PYTHON,
            content=content,
        )

        self._extract_symbols(tree.root_node, content, parsed_file, "")
        self._extract_references(tree.root_node, content, parsed_file)
        self._extract_imports(tree.root_node, content, parsed_file)

        return parsed_file

    def _extract_symbols(self, node, content: str, parsed_file: ParsedFile, parent_qualified: str, in_decorated: bool = False):
        """Extract symbols from AST node."""
        symbol_map = {
            "class_definition": SymbolKind.CLASS,
            "function_definition": SymbolKind.FUNCTION,
            "decorated_definition": SymbolKind.FUNCTION,
        }

        # Skip function_definition if inside decorated_definition (already handled)
        if in_decorated and node.type == "function_definition":
            return

        # Process current node if it's a symbol
        if node.type in symbol_map:
            kind = symbol_map[node.type]
            
            # For decorated_definition, get name from inner function
            name_node = node.child_by_field_name("name")
            if node.type == "decorated_definition":
                # Find inner function_definition
                for child in node.children:
                    if child.type == "function_definition":
                        name_node = child.child_by_field_name("name")
                        break
            
            if name_node:
                name = content[name_node.start_byte:name_node.end_byte]
                qualified = f"{parent_qualified}.{name}" if parent_qualified else name

                # Get decorators
                decorators = []
                if node.type == "decorated_definition":
                    for child in node.children:
                        if child.type == "decorator":
                            dec_text = content[child.start_byte:child.end_byte]
                            decorators.append(dec_text.strip())

                # Check for async (function_definition can have async child)
                is_async = False
                if node.type == "function_definition":
                    for child in node.children:
                        if child.type == "async":
                            is_async = True
                            break

                # Get docstring
                docstring = self._get_docstring(node, content)

                # Get signature
                signature = self._get_signature(node, content)

                symbol = ParsedSymbol(
                    name=name,
                    qualified_name=qualified,
                    kind=kind,
                    signature=signature,
                    docstring=docstring,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    start_column=node.start_point[1],
                    end_column=node.end_point[1],
                    visibility=self._get_visibility(name),
                    is_async=is_async,
                    is_static=self._is_static(node, content),
                    is_abstract=self._is_abstract(node, content, decorators),
                    decorators=decorators,
                    type_annotation=self._get_return_type(node, content),
                )

                parsed_file.symbols.append(symbol)

                # Recurse into children for nested symbols with correct in_decorated flag
                next_in_decorated = in_decorated or (node.type == "decorated_definition")
                for child in node.children:
                    self._extract_symbols(child, content, parsed_file, qualified, next_in_decorated)
            else:
                # No name node, still recurse with current qualified
                next_in_decorated = in_decorated or (node.type == "decorated_definition")
                for child in node.children:
                    self._extract_symbols(child, content, parsed_file, parent_qualified, next_in_decorated)
        else:
            # Not a symbol node, always recurse into children
            next_in_decorated = in_decorated or (node.type == "decorated_definition")
            for child in node.children:
                self._extract_symbols(child, content, parsed_file, parent_qualified, next_in_decorated)

    def _get_docstring(self, node, content: str) -> Optional[str]:
        """Extract docstring from function/class."""
        body = node.child_by_field_name("body")
        if body and body.children:
            first_stmt = body.children[0]
            if first_stmt.type == "expression_statement":
                expr = first_stmt.children[0]
                if expr.type == "string":
                    return content[expr.start_byte:expr.end_byte].strip('"\'')
        return None

    def _get_signature(self, node, content: str) -> Optional[str]:
        """Extract function signature."""
        if node.type in ("function_definition", "async_function_definition", "decorated_definition"):
            # Find the actual function node
            func_node = node
            if node.type == "decorated_definition":
                for child in node.children:
                    if child.type in ("function_definition", "async_function_definition"):
                        func_node = child
                        break

            params = func_node.child_by_field_name("parameters")
            return_type = func_node.child_by_field_name("return_type")
            name = func_node.child_by_field_name("name")

            if name and params:
                name_text = content[name.start_byte:name.end_byte]
                params_text = content[params.start_byte:params.end_byte]
                ret_text = f" -> {content[return_type.start_byte:return_type.end_byte]}" if return_type else ""
                return f"def {name_text}{params_text}{ret_text}"
        elif node.type == "class_definition":
            name = node.child_by_field_name("name")
            if name:
                return f"class {content[name.start_byte:name.end_byte]}"
        return None

    def _get_return_type(self, node, content: str) -> Optional[str]:
        """Extract return type annotation."""
        func_node = node
        if node.type == "decorated_definition":
            for child in node.children:
                if child.type in ("function_definition", "async_function_definition"):
                    func_node = child
                    break

        return_type = func_node.child_by_field_name("return_type")
        if return_type:
            return content[return_type.start_byte:return_type.end_byte]
        return None

    def _get_visibility(self, name: str) -> str:
        """Determine visibility from name."""
        if name.startswith("__") and not name.endswith("__"):
            return "private"
        elif name.startswith("_"):
            return "protected"
        return "public"

    def _is_static(self, node, content: str) -> bool:
        """Check if method is static."""
        for child in node.children:
            if child.type == "decorator":
                dec_text = content[child.start_byte:child.end_byte]
                if "staticmethod" in dec_text:
                    return True
        return False

    def _is_abstract(self, node, content: str, decorators: list[str]) -> bool:
        """Check if class/method is abstract."""
        for dec in decorators:
            if "abstractmethod" in dec or "ABC" in dec:
                return True
        return False

    def _extract_references(self, node, content: str, parsed_file: ParsedFile):
        """Extract references (calls, imports, etc.) from AST."""
        # Extract function calls
        if node.type == "call":
            func = node.child_by_field_name("function")
            if func:
                call_text = content[func.start_byte:func.end_byte]
                parsed_file.references.append(ParsedReference(
                    source_name="",
                    source_qualified_name="",
                    target_name=call_text,
                    target_qualified_name=None,
                    kind=ReferenceKind.CALL,
                    line=node.start_point[0] + 1,
                    column=node.start_point[1],
                    context=content[node.start_byte:node.end_byte][:100],
                ))

        for child in node.children:
            self._extract_references(child, content, parsed_file)

    def _extract_imports(self, node, content: str, parsed_file: ParsedFile):
        """Extract imports from AST."""
        if node.type in ("import_statement", "import_from_statement"):
            import_text = content[node.start_byte:node.end_byte]
            parsed_file.imports.append(import_text)

        for child in node.children:
            self._extract_imports(child, content, parsed_file)

    def _fallback_parse(self, file_path: Path, content: str) -> ParsedFile:
        """Fallback regex-based parser when tree-sitter not available."""
        import re

        parsed_file = ParsedFile(
            path=str(file_path),
            relative_path=str(file_path),
            language=Language.PYTHON,
            content=content,
        )

        # Patterns
        class_pattern = re.compile(r'^(\s*)class\s+(\w+)', re.MULTILINE)
        func_pattern = re.compile(r'^(\s*)(?:async\s+)?def\s+(\w+)\s*\(([^)]*)\)', re.MULTILINE)
        decorator_pattern = re.compile(r'^(\s*)(@\S+)', re.MULTILINE)
        import_pattern = re.compile(r'^(?:from\s+(\S+)\s+)?import\s+(.+)$', re.MULTILINE)

        # Build a map: line_number -> decorator text, for decorators that
        # immediately precede a def/class line.
        lines = content.splitlines()

        def get_decorators_before(def_line: int) -> list[str]:
            """Collect decorator lines (1-indexed) immediately before def_line."""
            decs = []
            i = def_line - 2  # 0-indexed line just above
            while i >= 0 and lines[i].lstrip().startswith('@'):
                decs.insert(0, lines[i].strip())
                i -= 1
            return decs

        # Build class ranges: list of (indent, name, start_line)
        # We use indentation to determine which class a def belongs to.
        class_info = []
        for match in class_pattern.finditer(content):
            indent = len(match.group(1))
            name = match.group(2)
            line = content[:match.start()].count('\n') + 1
            class_info.append((indent, name, line))
            parsed_file.symbols.append(ParsedSymbol(
                name=name,
                qualified_name=name,
                kind=SymbolKind.CLASS,
                signature=f"class {name}",
                docstring=None,
                start_line=line,
                end_line=line,
                start_column=match.start(2),
                end_column=match.end(2),
                visibility="public",
                is_async=False,
                is_static=False,
                is_abstract=False,
                decorators=get_decorators_before(line),
                type_annotation=None,
            ))

        def find_containing_class(func_indent: int, func_line: int) -> str:
            """Return the name of the nearest enclosing class, or '' if none."""
            # A def is a method if its indent is strictly greater than the class indent
            # and the class is defined before it.
            best = None
            for cls_indent, cls_name, cls_line in class_info:
                if cls_line < func_line and func_indent > cls_indent:
                    if best is None or cls_line > best[1]:
                        best = (cls_name, cls_line)
            return best[0] if best else ""

        for match in func_pattern.finditer(content):
            indent = len(match.group(1))
            name = match.group(2)
            params = match.group(3)
            line = content[:match.start()].count('\n') + 1
            is_async = "async" in match.group(0)
            decorators = get_decorators_before(line)

            containing_class = find_containing_class(indent, line)
            qualified_name = f"{containing_class}.{name}" if containing_class else name

            parsed_file.symbols.append(ParsedSymbol(
                name=name,
                qualified_name=qualified_name,
                kind=SymbolKind.FUNCTION,
                signature=f"{'async ' if is_async else ''}def {name}({params})",
                docstring=None,
                start_line=line,
                end_line=line,
                start_column=match.start(2),
                end_column=match.end(2),
                visibility=self._get_visibility(name),
                is_async=is_async,
                is_static=False,
                is_abstract=False,
                decorators=decorators,
                type_annotation=None,
            ))

        for match in import_pattern.finditer(content):
            parsed_file.imports.append(match.group(0))

        return parsed_file


class TypeScriptParser(LanguageParser):
    """TypeScript/JavaScript code parser using tree-sitter."""

    @property
    def language(self) -> Language:
        return Language.TYPESCRIPT

    @property
    def file_extensions(self) -> list[str]:
        return [".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"]

    def parse(self, file_path: Path, content: str) -> ParsedFile:
        try:
            import tree_sitter_typescript as tstypescript
            from tree_sitter import Language as TSLanguage, Parser
        except ImportError:
            logger.warning("tree_sitter_typescript not available, using fallback parser")
            return self._fallback_parse(file_path, content)

        # Determine if TSX
        is_tsx = file_path.suffix in (".tsx", ".jsx")
        ts_language = TSLanguage(tstypescript.language_tsx() if is_tsx else tstypescript.language_typescript())
        parser = Parser(ts_language)
        tree = parser.parse(content.encode())

        parsed_file = ParsedFile(
            path=str(file_path),
            relative_path=str(file_path),
            language=Language.TYPESCRIPT,
            content=content,
        )

        self._extract_symbols_ts(tree.root_node, content, parsed_file, "")
        self._extract_references_ts(tree.root_node, content, parsed_file)
        self._extract_imports_ts(tree.root_node, content, parsed_file)

        return parsed_file

    def _extract_symbols_ts(self, node, content: str, parsed_file: ParsedFile, parent_qualified: str):
        """Extract TypeScript symbols."""
        symbol_map = {
            "class_declaration": SymbolKind.CLASS,
            "interface_declaration": SymbolKind.INTERFACE,
            "function_declaration": SymbolKind.FUNCTION,
            "method_definition": SymbolKind.METHOD,
            "function_expression": SymbolKind.FUNCTION,
            "arrow_function": SymbolKind.FUNCTION,
            "variable_declarator": SymbolKind.VARIABLE,
            "type_alias_declaration": SymbolKind.TYPE_ALIAS,
            "enum_declaration": SymbolKind.ENUM,
        }

        if node.type in symbol_map:
            kind = symbol_map[node.type]
            name_node = node.child_by_field_name("name")
            if name_node:
                name = content[name_node.start_byte:name_node.end_byte]
                qualified = f"{parent_qualified}.{name}" if parent_qualified else name

                # Get decorators
                decorators = []
                for child in node.children:
                    if child.type == "decorator":
                        dec_text = content[child.start_byte:child.end_byte]
                        decorators.append(dec_text.strip())

                # Get docstring (JSDoc)
                docstring = self._get_jsdoc(node, content)

                # Get signature
                signature = self._get_ts_signature(node, content, kind)

                symbol = ParsedSymbol(
                    name=name,
                    qualified_name=qualified,
                    kind=kind,
                    signature=signature,
                    docstring=docstring,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    start_column=node.start_point[1],
                    end_column=node.end_point[1],
                    visibility=self._get_ts_visibility(node, content),
                    is_async=self._is_async_ts(node, content),
                    is_static=self._is_static_ts(node, content),
                    is_abstract=self._is_abstract_ts(node, content),
                    decorators=decorators,
                    type_annotation=self._get_ts_type(node, content),
                )

                parsed_file.symbols.append(symbol)

                # Recurse for nested with qualified name - only recurse into children
                # that might contain nested symbols (not the name node itself)
                for child in node.children:
                    if child.type != "type_identifier" and child.type != "name":
                        self._extract_symbols_ts(child, content, parsed_file, qualified)

        # For non-matching nodes, recurse into all children with same parent_qualified
        if node.type not in symbol_map:
            for child in node.children:
                self._extract_symbols_ts(child, content, parsed_file, parent_qualified)

    def _get_jsdoc(self, node, content: str) -> Optional[str]:
        """Extract JSDoc comment."""
        prev = node.prev_sibling
        if prev and prev.type == "comment" and content[prev.start_byte:prev.start_byte+3] == "/**":
            return content[prev.start_byte:prev.end_byte]
        return None

    def _get_ts_signature(self, node, content: str, kind: SymbolKind) -> Optional[str]:
        """Extract TypeScript signature."""
        if kind in (SymbolKind.FUNCTION, SymbolKind.METHOD):
            params = node.child_by_field_name("parameters")
            return_type = node.child_by_field_name("return_type")
            name = node.child_by_field_name("name")

            if name and params:
                name_text = content[name.start_byte:name.end_byte]
                params_text = content[params.start_byte:params.end_byte]
                ret_text = f": {content[return_type.start_byte:return_type.end_byte]}" if return_type else ""
                async_text = "async " if self._is_async_ts(node, content) else ""
                return f"{async_text}function {name_text}{params_text}{ret_text}"
        elif kind == SymbolKind.CLASS:
            name = node.child_by_field_name("name")
            if name:
                heritage = node.child_by_field_name("heritage")
                heritage_text = f" extends {content[heritage.start_byte:heritage.end_byte]}" if heritage else ""
                return f"class {content[name.start_byte:name.end_byte]}{heritage_text}"
        elif kind == SymbolKind.INTERFACE:
            name = node.child_by_field_name("name")
            if name:
                heritage = node.child_by_field_name("extends")
                heritage_text = f" extends {content[heritage.start_byte:heritage.end_byte]}" if heritage else ""
                return f"interface {content[name.start_byte:name.end_byte]}{heritage_text}"
        elif kind == SymbolKind.TYPE_ALIAS:
            name = node.child_by_field_name("name")
            value = node.child_by_field_name("value")
            if name and value:
                return f"type {content[name.start_byte:name.end_byte]} = {content[value.start_byte:value.end_byte]}"
        return None

    def _get_ts_visibility(self, node, content: str) -> str:
        """Get visibility modifier."""
        for child in node.children:
            if child.type in ("public", "private", "protected"):
                return content[child.start_byte:child.end_byte]
        return "public"

    def _is_async_ts(self, node, content: str) -> bool:
        """Check if async."""
        for child in node.children:
            if child.type == "async":
                return True
        return False

    def _is_static_ts(self, node, content: str) -> bool:
        """Check if static."""
        for child in node.children:
            if child.type == "static":
                return True
        return False

    def _is_abstract_ts(self, node, content: str) -> bool:
        """Check if abstract."""
        for child in node.children:
            if child.type == "abstract":
                return True
        return False

    def _get_ts_type(self, node, content: str) -> Optional[str]:
        """Get type annotation."""
        type_ann = node.child_by_field_name("type")
        if type_ann:
            return content[type_ann.start_byte:type_ann.end_byte]
        return None

    def _extract_references_ts(self, node, content: str, parsed_file: ParsedFile):
        """Extract TypeScript references."""
        if node.type == "call_expression":
            func = node.child_by_field_name("function")
            if func:
                call_text = content[func.start_byte:func.end_byte]
                parsed_file.references.append(ParsedReference(
                    source_name="",
                    source_qualified_name="",
                    target_name=call_text,
                    target_qualified_name=None,
                    kind=ReferenceKind.CALL,
                    line=node.start_point[0] + 1,
                    column=node.start_point[1],
                    context=content[node.start_byte:node.end_byte][:100],
                ))

        for child in node.children:
            self._extract_references_ts(child, content, parsed_file)

    def _extract_imports_ts(self, node, content: str, parsed_file: ParsedFile):
        """Extract TypeScript imports."""
        if node.type in ("import_statement", "export_statement"):
            import_text = content[node.start_byte:node.end_byte]
            parsed_file.imports.append(import_text)

        for child in node.children:
            self._extract_imports_ts(child, content, parsed_file)

    def _fallback_parse(self, file_path: Path, content: str) -> ParsedFile:
        """Fallback regex-based parser for TypeScript/JavaScript."""
        import re

        parsed_file = ParsedFile(
            path=str(file_path),
            relative_path=str(file_path),
            language=Language.TYPESCRIPT,
            content=content,
        )

        # Class pattern
        class_pattern = re.compile(r'(?:export\s+)?(?:abstract\s+)?class\s+(\w+)', re.MULTILINE)
        # Interface pattern
        interface_pattern = re.compile(r'(?:export\s+)?interface\s+(\w+)', re.MULTILINE)
        # Function pattern (top-level)
        func_pattern = re.compile(r'(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(([^)]*)\)', re.MULTILINE)
        # Arrow function pattern
        arrow_pattern = re.compile(r'(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?\(([^)]*)\)\s*=>', re.MULTILINE)
        # Method pattern inside class body: indented identifier followed by ( ... ) { 
        # Matches lines like:  myMethod(): number {  or  async myMethod() {
        method_pattern = re.compile(
            r'^([ \t]+)(?:(?:public|private|protected|static|async|override)\s+)*(\w+)\s*\([^)]*\)\s*(?::\s*[^\{]+?)?\s*\{',
            re.MULTILINE
        )
        # Import pattern
        import_pattern = re.compile(r'import\s+.*?from\s+[\'"]([^\'"]+)[\'"]', re.MULTILINE)

        # Collect class ranges: (name, start_line, start_char, end_char)
        # We approximate the class body end by finding matching brace.
        lines = content.splitlines()

        def find_class_end(start_pos: int) -> int:
            """Find the closing brace of a class body, return its char offset."""
            depth = 0
            i = start_pos
            while i < len(content):
                if content[i] == '{':
                    depth += 1
                elif content[i] == '}':
                    depth -= 1
                    if depth == 0:
                        return i
                i += 1
            return len(content)

        class_ranges = []
        for match in class_pattern.finditer(content):
            name = match.group(1)
            line = content[:match.start()].count('\n') + 1
            # Find the opening brace of the class body
            brace_pos = content.find('{', match.end())
            if brace_pos == -1:
                class_end = len(content)
            else:
                class_end = find_class_end(brace_pos)
            class_ranges.append((name, match.start(), class_end, line))
            parsed_file.symbols.append(ParsedSymbol(
                name=name,
                qualified_name=name,
                kind=SymbolKind.CLASS,
                signature=f"class {name}",
                docstring=None,
                start_line=line,
                end_line=content[:class_end].count('\n') + 1,
                start_column=match.start(1),
                end_column=match.end(1),
                visibility="public",
                is_async=False,
                is_static=False,
                is_abstract="abstract" in match.group(0),
                decorators=[],
                type_annotation=None,
            ))

        def find_containing_class(pos: int):
            """Return (class_name, class_line) if pos is inside a class body."""
            best = None
            for cls_name, cls_start, cls_end, cls_line in class_ranges:
                if cls_start < pos < cls_end:
                    if best is None or cls_start > best[1]:
                        best = (cls_name, cls_start)
            return best[0] if best else None

        for match in interface_pattern.finditer(content):
            name = match.group(1)
            line = content[:match.start()].count('\n') + 1
            parsed_file.symbols.append(ParsedSymbol(
                name=name,
                qualified_name=name,
                kind=SymbolKind.INTERFACE,
                signature=f"interface {name}",
                docstring=None,
                start_line=line,
                end_line=line,
                start_column=match.start(1),
                end_column=match.end(1),
                visibility="public",
                is_async=False,
                is_static=False,
                is_abstract=False,
                decorators=[],
                type_annotation=None,
            ))

        for match in func_pattern.finditer(content):
            name = match.group(1)
            params = match.group(2)
            line = content[:match.start()].count('\n') + 1
            is_async = "async" in match.group(0)
            parsed_file.symbols.append(ParsedSymbol(
                name=name,
                qualified_name=name,
                kind=SymbolKind.FUNCTION,
                signature=f"{'async ' if is_async else ''}function {name}({params})",
                docstring=None,
                start_line=line,
                end_line=line,
                start_column=match.start(1),
                end_column=match.end(1),
                visibility="public",
                is_async=is_async,
                is_static=False,
                is_abstract=False,
                decorators=[],
                type_annotation=None,
            ))

        for match in arrow_pattern.finditer(content):
            name = match.group(1)
            params = match.group(2)
            line = content[:match.start()].count('\n') + 1
            is_async = "async" in match.group(0)
            parsed_file.symbols.append(ParsedSymbol(
                name=name,
                qualified_name=name,
                kind=SymbolKind.FUNCTION,
                signature=f"{'async ' if is_async else ''}const {name} = ({params}) =>",
                docstring=None,
                start_line=line,
                end_line=line,
                start_column=match.start(1),
                end_column=match.end(1),
                visibility="public",
                is_async=is_async,
                is_static=False,
                is_abstract=False,
                decorators=[],
                type_annotation=None,
            ))

        # Extract class methods (indented definitions inside a class body)
        # Avoid re-matching top-level functions already captured above
        func_positions = {m.start() for m in func_pattern.finditer(content)}
        func_positions |= {m.start() for m in arrow_pattern.finditer(content)}
        # Also skip constructor keyword as it's not a user-named method we need
        constructor_re = re.compile(r'^\s+constructor\s*\(', re.MULTILINE)
        constructor_positions = {m.start() for m in constructor_re.finditer(content)}

        for match in method_pattern.finditer(content):
            # Must be indented (not top-level)
            if not match.group(1):
                continue
            name = match.group(2)
            # Skip keywords
            if name in ('if', 'for', 'while', 'switch', 'catch', 'return', 'function',
                        'class', 'interface', 'constructor', 'import', 'export', 'async',
                        'static', 'public', 'private', 'protected', 'new', 'typeof', 'else'):
                continue
            pos = match.start()
            if pos in func_positions or pos in constructor_positions:
                continue
            containing_cls = find_containing_class(pos)
            if containing_cls is None:
                continue  # only emit methods that are inside a class
            line = content[:pos].count('\n') + 1
            is_async = "async" in content[max(0, pos - 20):match.start(2)]
            is_static = "static" in content[max(0, pos - 30):match.start(2)]
            qualified_name = f"{containing_cls}.{name}"
            parsed_file.symbols.append(ParsedSymbol(
                name=name,
                qualified_name=qualified_name,
                kind=SymbolKind.METHOD,
                signature=f"{'async ' if is_async else ''}{name}()",
                docstring=None,
                start_line=line,
                end_line=line,
                start_column=match.start(2),
                end_column=match.end(2),
                visibility="public",
                is_async=is_async,
                is_static=is_static,
                is_abstract=False,
                decorators=[],
                type_annotation=None,
            ))

        for match in import_pattern.finditer(content):
            parsed_file.imports.append(match.group(0))

        return parsed_file


class GenericParser(LanguageParser):
    """Generic fallback parser for unsupported languages."""

    @property
    def language(self) -> Language:
        return Language.OTHER

    @property
    def file_extensions(self) -> list[str]:
        return []

    def parse(self, file_path: Path, content: str) -> ParsedFile:
        return ParsedFile(
            path=str(file_path),
            relative_path=str(file_path),
            language=Language.OTHER,
            content=content,
        )


class RepositoryParser:
    """
    Main repository parser that coordinates language-specific parsers.
    """

    def __init__(self):
        self.parsers: dict[Language, LanguageParser] = {
            Language.PYTHON: PythonParser(),
            Language.TYPESCRIPT: TypeScriptParser(),
            Language.JAVASCRIPT: TypeScriptParser(),  # Use TS parser for JS too
        }
        self.token_counter = TokenCounter()
        self._extension_map: dict[str, LanguageParser] = {}
        self._build_extension_map()

    def _build_extension_map(self):
        """Build extension to parser mapping."""
        for parser in self.parsers.values():
            for ext in parser.file_extensions:
                self._extension_map[ext] = parser

    def get_parser_for_file(self, file_path: Path) -> LanguageParser:
        """Get appropriate parser for a file."""
        ext = file_path.suffix.lower()
        return self._extension_map.get(ext, GenericParser())

    def detect_language(self, file_path: Path) -> Language:
        """Detect language from file extension."""
        ext = file_path.suffix.lower()
        parser = self._extension_map.get(ext)
        if parser:
            return parser.language
        return Language.OTHER

    def parse_file(self, file_path: Path, content: str) -> ParsedFile:
        """Parse a single file."""
        parser = self.get_parser_for_file(file_path)
        return parser.parse(file_path, content)

    def parse_repository(
        self,
        repo_path: Path,
        include_patterns: Optional[list[str]] = None,
        exclude_patterns: Optional[list[str]] = None,
        max_file_size: int = 1024 * 1024,
    ) -> list[ParsedFile]:
        """
        Parse all supported files in a repository.

        Args:
            repo_path: Root path of repository
            include_patterns: Glob patterns to include
            exclude_patterns: Glob patterns to exclude
            max_file_size: Maximum file size to parse

        Returns:
            List of parsed files
        """

        default_excludes = [
            "**/node_modules/**",
            "**/.git/**",
            "**/__pycache__/**",
            "**/.venv/**",
            "**/venv/**",
            "**/dist/**",
            "**/build/**",
            "**/*.min.js",
            "**/*.min.css",
            "**/package-lock.json",
            "**/yarn.lock",
            "**/pnpm-lock.yaml",
            "**/poetry.lock",
            "**/requirements.txt",
            "**/Pipfile.lock",
        ]

        exclude_patterns = (exclude_patterns or []) + default_excludes

        def _glob_to_regex(pattern: str) -> str:
            """Convert glob pattern to regex."""
            # Build regex character by character, handling glob constructs
            regex = ''
            i = 0
            while i < len(pattern):
                # Check for ** patterns first
                if i + 1 < len(pattern) and pattern[i] == '*' and pattern[i + 1] == '*':
                    # ** at start
                    if i == 0:
                        if i + 2 < len(pattern) and pattern[i + 2] == '/':
                            # **/ at start: zero or more path segments
                            regex += '(?:[^/]*/)*'
                            i += 3
                        else:
                            regex += '.*'
                            i += 2
                    # ** at end
                    elif i + 2 == len(pattern):
                        # ** at end matches rest of path
                        regex += '.*'
                        i += 2
                    # ** in middle (between /)
                    elif i > 0 and pattern[i - 1] == '/' and i + 2 < len(pattern) and pattern[i + 2] == '/':
                        regex += '(?:/.*)?'
                        i += 3
                    else:
                        regex += '.*'
                        i += 2
                elif pattern[i] == '*':
                    regex += '[^/]*'
                    i += 1
                elif pattern[i] == '?':
                    regex += '[^/]'
                    i += 1
                elif pattern[i] in '.+()|^$[]{}':
                    regex += '\\' + pattern[i]
                    i += 1
                else:
                    regex += pattern[i]
                    i += 1
            return '^' + regex + '$'

        # Pre-compile regex patterns
        exclude_regexes = [_glob_to_regex(p) for p in exclude_patterns]
        include_regexes = [_glob_to_regex(p) for p in include_patterns] if include_patterns else []

        def should_include(path: Path) -> bool:
            rel_path = path.relative_to(repo_path)
            # Normalize to forward slashes for pattern matching
            rel_str = str(rel_path).replace('\\', '/')
            name_str = path.name

            # Check excludes
            for regex in exclude_regexes:
                import re
                if re.match(regex, rel_str) or re.match(regex, name_str):
                    return False

            # Check includes
            if include_regexes:
                matched = False
                for regex in include_regexes:
                    import re
                    if re.match(regex, rel_str) or re.match(regex, name_str):
                        matched = True
                        break
                if not matched:
                    return False

            return True

        parsed_files = []

        for file_path in repo_path.rglob("*"):
            if not file_path.is_file():
                continue

            if not should_include(file_path):
                continue

            # Check file size
            try:
                size = file_path.stat().st_size
                if size > max_file_size:
                    logger.debug("skipping_large_file path=%s", str(file_path), size=size)
                    continue
            except OSError:
                continue

            # Read file
            try:
                content = file_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                # Binary file
                continue
            except Exception as e:
                logger.warning("failed_to_read_file path=%s", str(file_path), error=str(e))
                continue

            # Parse
            try:
                parsed = self.parse_file(file_path, content)
                parsed.relative_path = str(file_path.relative_to(repo_path))
                parsed_files.append(parsed)
            except Exception as e:
                logger.warning("failed_to_parse_file path=%s", str(file_path), error=str(e))

        logger.info("repository_parsed repo_path=%s", str(repo_path), file_count=len(parsed_files))
        return parsed_files


# Singleton instance
_repository_parser: Optional[RepositoryParser] = None


def get_repository_parser() -> RepositoryParser:
    """Get or create the global repository parser instance."""
    global _repository_parser
    if _repository_parser is None:
        _repository_parser = RepositoryParser()
    return _repository_parser

