from typing import Dict, Optional, List
from pathlib import Path
import tree_sitter
from tree_sitter import Language, Parser, Tree, Node

from config import Config
from parsers.base import BaseParser, ParseResult, ParseError
from core.scanner import FileNode

class TreeSitterManager:
    """
    Manages tree-sitter languages and parser instances
    Handles language loading and parser caching
    """
    
    def __init__(self):
        self._languages: Dict[str, Language] = {}
        self._parsers: Dict[str, Parser] = {}
        self._language_parsers: Dict[str, BaseParser] = {}
    
    def register_language(self, language_name: str, language_path: str):
        """
        Register a tree-sitter language grammar
        
        Args:
            language_name: Language identifier (e.g., 'python', 'javascript')
            language_path: Path to compiled tree-sitter language (.so file)
        """
        try:
            language = Language(language_path, language_name)
            self._languages[language_name] = language
            
            # Create parser for this language
            parser = Parser()
            parser.set_language(language)
            self._parsers[language_name] = parser
            
        except Exception as e:
            raise RuntimeError(f"Failed to load tree-sitter language '{language_name}': {e}")
    
    def register_parser(self, language_name: str, parser_instance: BaseParser):
        """
        Register a language-specific parser implementation
        
        Args:
            language_name: Language identifier
            parser_instance: Parser that handles this language
        """
        if language_name not in self._languages:
            raise ValueError(f"Language '{language_name}' not registered. Call register_language() first.")
        
        # Set up bidirectional reference
        parser_instance.set_tree_sitter_parser(self._parsers[language_name])
        self._language_parsers[language_name] = parser_instance
    
    def get_parser(self, language_name: str) -> Optional[BaseParser]:
        """Get the parser for a specific language"""
        return self._language_parsers.get(language_name)
    
    def get_tree_sitter_parser(self, language_name: str) -> Optional[Parser]:
        """Get the raw tree-sitter parser for a language"""
        return self._parsers.get(language_name)
    
    def is_language_supported(self, language_name: str) -> bool:
        """Check if a language is fully supported (grammar + parser)"""
        return language_name in self._language_parsers
    
    def get_supported_languages(self) -> List[str]:
        """Get list of all supported language identifiers"""
        return list(self._language_parsers.keys())

