from typing import List, Dict, Set, Optional, Tuple
from pathlib import Path
from dataclasses import dataclass, field
from collections import defaultdict

from config import Config
from parsers.base import ParseResult, CodeNode, ImportNode, InheritanceNode, NodeType
from core.scanner import ScanResult

@dataclass
class DependencyEdge:
    """
    Represents a dependency relationship between two files or modules
    Used for building dependency graphs
    """
    source: str              # Source file/module path
    target: str              # Target file/module path  
    dependency_type: str     # 'import', 'inheritance', 'function_call'
    weight: int = 1         # Number of dependencies (multiple imports = higher weight)
    metadata: Dict = field(default_factory=dict)  # Additional relationship info

@dataclass
class CodeGraph:
    """
    Complete graph representation of the codebase structure
    Contains all relationships needed for diagram generation
    """
    # File-level structure
    files: Dict[str, List[CodeNode]]           # file_path -> code elements
    directories: Dict[str, List[str]]          # directory -> list of files
    
    # Dependencies and relationships  
    file_dependencies: List[DependencyEdge]    # File-to-file dependencies
    class_inheritance: List[InheritanceNode]   # Class inheritance relationships
    
    # Quick lookup indices
    classes_by_file: Dict[str, List[CodeNode]]     # file_path -> classes
    functions_by_file: Dict[str, List[CodeNode]]   # file_path -> functions
    imports_by_file: Dict[str, List[ImportNode]]   # file_path -> imports
    
    # Graph statistics
    total_files: int = 0
    total_classes: int = 0
    total_functions: int = 0
    total_imports: int = 0

