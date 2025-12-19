# DeltaMind DB - Quick Reference Guide

## 🆕 New Features (v1.2.0)

### Java Usage Search
**Find where database objects are used in Java code**

**Location:** Database Objects tab → Click "Java Usage" button on Packages, Procedures, or Functions

**Quick Steps:**
1. Navigate to "Database Objects" tab
2. Select your database environment
3. Find a Package, Procedure, or Function
4. Click "Java Usage" button
5. View all Java references with file links

**What you'll see:**
- Java file name and path
- Class name
- Method name where object is called
- Line number and code snippet
- Direct link to view file in Bitbucket

**Example:**
```
File: EmployeeService.java
Class: EmployeeService
Method: calculatePayroll
Line 235: cs = conn.prepareCall("{call P2K_PROCEDURES.CALC_PAY(?, ?)}");
```

**Branch mapping:**
- QA1/STG2 → searches `develop` branch
- Local/DBO1 → searches `develop-highline` branch

---

### Package Bodies
**Browse and manage package bodies separately**

**Location:** Database Objects tab → Select "Package Bodies" from dropdown

**Quick Steps:**
1. Go to "Database Objects" tab
2. Select "Package Bodies" from object type dropdown
3. Filter by status (All/Valid/Invalid)
4. Click package body name to view code
5. Use buttons: View Code, Dependencies, Dependents, Validation Errors

**Features:**
- View both spec and body code
- Check compilation status (VALID/INVALID)
- View validation errors with smart suggestions
- Recompile invalid package bodies
- See dependencies and dependents

**Status filtering:**
- All Status - shows everything
- Valid Only - shows compilable packages
- Invalid Only - shows packages with errors

---

### Manual Search Trigger
**Control when searches execute**

**Previous:** Pressing Enter automatically triggered search
**Now:** Must click a search button to execute

**Available buttons:**
- **"Search From Local Repo"** - searches your local files
- **"Search Legacy"** - searches Bitbucket develop-highline branch
- **"Search SaaS"** - searches Bitbucket develop branch

**Why:** Prevents accidental searches, gives you control

---

## Common Tasks

### Task 1: Check where a stored procedure is called in Java
```
1. Database Objects → Procedures
2. Find your procedure (e.g., "CALC_OVERTIME")
3. Click "Java Usage" button
4. Review all Java files that call this procedure
5. Click file links to view in Bitbucket
```

### Task 2: Find and fix invalid package bodies
```
1. Database Objects → Package Bodies
2. Status Filter → "Invalid Only"
3. Click package body name
4. Click "Validation" button to see errors
5. Review error messages and suggestions
6. Fix code in your editor
7. Click "Recompile All Invalid" to test
```

### Task 3: Search Bitbucket without auto-trigger
```
1. Bitbucket Search tab
2. Type your search term (don't press Enter!)
3. Select folder/type if needed
4. Click "Search Legacy" or "Search SaaS" button
5. Wait for results
```

### Task 4: Impact analysis before changing a database object
```
1. Database Objects → Find your object
2. Click "Dependents" - see what depends on it
3. Click "Java Usage" - see Java code that calls it
4. Review both before making changes
5. Plan your migration strategy
```

---

## Keyboard Shortcuts

**Database Objects Tab:**
- Arrow Up/Down - Navigate between objects in modal
- Escape - Close modal

**Search Tab:**
- Type in search box - Type normally
- ~~Enter~~ - **DISABLED** (must click button)
- Tab - Navigate between fields

---

## Status Indicators

### Object Status Badges
- 🟢 **VALID** (green) - Object compiled successfully
- 🔴 **INVALID** (red) - Object has compilation errors

### Loading Indicators
- Spinner with "Loading..." - Fetching data
- "Searching Java files..." - Java search in progress (may take 1-2 minutes)
- "Searching Bitbucket..." - Repository search in progress

---

## Tips & Tricks

### Java Search
✅ **Do:**
- Use it before modifying database objects
- Check both branches for complete picture
- Click file links to see full context
- Note the method names for code review

❌ **Don't:**
- Run it repeatedly (results are cached per session)
- Expect instant results (can take 1-2 minutes)
- Search for tables (only procedures/packages/functions)

### Package Bodies
✅ **Do:**
- Use "Invalid Only" filter to focus on problems
- Read error suggestions carefully
- Use "Recompile All Invalid" after fixes
- Check dependencies before recompiling

❌ **Don't:**
- Recompile without reviewing errors first
- Ignore dependency warnings
- Forget to refresh after external changes

### Search Behavior
✅ **Do:**
- Click the correct search button for your needs
- Wait for previous search to complete
- Use folder filters to narrow results
- Export results before closing

❌ **Don't:**
- Press Enter expecting search to run
- Click multiple search buttons rapidly
- Switch tabs during active search

---

## Troubleshooting

### "Java Usage" shows no results
**Possible causes:**
- Object isn't called in Java code (legitimate)
- Bitbucket credentials not configured
- Network connectivity issue
- Search path incorrect

**Fix:**
1. Check console output for errors
2. Verify Bitbucket credentials in db_config.json
3. Ensure you have repo access
4. Try a known object first (like P2K_PROCEDURES)

### "Invalid Only" shows no package bodies
**This is normal if:**
- All package bodies compiled successfully
- You're in the wrong environment
- Schema is empty

**Verify:**
1. Switch to "All Status" to see total count
2. Check if you selected correct environment
3. Try "Packages" to compare counts

### Search button doesn't respond
**Possible causes:**
- Previous search still running
- Required field empty
- Network issue

**Fix:**
1. Wait for previous search to complete
2. Check that search term is filled
3. Check Flask console for errors
4. Refresh page if needed

---

## Quick Command Reference

### Start Application
```bash
# Windows
start_deltamind_db.bat

# Or manually
python search_web_app.py
```

### Check Server Status
```bash
netstat -ano | findstr :5001
```

### Restart Server
```bash
# Kill server
taskkill /F /PID <process_id>

# Start new
python search_web_app.py
```

### View Logs
Check console where `search_web_app.py` is running for detailed logs

---

## Configuration Files

### db_config.json
- Database connections
- Bitbucket credentials (optional)
- Search paths

**Location:** `c:\Users\svelusamy\Documents\DeltaMind DB\db_config.json`

### Important paths
- **Java search path:** `HLApplication/HLApplication/src/com/highlinecorp/business`
- **Bitbucket API:** `https://bitbucket.neogov.com/rest/api/1.0`
- **Local search:** Configured in `search_paths` section

---

## Support Resources

**Documentation:**
- [README.md](README.md) - Overview and setup
- [CHANGELOG.md](CHANGELOG.md) - Detailed feature documentation
- [SETUP_INSTRUCTIONS.md](SETUP_INSTRUCTIONS.md) - Installation guide

**In-App Help:**
- Hover over buttons for tooltips
- Check console output for detailed logging
- Error messages include suggestions

**Common Issues:**
- Database connection: Check db_config.json
- Bitbucket access: Verify credentials
- Missing features: Ensure server restarted after update

---

**Version:** 1.2.0
**Quick Reference Last Updated:** December 17, 2024