class TreeSitterParser:
    """
    Main parsing coordinator that uses tree-sitter and language-specific parsers
    Orchestrates the parsing process for multiple languages
    """
    
    def __init__(self, config: Config):
        self.config = config
        self.manager = TreeSitterManager()
        self._setup_default_languages()
    
    def _setup_default_languages(self):
        """
        Initialize default language support
        In a real implementation, you'd install tree-sitter languages via pip
        or compile them separately
        """
        # Note: In practice, you'd do something like:
        # pip install tree-sitter-python tree-sitter-javascript tree-sitter-go
        # and then load the compiled grammars
        
        default_languages = {
            'python': 'tree_sitter_python',
            'javascript': 'tree_sitter_javascript', 
            'typescript': 'tree_sitter_typescript',
            'go': 'tree_sitter_go',
            'rust': 'tree_sitter_rust'
        }
        
        for lang_name, module_name in default_languages.items():
            try:
                # This would load the actual grammar in production
                # For now, we'll defer the actual loading until parsers are registered
                pass
            except ImportError:
                # Language not available, skip silently
                pass
    
    def register_language_parser(self, language_name: str, parser_instance: BaseParser, grammar_path: Optional[str] = None):
        """
        Register a complete language support (grammar + parser)
        
        Args:
            language_name: Language identifier
            parser_instance: Parser implementation for this language
            grammar_path: Path to compiled grammar (None for auto-detection)
        """
        # Load tree-sitter grammar
        if grammar_path:
            self.manager.register_language(language_name, grammar_path)
        else:
            # Try to auto-load common grammar locations
            self._auto_load_grammar(language_name)
        
        # Register the parser
        self.manager.register_parser(language_name, parser_instance)
    
    def _auto_load_grammar(self, language_name: str):
        """
        Attempt to automatically load tree-sitter grammar
        Tries common installation locations and package names
        """
        try:
            # Try importing the tree-sitter language package
            if language_name == 'python':
                import tree_sitter_python as grammar
            elif language_name == 'javascript':
                import tree_sitter_javascript as grammar
            elif language_name == 'typescript':
                import tree_sitter_typescript as grammar
            elif language_name == 'go':
                import tree_sitter_go as grammar
            elif language_name == 'rust':
                import tree_sitter_rust as grammar
            else:
                raise ImportError(f"No auto-loader for {language_name}")
            
            # Get the language from the module
            language = grammar.language()
            self.manager._languages[language_name] = language
            
            # Create parser
            parser = Parser()
            parser.set_language(language)
            self.manager._parsers[language_name] = parser
            
        except ImportError:
            raise RuntimeError(f"Could not auto-load grammar for '{language_name}'. "
                             f"Install with: pip install tree-sitter-{language_name}")
    
    def parse_file(self, file_node: FileNode) -> Optional[ParseResult]:
        """
        Parse a single file using the appropriate language parser
        
        Args:
            file_node: File to parse with metadata
            
        Returns:
            ParseResult if successful, None if language not supported
            
        Raises:
            ParseError: If parsing fails critically
        """
        if not file_node.language:
            return None
        
        if not self.manager.is_language_supported(file_node.language):
            return None
        
        try:
            # Read source code
            source_code = file_node.path.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            try:
                # Try with latin-1 as fallback
                source_code = file_node.path.read_text(encoding='latin-1')
            except Exception as e:
                raise ParseError(f"Could not read file: {e}", file_node.path)
        except Exception as e:
            raise ParseError(f"File read error: {e}", file_node.path)
        
        # Get the language-specific parser
        parser = self.manager.get_parser(file_node.language)
        
        # Parse using language-specific logic
        try:
            return parser.parse_file(file_node.path, source_code)
        except Exception as e:
            # Convert any parsing exception to ParseError
            raise ParseError(f"Parser failed: {e}", file_node.path)
    
    def parse_files(self, file_nodes: List[FileNode]) -> List[ParseResult]:
        """
        Parse multiple files, handling errors gracefully
        
        Args:
            file_nodes: List of files to parse
            
        Returns:
            List of successful parse results (failures are logged/skipped)
        """
        results = []
        
        for file_node in file_nodes:
            try:
                result = self.parse_file(file_node)
                if result:
                    results.append(result)
            except ParseError as e:
                # Log error but continue processing other files
                print(f"Warning: {e}")
                continue
        
        return results
    
    def get_parse_statistics(self, file_nodes: List[FileNode]) -> Dict[str, int]:
        """
        Get statistics about parsing support for a list of files
        Useful for reporting and debugging
        """
        stats = {
            'total_files': len(file_nodes),
            'parseable_files': 0,
            'supported_languages': 0,
            'by_language': {}
        }
        
        for file_node in file_nodes:
            if file_node.language:
                stats['parseable_files'] += 1
                
                # Count by language
                lang = file_node.language
                if lang not in stats['by_language']:
                    stats['by_language'][lang] = {
                        'files': 0,
                        'supported': self.manager.is_language_supported(lang)
                    }
                stats['by_language'][lang]['files'] += 1
        
        # Count supported languages
        stats['supported_languages'] = len([
            lang for lang, info in stats['by_language'].items() 
            if info['supported']
        ])
        
        return stats

def create_default_parser(config: Config) -> TreeSitterParser:
    """
    Factory function to create a TreeSitterParser with default language support
    Attempts to register all commonly available languages
    """
    parser = TreeSitterParser(config)
    
    # Try to register common languages
    # In practice, you'd import the specific parser classes here
    try:
        # parser.register_language_parser('python', PythonParser('python'))
        # parser.register_language_parser('javascript', JavaScriptParser('javascript')) 
        # parser.register_language_parser('go', GoParser('go'))
        pass
    except Exception as e:
        # Some languages might not be available, that's OK
        print(f"Warning: Could not register some languages: {e}")
    
    return parser