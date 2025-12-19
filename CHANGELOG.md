# DeltaMind DB - Changelog

## Version 1.2.0 (December 2024)

### 🎉 New Features

#### 1. Java Code Search
**Search Java source code for database object references**

- **Location:** "Java Usage" buttons on Packages, Procedures, and Functions
- **What it does:** Searches Java files in Bitbucket to find where database objects are called
- **Search scope:** `HLApplication/HLApplication/src/com/highlinecorp/business/`
- **Object types supported:** PROCEDURES, PACKAGES, and FUNCTIONS only (not tables)
- **Branch logic:**
  - STG2/QA1 environments → searches `develop` branch
  - Local/DBO1 environments → searches `develop-highline` branch

**Display includes:**
- Java file path with clickable Bitbucket link
- Class name containing the reference
- Method name where the object is called
- Line number and code snippet
- Full path to the Java file

**How to use:**
1. Navigate to "Database Objects" tab
2. Select a Package, Procedure, or Function
3. Click the "Java Usage" button
4. View all Java references in a modal dialog

**Example output:**
```
File: BusinessLogic.java
Class: EmployeeService
Method: processPayroll
Line 142: CallableStatement cs = conn.prepareCall("{call P2K_PROCEDURES.CALC_PAY(?, ?)}");
```

---

#### 2. Package Bodies Support
**Browse and manage Package Bodies separately**

- **New dropdown option:** "Package Bodies" in DB Object Type selector
- **Features available:**
  - View all package bodies in the database
  - See VALID/INVALID status with color coding
  - View source code (spec + body)
  - View dependencies and dependents
  - Check validation errors for INVALID package bodies
  - Recompile invalid package bodies

**Status filter:**
- All Status (default)
- Valid Only
- Invalid Only

**How to use:**
1. Go to "Database Objects" tab
2. Select "Package Bodies" from dropdown
3. Browse, view code, check dependencies, or recompile as needed

---

#### 3. Manual Search Trigger
**Searches now only trigger when explicitly requested**

- **Previous behavior:** Pressing Enter automatically triggered local repository search
- **New behavior:** Enter key is disabled - searches ONLY start when you click a button
- **Available search buttons:**
  - "Search From Local Repo" - searches local files
  - "Search Legacy" - searches Bitbucket develop-highline branch
  - "Search SaaS" - searches Bitbucket develop branch

**Why this change:**
- Prevents accidental searches when typing
- Gives users full control over when searches execute
- Reduces unintended API calls to Bitbucket

**How to use:**
1. Enter your search term
2. Click the specific search button you want to use
3. Wait for results (no auto-search on Enter)

---

### 🔧 Technical Details

#### Java Search Implementation
- **Module:** `java_code_search.py`
- **API Endpoint:** `/api/db/java-usage/<object_name>`
- **Search patterns:** Detects CallableStatement, prepareCall, CALL/EXECUTE statements, BEGIN...END blocks, and string literals
- **Performance:** Uses ThreadPoolExecutor with 10 parallel workers
- **Method extraction:** Searches backwards up to 50 lines to find containing method
- **Class extraction:** Parses package declaration or uses filename

#### Bitbucket Integration
- **Authentication:** Uses Git credential helper or Windows Credential Manager
- **Connection pooling:** Configured with retry strategy for reliability
- **Rate limiting:** Respects Bitbucket API limits with backoff strategy

#### UI Changes
- **Frontend:** `templates/search.html`
  - Lines 2705-2707: Java Usage button for packages
  - Lines 2738-2740: Java Usage button for procedures
  - Lines 2756-2758: Java Usage button for functions
  - Lines 3881-3916: `viewJavaUsage()` function
  - Lines 3918-3979: `displayJavaUsage()` function
  - Lines 2247-2253: Enter key disabled (commented out)

#### Backend Changes
- **Flask app:** `search_web_app.py`
  - Line 10: Import `java_code_search` module
  - Lines 2487-2569: Java usage API endpoint
  - Lines 1154-1223: Package bodies API endpoint

---

### 🐛 Bug Fixes

