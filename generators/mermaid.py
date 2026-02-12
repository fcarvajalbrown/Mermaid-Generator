from typing import List, Dict, Set, Optional
from pathlib import Path
from dataclasses import dataclass
from enum import Enum

from config import Config, DiagramType
from core.graph_builder import CodeGraph, DependencyEdge
from parsers.base import CodeNode, NodeType

class MermaidDiagramType(Enum):
    """Mermaid-specific diagram types with their syntax"""
    FLOWCHART = "flowchart TD"
    GRAPH = "graph TD" 
    CLASS_DIAGRAM = "classDiagram"
    GITGRAPH = "gitgraph"

@dataclass
class MermaidNode:
    """
    Represents a node in a Mermaid diagram
    Handles styling and linking for different node types
    """
    id: str                    # Unique identifier for the node
    label: str                 # Display text
    shape: str = "rect"        # Node shape (rect, circle, diamond, etc.)
    css_class: str = ""        # CSS class for styling
    url: str = ""             # Optional link URL
    
    def render(self) -> str:
        """Render the node in Mermaid syntax"""
        if self.shape == "rect":
            node_def = f'{self.id}["{self.label}"]'
        elif self.shape == "circle":
            node_def = f'{self.id}(("{self.label}"))'
        elif self.shape == "diamond":
            node_def = f'{self.id}{{{self.label}}}'
        elif self.shape == "round_rect":
            node_def = f'{self.id}("{self.label}")'
        else:
            node_def = f'{self.id}["{self.label}"]'
        
        # Add styling if specified
        result = node_def
        if self.css_class:
            result += f"\n    class {self.id} {self.css_class}"
        if self.url:
            result += f'\n    click {self.id} "{self.url}"'
            
        return result

@dataclass
class MermaidEdge:
    """
    Represents a connection between nodes in Mermaid
    Handles different arrow types and labels
    """
    source: str               # Source node ID
    target: str              # Target node ID  
    label: str = ""          # Optional edge label
    arrow_type: str = "-->"  # Arrow style (-->, -..->, ==>, etc.)
    
    def render(self) -> str:
        """Render the edge in Mermaid syntax"""
        if self.label:
            return f"    {self.source} {self.arrow_type}|{self.label}| {self.target}"
        else:
            return f"    {self.source} {self.arrow_type} {self.target}"

from pathlib import Path
from typing import List, Tuple

