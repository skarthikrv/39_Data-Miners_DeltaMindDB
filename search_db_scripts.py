#!/usr/bin/env python3
"""
Database Script Search Tool
Searches for table inserts, column alterations, and other DDL operations
in the Database directory.
"""

import os
import re
import sys
from pathlib import Path
from typing import List, Tuple, Dict
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache
import threading


def _search_file_worker(file_path: Path, patterns: List[re.Pattern], search_term: str) -> List[Dict]:
    """
    Worker function for parallel file searching.
    Must be at module level for pickling in multiprocessing.
    """
    results = []
    seen_matches = set()  # Use set for O(1) duplicate checking

    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()

        # First pass: Line-by-line search
        for line_num, line in enumerate(lines, 1):
            for pattern in patterns:
                if pattern.search(line):
                    # Create unique key for duplicate detection
                    match_key = (str(file_path), line_num, line.strip())

                    if match_key not in seen_matches:
                        seen_matches.add(match_key)
                        results.append({
                            'file': str(file_path),
                            'line_number': line_num,
                            'line_content': line.strip(),
                            'pattern': pattern.pattern
                        })

        # Second pass: Multi-line statement detection
        multiline_results = _search_multiline_statements_worker(file_path, lines, search_term, seen_matches)
        results.extend(multiline_results)

    except Exception as e:
        # Return empty list on error (will be handled by caller)
        pass

    return results


def _search_multiline_statements_worker(file_path: Path, lines: List[str], search_term: str, seen_matches: set) -> List[Dict]:
    """
    Search for column names in multi-line INSERT/UPDATE statements.
    Worker version for parallel processing.
    """
    results = []
    term = re.escape(search_term)

    # Track if we're inside an INSERT or UPDATE statement
    in_insert = False
    in_update = False
    statement_start_line = 0
    statement_lines = []

    insert_start = re.compile(r'\bINSERT\s+INTO\s+\w+', re.IGNORECASE)
    update_start = re.compile(r'\bUPDATE\s+\w+', re.IGNORECASE)

    for line_num, line in enumerate(lines, 1):
        # Check if starting a new INSERT statement
        if insert_start.search(line):
            in_insert = True
            in_update = False
            statement_start_line = line_num
            statement_lines = [line]
        # Check if starting a new UPDATE statement
        elif update_start.search(line):
            in_update = True
            in_insert = False
            statement_start_line = line_num
            statement_lines = [line]
        elif in_insert or in_update:
            statement_lines.append(line)

            # Check if statement ends (semicolon)
            if ';' in line:
                # Join the statement and search for the column name
                full_statement = ' '.join(statement_lines)

                # Check if the column appears in this statement
                if re.search(rf'\b{term}\b', full_statement, re.IGNORECASE):
                    # Find which line contains the column name
                    for i, stmt_line in enumerate(statement_lines):
                        if re.search(rf'\b{term}\b', stmt_line, re.IGNORECASE):
                            actual_line_num = statement_start_line + i
                            context = "INSERT" if in_insert else "UPDATE"
                            line_content = f"{stmt_line.strip()} [{context} statement from line {statement_start_line}]"

                            # Check if not already recorded using set
                            match_key = (str(file_path), actual_line_num, stmt_line.strip())

                            if match_key not in seen_matches:
                                seen_matches.add(match_key)
                                results.append({
                                    'file': str(file_path),
                                    'line_number': actual_line_num,
                                    'line_content': line_content,
                                    'pattern': f'Multi-line {context} statement'
                                })

                # Reset state
                in_insert = False
                in_update = False
                statement_lines = []

    return results


