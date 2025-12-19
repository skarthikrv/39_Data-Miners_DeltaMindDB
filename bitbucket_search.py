#!/usr/bin/env python3
"""
Bitbucket Search Module
Uses Bitbucket REST API to search files directly in Bitbucket repository
"""

import re
import subprocess
import sys
from typing import List, Dict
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


class BitbucketSearcher:
    """Search files in Bitbucket repository using REST API"""

    def __init__(self, username: str = None, password: str = None):
        """
        Initialize Bitbucket searcher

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

    def search_in_branch(
        self,
        search_term: str,
        branch: str,
        folder_path: str = "Database",
        search_type: str = "all"
    ) -> List[Dict]:
        """
        Search for a term in Bitbucket repository using REST API

        Args:
            search_term: The term to search for
            branch: The branch to search in (e.g., 'develop', 'develop-highline')
            folder_path: The folder path to search in (default: 'Database')
            search_type: Type of search (table, column, all, etc.)

        Returns:
            List of dictionaries containing search results
        """
        results = []

        try:
            print(f"[BITBUCKET SEARCH] Searching for '{search_term}' in branch '{branch}'")
            print(f"[BITBUCKET SEARCH] Folder: {folder_path}")

            # First, get all files in the Database folder
            files = self._get_files_in_folder(branch, folder_path)
            print(f"[BITBUCKET SEARCH] Found {len(files)} files in {folder_path}")

            # Filter to only SQL and DDL files
            sql_files = [f for f in files if f['path'].endswith('.sql') or f['path'].endswith('.ddl')]
            print(f"[BITBUCKET SEARCH] Filtering to {len(sql_files)} SQL/DDL files")

            # Search files in parallel using ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=10) as executor:
                # Submit all file search tasks
                # NOTE: file_info['path'] is relative to folder_path, so we need to construct full path
                future_to_file = {
                    executor.submit(self._search_file_content, f"{folder_path}/{file_info['path']}", search_term, branch, search_type): file_info
                    for file_info in sql_files
                }

                # Collect results as they complete
                completed = 0
                for future in as_completed(future_to_file):
                    completed += 1
                    if completed % 50 == 0 or completed == len(sql_files):
                        print(f"[BITBUCKET SEARCH] Progress: {completed}/{len(sql_files)} files searched")

                    try:
                        content_results = future.result()
                        if content_results:
                            results.extend(content_results)
                    except Exception as e:
                        file_info = future_to_file[future]
                        print(f"[WARN] Error searching file {file_info['path']}: {e}")

            print(f"[BITBUCKET SEARCH] Total matches found: {len(results)}")

        except Exception as e:
            print(f"[ERROR] Bitbucket API search failed: {e}")
            import traceback
            traceback.print_exc()

        return results

    def _get_files_in_folder(self, branch: str, folder_path: str, limit: int = 10000) -> List[Dict]:
        """Get all files in a folder using Bitbucket REST API"""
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

    def _build_search_patterns(self, search_term: str, search_type: str) -> List[re.Pattern]:
        """Build regex patterns based on search type - same logic as local search"""
        patterns = []
        term = re.escape(search_term)

        # Also create a pattern that matches with optional schema prefix and quotes
        term_with_schema = rf'(?:"?\w+"?\.)?\"{re.escape(search_term)}\"?|{term}'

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

    def _get_file_commit_info(self, file_path: str, branch: str) -> Dict:
        """
        Get the last commit info for a file including author and PR (optimized)
        Uses Bitbucket API to find PRs associated with the commit
        """
        try:
            # Get the last commit for this file
            commits_url = f"{self.api_base}/projects/{self.project}/repos/{self.repo}/commits"
            params = {
                'path': file_path,
                'limit': 1,
                'until': branch
            }

            response = self.session.get(commits_url, params=params, timeout=5)

            if response.status_code == 200:
                commits_data = response.json()
                commits = commits_data.get('values', [])

                if commits:
                    latest_commit = commits[0]
                    commit_hash = latest_commit.get('id')
                    author_info = latest_commit.get('author', {})
                    commit_message = latest_commit.get('message', '')

                    # First, try to find PR using Bitbucket API
                    pr_number = self._get_pr_from_commit(commit_hash)

                    # If API lookup fails, fall back to parsing commit message
                    if not pr_number:
                        pr_patterns = [
                            r'[Pp]ull [Rr]equest #(\d+)',
                            r'PR[- ]#?(\d+)',
                            r'\(#(\d+)\)',
                            r'[Mm]erge.*#(\d+)'
                        ]

                        for pattern in pr_patterns:
                            match = re.search(pattern, commit_message)
                            if match:
                                pr_number = int(match.group(1))
                                print(f"[PR INFO] Found PR #{pr_number} from commit message for {file_path}")
                                break

                    if not pr_number:
                        print(f"[PR INFO] No PR number found for commit {commit_hash[:8]} in {file_path}")

                    return {
                        'modified_by': author_info.get('displayName', author_info.get('name', 'Unknown')),
                        'pr_number': pr_number
                    }

        except Exception as e:
            print(f"[WARN] Could not get commit info for {file_path}: {e}")

        return {'modified_by': None, 'pr_number': None}

    def _get_pr_from_commit(self, commit_hash: str) -> int:
        """
        Find the PR number associated with a commit using Bitbucket API

        Args:
            commit_hash: The commit hash to look up

        Returns:
            PR number if found, None otherwise
        """
        try:
            # Bitbucket API endpoint to get PRs for a commit
            pr_url = f"{self.api_base}/projects/{self.project}/repos/{self.repo}/commits/{commit_hash}/pull-requests"

            response = self.session.get(pr_url, timeout=5)

            if response.status_code == 200:
                pr_data = response.json()
                prs = pr_data.get('values', [])

                if prs:
                    # Filter for MERGED PRs first (most relevant)
                    merged_prs = [pr for pr in prs if pr.get('state') == 'MERGED']

                    if merged_prs:
                        # Sort by updated date (most recent first) and take the first
                        merged_prs.sort(key=lambda x: x.get('updatedDate', 0), reverse=True)
                        pr_number = merged_prs[0].get('id')
                        print(f"[PR INFO] Found merged PR #{pr_number} via API for commit {commit_hash[:8]}")
                        return pr_number
                    else:
                        # No merged PRs, just take the first one
                        pr_number = prs[0].get('id')
                        pr_state = prs[0].get('state', 'UNKNOWN')
                        print(f"[PR INFO] Found PR #{pr_number} (state: {pr_state}) via API for commit {commit_hash[:8]}")
                        return pr_number
            elif response.status_code == 404:
                # Endpoint might not exist or commit has no PRs
                pass
            else:
                print(f"[WARN] PR lookup returned status {response.status_code} for commit {commit_hash[:8]}")

        except Exception as e:
            print(f"[WARN] Could not lookup PR for commit {commit_hash[:8]}: {e}")

        return None

    def _search_file_content(self, file_path: str, search_term: str, branch: str, search_type: str = 'all') -> List[Dict]:
        """Search for term in file content using appropriate patterns based on search type"""
        results = []

        try:
            # Get file content
            url = f"{self.api_base}/projects/{self.project}/repos/{self.repo}/browse/{file_path}"

            params = {
                'at': f'refs/heads/{branch}',
                'limit': 10000  # Increase limit to get full file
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

                    # Build search patterns based on search type
                    search_patterns = self._build_search_patterns(search_term, search_type)

                    # Get commit info once per file (includes modified user and PR)
                    commit_info = self._get_file_commit_info(file_path, branch)

                    # Enumerate lines to get correct line numbers (1-based)
                    for line_index, line_info in enumerate(lines, start=1):
                        line_text = line_info.get('text', '')

                        # Check if any pattern matches
                        for pattern in search_patterns:
                            if pattern.search(line_text):
                                # Use line_index for correct line number
                                file_url = f"{self.base_url}/projects/{self.project}/repos/{self.repo}/browse/{file_path}?at=refs/heads/{branch}#L{line_index}"

                                # Build PR URL if we have a PR number
                                pr_url = None
                                if commit_info['pr_number']:
                                    pr_url = f"{self.base_url}/projects/{self.project}/repos/{self.repo}/pull-requests/{commit_info['pr_number']}"

                                results.append({
                                    'file': file_path,
                                    'file_url': file_url,
                                    'line_number': line_index,
                                    'line_content': line_text.strip(),
                                    'branch': branch,
                                    'modified_by': commit_info['modified_by'],
                                    'pr_number': commit_info['pr_number'],
                                    'pr_url': pr_url
                                })
                                break  # Only add each line once

        except Exception as e:
            print(f"[WARN] Error searching file {file_path}: {e}")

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


def search_bitbucket_sync(
    search_term: str,
    branch: str,
    folder_path: str = "Database",
    search_type: str = "all",
    username: str = None,
    password: str = None
) -> List[Dict]:
    """
    Synchronous wrapper for Bitbucket search using REST API

    Args:
        search_term: The term to search for
        branch: The branch to search in
        folder_path: The folder path to search in
        search_type: Type of search
        username: Bitbucket username (optional)
        password: Bitbucket password (optional)

    Returns:
        List of search results
    """
    with BitbucketSearcher(username, password) as searcher:
        return searcher.search_in_branch(search_term, branch, folder_path, search_type)


if __name__ == "__main__":
    # Test the searcher
    results = search_bitbucket_sync("P2K_PR_VENDORS", "develop-highline", "Database")
    print(f"\nFound {len(results)} results:")
    for result in results:
        print(f"  {result['file']} (line {result['line_number']}): {result['line_content'][:100]}")
