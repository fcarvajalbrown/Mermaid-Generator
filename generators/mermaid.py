from typing import List, Dict, Set, Optional, Tuple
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

class MermaidSplitter:
    """
    Handles splitting large diagrams into smaller, manageable chunks
    Focused on dependency tree and C4 model splitting strategies
    """
    
    def __init__(self, config: Config, max_nodes_per_diagram: int = 40):
        self.config = config
        self.max_nodes_per_diagram = max_nodes_per_diagram
        self.max_text_length = 45000  # Conservative Mermaid limit
    
    def split_diagram(self, graph: CodeGraph) -> List[Tuple[str, str]]:
        """
        Main splitting method - routes to appropriate strategy
        """
        diagram_type = self.config.diagram_type
        
        if diagram_type == DiagramType.DEPENDENCY_TREE:
            return self.split_dependency_tree(graph)
        elif diagram_type == DiagramType.C4_COMPONENT:
            return self.split_c4_component(graph)
        elif diagram_type == DiagramType.C4_CONTAINER:
            return self.split_c4_container(graph)
        else:
            # Fallback - split by file count
            return self.split_by_file_chunks(graph)

    def split_dependency_tree(self, graph: CodeGraph) -> List[Tuple[str, str]]:
        """
        Split dependency tree by root nodes and depth
        Each major dependency chain gets its own tree
        """
        diagrams = []
        
        # Find root nodes (entry points)
        dependencies = {}
        importers = {}
        
        for edge in graph.file_dependencies:
            if edge.source not in dependencies:
                dependencies[edge.source] = []
            dependencies[edge.source].append(edge.target)
            
            if edge.target not in importers:
                importers[edge.target] = []
            importers[edge.target].append(edge.source)
        
        all_sources = set(dependencies.keys())
        all_targets = set(importers.keys())
        root_nodes = all_sources - all_targets
        
        # If no clear roots, find high-centrality nodes
        if not root_nodes:
            centrality_scores = {}
            for file_path in all_sources:
                centrality_scores[file_path] = len(dependencies.get(file_path, []))
            
            # Take top nodes as roots
            sorted_nodes = sorted(centrality_scores.items(), key=lambda x: x[1], reverse=True)
            root_nodes = {node for node, score in sorted_nodes[:5]}
        
        # Create tree for each root with limited depth
        tree_num = 1
        for root in sorted(root_nodes):
            tree_diagram = self._generate_dependency_subtree_diagram(
                root, dependencies, f"Dependency Tree {tree_num}", max_depth=4
            )
            diagrams.append((f"dep_tree_{tree_num}.mmd", tree_diagram))
            tree_num += 1
        
        return diagrams

    def split_c4_component(self, graph: CodeGraph) -> List[Tuple[str, str]]:
        """
        Split C4 component diagram by modules/packages
        Each major component gets its own diagram
        """
        diagrams = []
        
        # Group files by directory (representing components)
        components = {}
        for file_path in graph.files.keys():
            component_path = str(Path(file_path).parent)
            if component_path == ".":
                component_path = "root"
            
            if component_path not in components:
                components[component_path] = []
            components[component_path].append(file_path)
        
        # Create diagram for each component
        for component_name, files in components.items():
            if len(files) > 2:  # Only create diagrams for substantial components
                component_diagram = self._generate_c4_component_diagram(
                    component_name, files, graph
                )
                safe_name = component_name.replace('/', '_').replace('\\', '_')
                diagrams.append((f"c4_component_{safe_name}.mmd", component_diagram))
        
        # Create overview diagram showing component relationships
        overview_diagram = self._generate_c4_component_overview(components, graph)
        diagrams.append(("c4_components_overview.mmd", overview_diagram))
        
        return diagrams

    def split_c4_container(self, graph: CodeGraph) -> List[Tuple[str, str]]:
        """
        Split C4 container diagram by major subsystems
        """
        diagrams = []
        
        # Analyze file structure to identify containers (major subsystems)
        containers = self._identify_containers(graph)
        
        # Create container overview diagram
        container_diagram = self._generate_c4_container_diagram(containers, graph)
        diagrams.append(("c4_containers.mmd", container_diagram))
        
        return diagrams

    def split_by_file_chunks(self, graph: CodeGraph) -> List[Tuple[str, str]]:
        """
        Fallback method: split files into chunks alphabetically
        """
        diagrams = []
        all_files = sorted(graph.files.keys())
        
        chunk_size = self.max_nodes_per_diagram
        chunks = [all_files[i:i + chunk_size] for i in range(0, len(all_files), chunk_size)]
        
        for i, chunk in enumerate(chunks, 1):
            # Generate simple hierarchy for this chunk
            diagram_lines = ["graph TD"]
            
            for file_path in chunk:
                file_id = self._get_clean_id(file_path)
                file_name = Path(file_path).stem
                diagram_lines.append(f'    {file_id}["{file_name}"]')
            
            diagram_content = "\n".join(diagram_lines)
            diagrams.append((f"files_chunk_{i}.mmd", diagram_content))
        
        return diagrams

    def _generate_dependency_subtree_diagram(self, root: str, dependencies: Dict, title: str, max_depth: int = 4) -> str:
        """Generate dependency tree diagram starting from a root file"""
        lines = ["graph TD"]
        lines.append(f'    subgraph tree["{title}"]')
        
        rendered = set()
        
        def render_node(file_path: str, depth: int):
            if file_path in rendered or depth > max_depth:
                return
            
            rendered.add(file_path)
            file_id = self._get_clean_id(file_path)
            file_name = Path(file_path).stem
            icon = self._get_file_icon(file_path)
            
            # Apply depth-based styling
            level_class = f"level{min(depth, 4)}"
            lines.append(f'        {file_id}["{icon} {file_name}"]')
            lines.append(f'        class {file_id} {level_class}')
            
            # Render dependencies
            if file_path in dependencies:
                for dep_file in dependencies[file_path]:
                    dep_id = self._get_clean_id(dep_file)
                    lines.append(f'        {file_id} --> {dep_id}')
                    render_node(dep_file, depth + 1)
        
        render_node(root, 0)
        lines.append("    end")
        
        # Add dependency tree styling
        lines.extend(self._get_dependency_tree_styles())
        
        return "\n".join(lines)

    def _generate_c4_component_diagram(self, component_name: str, files: List[str], graph: CodeGraph) -> str:
        """Generate C4 component diagram for a specific component"""
        lines = ["graph TD"]
        component_display = Path(component_name).name or "Root"
        lines.append(f'    subgraph component["🧩 {component_display} Component"]')
        
        # Add files as sub-components
        for file_path in files:
            file_id = self._get_clean_id(file_path)
            file_name = Path(file_path).stem
            
            # Classify file type for C4 styling
            file_type = self._classify_c4_file_type(file_path, graph)
            icon = self._get_c4_icon(file_type)
            
            lines.append(f'        {file_id}["{icon} {file_name}"]')
            lines.append(f'        class {file_id} {file_type}')
        
        lines.append("    end")
        
        # Add internal dependencies within this component
        component_files = set(files)
        for edge in graph.file_dependencies:
            if edge.source in component_files and edge.target in component_files:
                source_id = self._get_clean_id(edge.source)
                target_id = self._get_clean_id(edge.target)
                lines.append(f'    {source_id} --> {target_id}')
        
        # Add C4 component styling
        lines.extend(self._get_c4_component_styles())
        
        return "\n".join(lines)

    def _generate_c4_component_overview(self, components: Dict[str, List[str]], graph: CodeGraph) -> str:
        """Generate C4 component overview showing inter-component relationships"""
        lines = ["graph TD"]
        
        # Create component nodes
        for component_name in components.keys():
            component_id = self._get_clean_id(f"component_{component_name}")
            display_name = Path(component_name).name or "Root"
            file_count = len(components[component_name])
            
            lines.append(f'    {component_id}["🧩 {display_name}<br/>{file_count} files"]')
            lines.append(f'    class {component_id} component')
        
        # Add inter-component dependencies
        inter_component_deps = {}
        
        for edge in graph.file_dependencies:
            source_component = str(Path(edge.source).parent)
            target_component = str(Path(edge.target).parent)
            
            if source_component != target_component:
                key = (source_component, target_component)
                inter_component_deps[key] = inter_component_deps.get(key, 0) + 1
        
        # Render inter-component edges
        for (source_comp, target_comp), count in inter_component_deps.items():
            source_id = self._get_clean_id(f"component_{source_comp}")
            target_id = self._get_clean_id(f"component_{target_comp}")
            
            if count > 1:
                lines.append(f'    {source_id} -.->|{count} deps| {target_id}')
            else:
                lines.append(f'    {source_id} -.-> {target_id}')
        
        lines.extend(self._get_c4_component_styles())
        
        return "\n".join(lines)

    def _generate_c4_container_diagram(self, containers: Dict[str, List[str]], graph: CodeGraph) -> str:
        """Generate C4 container diagram showing major subsystems"""
        lines = ["graph TD"]
        
        # Create container nodes
        for container_name, components in containers.items():
            container_id = self._get_clean_id(f"container_{container_name}")
            component_count = len(components)
            
            container_type = self._classify_container_type(container_name)
            icon = self._get_c4_container_icon(container_type)
            
            lines.append(f'    {container_id}["{icon} {container_name}<br/>{component_count} components"]')
            lines.append(f'    class {container_id} {container_type}Container')
        
        # Add container relationships (simplified for overview)
        # This would need more sophisticated analysis in a real implementation
        lines.extend(self._get_c4_container_styles())
        
        return "\n".join(lines)

    def _identify_containers(self, graph: CodeGraph) -> Dict[str, List[str]]:
        """Identify major containers (subsystems) in the codebase"""
        # Simple heuristic: top-level directories are containers
        containers = {}
        
        for file_path in graph.files.keys():
            path_parts = Path(file_path).parts
            if len(path_parts) > 1:
                container_name = path_parts[0]
            else:
                container_name = "core"
            
            if container_name not in containers:
                containers[container_name] = []
            
            # Add the component (parent directory of file)
            component_path = str(Path(file_path).parent)
            if component_path not in containers[container_name]:
                containers[container_name].append(component_path)
        
        return containers

    def _classify_c4_file_type(self, file_path: str, graph: CodeGraph) -> str:
        """Classify file type for C4 component diagram"""
        file_name = Path(file_path).stem.lower()
        
        if any(term in file_name for term in ['main', 'app', 'cli']):
            return 'application'
        elif any(term in file_name for term in ['service', 'handler', 'controller']):
            return 'service'
        elif any(term in file_name for term in ['model', 'entity', 'data']):
            return 'datastore'
        elif any(term in file_name for term in ['util', 'helper', 'common']):
            return 'utility'
        elif any(term in file_name for term in ['config', 'setting']):
            return 'configuration'
        else:
            return 'component'

    def _classify_container_type(self, container_name: str) -> str:
        """Classify container type for C4 container diagram"""
        name_lower = container_name.lower()
        
        if any(term in name_lower for term in ['web', 'api', 'server']):
            return 'webApplication'
        elif any(term in name_lower for term in ['db', 'database', 'data']):
            return 'database'
        elif any(term in name_lower for term in ['worker', 'job', 'queue']):
            return 'backgroundService'
        elif any(term in name_lower for term in ['mobile', 'ios', 'android']):
            return 'mobileApp'
        else:
            return 'generic'

    def _get_c4_icon(self, file_type: str) -> str:
        """Get C4 icon for file type"""
        icons = {
            'application': '🏗️',
            'service': '⚙️',
            'datastore': '💾',
            'utility': '🔧',
            'configuration': '⚙️',
            'component': '🧩'
        }
        return icons.get(file_type, '🧩')

    def _get_c4_container_icon(self, container_type: str) -> str:
        """Get C4 icon for container type"""
        icons = {
            'webApplication': '🌐',
            'database': '🗄️',
            'backgroundService': '🔄',
            'mobileApp': '📱',
            'generic': '📦'
        }
        return icons.get(container_type, '📦')

    def _get_clean_id(self, path: str) -> str:
        """Generate clean ID from path"""
        clean = "".join(c if c.isalnum() or c == "_" else "_" for c in path)
        return f"node_{clean}".replace("__", "_").strip("_")

    def _get_file_icon(self, file_path: str) -> str:
        """Get file icon"""
        suffix = Path(file_path).suffix.lower()
        icons = {'.py': '🐍', '.js': '🟨', '.ts': '🟦', '.go': '🐹', '.rs': '🦀'}
        return icons.get(suffix, '📄')

    def _get_dependency_tree_styles(self) -> List[str]:
        """Styling for dependency trees with level-based colors"""
        return [
            "    classDef level0 fill:#c8e6c9,stroke:#4caf50,stroke-width:3px",
            "    classDef level1 fill:#dcedc8,stroke:#8bc34a,stroke-width:2px",
            "    classDef level2 fill:#f0f4c3,stroke:#cddc39,stroke-width:2px", 
            "    classDef level3 fill:#fff8e1,stroke:#ffc107,stroke-width:1px",
            "    classDef level4 fill:#fce4ec,stroke:#e91e63,stroke-width:1px"
        ]

    def _get_c4_component_styles(self) -> List[str]:
        """Styling for C4 component diagrams"""
        return [
            "    classDef application fill:#e8f5e8,stroke:#4caf50,stroke-width:3px",
            "    classDef service fill:#fff3e0,stroke:#ff9800,stroke-width:2px",
            "    classDef datastore fill:#e3f2fd,stroke:#2196f3,stroke-width:2px",
            "    classDef utility fill:#fce4ec,stroke:#e91e63,stroke-width:1px",
            "    classDef configuration fill:#f3e5f5,stroke:#9c27b0,stroke-width:1px",
            "    classDef component fill:#eceff1,stroke:#607d8b,stroke-width:1px"
        ]

    def _get_c4_container_styles(self) -> List[str]:
        """Styling for C4 container diagrams"""
        return [
            "    classDef webApplicationContainer fill:#e8f5e8,stroke:#4caf50,stroke-width:4px",
            "    classDef databaseContainer fill:#e3f2fd,stroke:#2196f3,stroke-width:4px",
            "    classDef backgroundServiceContainer fill:#fff3e0,stroke:#ff9800,stroke-width:4px",
            "    classDef mobileAppContainer fill:#fce4ec,stroke:#e91e63,stroke-width:4px",
            "    classDef genericContainer fill:#eceff1,stroke:#607d8b,stroke-width:3px"
        ]