class DatabaseScriptSearcher:
    def __init__(self, base_path: str):
        self.base_path = Path(base_path)
        self.results: List[Dict] = []
        self._file_cache = None
        self._cache_lock = threading.Lock()
        self.progress_callback = None

    def _get_file_list(self, folder_filter: str = None) -> List[Path]:
        """Get list of SQL/DDL files, with caching for performance"""
        cache_key = folder_filter or "all"

        with self._cache_lock:
            if self._file_cache is None:
                self._file_cache = {}

            if cache_key not in self._file_cache:
                if folder_filter:
                    search_path = self.base_path / folder_filter
                    if not search_path.exists():
                        return []
                    sql_files = list(search_path.rglob("*.sql")) + list(search_path.rglob("*.ddl"))
                else:
                    sql_files = list(self.base_path.rglob("*.sql")) + list(self.base_path.rglob("*.ddl"))

                self._file_cache[cache_key] = sql_files

            return self._file_cache[cache_key]

    def search_patterns(self, search_term: str, search_type: str, folder_filter: str = None, use_parallel: bool = True) -> List[Dict]:
        """
        Search for specific patterns in SQL/DDL files

        Args:
            search_term: The table name, column name, or text to search for
            search_type: Type of search (table, column, insert, alter, usage, literal, all)
            folder_filter: Optional folder path to limit search (e.g., "10_procedures", "20_packages")
            use_parallel: Use parallel processing for faster searches (default: True)
        """
        self.results = []
        patterns = self._build_search_patterns(search_term, search_type)

        # Get file list (cached)
        sql_files = self._get_file_list(folder_filter)

        if not sql_files:
            if folder_filter:
                print(f"Warning: Folder '{folder_filter}' not found in {self.base_path}")
            return self.results

        if folder_filter:
            print(f"\nSearching {len(sql_files)} files in '{folder_filter}' for '{search_term}' (type: {search_type})...")
        else:
            print(f"\nSearching {len(sql_files)} files for '{search_term}' (type: {search_type})...")

        print("-" * 80)

        # Use parallel processing for large file sets
        if use_parallel and len(sql_files) > 10:
            self._search_parallel(sql_files, patterns, search_term)
        else:
            # Sequential search for small file sets
            for file_path in sql_files:
                self._search_file(file_path, patterns, search_term)

        return self.results

    def _build_search_patterns(self, search_term: str, search_type: str) -> List[re.Pattern]:
        """Build regex patterns based on search type"""
        patterns = []
        term = re.escape(search_term)

        # Also create a pattern that matches with optional schema prefix and quotes
        # This allows searching for "P2K_PR_VENDORS" to match "P2K"."P2K_PR_VENDORS"
        term_with_schema = rf'(?:"?\w+"?\.)?"{re.escape(search_term)}"?|{term}'

        if search_type in ['table', 'all']:
            # CREATE TABLE (with or without schema)
            patterns.append(re.compile(rf'\bCREATE\s+TABLE\s+(?:{term_with_schema})', re.IGNORECASE))
            # INSERT INTO table (with or without schema)
            patterns.append(re.compile(rf'\bINSERT\s+INTO\s+(?:{term_with_schema})', re.IGNORECASE))
            # DROP TABLE (with or without schema)
            patterns.append(re.compile(rf'\bDROP\s+TABLE\s+(?:{term_with_schema})', re.IGNORECASE))
            # ALTER TABLE (with or without schema)
            patterns.append(re.compile(rf'\bALTER\s+TABLE\s+(?:{term_with_schema})', re.IGNORECASE))
            # UPDATE table (with or without schema)
            patterns.append(re.compile(rf'\bUPDATE\s+(?:{term_with_schema})', re.IGNORECASE))
            # DELETE FROM table (with or without schema)
            patterns.append(re.compile(rf'\bDELETE\s+FROM\s+(?:{term_with_schema})', re.IGNORECASE))

        if search_type in ['column', 'all']:
            # ADD COLUMN
            patterns.append(re.compile(rf'\bADD\s+COLUMN\s+{term}\b', re.IGNORECASE))
            patterns.append(re.compile(rf'\bADD\s+{term}\s+\w+', re.IGNORECASE))
            # DROP COLUMN
            patterns.append(re.compile(rf'\bDROP\s+COLUMN\s+{term}\b', re.IGNORECASE))
            # MODIFY COLUMN
            patterns.append(re.compile(rf'\bMODIFY\s+COLUMN\s+{term}\b', re.IGNORECASE))
            patterns.append(re.compile(rf'\bMODIFY\s+{term}\s+\w+', re.IGNORECASE))
            # ALTER COLUMN
            patterns.append(re.compile(rf'\bALTER\s+COLUMN\s+{term}\b', re.IGNORECASE))
            # Column in CREATE TABLE
            patterns.append(re.compile(rf'\b{term}\s+\w+.*,', re.IGNORECASE))
            # Column in UPDATE SET clause
            patterns.append(re.compile(rf'\bSET\s+{term}\s*=', re.IGNORECASE))
            patterns.append(re.compile(rf',\s*{term}\s*=', re.IGNORECASE))
            # Column in INSERT column list (parentheses context)
            patterns.append(re.compile(rf'\(\s*{term}\s*[,\)]', re.IGNORECASE))
            patterns.append(re.compile(rf',\s*{term}\s*[,\)]', re.IGNORECASE))

        if search_type in ['insert', 'all']:
            # INSERT statements
            patterns.append(re.compile(rf'\bINSERT\s+INTO\s+\w+.*{term}', re.IGNORECASE))

        if search_type in ['alter', 'all']:
            # ALTER TABLE statements
            patterns.append(re.compile(rf'\bALTER\s+TABLE\s+.*{term}', re.IGNORECASE))

        if search_type in ['usage', 'all']:
            # Table usage patterns (for finding all references in procedures/packages)
            # FROM clause
            patterns.append(re.compile(rf'\bFROM\s+(?:{term_with_schema})', re.IGNORECASE))
            # JOIN clauses
            patterns.append(re.compile(rf'\bJOIN\s+(?:{term_with_schema})', re.IGNORECASE))
            patterns.append(re.compile(rf'\bINNER\s+JOIN\s+(?:{term_with_schema})', re.IGNORECASE))
            patterns.append(re.compile(rf'\bLEFT\s+(?:OUTER\s+)?JOIN\s+(?:{term_with_schema})', re.IGNORECASE))
            patterns.append(re.compile(rf'\bRIGHT\s+(?:OUTER\s+)?JOIN\s+(?:{term_with_schema})', re.IGNORECASE))
            patterns.append(re.compile(rf'\bFULL\s+(?:OUTER\s+)?JOIN\s+(?:{term_with_schema})', re.IGNORECASE))
            patterns.append(re.compile(rf'\bCROSS\s+JOIN\s+(?:{term_with_schema})', re.IGNORECASE))
            # Subqueries and inline views
            patterns.append(re.compile(rf'\(\s*SELECT\s+.*\bFROM\s+(?:{term_with_schema})', re.IGNORECASE))

        # For 'literal' search type, just search for the text anywhere
        if search_type == 'literal':
            patterns.append(re.compile(rf'{term}', re.IGNORECASE))

        # For 'all' search type, also include a generic pattern to catch literals, conditionals, etc.
        if search_type == 'all':
            patterns.append(re.compile(rf'{term}', re.IGNORECASE))

        # If no specific type, search for the term anywhere
        if not patterns:
            patterns.append(re.compile(rf'{term}', re.IGNORECASE))

        return patterns

    def _search_parallel(self, file_paths: List[Path], patterns: List[re.Pattern], search_term: str):
        """Search files in parallel using multiple processes"""
        # Use number of CPU cores for optimal performance
        max_workers = min(os.cpu_count() or 4, len(file_paths))

        # Track progress
        completed = 0
        total = len(file_paths)

        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            # Submit all file search tasks
            future_to_file = {
                executor.submit(_search_file_worker, file_path, patterns, search_term): file_path
                for file_path in file_paths
            }

            # Collect results as they complete
            for future in as_completed(future_to_file):
                completed += 1
                if completed % 100 == 0 or completed == total:
                    print(f"Progress: {completed}/{total} files processed", end='\r')

                try:
                    file_results = future.result()
                    if file_results:
                        self.results.extend(file_results)
                except Exception as e:
                    file_path = future_to_file[future]
                    print(f"\nError processing {file_path}: {e}")

        print()  # New line after progress

    def _search_file(self, file_path: Path, patterns: List[re.Pattern], search_term: str):
        """Search a single file for patterns"""
        try:
            results = _search_file_worker(file_path, patterns, search_term)
            if results:
                self.results.extend(results)
        except Exception as e:
            print(f"Error reading {file_path}: {e}")

    def display_results(self):
        """Display search results in a formatted way"""
        if not self.results:
            print("\nNo matches found.")
            return

        print(f"\nFound {len(self.results)} matches:\n")

        current_file = None
        for result in self.results:
            file_path = result['file']

            # Print file header when it changes
            if file_path != current_file:
                current_file = file_path
                print(f"\n{'=' * 80}")
                print(f"File: {file_path}")
                print(f"{'=' * 80}")

            print(f"  Line {result['line_number']:5d}: {result['line_content']}")

    def export_results(self, output_file: str):
        """Export results to a file"""
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(f"Database Script Search Results\n")
            f.write(f"{'=' * 80}\n\n")

            current_file = None
            for result in self.results:
                if result['file'] != current_file:
                    current_file = result['file']
                    f.write(f"\n{'=' * 80}\n")
                    f.write(f"File: {current_file}\n")
                    f.write(f"{'=' * 80}\n")

                f.write(f"Line {result['line_number']:5d}: {result['line_content']}\n")

        print(f"\nResults exported to: {output_file}")


