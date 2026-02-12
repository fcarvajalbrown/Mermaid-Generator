from typing import List, Dict, Optional
from pathlib import Path
import tree_sitter
from tree_sitter import Node

from parsers.base import (
    BaseParser, ParseResult, CodeNode, ImportNode, InheritanceNode, 
    NodeType, ParseError
)

class PythonParser(BaseParser):
    """
    Python-specific parser implementation
    Handles Python syntax using tree-sitter-python grammar
    """
    
    def __init__(self):
        super().__init__('python')
        # Python-specific tree-sitter queries (S-expression syntax)
        self.import_query = """
        [
            (import_statement name: (dotted_name) @import_name)
            (import_from_statement 
                module_name: (dotted_name) @module_name
                name: (dotted_name) @import_name)
            (import_from_statement 
                module_name: (dotted_name) @module_name
                name: (aliased_import 
                    name: (dotted_name) @import_name
                    alias: (identifier) @alias))
            (import_statement 
                name: (aliased_import 
                    name: (dotted_name) @import_name
                    alias: (identifier) @alias))
        ]
        """
        
        self.class_query = """
        (class_definition
            name: (identifier) @class_name
            superclasses: (argument_list)? @superclasses
            body: (block) @class_body)
        """
        
        self.function_query = """
        [
            (function_definition
                name: (identifier) @func_name
                parameters: (parameters) @params
                body: (block) @func_body)
            (async_function_definition
                name: (identifier) @func_name
                parameters: (parameters) @params  
                body: (block) @func_body)
        ]
        """

    def parse_file(self, file_path: Path, source_code: str) -> ParseResult:
        """
        Parse Python file and extract all code elements
        Main entry point for Python parsing
        """
        if not self._tree_sitter_parser:
            raise ParseError("Tree-sitter parser not initialized", file_path)
        
        try:
            # Parse source code into syntax tree
            source_bytes = source_code.encode('utf-8')
            tree = self._tree_sitter_parser.parse(source_bytes)
            
            if not tree or not tree.root_node:
                raise ParseError("Failed to parse syntax tree", file_path)
            
            # Extract different code elements
            imports = self.extract_imports(tree, source_code)
            classes = self.extract_classes(tree, source_code)  
            functions = self.extract_functions(tree, source_code)
            inheritance = self.extract_inheritance(tree, source_code)
            
            # Combine all code nodes
            all_nodes = []
            all_nodes.extend(classes)
            all_nodes.extend(functions)
            
            # Add import nodes as CodeNodes for consistency
            for import_node in imports:
                code_node = CodeNode(
                    name=import_node.imported_module,
                    node_type=NodeType.IMPORT,
                    file_path=file_path,
                    line_start=import_node.line_number,
                    line_end=import_node.line_number,
                    metadata={
                        'import_type': import_node.import_type,
                        'alias': import_node.alias
                    }
                )
                all_nodes.append(code_node)
            
            return ParseResult(
                file_path=file_path,
                language='python',
                code_nodes=all_nodes,
                imports=imports,
                inheritance=inheritance,
                parse_errors=[]
            )
            
        except Exception as e:
            raise ParseError(f"Python parsing failed: {e}", file_path)

    def extract_imports(self, tree, source_code: str) -> List[ImportNode]:
        """
        Extract Python import statements (import, from...import)
        Handles regular imports, aliased imports, and relative imports
        """
        imports = []
        
        # Find all import-related nodes
        import_nodes = self._query_tree(tree, """
        [
            (import_statement) @import
            (import_from_statement) @from_import
        ]
        """)
        
        for node in import_nodes:
            line_number = node.start_point[0] + 1
            node_text = self._get_node_text(node, source_code)
            
            if node.type == 'import_statement':
                # Handle: import os, sys
                # Handle: import numpy as np
                imports.extend(self._parse_import_statement(node, source_code, line_number))
            
            elif node.type == 'import_from_statement':
                # Handle: from pathlib import Path
                # Handle: from .module import function
                imports.extend(self._parse_from_import_statement(node, source_code, line_number))
        
        return imports

    def _parse_import_statement(self, node: Node, source_code: str, line_number: int) -> List[ImportNode]:
        """Parse 'import module' statements"""
        imports = []
        
        # Get all imported names
        for child in node.children:
            if child.type == 'dotted_name':
                module_name = self._get_node_text(child, source_code)
                imports.append(ImportNode(
                    source_file=Path(),  # Will be set by caller
                    imported_module=module_name,
                    import_type='import',
                    line_number=line_number
                ))
            elif child.type == 'aliased_import':
                # Handle 'import module as alias'
                name_node = child.child_by_field_name('name')
                alias_node = child.child_by_field_name('alias')
                
                if name_node and alias_node:
                    module_name = self._get_node_text(name_node, source_code)
                    alias = self._get_node_text(alias_node, source_code)
                    
                    imports.append(ImportNode(
                        source_file=Path(),
                        imported_module=module_name,
                        import_type='import',
                        line_number=line_number,
                        alias=alias
                    ))
        
        return imports

    def _parse_from_import_statement(self, node: Node, source_code: str, line_number: int) -> List[ImportNode]:
        """Parse 'from module import name' statements"""
        imports = []
        
        # Get module name
        module_node = node.child_by_field_name('module_name')
        if not module_node:
            return imports
            
        module_name = self._get_node_text(module_node, source_code)
        
        # Determine if relative import
        is_relative = module_name.startswith('.') or module_name == '.'
        import_type = 'relative' if is_relative else 'from_import'
        
        # Get imported names
        name_node = node.child_by_field_name('name')
        if name_node:
            if name_node.type == 'dotted_name':
                # Single import: from module import name
                imported_name = self._get_node_text(name_node, source_code)
                imports.append(ImportNode(
                    source_file=Path(),
                    imported_module=f"{module_name}.{imported_name}",
                    import_type=import_type,
                    line_number=line_number
                ))
            
            elif name_node.type == 'import_list':
                # Multiple imports: from module import name1, name2
                for child in name_node.children:
                    if child.type == 'dotted_name':
                        imported_name = self._get_node_text(child, source_code)
                        imports.append(ImportNode(
                            source_file=Path(),
                            imported_module=f"{module_name}.{imported_name}",
                            import_type=import_type,
                            line_number=line_number
                        ))
                    elif child.type == 'aliased_import':
                        # from module import name as alias
                        real_name_node = child.child_by_field_name('name')
                        alias_node = child.child_by_field_name('alias')
                        
                        if real_name_node and alias_node:
                            real_name = self._get_node_text(real_name_node, source_code)
                            alias = self._get_node_text(alias_node, source_code)
                            
                            imports.append(ImportNode(
                                source_file=Path(),
                                imported_module=f"{module_name}.{real_name}",
                                import_type=import_type,
                                line_number=line_number,
                                alias=alias
                            ))
        
        return imports

    def extract_classes(self, tree, source_code: str) -> List[CodeNode]:
        """
        Extract Python class definitions with inheritance information
        """
        classes = []
        
        class_nodes = self._query_tree(tree, """
        (class_definition
            name: (identifier) @class_name
            superclasses: (argument_list)? @superclasses) @class_def
        """)
        
        for node in class_nodes:
            class_name_node = node.child_by_field_name('name')
            if not class_name_node:
                continue
                
            class_name = self._get_node_text(class_name_node, source_code)
            start_line, end_line = self._get_node_position(node)
            
            # Extract parent classes
            parent_classes = []
            superclasses_node = node.child_by_field_name('superclasses')
            if superclasses_node:
                parent_classes = self._extract_parent_classes(superclasses_node, source_code)
            
            # Extract methods within this class
            methods = self._extract_class_methods(node, source_code, class_name)
            
            class_node = CodeNode(
                name=class_name,
                node_type=NodeType.CLASS,
                file_path=Path(),  # Will be set by caller
                line_start=start_line,
                line_end=end_line,
                metadata={
                    'parent_classes': parent_classes,
                    'methods': [m.name for m in methods],
                    'method_count': len(methods)
                }
            )
            
            classes.append(class_node)
            # Add methods as separate nodes with parent reference
            for method in methods:
                method.parent = class_name
                classes.append(method)
        
        return classes

    def _extract_parent_classes(self, superclasses_node: Node, source_code: str) -> List[str]:
        """Extract parent class names from superclasses argument list"""
        parents = []
        
        for child in superclasses_node.children:
            if child.type == 'identifier':
                parents.append(self._get_node_text(child, source_code))
            elif child.type == 'attribute':
                # Handle qualified names like module.ClassName
                parents.append(self._get_node_text(child, source_code))
        
        return parents

    def _extract_class_methods(self, class_node: Node, source_code: str, class_name: str) -> List[CodeNode]:
        """Extract methods defined within a class"""
        methods = []
        
        # Find function definitions within the class body
        body_node = class_node.child_by_field_name('body')
        if not body_node:
            return methods
        
        for child in body_node.children:
            if child.type in ['function_definition', 'async_function_definition']:
                method = self._parse_function_node(child, source_code)
                if method:
                    # Mark as method and add class context
                    method.metadata['is_method'] = True
                    method.metadata['class_name'] = class_name
                    methods.append(method)
        
        return methods

    def extract_functions(self, tree, source_code: str) -> List[CodeNode]:
        """
        Extract Python function definitions (excluding methods)
        Methods are handled by extract_classes
        """
        functions = []
        
        function_nodes = self._query_tree(tree, """
        [
            (function_definition) @function
            (async_function_definition) @async_function
        ]
        """)
        
        for node in function_nodes:
            # Skip functions that are inside classes (those are methods)
            if self._is_inside_class(node):
                continue
                
            function = self._parse_function_node(node, source_code)
            if function:
                functions.append(function)
        
        return functions

    def _parse_function_node(self, node: Node, source_code: str) -> Optional[CodeNode]:
        """Parse a single function definition node"""
        name_node = node.child_by_field_name('name')
        if not name_node:
            return None
            
        func_name = self._get_node_text(name_node, source_code)
        start_line, end_line = self._get_node_position(node)
        
        # Extract parameters
        params_node = node.child_by_field_name('parameters')
        parameters = self._extract_parameters(params_node, source_code) if params_node else []
        
        return CodeNode(
            name=func_name,
            node_type=NodeType.FUNCTION,
            file_path=Path(),  # Will be set by caller
            line_start=start_line,
            line_end=end_line,
            metadata={
                'parameters': parameters,
                'is_async': node.type == 'async_function_definition',
                'is_method': False  # Will be overridden for methods
            }
        )

    def _extract_parameters(self, params_node: Node, source_code: str) -> List[str]:
        """Extract parameter names from function parameter list"""
        params = []
        
        for child in params_node.children:
            if child.type == 'identifier':
                params.append(self._get_node_text(child, source_code))
            elif child.type == 'default_parameter':
                # Handle parameters with default values
                name_node = child.child_by_field_name('name')
                if name_node:
                    params.append(self._get_node_text(name_node, source_code))
        
        return params

    def extract_inheritance(self, tree, source_code: str) -> List[InheritanceNode]:
        """
        Extract class inheritance relationships
        """
        inheritance = []
        
        class_nodes = self._query_tree(tree, """
        (class_definition
            name: (identifier) @class_name
            superclasses: (argument_list) @superclasses) @class_def
        """)
        
        for node in class_nodes:
            class_name_node = node.child_by_field_name('name')
            superclasses_node = node.child_by_field_name('superclasses')
            
            if not class_name_node or not superclasses_node:
                continue
                
            child_class = self._get_node_text(class_name_node, source_code)
            parent_classes = self._extract_parent_classes(superclasses_node, source_code)
            
            for parent_class in parent_classes:
                inheritance.append(InheritanceNode(
                    child_class=child_class,
                    parent_class=parent_class,
                    file_path=Path(),  # Will be set by caller
                    inheritance_type='extends'
                ))
        
        return inheritance

    def _is_inside_class(self, node: Node) -> bool:
        """Check if a node is nested inside a class definition"""
        current = node.parent
        while current:
            if current.type == 'class_definition':
                return True
            current = current.parent
        return False

    def _query_tree(self, tree, query_string: str) -> List[Node]:
        """
        Helper to execute tree-sitter queries and return matching nodes
        Simplifies query execution for different patterns
        """
        if not self._tree_sitter_parser:
            return []
        
        try:
            language = self._tree_sitter_parser.language
            query = language.query(query_string)
            captures = query.captures(tree.root_node)
            
            # Extract just the nodes from captures
            return [capture[0] for capture in captures]
        except Exception:
            # Query failed, return empty list
            return []