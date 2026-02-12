import argparse
import sys
from pathlib import Path
from typing import Optional

from config import Config, DiagramType, OutputFormat
from core.scanner import RepositoryScanner
from core.tree_sitter_parser import TreeSitterParser, create_default_parser
from core.graph_builder import GraphBuilder
from generators.mermaid import MermaidGenerator, save_mermaid_diagram
from parsers.python_parser import PythonParser

def create_parser() -> argparse.ArgumentParser:
    """
    Create command-line argument parser
    Defines all CLI options and their validation
    """
    parser = argparse.ArgumentParser(
        prog='repo-visualizer',
        description='Generate diagrams from code repository structure',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic hierarchy diagram
  repo-visualizer /path/to/repo
  
  # Dependency diagram with custom output
  repo-visualizer /path/to/repo --type dependencies --output deps.mmd
  
  # Class diagram for Python files only  
  repo-visualizer /path/to/repo --type classes --extensions .py
  
  # Limit depth and ignore common directories
  repo-visualizer /path/to/repo --max-depth 3 --ignore node_modules __pycache__
        """
    )
    
    # === REQUIRED ARGUMENTS ===
    parser.add_argument(
        'target_dir',
        type=str,
        help='Path to repository or directory to analyze'
    )
    
    # === DIAGRAM CONFIGURATION ===
    parser.add_argument(
        '--type', '-t',
        choices=[dt.value for dt in DiagramType],
        default=DiagramType.HIERARCHY.value,
        help='Type of diagram to generate (default: hierarchy)'
    )
    
    parser.add_argument(
        '--format', '-f',
        choices=[of.value for of in OutputFormat], 
        default=OutputFormat.MERMAID.value,
        help='Output format (default: mermaid)'
    )
    
    parser.add_argument(
        '--output', '-o',
        type=str,
        help='Output file path (default: stdout)'
    )
    
    # === SCANNING OPTIONS ===
    parser.add_argument(
        '--max-depth',
        type=int,
        default=10,
        help='Maximum directory depth to scan (default: 10)'
    )
    
    parser.add_argument(
        '--ignore',
        nargs='+',
        default=[],
        help='Additional directories to ignore (space-separated)'
    )
    
    parser.add_argument(
        '--extensions',
        nargs='+',
        default=[],
        help='File extensions to process (default: .py .js .ts .go .rs)'
    )
    
    # === DIAGRAM CUSTOMIZATION ===
    parser.add_argument(
        '--no-extensions',
        action='store_true',
        help='Hide file extensions in diagram labels'
    )
    
    parser.add_argument(
        '--no-colors',
        action='store_true', 
        help='Disable color coding by file type'
    )
    
    parser.add_argument(
        '--max-nodes',
        type=int,
        default=100,
        help='Maximum number of nodes in diagram (default: 100)'
    )
    
    parser.add_argument(
        '--no-collapse',
        action='store_true',
        help='Disable collapsing single-child directories'
    )
    
    # === OUTPUT OPTIONS ===
    parser.add_argument(
        '--html',
        action='store_true',
        help='Generate complete HTML file with Mermaid viewer'
    )
    
    parser.add_argument(
        '--stats',
        action='store_true',
        help='Show parsing statistics'
    )
    
    # === DEBUGGING ===
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Enable verbose output'
    )
    
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Parse repository but don\'t generate diagram'
    )
    
    return parser

def validate_args(args) -> None:
    """
    Validate command-line arguments
    Raises SystemExit with error message if validation fails
    """
    # Check target directory exists
    target_path = Path(args.target_dir)
    if not target_path.exists():
        print(f"Error: Directory '{args.target_dir}' does not exist", file=sys.stderr)
        sys.exit(1)
    
    if not target_path.is_dir():
        print(f"Error: '{args.target_dir}' is not a directory", file=sys.stderr)
        sys.exit(1)
    
    # Validate output path if specified
    if args.output:
        output_path = Path(args.output)
        if output_path.exists() and output_path.is_dir():
            print(f"Error: Output path '{args.output}' is a directory", file=sys.stderr)
            sys.exit(1)
            
        # Check parent directory exists
        if not output_path.parent.exists():
            print(f"Error: Output directory '{output_path.parent}' does not exist", file=sys.stderr)
            sys.exit(1)
    
    # Validate extensions format
    if args.extensions:
        for ext in args.extensions:
            if not ext.startswith('.'):
                print(f"Error: File extension '{ext}' should start with '.'", file=sys.stderr)
                sys.exit(1)
    
    # Validate numeric parameters
    if args.max_depth < 1:
        print("Error: max-depth must be at least 1", file=sys.stderr)
        sys.exit(1)
        
    if args.max_nodes < 1:
        print("Error: max-nodes must be at least 1", file=sys.stderr)
        sys.exit(1)

def setup_parser_languages(tree_sitter_parser: TreeSitterParser, verbose: bool = False) -> None:
    """
    Register language parsers with the TreeSitterParser
    Only registers languages that are actually available
    """
    available_languages = []
    
    # Try to register Python parser
    try:
        python_parser = PythonParser()
        tree_sitter_parser.register_language_parser('python', python_parser)
        available_languages.append('python')
        if verbose:
            print("✓ Python parser registered")
    except Exception as e:
        if verbose:
            print(f"⚠ Python parser failed to register: {e}")
    
    # TODO: Register other language parsers as they're implemented
    # try:
    #     javascript_parser = JavaScriptParser()
    #     tree_sitter_parser.register_language_parser('javascript', javascript_parser)
    #     available_languages.append('javascript')
    # except Exception as e:
    #     if verbose:
    #         print(f"⚠ JavaScript parser failed to register: {e}")
    
    if verbose:
        if available_languages:
            print(f"Available languages: {', '.join(available_languages)}")
        else:
            print("⚠ No language parsers available - only filesystem structure will be shown")

def create_config_from_args(args) -> Config:
    """
    Convert parsed command-line arguments to Config object
    Handles type conversions and default value merging
    """
    # Use hardcoded defaults (same as in config.py)
    ignored_dirs = {
        '.git', '.vscode', '__pycache__', 'node_modules', 
        '.pytest_cache', 'venv', '.env', 'dist', 'build'
    }
    if args.ignore:
        ignored_dirs.update(args.ignore)
    
    # Build supported extensions set
    if args.extensions:
        supported_extensions = set(args.extensions)
    else:
        supported_extensions = {
            '.py', '.js', '.ts', '.go', '.rs', '.java', '.cpp', '.h'
        }
    
    return Config.from_args(
        target_dir=args.target_dir,
        max_depth=args.max_depth,
        ignored_dirs=ignored_dirs,
        supported_extensions=supported_extensions,
        diagram_type=args.type,
        output_format=args.format,
        output_file=args.output,
        show_file_extensions=not args.no_extensions,
        color_by_type=not args.no_colors,
        max_nodes=args.max_nodes,
        collapse_single_child=not args.no_collapse
    )

def print_statistics(scan_result, parse_results, graph, verbose: bool = False):
    """
    Print analysis statistics to stderr
    Provides useful feedback about what was processed
    """
    print("\n=== Repository Analysis Statistics ===", file=sys.stderr)
    print(f"Files scanned: {scan_result.total_files}", file=sys.stderr)
    print(f"Files parsed: {len(parse_results)}", file=sys.stderr)
    print(f"Max depth: {scan_result.get_max_depth()}", file=sys.stderr)
    
    if graph:
        print(f"Total classes: {graph.total_classes}", file=sys.stderr)
        print(f"Total functions: {graph.total_functions}", file=sys.stderr)
        print(f"Total imports: {graph.total_imports}", file=sys.stderr)
        print(f"Dependency edges: {len(graph.file_dependencies)}", file=sys.stderr)
        print(f"Inheritance relationships: {len(graph.class_inheritance)}", file=sys.stderr)
    
    if verbose and parse_results:
        print("\n=== Files by Language ===", file=sys.stderr)
        by_language = {}
        for result in parse_results:
            lang = result.language
            if lang not in by_language:
                by_language[lang] = 0
            by_language[lang] += 1
        
        for language, count in sorted(by_language.items()):
            print(f"  {language}: {count} files", file=sys.stderr)

def main():
    """
    Main CLI entry point
    Orchestrates the complete analysis and diagram generation process
    """
    # Parse command line arguments
    parser = create_parser()
    args = parser.parse_args()
    
    # Validate arguments
    validate_args(args)
    
    # Create configuration
    config = create_config_from_args(args)
    
    if args.verbose:
        print(f"Analyzing repository: {config.target_dir}", file=sys.stderr)
        print(f"Diagram type: {config.diagram_type.value}", file=sys.stderr)
        print(f"Output format: {config.output_format.value}", file=sys.stderr)
    
    try:
        # === STEP 1: SCAN FILESYSTEM ===
        if args.verbose:
            print("\n🔍 Scanning filesystem...", file=sys.stderr)
        
        scanner = RepositoryScanner(config)
        scan_result = scanner.scan()
        
        if args.verbose:
            print(f"Found {scan_result.total_files} files", file=sys.stderr)
        
        # === STEP 2: PARSE CODE ===
        parse_results = []
        
        # Only parse if we need code-level information
        if config.diagram_type in [DiagramType.DEPENDENCIES, DiagramType.CLASSES, DiagramType.MODULES]:
            if args.verbose:
                print("\n📝 Parsing source code...", file=sys.stderr)
            
            tree_sitter_parser = create_default_parser(config)
            setup_parser_languages(tree_sitter_parser, args.verbose)
            
            # Get files that can be parsed
            parseable_files = scan_result.get_parseable_files()
            
            if parseable_files:
                parse_results = tree_sitter_parser.parse_files(parseable_files)
                
                if args.verbose:
                    print(f"Successfully parsed {len(parse_results)} files", file=sys.stderr)
            else:
                if args.verbose:
                    print("No parseable files found", file=sys.stderr)
        
        # === STEP 3: BUILD GRAPH ===
        if args.verbose:
            print("\n🕸 Building dependency graph...", file=sys.stderr)
        
        graph_builder = GraphBuilder(config)
        graph = graph_builder.build_graph(scan_result, parse_results)
        
        # === STEP 4: SHOW STATISTICS ===
        if args.stats or args.verbose:
            print_statistics(scan_result, parse_results, graph, args.verbose)
        
        # === STEP 5: GENERATE DIAGRAM ===
        if not args.dry_run:
            if args.verbose:
                print(f"\n🎨 Generating {config.diagram_type.value} diagram...", file=sys.stderr)
            
            if config.output_format == OutputFormat.MERMAID:
                generator = MermaidGenerator(config)
                diagram_content = generator.generate(graph)
                
                # Output diagram
                if config.output_file:
                    save_mermaid_diagram(diagram_content, config.output_file, args.html)
                    print(f"Diagram saved to: {config.output_file}", file=sys.stderr)
                else:
                    # Print to stdout
                    print(diagram_content)
            else:
                print(f"Error: Output format {config.output_format.value} not implemented yet", file=sys.stderr)
                sys.exit(1)
        
        if args.verbose:
            print("\n✅ Analysis complete!", file=sys.stderr)
    
    except KeyboardInterrupt:
        print("\n⏹ Analysis interrupted by user", file=sys.stderr)
        sys.exit(130)
    
    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc(file=sys.stderr)
        sys.exit(1)

def cli_entry_point():
    """
    Entry point for pip-installed command
    Enables 'repo-visualizer' command after installation
    """
    main()

if __name__ == '__main__':
    main()