class GraphBuilder:
    """
    Builds graph representation from parsed code and filesystem data
    Creates relationships and indices needed for diagram generation
    """
    
    def __init__(self, config: Config):
        self.config = config
        self.graph: Optional[CodeGraph] = None
    
    def build_graph(self, scan_result: ScanResult, parse_results: List[ParseResult]) -> CodeGraph:
        """
        Main method to build complete code graph
        Combines filesystem structure with parsed code relationships
        
        Args:
            scan_result: Filesystem scan results  
            parse_results: Parsed code from all files
            
        Returns:
            Complete CodeGraph ready for diagram generation
        """
        # Initialize graph structure
        graph = CodeGraph(
            files={},
            directories={},
            file_dependencies=[],
            class_inheritance=[],
            classes_by_file={},
            functions_by_file={},
            imports_by_file={}
        )
        
        # Build filesystem structure
        self._build_directory_structure(graph, scan_result)
        
        # Process all parsed files
        self._process_parse_results(graph, parse_results)
        
        # Build dependency relationships
        self._build_file_dependencies(graph, parse_results)
        
        # Extract inheritance relationships
        self._build_inheritance_graph(graph, parse_results)
        
        # Calculate statistics
        self._calculate_statistics(graph)
        
        self.graph = graph
        return graph
    
    def _build_directory_structure(self, graph: CodeGraph, scan_result: ScanResult):
        """
        Build directory -> files mapping from filesystem scan
        Creates the hierarchical structure for hierarchy diagrams
        """
        # Process directory tree recursively
        def process_directory(dir_node, parent_path: str = ""):
            current_path = str(dir_node.relative_path)
            graph.directories[current_path] = []
            
            # Add files in this directory
            for file_node in dir_node.files:
                file_path = str(file_node.relative_path)
                graph.directories[current_path].append(file_path)
                
                # Initialize file entry
                if file_path not in graph.files:
                    graph.files[file_path] = []
            
            # Process subdirectories
            for subdir in dir_node.subdirs:
                process_directory(subdir, current_path)
        
        process_directory(scan_result.directory_tree)
    
    def _process_parse_results(self, graph: CodeGraph, parse_results: List[ParseResult]):
        """
        Process all parsed files and organize code elements
        Creates lookup indices for quick access by type
        """
        for result in parse_results:
            file_path = str(result.file_path.relative_to(self.config.target_dir))
            
            # Store all code nodes for this file
            graph.files[file_path] = result.code_nodes.copy()
            
            # Build type-specific indices
            graph.classes_by_file[file_path] = result.get_classes()
            graph.functions_by_file[file_path] = result.get_functions() 
            graph.imports_by_file[file_path] = result.imports
            
            # Update file paths in nodes (they were set to empty Path() during parsing)
            for node in result.code_nodes:
                node.file_path = Path(file_path)
            
            for import_node in result.imports:
                import_node.source_file = Path(file_path)
            
            for inheritance in result.inheritance:
                inheritance.file_path = Path(file_path)
    
    def _build_file_dependencies(self, graph: CodeGraph, parse_results: List[ParseResult]):
        """
        Build file-to-file dependency relationships from imports
        Creates edges for dependency graph diagrams
        """
        # Map module names to file paths for local imports
        module_to_file = self._build_module_mapping(parse_results)
        
        for result in parse_results:
            source_file = str(result.file_path.relative_to(self.config.target_dir))
            
            # Group imports by target file to calculate weights
            target_counts = defaultdict(int)
            import_details = defaultdict(list)
            
            for import_node in result.imports:
                target_file = self._resolve_import_target(import_node, module_to_file, source_file)
                
                if target_file:
                    target_counts[target_file] += 1
                    import_details[target_file].append({
                        'module': import_node.imported_module,
                        'type': import_node.import_type,
                        'line': import_node.line_number,
                        'alias': import_node.alias
                    })
            
            # Create dependency edges
            for target_file, count in target_counts.items():
                edge = DependencyEdge(
                    source=source_file,
                    target=target_file,
                    dependency_type='import',
                    weight=count,
                    metadata={
                        'imports': import_details[target_file],
                        'import_count': count
                    }
                )
                graph.file_dependencies.append(edge)
    
    def _build_module_mapping(self, parse_results: List[ParseResult]) -> Dict[str, str]:
        """
        Create mapping from module names to file paths
        Handles Python package structure for resolving local imports
        """
        module_to_file = {}
        
        for result in parse_results:
            file_path = str(result.file_path.relative_to(self.config.target_dir))
            
            # Convert file path to module name
            # src/utils/helper.py -> src.utils.helper
            module_path = file_path.replace('/', '.').replace('\\', '.')
            if module_path.endswith('.py'):
                module_path = module_path[:-3]
            
            module_to_file[module_path] = file_path
            
            # Also map just the filename without path
            # helper.py -> helper
            filename = Path(file_path).stem
            if filename != '__init__':
                module_to_file[filename] = file_path
        
        return module_to_file
    
    def _resolve_import_target(self, import_node: ImportNode, module_to_file: Dict[str, str], source_file: str) -> Optional[str]:
        """
        Resolve import statement to target file path
        Handles relative imports and package structure
        """
        module_name = import_node.imported_module
        
        # Handle relative imports
        if import_node.import_type == 'relative':
            source_dir = str(Path(source_file).parent)
            
            # Count dots to determine relative depth
            dots = 0
            for char in module_name:
                if char == '.':
                    dots += 1
                else:
                    break
            
            # Navigate up directory structure
            target_dir = source_dir
            for _ in range(dots):
                target_dir = str(Path(target_dir).parent)
            
            # Add remaining module path
            remaining_path = module_name[dots:]
            if remaining_path:
                target_module = f"{target_dir}.{remaining_path}".replace('/', '.').replace('\\', '.')
            else:
                target_module = target_dir
            
            return module_to_file.get(target_module)
        
        # Handle absolute local imports
        if module_name in module_to_file:
            return module_to_file[module_name]
        
        # Handle from_import - extract base module
        if '.' in module_name:
            base_module = module_name.split('.')[0]
            if base_module in module_to_file:
                return module_to_file[base_module]
        
        # External import - not resolved to local file
        return None
    
    def _build_inheritance_graph(self, graph: CodeGraph, parse_results: List[ParseResult]):
        """
        Collect all inheritance relationships across files
        Used for class diagram generation
        """
        for result in parse_results:
            # Update file paths in inheritance nodes
            for inheritance in result.inheritance:
                inheritance.file_path = result.file_path.relative_to(self.config.target_dir)
            
            graph.class_inheritance.extend(result.inheritance)
    
    def _calculate_statistics(self, graph: CodeGraph):
        """
        Calculate graph statistics for reporting and validation
        """
        graph.total_files = len(graph.files)
        graph.total_classes = sum(len(classes) for classes in graph.classes_by_file.values())
        graph.total_functions = sum(len(functions) for functions in graph.functions_by_file.values())
        graph.total_imports = sum(len(imports) for imports in graph.imports_by_file.values())
    
    def get_dependency_matrix(self) -> Dict[str, Dict[str, int]]:
        """
        Create adjacency matrix representation of file dependencies
        Useful for analysis and some diagram generators
        """
        if not self.graph:
            raise RuntimeError("Graph not built yet. Call build_graph() first.")
        
        # Get all files
        all_files = set(self.graph.files.keys())
        
        # Initialize matrix
        matrix = {}
        for source in all_files:
            matrix[source] = {}
            for target in all_files:
                matrix[source][target] = 0
        
        # Fill in dependencies
        for edge in self.graph.file_dependencies:
            if edge.source in matrix and edge.target in matrix:
                matrix[edge.source][edge.target] = edge.weight
        
        return matrix
    
    def get_strongly_connected_components(self) -> List[List[str]]:
        """
        Find circular dependencies using Tarjan's algorithm
        Useful for identifying problematic dependency cycles
        """
        if not self.graph:
            raise RuntimeError("Graph not built yet. Call build_graph() first.")
        
        # Build adjacency list
        adj_list = defaultdict(list)
        for edge in self.graph.file_dependencies:
            adj_list[edge.source].append(edge.target)
        
        # Tarjan's algorithm for SCC
        index_counter = [0]
        stack = []
        lowlinks = {}
        index = {}
        on_stack = {}
        components = []
        
        def strongconnect(node):
            index[node] = index_counter[0]
            lowlinks[node] = index_counter[0]
            index_counter[0] += 1
            stack.append(node)
            on_stack[node] = True
            
            for successor in adj_list[node]:
                if successor not in index:
                    strongconnect(successor)
                    lowlinks[node] = min(lowlinks[node], lowlinks[successor])
                elif on_stack[successor]:
                    lowlinks[node] = min(lowlinks[node], index[successor])
            
            if lowlinks[node] == index[node]:
                component = []
                while True:
                    w = stack.pop()
                    on_stack[w] = False
                    component.append(w)
                    if w == node:
                        break
                components.append(component)
        
        for node in self.graph.files.keys():
            if node not in index:
                strongconnect(node)
        
        # Return only components with more than one file (actual cycles)
        return [comp for comp in components if len(comp) > 1]
    
    def get_file_metrics(self) -> Dict[str, Dict[str, int]]:
        """
        Calculate metrics for each file
        Useful for complexity analysis and filtering
        """
        if not self.graph:
            raise RuntimeError("Graph not built yet. Call build_graph() first.")
        
        metrics = {}
        
        for file_path in self.graph.files.keys():
            classes = len(self.graph.classes_by_file.get(file_path, []))
            functions = len(self.graph.functions_by_file.get(file_path, []))
            imports = len(self.graph.imports_by_file.get(file_path, []))
            
            # Count incoming/outgoing dependencies
            incoming = len([e for e in self.graph.file_dependencies if e.target == file_path])
            outgoing = len([e for e in self.graph.file_dependencies if e.source == file_path])
            
            metrics[file_path] = {
                'classes': classes,
                'functions': functions,
                'imports': imports,
                'incoming_deps': incoming,
                'outgoing_deps': outgoing,
                'total_elements': classes + functions
            }
        
        return metrics