class MermaidSplitter:
    """
    Handles splitting large diagrams into smaller, manageable chunks
    Creates multiple .mmd files when content exceeds Mermaid limits
    """
    
    def __init__(self, config: Config, max_nodes_per_diagram: int = 50):
        self.config = config
        self.max_nodes_per_diagram = max_nodes_per_diagram
        self.max_text_length = 50000  # Mermaid's approximate text limit
    
    def split_hierarchy_diagram(self, graph: CodeGraph) -> List[Tuple[str, str]]:
        """
        Split hierarchy diagram by directory depth or file count
        Returns list of (filename, diagram_content) tuples
        """
        diagrams = []
        
        # Group directories by depth level
        dirs_by_depth = {}
        for dir_path in graph.directories.keys():
            depth = len(Path(dir_path).parts) if dir_path else 0
            if depth not in dirs_by_depth:
                dirs_by_depth[depth] = []
            dirs_by_depth[depth].append(dir_path)
        
        # Create separate diagrams for each depth level or group
        current_batch = []
        batch_number = 1
        
        for depth in sorted(dirs_by_depth.keys()):
            for dir_path in dirs_by_depth[depth]:
                files = graph.directories[dir_path]
                
                # If adding this directory would exceed limits, save current batch
                if len(current_batch) + len(files) > self.max_nodes_per_diagram:
                    if current_batch:
                        diagram_content = self._generate_batch_hierarchy(current_batch, graph, batch_number)
                        filename = f"hierarchy_part_{batch_number}.mmd"
                        diagrams.append((filename, diagram_content))
                        batch_number += 1
                        current_batch = []
                
                current_batch.append((dir_path, files))
        
        # Handle remaining batch
        if current_batch:
            diagram_content = self._generate_batch_hierarchy(current_batch, graph, batch_number)
            filename = f"hierarchy_part_{batch_number}.mmd"
            diagrams.append((filename, diagram_content))
        
        return diagrams
    
    def split_dependency_diagram(self, graph: CodeGraph) -> List[Tuple[str, str]]:
        """
        Split dependency diagram by modules or file groups
        """
        diagrams = []
        
        # Group files by their parent directory (module)
        modules = {}
        for file_path in graph.files.keys():
            module_path = str(Path(file_path).parent)
            if module_path == ".":
                module_path = "root"
            
            if module_path not in modules:
                modules[module_path] = []
            modules[module_path].append(file_path)
        
        # Create diagram for each module
        for module_name, files in modules.items():
            # Get dependencies within and from this module
            module_edges = []
            for edge in graph.file_dependencies:
                source_module = str(Path(edge.source).parent)
                target_module = str(Path(edge.target).parent)
                
                # Include if source OR target is in current module
                if source_module == module_path or target_module == module_path:
                    module_edges.append(edge)
            
            if files:  # Only create diagram if module has files
                diagram_content = self._generate_module_dependency_diagram(
                    module_name, files, module_edges, graph
                )
                filename = f"dependencies_{module_name.replace('/', '_')}.mmd"
                diagrams.append((filename, diagram_content))
        
        return diagrams
    
    def split_class_diagram(self, graph: CodeGraph) -> List[Tuple[str, str]]:
        """
        Split class diagram by inheritance chains or file groups
        """
        diagrams = []
        
        # Group classes by file
        for file_path, classes in graph.classes_by_file.items():
            if not classes:
                continue
                
            # Get inheritance for classes in this file
            file_inheritance = [
                inh for inh in graph.class_inheritance 
                if str(inh.file_path) == file_path
            ]
            
            diagram_content = self._generate_file_class_diagram(
                file_path, classes, file_inheritance
            )
            
            filename = f"classes_{Path(file_path).stem}.mmd"
            diagrams.append((filename, diagram_content))
        
        return diagrams
    
    def _generate_batch_hierarchy(self, batch: List[Tuple[str, List[str]]], 
                                graph: CodeGraph, batch_number: int) -> str:
        """Generate hierarchy diagram for a batch of directories"""
        lines = [f"flowchart TD"]
        lines.append(f"    subgraph batch{batch_number}[\"Part {batch_number}\"]")
        
        # Use similar logic to original hierarchy generation but scoped to batch
        generator = MermaidGenerator(self.config)
        
        for dir_path, files in batch:
            dir_id = generator._get_node_id(dir_path or "root")
            dir_name = Path(dir_path).name if dir_path else "root"
            
            lines.append(f'        {dir_id}["📁 {dir_name}"]')
            
            for file_path in files:
                file_id = generator._get_node_id(file_path)
                file_name = Path(file_path).name
                icon = generator._get_file_icon(file_path)
                
                lines.append(f'        {file_id}["{icon} {file_name}"]')
                lines.append(f'        {dir_id} --> {file_id}')
        
        lines.append("    end")
        lines.extend(generator._get_hierarchy_styles())
        
        return "\n".join(lines)
    
    def _generate_module_dependency_diagram(self, module_name: str, files: List[str], 
                                          edges: List, graph: CodeGraph) -> str:
        """Generate dependency diagram for a specific module"""
        lines = [f"flowchart TD"]
        lines.append(f'    subgraph module["{module_name}"]')
        
        generator = MermaidGenerator(self.config)
        
        # Add nodes for files in this module
        for file_path in files:
            file_id = generator._get_node_id(file_path)
            file_name = Path(file_path).stem
            icon = generator._get_file_icon(file_path)
            lines.append(f'        {file_id}["{icon} {file_name}"]')
        
        lines.append("    end")
        
        # Add external dependencies
        external_files = set()
        for edge in edges:
            if edge.source not in files:
                external_files.add(edge.source)
            if edge.target not in files:
                external_files.add(edge.target)
        
        for ext_file in external_files:
            ext_id = generator._get_node_id(ext_file)
            ext_name = Path(ext_file).stem
            icon = generator._get_file_icon(ext_file)
            lines.append(f'    {ext_id}["{icon} {ext_name}"]')
        
        # Add edges
        for edge in edges:
            source_id = generator._get_node_id(edge.source)
            target_id = generator._get_node_id(edge.target)
            lines.append(f"    {source_id} --> {target_id}")
        
        lines.extend(generator._get_dependency_styles())
        
        return "\n".join(lines)
    
    def _generate_file_class_diagram(self, file_path: str, classes: List, 
                                   inheritance: List) -> str:
        """Generate class diagram for a specific file"""
        lines = [f"classDiagram"]
        lines.append(f"    note \"{Path(file_path).name}\"")
        
        # Add classes
        for class_node in classes:
            class_name = class_node.name
            lines.append(f"    class {class_name} {{")
            
            if 'methods' in class_node.metadata:
                for method_name in class_node.metadata['methods'][:5]:  # Limit methods
                    lines.append(f"        +{method_name}()")
                if len(class_node.metadata['methods']) > 5:
                    lines.append(f"        +...({len(class_node.metadata['methods'])-5} more)")
            
            lines.append("    }")
        
        # Add inheritance
        for inh in inheritance:
            lines.append(f"    {inh.parent_class} <|-- {inh.child_class}")
        
        return "\n".join(lines)

