from dataclasses import dataclass, field
from typing import Set, Dict, Optional
from pathlib import Path
from enum import Enum

class DiagramType(Enum):
    """Types of diagrams the tool can generate"""
    HIERARCHY = "hierarchy"          # File/folder structure tree
    DEPENDENCIES = "dependencies"    # Import/dependency relationships between files
    CLASSES = "classes"             # Class inheritance and composition
    MODULES = "modules"             # Module-level relationships and imports

class OutputFormat(Enum):
    """Supported output diagram formats"""
    MERMAID = "mermaid"    # Mermaid.js syntax for web rendering
    GRAPHVIZ = "graphviz"  # DOT language for Graphviz tools

@dataclass
class Config:
    """Main configuration class that controls all aspects of repository analysis"""
    
    # === TARGET CONFIGURATION ===
    target_dir: Path  # Root directory to analyze
    
    # === SCANNING OPTIONS ===
    max_depth: int = 10  # Maximum directory depth to traverse (prevents infinite recursion)
    
    # Directories to skip during filesystem traversal (performance + relevance)
    ignored_dirs: Set[str] = field(default_factory=lambda: {
        '.git', '.vscode', '__pycache__', 'node_modules', 
        '.pytest_cache', 'venv', '.env', 'dist', 'build'
    })
    
    # Files to skip during analysis (noise reduction)
    ignored_files: Set[str] = field(default_factory=lambda: {
        '.DS_Store', '.gitignore', '*.pyc', '*.log'
    })
    
    # === LANGUAGE SUPPORT ===
    # File extensions that will be parsed for code structure
    supported_extensions: Set[str] = field(default_factory=lambda: {
        '.py', '.js', '.ts', '.go', '.rs', '.java', '.cpp', '.h'
    })
    
    # === OUTPUT CONFIGURATION ===
    diagram_type: DiagramType = DiagramType.HIERARCHY  # What kind of diagram to generate
    output_format: OutputFormat = OutputFormat.MERMAID  # Which syntax to use
    output_file: Optional[Path] = None  # Where to save (None = stdout)
    
    # === DIAGRAM CUSTOMIZATION ===
    show_file_extensions: bool = True  # Include .py, .js etc in node names
    collapse_single_child: bool = True  # Merge folders with only one child
    max_nodes: int = 100  # Limit diagram size for readability
    color_by_type: bool = True  # Different colors for different file types
    
    # === TREE-SITTER SPECIFIC ===
    # Maps file extensions to tree-sitter language identifiers
    language_configs: Dict[str, str] = field(default_factory=lambda: {
        '.py': 'python',     # Python files
        '.js': 'javascript', # JavaScript files
        '.ts': 'typescript', # TypeScript files
        '.go': 'go',         # Go files
        '.rs': 'rust'        # Rust files
    })

    @classmethod
    def from_args(cls, **kwargs) -> 'Config':
        """
        Factory method to create Config from CLI arguments
        Handles type conversion and validation
        """
        # Convert string paths to Path objects for type safety
        if 'target_dir' in kwargs:
            kwargs['target_dir'] = Path(kwargs['target_dir'])
        if 'output_file' in kwargs and kwargs['output_file']:
            kwargs['output_file'] = Path(kwargs['output_file'])
            
        # Convert string arguments to enum values
        if 'diagram_type' in kwargs:
            kwargs['diagram_type'] = DiagramType(kwargs['diagram_type'])
        if 'output_format' in kwargs:
            kwargs['output_format'] = OutputFormat(kwargs['output_format'])
            
        return cls(**kwargs)

    def should_ignore_dir(self, dir_name: str) -> bool:
        """
        Check if a directory should be skipped during traversal
        Used by scanner to avoid processing irrelevant directories
        """
        return dir_name in self.ignored_dirs

    def should_process_file(self, file_path: Path) -> bool:
        """
        Check if a file should be analyzed based on its extension
        Only files with supported extensions get parsed
        """
        return file_path.suffix in self.supported_extensions

    def get_language_for_file(self, file_path: Path) -> Optional[str]:
        """
        Get the tree-sitter language identifier for a file
        Returns None if the file type isn't supported
        Used by parser to load the correct grammar
        """
        return self.language_configs.get(file_path.suffix)