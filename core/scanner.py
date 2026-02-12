from pathlib import Path
from typing import List, Set, Generator, Optional
from dataclasses import dataclass
from config import Config

@dataclass
class FileNode:
    """
    Represents a file in the repository with metadata for analysis
    Contains both filesystem info and parsing state
    """
    path: Path              # Full path to the file
    relative_path: Path     # Path relative to scan root (for display)
    size: int              # File size in bytes
    language: Optional[str] # Tree-sitter language identifier (None if unsupported)
    depth: int             # Directory depth from scan root

    @property
    def name(self) -> str:
        """Display name for the file"""
        return self.path.name
    
    @property
    def extension(self) -> str:
        """File extension (includes the dot)"""
        return self.path.suffix

@dataclass 
class DirectoryNode:
    """
    Represents a directory with its contained files and subdirectories
    Used for hierarchy diagram generation
    """
    path: Path              # Full path to directory
    relative_path: Path     # Path relative to scan root
    depth: int             # Directory depth from scan root
    files: List[FileNode]  # Files directly in this directory
    subdirs: List['DirectoryNode']  # Immediate subdirectories

    @property
    def name(self) -> str:
        """Display name for the directory"""
        return self.path.name
    
    @property
    def total_files(self) -> int:
        """Total number of files in this directory and all subdirectories"""
        return len(self.files) + sum(subdir.total_files for subdir in self.subdirs)

class RepositoryScanner:
    """
    Handles filesystem traversal and builds the initial file/directory structure
    Main entry point for repository analysis
    """
    
    def __init__(self, config: Config):
        self.config = config
        self._scanned_files: List[FileNode] = []
        self._directory_tree: Optional[DirectoryNode] = None
    
    def scan(self) -> 'ScanResult':
        """
        Main scanning method - traverses the repository and builds file tree
        Returns structured data ready for parsing and diagram generation
        """
        if not self.config.target_dir.exists():
            raise FileNotFoundError(f"Target directory not found: {self.config.target_dir}")
        
        if not self.config.target_dir.is_dir():
            raise ValueError(f"Target path is not a directory: {self.config.target_dir}")
        
        # Reset state for fresh scan
        self._scanned_files = []
        
        # Build directory tree and collect files
        self._directory_tree = self._scan_directory(self.config.target_dir, depth=0)
        
        return ScanResult(
            root_dir=self.config.target_dir,
            files=self._scanned_files.copy(),
            directory_tree=self._directory_tree,
            total_files=len(self._scanned_files)
        )
    
    def _scan_directory(self, dir_path: Path, depth: int) -> DirectoryNode:
        """
        Recursively scan a single directory
        Builds DirectoryNode with files and subdirectories
        """
        relative_path = dir_path.relative_to(self.config.target_dir)
        
        directory_node = DirectoryNode(
            path=dir_path,
            relative_path=relative_path, 
            depth=depth,
            files=[],
            subdirs=[]
        )
        
        # Skip if we've hit max depth
        if depth >= self.config.max_depth:
            return directory_node
            
        try:
            # Get all items in directory (files + subdirs)
            items = list(dir_path.iterdir())
        except PermissionError:
            # Skip directories we can't read
            return directory_node
        
        # Process subdirectories first
        for item in items:
            if item.is_dir() and not self.config.should_ignore_dir(item.name):
                subdir = self._scan_directory(item, depth + 1)
                directory_node.subdirs.append(subdir)
        
        # Process files
        for item in items:
            if item.is_file() and self.config.should_process_file(item):
                file_node = self._create_file_node(item, depth)
                directory_node.files.append(file_node)
                self._scanned_files.append(file_node)  # Add to global list
        
        return directory_node
    
    def _create_file_node(self, file_path: Path, depth: int) -> FileNode:
        """
        Create FileNode with metadata for a single file
        Determines language and gathers file info
        """
        relative_path = file_path.relative_to(self.config.target_dir)
        
        # Get file size safely
        try:
            size = file_path.stat().st_size
        except OSError:
            size = 0
        
        # Determine language for tree-sitter
        language = self.config.get_language_for_file(file_path)
        
        return FileNode(
            path=file_path,
            relative_path=relative_path,
            size=size,
            language=language,
            depth=depth
        )
    
    def get_files_by_language(self) -> dict[str, List[FileNode]]:
        """
        Group scanned files by programming language
        Useful for language-specific analysis
        """
        if not self._scanned_files:
            raise RuntimeError("No files scanned. Call scan() first.")
            
        grouped = {}
        for file_node in self._scanned_files:
            if file_node.language:
                if file_node.language not in grouped:
                    grouped[file_node.language] = []
                grouped[file_node.language].append(file_node)
        
        return grouped
    
    def get_files_by_extension(self) -> dict[str, List[FileNode]]:
        """
        Group scanned files by file extension
        Alternative grouping for analysis
        """
        if not self._scanned_files:
            raise RuntimeError("No files scanned. Call scan() first.")
            
        grouped = {}
        for file_node in self._scanned_files:
            ext = file_node.extension
            if ext not in grouped:
                grouped[ext] = []
            grouped[ext].append(file_node)
        
        return grouped

@dataclass
class ScanResult:
    """
    Container for scan results - provides clean interface to scanner output
    Separates scanning logic from result consumption
    """
    root_dir: Path                    # Original scan target
    files: List[FileNode]            # All files found (flat list)
    directory_tree: DirectoryNode    # Hierarchical directory structure  
    total_files: int                 # Quick access to file count
    
    def get_parseable_files(self) -> List[FileNode]:
        """
        Get only files that have a supported language (can be parsed)
        Filters out files that tree-sitter can't handle
        """
        return [f for f in self.files if f.language is not None]
    
    def get_max_depth(self) -> int:
        """
        Get the actual maximum depth found during scanning
        Useful for diagram layout decisions
        """
        return max(f.depth for f in self.files) if self.files else 0