class MermaidGenerator:
    """
    Generates Mermaid diagrams from CodeGraph data
    Supports multiple diagram types with customizable styling
    """
    
    def __init__(self, config: Config):
        self.config = config
        self.node_counter = 0
        self.node_id_map: Dict[str, str] = {}  # Maps readable names to unique IDs
    
    def generate(self, graph: CodeGraph) -> str:
        """
        Main generation method - routes to specific diagram type
        
        Args:
            graph: Complete code graph with all relationships
            
        Returns:
            Complete Mermaid diagram as string
        """
        diagram_type = self.config.diagram_type
        
        if diagram_type == DiagramType.HIERARCHY:
            return self._generate_hierarchy_diagram(graph)
        elif diagram_type == DiagramType.DEPENDENCIES:
            return self._generate_dependency_diagram(graph)
        elif diagram_type == DiagramType.CLASSES:
            return self._generate_class_diagram(graph)
        elif diagram_type == DiagramType.MODULES:
            return self._generate_module_diagram(graph)
        else:
            raise ValueError(f"Unsupported diagram type: {diagram_type}")
    
    def _generate_hierarchy_diagram(self, graph: CodeGraph) -> str:
        """
        Generate file/directory hierarchy as flowchart
        Shows filesystem structure with files and folders
        """
        lines = ["flowchart TD"]
        nodes = []
        edges = []
        
        # Process directories and files
        for dir_path, files in graph.directories.items():
            if not dir_path:  # Root directory
                dir_id = self._get_node_id("root")
                dir_node = MermaidNode(
                    id=dir_id,
                    label="📁 " + (self.config.target_dir.name or "root"),
                    shape="round_rect",
                    css_class="directory"
                )
            else:
                dir_id = self._get_node_id(dir_path)
                dir_name = Path(dir_path).name
                dir_node = MermaidNode(
                    id=dir_id,
                    label="📁 " + dir_name,
                    shape="round_rect", 
                    css_class="directory"
                )
            
            nodes.append(dir_node)
            
            # Add files in this directory
            for file_path in files:
                file_id = self._get_node_id(file_path)
                file_name = Path(file_path).name
                
                # Color files by extension if configured
                css_class = self._get_file_css_class(file_path) if self.config.color_by_type else "file"
                
                # Show file extension or not based on config
                display_name = file_name if self.config.show_file_extensions else Path(file_name).stem
                icon = self._get_file_icon(file_path)
                
                file_node = MermaidNode(
                    id=file_id,
                    label=f"{icon} {display_name}",
                    shape="rect",
                    css_class=css_class
                )
                
                nodes.append(file_node)
                
                # Connect directory to file
                edge = MermaidEdge(source=dir_id, target=file_id)
                edges.append(edge)
            
            # Connect parent directory to this directory
            if dir_path:  # Not root
                parent_path = str(Path(dir_path).parent)
                if parent_path == ".":
                    parent_id = self._get_node_id("root")
                else:
                    parent_id = self._get_node_id(parent_path)
                
                edge = MermaidEdge(source=parent_id, target=dir_id)
                edges.append(edge)
        
        # Render all nodes
        for node in nodes:
            lines.append("    " + node.render().replace("\n", "\n    "))
        
        # Render all edges  
        for edge in edges:
            lines.append(edge.render())
        
        # Add styling
        lines.extend(self._get_hierarchy_styles())
        
        return "\n".join(lines)
    
    def _generate_dependency_diagram(self, graph: CodeGraph) -> str:
        """
        Generate file dependency diagram as flowchart
        Shows import relationships between files
        """
        lines = ["flowchart TD"]
        nodes = []
        edges = []
        
        # Create nodes for all files that have dependencies
        involved_files = set()
        for edge in graph.file_dependencies:
            involved_files.add(edge.source)
            involved_files.add(edge.target)
        
        # Add nodes for involved files
        for file_path in involved_files:
            file_id = self._get_node_id(file_path)
            file_name = Path(file_path).stem  # Remove extension for cleaner display
            
            # Determine node styling based on file type
            css_class = self._get_file_css_class(file_path) if self.config.color_by_type else "file"
            icon = self._get_file_icon(file_path)
            
            node = MermaidNode(
                id=file_id,
                label=f"{icon} {file_name}",
                shape="rect",
                css_class=css_class
            )
            nodes.append(node)
        
        # Create dependency edges
        for dep_edge in graph.file_dependencies:
            source_id = self._get_node_id(dep_edge.source)
            target_id = self._get_node_id(dep_edge.target)
            
            # Create edge label based on import count
            label = ""
            if dep_edge.weight > 1:
                label = f"{dep_edge.weight} imports"
            
            # Style arrow based on dependency type
            arrow_type = "-->"
            if dep_edge.dependency_type == "inheritance":
                arrow_type = "==>"
            
            edge = MermaidEdge(
                source=source_id,
                target=target_id,
                label=label,
                arrow_type=arrow_type
            )
            edges.append(edge)
        
        # Render nodes
        for node in nodes:
            lines.append("    " + node.render().replace("\n", "\n    "))
        
        # Render edges
        for edge in edges:
            lines.append(edge.render())
        
        # Add styling
        lines.extend(self._get_dependency_styles())
        
        return "\n".join(lines)
    
    def _generate_class_diagram(self, graph: CodeGraph) -> str:
        """
        Generate class inheritance diagram using Mermaid classDiagram syntax
        Shows classes, methods, and inheritance relationships
        """
        lines = ["classDiagram"]
        
        # Collect all classes across all files
        all_classes = []
        for file_path, classes in graph.classes_by_file.items():
            all_classes.extend(classes)
        
        # Define classes with their methods
        for class_node in all_classes:
            class_name = class_node.name
            
            # Start class definition
            lines.append(f"    class {class_name} {{")
            
            # Add methods if available
            if 'methods' in class_node.metadata:
                for method_name in class_node.metadata['methods']:
                    lines.append(f"        +{method_name}()")
            
            lines.append("    }")
        
        # Add inheritance relationships
        for inheritance in graph.class_inheritance:
            child = inheritance.child_class
            parent = inheritance.parent_class
            
            if inheritance.inheritance_type == "extends":
                lines.append(f"    {parent} <|-- {child}")
            elif inheritance.inheritance_type == "implements":
                lines.append(f"    {parent} <|.. {child}")
        
        # Add styling for class types
        lines.extend(self._get_class_diagram_styles())
        
        return "\n".join(lines)
    
    def _generate_module_diagram(self, graph: CodeGraph) -> str:
        """
        Generate module relationship diagram
        Groups files by directory and shows cross-module dependencies
        """
        lines = ["flowchart TD"]
        nodes = []
        edges = []
        
        # Group files by their parent directory (module)
        modules = {}
        for file_path in graph.files.keys():
            module_path = str(Path(file_path).parent)
            if module_path == ".":
                module_path = "root"
            
            if module_path not in modules:
                modules[module_path] = []
            modules[module_path].append(file_path)
        
        # Create subgraph for each module
        for module_path, files in modules.items():
            module_id = self._get_node_id(f"module_{module_path}")
            module_name = Path(module_path).name or "root"
            
            lines.append(f'    subgraph {module_id}["{module_name}"]')
            
            # Add files in this module
            for file_path in files:
                file_id = self._get_node_id(file_path)
                file_name = Path(file_path).stem
                lines.append(f'        {file_id}["{file_name}"]')
            
            lines.append("    end")
        
        # Add inter-module dependencies
        for dep_edge in graph.file_dependencies:
            source_module = str(Path(dep_edge.source).parent)
            target_module = str(Path(dep_edge.target).parent)
            
            # Only show cross-module dependencies
            if source_module != target_module:
                source_id = self._get_node_id(dep_edge.source)
                target_id = self._get_node_id(dep_edge.target)
                
                edge = MermaidEdge(
                    source=source_id,
                    target=target_id,
                    arrow_type="-->"
                )
                edges.append(edge)
        
        # Render edges
        for edge in edges:
            lines.append(edge.render())
        
        lines.extend(self._get_module_styles())
        
        return "\n".join(lines)
    
    def _get_node_id(self, name: str) -> str:
        """
        Generate unique, valid Mermaid node ID from name
        Handles special characters and ensures uniqueness
        """
        if name in self.node_id_map:
            return self.node_id_map[name]
        
        # Clean name for Mermaid ID (alphanumeric + underscore only)
        clean_name = "".join(c if c.isalnum() or c == "_" else "_" for c in name)
        clean_name = clean_name.strip("_")
        
        # Ensure uniqueness
        base_id = f"node_{clean_name}" if clean_name else f"node_{self.node_counter}"
        node_id = base_id
        counter = 1
        
        while node_id in self.node_id_map.values():
            node_id = f"{base_id}_{counter}"
            counter += 1
        
        self.node_id_map[name] = node_id
        self.node_counter += 1
        
        return node_id
    
    def _get_file_icon(self, file_path: str) -> str:
        """Get appropriate emoji icon for file type"""
        suffix = Path(file_path).suffix.lower()
        
        icons = {
            '.py': '🐍',
            '.js': '🟨', 
            '.ts': '🟦',
            '.go': '🐹',
            '.rs': '🦀',
            '.java': '☕',
            '.cpp': '⚡',
            '.c': '⚡',
            '.h': '📄'
        }
        
        return icons.get(suffix, '📄')
    
    def _get_file_css_class(self, file_path: str) -> str:
        """Get CSS class name for file type styling"""
        suffix = Path(file_path).suffix.lower()
        
        classes = {
            '.py': 'python-file',
            '.js': 'javascript-file',
            '.ts': 'typescript-file', 
            '.go': 'go-file',
            '.rs': 'rust-file',
            '.java': 'java-file',
            '.cpp': 'cpp-file',
            '.c': 'c-file',
            '.h': 'header-file'
        }
        
        return classes.get(suffix, 'generic-file')
    
    def _get_hierarchy_styles(self) -> List[str]:
        """Generate CSS styling for hierarchy diagrams"""
        return [
            "    classDef directory fill:#e1f5fe,stroke:#0277bd,stroke-width:2px",
            "    classDef python-file fill:#fff3e0,stroke:#ff6f00,stroke-width:1px",
            "    classDef javascript-file fill:#fff8e1,stroke:#fbc02d,stroke-width:1px", 
            "    classDef typescript-file fill:#e3f2fd,stroke:#1976d2,stroke-width:1px",
            "    classDef go-file fill:#e8f5e8,stroke:#4caf50,stroke-width:1px",
            "    classDef rust-file fill:#fce4ec,stroke:#e91e63,stroke-width:1px",
            "    classDef generic-file fill:#f5f5f5,stroke:#757575,stroke-width:1px"
        ]
    
    def _get_dependency_styles(self) -> List[str]:
        """Generate CSS styling for dependency diagrams"""
        return [
            "    classDef python-file fill:#ffecb3,stroke:#ff8f00,stroke-width:2px",
            "    classDef javascript-file fill:#fff9c4,stroke:#f57f17,stroke-width:2px",
            "    classDef typescript-file fill:#e1f5fe,stroke:#0288d1,stroke-width:2px",
            "    classDef go-file fill:#e8f5e8,stroke:#2e7d32,stroke-width:2px", 
            "    classDef rust-file fill:#fce4ec,stroke:#c2185b,stroke-width:2px",
            "    classDef generic-file fill:#eceff1,stroke:#546e7a,stroke-width:2px"
        ]
    
    def _get_class_diagram_styles(self) -> List[str]:
        """Generate CSS styling for class diagrams"""
        return [
            "    classDef baseClass fill:#e8f5e8,stroke:#4caf50,stroke-width:2px",
            "    classDef abstractClass fill:#fff3e0,stroke:#ff9800,stroke-width:2px",
            "    classDef interface fill:#e3f2fd,stroke:#2196f3,stroke-width:2px"
        ]
    
    def _get_module_styles(self) -> List[str]:
        """Generate CSS styling for module diagrams"""  
        return [
            "    classDef moduleFile fill:#f3e5f5,stroke:#9c27b0,stroke-width:1px"
        ]

def save_mermaid_diagram(diagram_content: str, output_path: Path, include_html: bool = False):
    """
    Save Mermaid diagram to file with optional HTML wrapper
    
    Args:
        diagram_content: Generated Mermaid diagram string
        output_path: Where to save the file
        include_html: Whether to wrap in complete HTML document
    """
    if include_html:
        html_content = f"""<!DOCTYPE html>
<html>
<head>
    <title>Repository Diagram</title>
    <script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>
</head>
<body>
    <div class="mermaid">
{diagram_content}
    </div>
    <script>
        mermaid.initialize({{startOnLoad: true}});
    </script>
</body>
</html>"""
        output_path.write_text(html_content, encoding='utf-8')
    else:
        # Save raw Mermaid syntax
        output_path.write_text(diagram_content, encoding='utf-8')