#### Java Search Path Correction
- **Issue:** HTTP 404 error when searching Java files
- **Root cause:** Path included repository name (`highline/`) which shouldn't be in API path
- **Fix:** Removed `highline/` prefix from `java_path` configuration
- **Before:** `highline/HLApplication/HLApplication/src/com/highlinecorp/business`
- **After:** `HLApplication/HLApplication/src/com/highlinecorp/business`
- **Impact:** Java search now works correctly without 404 errors

---

### 📝 Configuration

#### No configuration changes required
All new features work with your existing `db_config.json` configuration. The Java search uses the same Bitbucket credentials as the repository search.

---

### 🚀 Performance Improvements

- **Parallel file searching:** Java search uses ThreadPoolExecutor for concurrent file processing
- **Connection pooling:** Reuses HTTP connections to Bitbucket API
- **Retry strategy:** Automatic retry with exponential backoff for failed requests
- **Progress tracking:** Console output shows search progress every 50 files

---

### 📖 Usage Examples

#### Example 1: Find Java Usage of a Package
```
1. Navigate to "Database Objects" tab
2. Select database environment (e.g., "Local DB")
3. Select "Packages" from object type dropdown
4. Find "P2K_PROCEDURES" in the list
5. Click "Java Usage" button
6. View all Java files that call procedures from this package
7. Click file links to view in Bitbucket
```

#### Example 2: Check Package Body Status
```
1. Navigate to "Database Objects" tab
2. Select "Package Bodies" from dropdown
3. Select "Invalid Only" from status filter
4. Review list of invalid package bodies
5. Click package body name to view code
6. Click "Validation" to see compilation errors
7. Click "Recompile All Invalid" to attempt fixes
```

#### Example 3: Manual Search
```
1. Navigate to "Bitbucket Search" tab
2. Enter search term (e.g., "P2K_AM_EMPLOYEES")
3. Select search type and folder if needed
4. Click "Search Legacy" or "Search SaaS" button
5. Wait for results (Enter key will not trigger search)
6. Export results if needed
```

---

### 🔐 Security Notes

- Bitbucket credentials are retrieved from Windows Credential Manager or Git credential helper
- No credentials are stored in code or configuration files
- All API calls use HTTPS
- Session tokens are managed securely

---

### 🎯 Known Limitations

#### Java Search
- Only searches .java files in the business folder
- Only detects PROCEDURES, PACKAGES, and FUNCTIONS (tables not included by design)
- Search time depends on number of files (~1-2 minutes for large repositories)
- Requires valid Bitbucket credentials

#### Package Bodies
- Only shows P2K schema objects
- Recompile requires appropriate database privileges
- Status filter only applies to compilable objects

---

### 💡 Tips & Best Practices

1. **Java Search:**
   - Use for impact analysis before modifying database objects
   - Check both develop and develop-highline branches for complete picture
   - Click Bitbucket links to view full file context

2. **Package Bodies:**
   - Use status filter to focus on invalid objects
   - View validation errors to understand compilation issues
   - Use "Recompile All Invalid" for bulk fixes

3. **Manual Search:**
   - Type your search term first
   - Choose the appropriate search button for your needs
   - Use folder filters to narrow results

---

### 📞 Support

If you encounter any issues with the new features:

1. Check Flask console output for detailed error messages
2. Verify Bitbucket credentials are properly configured
3. Ensure database connection is working
4. Check network connectivity to Bitbucket

For the Java search specifically:
- Verify you have access to the Bitbucket repository
- Check that the repository structure hasn't changed
- Ensure your credentials have read access to the repo

---

### 🔄 Migration Notes

**No migration required** - All changes are backward compatible with existing functionality.

**Flask Server:** Restart required to apply changes
```bash
# Kill existing server
taskkill /F /PID <process_id>

# Start new server
python search_web_app.py
```

Current server is running on: **http://localhost:5001**

---

**Version:** 1.2.0
**Release Date:** December 17, 2024
**Compatibility:** Python 3.8+, Oracle 12c+, Modern browsers
**Dependencies:** Flask, requests, oracledb, keyring (optional)