class MermaidGenerator:
    """
    Generates Mermaid diagrams from CodeGraph data
    Focused on dependency trees and C4 model diagrams
    """
    
    def __init__(self, config: Config):
        self.config = config
        self.node_counter = 0
        self.node_id_map: Dict[str, str] = {}  # Maps readable names to unique IDs
    
    def generate(self, graph: CodeGraph) -> str:
        """
        Main generation method with automatic splitting for large diagrams
        """
        # Check if diagram needs splitting
        estimated_nodes = self._estimate_diagram_size(graph)
        
        if estimated_nodes > self.config.max_nodes:
            # Large diagram - split into multiple files
            return self._generate_split_diagrams(graph)
        else:
            # Small diagram - generate single diagram
            return self._generate_single_diagram(graph)

    def _generate_split_diagrams(self, graph: CodeGraph) -> str:
        """Generate multiple diagram files using intelligent splitting strategies"""
        splitter = MermaidSplitter(self.config)
        diagrams = splitter.split_diagram(graph)
        
        # Save multiple files
        output_dir = self.config.output_file.parent if self.config.output_file else Path('.')
        
        saved_files = []
        for filename, content in diagrams:
            output_path = output_dir / filename
            output_path.write_text(content, encoding='utf-8')
            saved_files.append(str(output_path))
        
        return f"Generated {len(diagrams)} diagram files:\n" + "\n".join(saved_files)

    def _estimate_diagram_size(self, graph: CodeGraph) -> int:
        """Estimate number of nodes in the diagram"""
        if self.config.diagram_type == DiagramType.DEPENDENCY_TREE:
            return graph.total_files
        elif self.config.diagram_type == DiagramType.C4_COMPONENT:
            return graph.total_files
        elif self.config.diagram_type == DiagramType.C4_CONTAINER:
            # Estimate based on number of top-level directories
            top_level_dirs = set()
            for file_path in graph.files.keys():
                parts = Path(file_path).parts
                if parts:
                    top_level_dirs.add(parts[0])
            return len(top_level_dirs) * 3  # Rough estimate
        else:
            return graph.total_files

    def _generate_single_diagram(self, graph: CodeGraph) -> str:
        """
        Generate single diagram for dependency tree or C4 model
        """
        diagram_type = self.config.diagram_type
        
        if diagram_type == DiagramType.DEPENDENCY_TREE:
            return self._generate_dependency_tree(graph)
        elif diagram_type == DiagramType.C4_COMPONENT:
            return self._generate_c4_component_diagram(graph)
        elif diagram_type == DiagramType.C4_CONTAINER:
            return self._generate_c4_container_diagram(graph)
        else:
            raise ValueError(f"Unsupported diagram type: {diagram_type}")

    def _generate_dependency_tree(self, graph: CodeGraph) -> str:
        """
        Generate hierarchical dependency tree
        Shows parent-child relationships in import chains
        """
        lines = ["graph TD"]
        
        # Build dependency relationships
        dependencies = {}  # file -> list of files it imports
        importers = {}     # file -> list of files that import it
        
        for edge in graph.file_dependencies:
            if edge.source not in dependencies:
                dependencies[edge.source] = []
            dependencies[edge.source].append(edge.target)
            
            if edge.target not in importers:
                importers[edge.target] = []
            importers[edge.target].append(edge.source)
        
        # Find root nodes (files that import others but aren't imported by anything)
        all_sources = set(dependencies.keys())
        all_targets = set(importers.keys())
        
        root_nodes = all_sources - all_targets
        
        # If no clear roots, find files with most imports
        if not root_nodes:
            import_counts = {src: len(deps) for src, deps in dependencies.items()}
            if import_counts:
                max_imports = max(import_counts.values())
                root_nodes = {f for f, count in import_counts.items() if count >= max_imports}
        
        # If still no roots, pick main-like files
        if not root_nodes:
            root_candidates = [f for f in all_sources if 'main' in Path(f).stem.lower()]
            root_nodes = set(root_candidates[:3]) if root_candidates else set(list(all_sources)[:3])
        
        # Generate tree from each root
        rendered = set()
        level_colors = ['level0', 'level1', 'level2', 'level3', 'level4']
        
        for root in sorted(root_nodes):
            self._render_dependency_node(root, dependencies, lines, rendered, 0, level_colors)
        
        # Handle remaining unrendered nodes
        remaining = (all_sources | all_targets) - rendered
        if remaining:
            lines.append("    %% Disconnected components")
            for node in sorted(remaining):
                self._render_dependency_node(node, dependencies, lines, rendered, 0, level_colors)
        
        lines.extend(self._get_dependency_tree_styles())
        
        return "\n".join(lines)

    def _generate_c4_component_diagram(self, graph: CodeGraph) -> str:
        """
        Generate C4 Level 3 Component diagram
        Shows components and their relationships
        """
        lines = ["graph TD"]
        
        # Group files by directory (representing components)
        components = {}
        for file_path in graph.files.keys():
            component_path = str(Path(file_path).parent)
            if component_path == ".":
                component_path = "core"
            
            if component_path not in components:
                components[component_path] = []
            components[component_path].append(file_path)
        
        # Create component nodes
        for component_path, files in components.items():
            component_id = self._get_node_id(f"component_{component_path}")
            component_name = Path(component_path).name or "Core"
            file_count = len(files)
            
            # Classify component type
            component_type = self._classify_component_type(component_name, files)
            icon = self._get_component_icon(component_type)
            
            lines.append(f'    {component_id}["{icon} {component_name}<br/>{file_count} files"]')
            lines.append(f'    class {component_id} {component_type}')
        
        # Add component relationships
        component_deps = {}
        for edge in graph.file_dependencies:
            source_component = str(Path(edge.source).parent) or "core"
            target_component = str(Path(edge.target).parent) or "core"
            
            if source_component != target_component:
                key = (source_component, target_component)
                component_deps[key] = component_deps.get(key, 0) + 1
        
        # Render component edges
        for (source_comp, target_comp), count in component_deps.items():
            source_id = self._get_node_id(f"component_{source_comp}")
            target_id = self._get_node_id(f"component_{target_comp}")
            
            if count > 2:
                lines.append(f'    {source_id} ==>|{count}| {target_id}')
            else:
                lines.append(f'    {source_id} --> {target_id}')
        
        lines.extend(self._get_c4_component_styles())
        
        return "\n".join(lines)

    def _generate_c4_container_diagram(self, graph: CodeGraph) -> str:
        """
        Generate C4 Level 2 Container diagram
        Shows major subsystems and their relationships
        """
        lines = ["graph TD"]
        
        # Identify containers (major subsystems)
        containers = self._identify_containers(graph)
        
        # Create container nodes
        for container_name, components in containers.items():
            container_id = self._get_node_id(f"container_{container_name}")
            component_count = len(components)
            
            container_type = self._classify_container_type(container_name)
            icon = self._get_container_icon(container_type)
            
            lines.append(f'    {container_id}["{icon} {container_name}<br/>{component_count} components"]')
            lines.append(f'    class {container_id} {container_type}Container')
        
        # Add container relationships (simplified)
        # In a real implementation, this would analyze cross-container dependencies
        lines.extend(self._get_c4_container_styles())
        
        return "\n".join(lines)

    def _render_dependency_node(self, file_path: str, dependencies: Dict, lines: List[str], 
                               rendered: Set[str], level: int, level_colors: List[str]):
        """Recursively render dependency tree nodes"""
        if file_path in rendered or level > 4:  # Prevent infinite loops and too deep trees
            return
        
        rendered.add(file_path)
        
        # Create node
        file_id = self._get_node_id(file_path)
        file_name = Path(file_path).stem
        icon = self._get_file_icon(file_path)
        
        # Apply level-based styling
        color_class = level_colors[min(level, len(level_colors)-1)]
        
        lines.append(f'    {file_id}["{icon} {file_name}"]')
        lines.append(f'    class {file_id} {color_class}')
        
        # Render dependencies
        if file_path in dependencies:
            for dep_file in dependencies[file_path]:
                dep_id = self._get_node_id(dep_file)
                lines.append(f'    {file_id} --> {dep_id}')
                
                # Recursively render dependencies
                self._render_dependency_node(dep_file, dependencies, lines, rendered, level + 1, level_colors)

    def _identify_containers(self, graph: CodeGraph) -> Dict[str, List[str]]:
        """Identify major containers in the codebase"""
        containers = {}
        
        for file_path in graph.files.keys():
            path_parts = Path(file_path).parts
            if len(path_parts) > 1:
                container_name = path_parts[0]
            else:
                container_name = "core"
            
            if container_name not in containers:
                containers[container_name] = []
            
            component_path = str(Path(file_path).parent)
            if component_path not in containers[container_name]:
                containers[container_name].append(component_path)
        
        return containers

    def _classify_component_type(self, component_name: str, files: List[str]) -> str:
        """Classify component for C4 styling"""
        name_lower = component_name.lower()
        
        if any(term in name_lower for term in ['service', 'api', 'handler']):
            return 'service'
        elif any(term in name_lower for term in ['model', 'data', 'entity']):
            return 'datastore'
        elif any(term in name_lower for term in ['util', 'helper', 'common']):
            return 'utility'
        elif any(term in name_lower for term in ['config', 'setting']):
            return 'configuration'
        else:
            return 'application'

    def _classify_container_type(self, container_name: str) -> str:
        """Classify container for C4 styling"""
        name_lower = container_name.lower()
        
        if any(term in name_lower for term in ['web', 'api', 'server', 'backend']):
            return 'webApplication'
        elif any(term in name_lower for term in ['db', 'database', 'data', 'storage']):
            return 'database'
        elif any(term in name_lower for term in ['worker', 'job', 'queue', 'background']):
            return 'backgroundService'
        elif any(term in name_lower for term in ['mobile', 'ios', 'android', 'app']):
            return 'mobileApp'
        elif any(term in name_lower for term in ['frontend', 'ui', 'client']):
            return 'webBrowser'
        else:
            return 'generic'

    def _get_component_icon(self, component_type: str) -> str:
        """Get icon for component type"""
        icons = {
            'service': '⚙️',
            'datastore': '💾',
            'utility': '🔧',
            'configuration': '⚙️',
            'application': '🏗️'
        }
        return icons.get(component_type, '🧩')

    def _get_container_icon(self, container_type: str) -> str:
        """Get icon for container type"""
        icons = {
            'webApplication': '🌐',
            'database': '🗄️',
            'backgroundService': '🔄',
            'mobileApp': '📱',
            'webBrowser': '💻',
            'generic': '📦'
        }
        return icons.get(container_type, '📦')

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
    
    def _get_dependency_tree_styles(self) -> List[str]:
        """Styling for dependency trees with level-based colors"""
        return [
            "    classDef level0 fill:#c8e6c9,stroke:#4caf50,stroke-width:3px",
            "    classDef level1 fill:#dcedc8,stroke:#8bc34a,stroke-width:2px",
            "    classDef level2 fill:#f0f4c3,stroke:#cddc39,stroke-width:2px", 
            "    classDef level3 fill:#fff8e1,stroke:#ffc107,stroke-width:1px",
            "    classDef level4 fill:#fce4ec,stroke:#e91e63,stroke-width:1px"
        ]

    def _get_c4_component_styles(self) -> List[str]:
        """Styling for C4 component diagrams"""
        return [
            "    classDef service fill:#fff3e0,stroke:#ff9800,stroke-width:3px",
            "    classDef datastore fill:#e3f2fd,stroke:#2196f3,stroke-width:3px",
            "    classDef utility fill:#fce4ec,stroke:#e91e63,stroke-width:2px",
            "    classDef configuration fill:#f3e5f5,stroke:#9c27b0,stroke-width:2px",
            "    classDef application fill:#e8f5e8,stroke:#4caf50,stroke-width:3px"
        ]

    def _get_c4_container_styles(self) -> List[str]:
        """Styling for C4 container diagrams"""
        return [
            "    classDef webApplicationContainer fill:#e8f5e8,stroke:#4caf50,stroke-width:4px",
            "    classDef databaseContainer fill:#e3f2fd,stroke:#2196f3,stroke-width:4px",
            "    classDef backgroundServiceContainer fill:#fff3e0,stroke:#ff9800,stroke-width:4px",
            "    classDef mobileAppContainer fill:#fce4ec,stroke:#e91e63,stroke-width:4px",
            "    classDef webBrowserContainer fill:#e1f5fe,stroke:#0288d1,stroke-width:4px",
            "    classDef genericContainer fill:#eceff1,stroke:#607d8b,stroke-width:3px"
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