def interactive_mode():
    """Run the tool in interactive mode"""
    # Get the directory where this script is located (project root)
    project_root = os.path.dirname(os.path.abspath(__file__))
    # Look for a Database folder in the project root
    base_path = os.path.join(project_root, "Database")

    # If Database folder doesn't exist, use project root
    if not os.path.exists(base_path):
        base_path = project_root

    print("=" * 80)
    print("Database Script Search Tool")
    print("=" * 80)
    print(f"Searching in: {base_path}\n")

    searcher = DatabaseScriptSearcher(base_path)

    while True:
        print("\nSearch Options:")
        print("1. Search for table operations (INSERT, ALTER, CREATE, DROP, UPDATE, DELETE)")
        print("2. Search for column alterations (ADD COLUMN, DROP COLUMN, MODIFY COLUMN)")
        print("3. Search for INSERT statements")
        print("4. Search for ALTER TABLE statements")
        print("5. Search for table usage (FROM, JOIN in procedures/packages)")
        print("6. Search for literal text (string literals, conditionals, any occurrence)")
        print("7. Search all patterns (structured SQL + literal text)")
        print("8. Exit")

        choice = input("\nSelect search type (1-8): ").strip()

        if choice == '8':
            print("Exiting...")
            break

        search_term = input("Enter the table/column/text to search for: ").strip()

        if not search_term:
            print("Search term cannot be empty!")
            continue

        # Ask for folder filter
        print("\nFolder Filter Options:")
        print("  - Press Enter to search all folders")
        print("  - Enter folder path (e.g., '04_stored_procedures/10_procedures', '04_stored_procedures/20_packages')")
        print("  - Common paths: '01_scripts', '10_procedures', '20_packages', '03_views', '05_triggers'")
        folder_filter = input("Folder filter (leave empty for all): ").strip()
        if not folder_filter:
            folder_filter = None

        # Map choice to search type
        search_type_map = {
            '1': 'table',
            '2': 'column',
            '3': 'insert',
            '4': 'alter',
            '5': 'usage',
            '6': 'literal',
            '7': 'all'
        }

        search_type = search_type_map.get(choice, 'all')

        # Perform search
        searcher.search_patterns(search_term, search_type, folder_filter)
        searcher.display_results()

        # Ask if user wants to export
        if searcher.results:
            export = input("\nExport results to file? (y/n): ").strip().lower()
            if export == 'y':
                output_file = input("Enter output filename (default: search_results.txt): ").strip()
                if not output_file:
                    output_file = "search_results.txt"
                searcher.export_results(output_file)


