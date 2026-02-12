from abc import ABC, abstractmethod
from typing import List, Dict, Set, Optional, Any
from dataclasses import dataclass
from pathlib import Path
from enum import Enum

class NodeType(Enum):
    """Types of code elements that can be extracted from source files"""
    CLASS = "class"           # Class definitions
    FUNCTION = "function"     # Function/method definitions  
    IMPORT = "import"         # Import statements
    VARIABLE = "variable"     # Global variable declarations
    MODULE = "module"         # Module/namespace definitions

@dataclass
class CodeNode:
    """
    Represents a single code element extracted from source files
    Language-agnostic representation of code structure
    """
    name: str                    # Element name (class name, function name, etc.)
    node_type: NodeType         # What kind of element this is
    file_path: Path             # Source file containing this element
    line_start: int             # Starting line number (1-indexed)
    line_end: int               # Ending line number (1-indexed)
    parent: Optional[str] = None # Parent element name (for nested classes/functions)
    
    # Type-specific data stored as flexible dict
    metadata: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}
    
    @property
    def qualified_name(self) -> str:
        """
        Full qualified name including parent context
        e.g., 'MyClass.my_method' instead of just 'my_method'
        """
        if self.parent:
            return f"{self.parent}.{self.name}"
        return self.name

@dataclass  
class ImportNode:
    """
    Represents an import/dependency relationship between files
    Used for dependency diagram generation
    """
    source_file: Path           # File that contains the import
    imported_module: str        # What is being imported
    import_type: str           # 'import', 'from_import', 'relative', etc.
    line_number: int           # Where the import occurs
    alias: Optional[str] = None # Import alias (e.g., 'import numpy as np')
    
    @property
    def is_local_import(self) -> bool:
        """
        Check if this import refers to a local module (relative import)
        vs external library import
        """
        return self.import_type == 'relative' or self.imported_module.startswith('.')

@dataclass
class InheritanceNode:
    """
    Represents class inheritance relationships
    Used for class diagram generation
    """
    child_class: str           # Name of the inheriting class
    parent_class: str          # Name of the parent class
    file_path: Path           # File containing the inheritance
    inheritance_type: str = "extends"  # Type of relationship (extends, implements, etc.)

@dataclass
class ParseResult:
    """
    Complete parsing result for a single file
    Contains all extracted code elements and relationships
    """
    file_path: Path                     # Source file that was parsed
    language: str                       # Programming language
    code_nodes: List[CodeNode]         # All code elements found
    imports: List[ImportNode]          # Import dependencies
    inheritance: List[InheritanceNode] # Class inheritance relationships
    parse_errors: List[str]           # Any errors encountered during parsing
    
    def get_nodes_by_type(self, node_type: NodeType) -> List[CodeNode]:
        """
        Filter code nodes by type
        Convenient access to specific element types
        """
        return [node for node in self.code_nodes if node.node_type == node_type]
    
    def get_classes(self) -> List[CodeNode]:
        """Get all class definitions"""
        return self.get_nodes_by_type(NodeType.CLASS)
    
    def get_functions(self) -> List[CodeNode]:
        """Get all function definitions"""
        return self.get_nodes_by_type(NodeType.FUNCTION)
    
    def get_imports(self) -> List[CodeNode]:
        """Get all import statements"""
        return self.get_nodes_by_type(NodeType.IMPORT)

class BaseParser(ABC):
    """
    Abstract base class for all language-specific parsers
    Defines the interface that all parsers must implement
    """
    
    def __init__(self, language: str):
        self.language = language  # Tree-sitter language identifier
        self._tree_sitter_parser = None  # Will be set by TreeSitterParser
    
    @abstractmethod
    def parse_file(self, file_path: Path, source_code: str) -> ParseResult:
        """
        Parse a single source file and extract code structure
        
        Args:
            file_path: Path to the source file
            source_code: Raw source code content
            
        Returns:
            ParseResult containing all extracted elements
            
        Raises:
            ParseError: If parsing fails critically
        """
        pass
    
    @abstractmethod  
    def extract_imports(self, tree, source_code: str) -> List[ImportNode]:
        """
        Extract import statements from the syntax tree
        Language-specific logic for finding dependencies
        
        Args:
            tree: Tree-sitter syntax tree
            source_code: Original source code (for getting text)
            
        Returns:
            List of all import relationships found
        """
        pass
    
    @abstractmethod
    def extract_classes(self, tree, source_code: str) -> List[CodeNode]:
        """
        Extract class definitions from the syntax tree
        
        Args:
            tree: Tree-sitter syntax tree  
            source_code: Original source code
            
        Returns:
            List of class CodeNodes with inheritance info in metadata
        """
        pass
    
    @abstractmethod
    def extract_functions(self, tree, source_code: str) -> List[CodeNode]:
        """
        Extract function/method definitions from the syntax tree
        
        Args:
            tree: Tree-sitter syntax tree
            source_code: Original source code
            
        Returns:
            List of function CodeNodes
        """
        pass
    
    def extract_inheritance(self, tree, source_code: str) -> List[InheritanceNode]:
        """
        Extract class inheritance relationships (optional override)
        Default implementation returns empty list
        
        Args:
            tree: Tree-sitter syntax tree
            source_code: Original source code
            
        Returns:
            List of inheritance relationships
        """
        return []
    
    def set_tree_sitter_parser(self, parser):
        """
        Set the tree-sitter parser instance
        Called by TreeSitterParser during initialization
        """
        self._tree_sitter_parser = parser
    
    def _get_node_text(self, node, source_code: str) -> str:
        """
        Helper method to extract text content from a tree-sitter node
        Handles byte/string conversion properly
        """
        start_byte = node.start_byte
        end_byte = node.end_byte
        return source_code[start_byte:end_byte]
    
    def _get_node_position(self, node) -> tuple[int, int]:
        """
        Helper method to get line numbers from tree-sitter node
        Returns (start_line, end_line) as 1-indexed values
        """
        return node.start_point[0] + 1, node.end_point[0] + 1

class ParseError(Exception):
    """
    Exception raised when parsing fails critically
    Distinguishes parsing errors from other system errors
    """
    def __init__(self, message: str, file_path: Path, line_number: int = None):
        self.file_path = file_path
        self.line_number = line_number
        super().__init__(f"Parse error in {file_path}:{line_number or '?'}: {message}")