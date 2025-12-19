#!/usr/bin/env python3
"""
Java Code Search Module
Searches Java source files in Bitbucket repository to find database object references
Only searches for PROCEDURES, PACKAGES, and FUNCTIONS (NOT tables, views, triggers)
"""

import re
import subprocess
import sys
from typing import List, Dict, Optional
import requests
from requests.auth import HTTPBasicAuth
from concurrent.futures import ThreadPoolExecutor, as_completed
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Try to import Windows Credential Manager (for automatic authentication)
try:
    if sys.platform == 'win32':
        import keyring
        KEYRING_AVAILABLE = True
    else:
        KEYRING_AVAILABLE = False
except ImportError:
    KEYRING_AVAILABLE = False


class JavaCodeSearcher:
    """Search Java files in Bitbucket repository for database object references"""

    def __init__(self, username: str = None, password: str = None):
        """
        Initialize Java code searcher

        Args:
            username: Bitbucket username (optional, will try to get from git credentials)
            password: Bitbucket password (optional, will try to get from git credentials)
        """
        self.username = username
        self.password = password
        self.base_url = "https://bitbucket.neogov.com"
        self.api_base = f"{self.base_url}/rest/api/1.0"
        self.project = "HIG"
        self.repo = "highline"
        self.java_path = "HLApplication/HLApplication/src/com/highlinecorp/business"

        # If no credentials provided, try to get from git
        if not self.username or not self.password:
            self._get_credentials_from_git()

        # Create session with connection pooling and retry logic
        self.session = requests.Session()
        self.session.auth = HTTPBasicAuth(self.username, self.password)

        # Configure retry strategy
        retry_strategy = Retry(
            total=3,
            backoff_factor=0.3,
            status_forcelist=[429, 500, 502, 503, 504]
        )
        adapter = HTTPAdapter(
            max_retries=retry_strategy,
            pool_connections=20,
            pool_maxsize=20
        )
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def _get_credentials_from_git(self):
        """
        Try to get credentials from Windows Credential Manager or git credential helper
        This ensures the credentials are retrieved from the current user's system
        """
        # First try Windows Credential Manager (if available)
        if KEYRING_AVAILABLE:
            try:
                # Try common Bitbucket credential targets
                targets = [
                    'bitbucket.neogov.com',
                    'git:https://bitbucket.neogov.com',
                    'LegacyGeneric:target=git:https://bitbucket.neogov.com'
                ]

                for target in targets:
                    try:
                        password = keyring.get_password(target, None)
                        if password:
                            # Try to get username from credential
                            username = keyring.get_password(f"{target}:username", None)
                            if username:
                                self.username = username
                                self.password = password
                                print(f"[OK] Retrieved Bitbucket credentials from Windows Credential Manager")
                                return
                    except Exception:
                        continue
            except Exception as e:
                print(f"[INFO] Could not retrieve credentials from Windows Credential Manager: {e}")

        # Fall back to git credential helper
        try:
            result = subprocess.run(
                ['git', 'credential', 'fill'],
                input=f'protocol=https\nhost=bitbucket.neogov.com\n\n',
                capture_output=True,
                text=True,
                timeout=5
            )

            if result.returncode == 0:
                output = result.stdout
                for line in output.split('\n'):
                    if line.startswith('username='):
                        self.username = line.split('=', 1)[1].strip()
                    elif line.startswith('password='):
                        self.password = line.split('=', 1)[1].strip()

                if self.username and self.password:
                    print(f"[OK] Retrieved Bitbucket credentials from Git credential helper for user: {self.username}")
                    return
        except Exception as e:
            print(f"[WARN] Could not get credentials from git: {e}")

        # If we still don't have credentials, warn the user
        if not self.username or not self.password:
            print(f"[WARN] No Bitbucket credentials found. Please configure git credentials or Windows Credential Manager.")

    def determine_branch(self, db_env: str) -> str:
        """
        Determine which branch to search based on database environment

        Args:
            db_env: Database environment (local, qa1, stg2, dbo1, etc.)

        Returns:
            Branch name to search
        """
        # STG2 and QA1 use develop branch
        if db_env.lower() in ['stg2', 'qa1']:
            return 'develop'
        # Local/DBO1 (Legacy) use develop-highline branch
        else:
            return 'develop-highline'

    def search_object_in_java(
        self,
        object_name: str,
        object_type: str,
        db_env: str
    ) -> List[Dict]:
        """
        Search for database object references in Java code

        Args:
            object_name: Name of the database object (e.g., 'P2K_PROCEDURES')
            object_type: Type of object (PACKAGE, PROCEDURE, FUNCTION)
            db_env: Database environment to determine branch

        Returns:
            List of dictionaries containing Java references with file, class, method, line number
        """
        results = []

        try:
            # Determine branch based on environment
            branch = self.determine_branch(db_env)
            print(f"[JAVA SEARCH] Searching for '{object_name}' ({object_type}) in branch '{branch}'")
            print(f"[JAVA SEARCH] Java path: {self.java_path}")

            # Get all Java files in the business folder
            java_files = self._get_files_in_folder(branch, self.java_path)
            print(f"[JAVA SEARCH] Found {len(java_files)} total files in {self.java_path}")

            # Filter to only .java files
            java_files = [f for f in java_files if f['path'].endswith('.java')]
            print(f"[JAVA SEARCH] Filtering to {len(java_files)} .java files")

            # Search files in parallel using ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=10) as executor:
                # Submit all file search tasks
                future_to_file = {
                    executor.submit(
                        self._search_java_file,
                        f"{self.java_path}/{file_info['path']}",
                        object_name,
                        object_type,
                        branch
                    ): file_info
                    for file_info in java_files
                }

                # Collect results as they complete
                completed = 0
                for future in as_completed(future_to_file):
                    completed += 1
                    if completed % 50 == 0 or completed == len(java_files):
                        print(f"[JAVA SEARCH] Progress: {completed}/{len(java_files)} files searched")

                    try:
                        file_results = future.result()
                        if file_results:
                            results.extend(file_results)
                    except Exception as e:
                        file_info = future_to_file[future]
                        print(f"[WARN] Error searching file {file_info['path']}: {e}")

            print(f"[JAVA SEARCH] Total references found: {len(results)}")

        except Exception as e:
            print(f"[ERROR] Java search failed: {e}")
            import traceback
            traceback.print_exc()

        return results

    def _get_files_in_folder(self, branch: str, folder_path: str, limit: int = 10000) -> List[Dict]:
        """Get all files in a folder using Bitbucket REST API (recursive)"""
        files = []

        try:
            # API endpoint for browsing files
            url = f"{self.api_base}/projects/{self.project}/repos/{self.repo}/files/{folder_path}"

            params = {
                'at': f'refs/heads/{branch}',
                'limit': limit
            }

            response = self.session.get(
                url,
                params=params,
                timeout=30
            )

            if response.status_code == 200:
                data = response.json()

                # Get file paths from response
                if 'values' in data:
                    for file_path in data['values']:
                        files.append({
                            'path': file_path,
                            'name': file_path.split('/')[-1]
                        })

            else:
                print(f"[WARN] Failed to get files: HTTP {response.status_code}")
                print(f"[WARN] Response: {response.text[:200]}")

        except Exception as e:
            print(f"[ERROR] Failed to get files from folder: {e}")

        return files

    def _build_search_patterns(self, object_name: str, object_type: str) -> List[re.Pattern]:
        """
        Build regex patterns to find database object references in Java code
        Only searches for PROCEDURES, PACKAGES, and FUNCTIONS

        Args:
            object_name: Name of the database object
            object_type: Type of object (PACKAGE, PROCEDURE, FUNCTION)

        Returns:
            List of compiled regex patterns
        """
        patterns = []

        # Escape the object name for regex
        escaped_name = re.escape(object_name)

        # Pattern 1: CallableStatement with stored procedure/function call
        # Example: CallableStatement cs = conn.prepareCall("{call P2K_PROCEDURES.MY_PROC(?, ?)}");
        patterns.append(re.compile(
            rf'\{{?\s*call\s+(?:\w+\.)?{escaped_name}(?:\.\w+)?\s*\(.*?\)\s*\}}?',
            re.IGNORECASE
        ))

        # Pattern 2: prepareCall with package.procedure
        # Example: connection.prepareCall("call P2K_PROCEDURES.MY_PROC")
        patterns.append(re.compile(
            rf'prepareCall\s*\(\s*["\'].*?{escaped_name}',
            re.IGNORECASE
        ))

        # Pattern 3: Direct SQL string with CALL or EXECUTE
        # Example: "CALL P2K_PROCEDURES.MY_PROC(?)"
        patterns.append(re.compile(
            rf'(?:CALL|EXECUTE)\s+(?:\w+\.)?{escaped_name}',
            re.IGNORECASE
        ))

        # Pattern 4: SQL string with BEGIN...END block
        # Example: "BEGIN P2K_PROCEDURES.MY_PROC(?); END;"
        patterns.append(re.compile(
            rf'BEGIN\s+(?:\w+\.)?{escaped_name}',
            re.IGNORECASE
        ))

        # Pattern 5: Package.procedure reference in SQL
        # Example: "SELECT P2K_FUNCTIONS.GET_VALUE(?) FROM DUAL"
        if object_type in ['PACKAGE', 'FUNCTION']:
            patterns.append(re.compile(
                rf'(?:\w+\.)?{escaped_name}(?:\.\w+)?\s*\(',
                re.IGNORECASE
            ))

        # Pattern 6: Literal string reference (case-insensitive)
        # Example: String procName = "P2K_PROCEDURES";
        patterns.append(re.compile(
            rf'["\'].*?{escaped_name}.*?["\']',
            re.IGNORECASE
        ))

        return patterns

    def _extract_class_name(self, file_path: str, file_lines: List[Dict]) -> Optional[str]:
        """
        Extract Java class name from file content

        Args:
            file_path: Path to the Java file
            file_lines: List of line dictionaries from Bitbucket API

        Returns:
            Class name or None
        """
        # Try to find class declaration
        for line_info in file_lines:
            line_text = line_info.get('text', '')
            # Look for: public class ClassName or class ClassName
            match = re.search(r'(?:public\s+)?class\s+(\w+)', line_text)
            if match:
                return match.group(1)

        # Fallback: extract from file path
        # Example: com/highlinecorp/business/MyClass.java -> MyClass
        file_name = file_path.split('/')[-1]
        if file_name.endswith('.java'):
            return file_name[:-5]  # Remove .java extension

        return None

    def _extract_method_name(self, file_lines: List[Dict], match_line_number: int) -> Optional[str]:
        """
        Extract method name that contains the matched line
        Searches backwards from the match line to find the method declaration

        Args:
            file_lines: List of line dictionaries from Bitbucket API
            match_line_number: Line number where the match was found

        Returns:
            Method name or None
        """
        # Search backwards from the match line to find method declaration
        for i in range(len(file_lines) - 1, -1, -1):
            line_info = file_lines[i]
            line_num = line_info.get('line', 0)

            # Stop if we've gone past the match line
            if line_num > match_line_number:
                continue

            # Stop if we reach the match line and still haven't found a method
            if line_num < match_line_number - 50:  # Don't search too far back
                break

            line_text = line_info.get('text', '')

            # Look for method declaration patterns
            # Example: public void myMethod(...), private String getStuff()
            method_match = re.search(
                r'(?:public|private|protected|static|\s)+[\w\<\>\[\]]+\s+(\w+)\s*\([^)]*\)\s*(?:throws\s+[\w\s,]+)?\s*\{?',
                line_text
            )
            if method_match and line_num <= match_line_number:
                return method_match.group(1)

        return None

    def _search_java_file(
        self,
        file_path: str,
        object_name: str,
        object_type: str,
        branch: str
    ) -> List[Dict]:
        """
        Search for object references in a single Java file

        Args:
            file_path: Full path to the Java file
            object_name: Name of the database object
            object_type: Type of object
            branch: Branch to search in

        Returns:
            List of dictionaries with file, class, method, line number, and code
        """
        results = []

        try:
            # Get file content
            url = f"{self.api_base}/projects/{self.project}/repos/{self.repo}/browse/{file_path}"

            params = {
                'at': f'refs/heads/{branch}',
                'limit': 10000  # Get full file
            }

            response = self.session.get(
                url,
                params=params,
                timeout=30
            )

            if response.status_code == 200:
                data = response.json()

                if 'lines' in data:
                    lines = data['lines']

                    # Extract class name from file
                    class_name = self._extract_class_name(file_path, lines)

                    # Build search patterns
                    search_patterns = self._build_search_patterns(object_name, object_type)

                    # Create a list of line dictionaries with correct line numbers for method extraction
                    lines_with_numbers = []
                    for line_index, line_info in enumerate(lines, start=1):
                        lines_with_numbers.append({
                            'line': line_index,
                            'text': line_info.get('text', '')
                        })

                    # Search each line with correct line numbers
                    for line_index, line_info in enumerate(lines, start=1):
                        line_text = line_info.get('text', '')

                        # Check if any pattern matches
                        for pattern in search_patterns:
                            if pattern.search(line_text):
                                # Extract method name using the lines with correct line numbers
                                method_name = self._extract_method_name(lines_with_numbers, line_index)

                                # Build file URL with correct line number
                                file_url = f"{self.base_url}/projects/{self.project}/repos/{self.repo}/browse/{file_path}?at=refs/heads/{branch}#L{line_index}"

                                results.append({
                                    'file': file_path,
                                    'file_url': file_url,
                                    'class_name': class_name or 'Unknown',
                                    'method_name': method_name or 'Unknown',
                                    'line_number': line_index,
                                    'line_content': line_text.strip(),
                                    'branch': branch
                                })
                                break  # Only add each line once

        except Exception as e:
            # Silently skip files that can't be read
            pass

        return results

    def close(self):
        """Close the session"""
        if hasattr(self, 'session'):
            self.session.close()

    def __enter__(self):
        """Context manager entry"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.close()


def search_java_code_sync(
    object_name: str,
    object_type: str,
    db_env: str,
    username: str = None,
    password: str = None
) -> List[Dict]:
    """
    Synchronous wrapper for Java code search

    Args:
        object_name: Name of the database object
        object_type: Type of object (PACKAGE, PROCEDURE, FUNCTION)
        db_env: Database environment (determines branch)
        username: Bitbucket username (optional)
        password: Bitbucket password (optional)

    Returns:
        List of Java references
    """
    with JavaCodeSearcher(username, password) as searcher:
        return searcher.search_object_in_java(object_name, object_type, db_env)


if __name__ == "__main__":
    # Test the searcher
    results = search_java_code_sync("P2K_PROCEDURES", "PACKAGE", "local")
    print(f"\nFound {len(results)} Java references:")
    for result in results:
        print(f"  {result['file']} - {result['class_name']}.{result['method_name']} (line {result['line_number']})")