def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(
        description='Search database scripts for table/column operations'
    )
    parser.add_argument(
        '-s', '--search',
        help='Search term (table name, column name, or text)'
    )
    parser.add_argument(
        '-t', '--type',
        choices=['table', 'column', 'insert', 'alter', 'usage', 'literal', 'all'],
        default='all',
        help='Type of search to perform'
    )
    parser.add_argument(
        '-o', '--output',
        help='Export results to file'
    )
    parser.add_argument(
        '-p', '--path',
        default=None,
        help='Base path to search (default: project root or Database folder if it exists)'
    )
    parser.add_argument(
        '-f', '--folder',
        help='Filter search to specific folder (e.g., "10_procedures", "04_stored_procedures/20_packages")'
    )

    args = parser.parse_args()

    # Determine the base path if not provided
    if args.path is None:
        # Get the directory where this script is located (project root)
        project_root = os.path.dirname(os.path.abspath(__file__))
        # Look for a Database folder in the project root
        search_path = os.path.join(project_root, "Database")
        # If Database folder doesn't exist, use project root
        if not os.path.exists(search_path):
            search_path = project_root
        args.path = search_path

    # If search term provided, run in command-line mode
    if args.search:
        searcher = DatabaseScriptSearcher(args.path)
        searcher.search_patterns(args.search, args.type, args.folder)
        searcher.display_results()

        if args.output:
            searcher.export_results(args.output)
    else:
        # Run in interactive mode
        interactive_mode()


if __name__ == "__main__":
    main()
