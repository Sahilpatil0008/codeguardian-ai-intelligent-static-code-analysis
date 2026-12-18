You are a senior staff-level full-stack engineer, software architect, cybersecurity engineer, ML engineer, UX/UI designer, and QA engineer.

You are working on my final-year B.Tech AI/ML project:

                    CODEGUARDIAN AI

"Intelligent Static Code Analysis, Bug Prediction & Verified AI-Powered Code Repair"

This is NOT a simple code editor.

The goal is to build a professional AI-powered developer security and code-quality platform capable of analyzing source code, detecting security vulnerabilities and bugs, predicting defect probability, explaining findings, generating safe fixes, verifying fixes, running code safely, and analyzing complete GitHub repositories.

============================================================
                    MOST IMPORTANT INSTRUCTION
============================================================

DO NOT blindly modify the existing implementation.

First understand the entire existing project.

Inspect:

- project structure
- frontend
- backend/API routes
- components
- state management
- analysis engine
- Tree-sitter integration
- AST feature extraction
- security rules
- ML/XGBoost pipeline
- repository scanner
- GitHub integration
- AI/LLM integration
- Assistant
- fix generation
- fix verification
- Run Code sandbox
- editor
- history
- metrics
- error handling
- large-file handling
- repository explorer

Understand how everything currently works.

Then identify what can be preserved and what must be redesigned.

DO NOT throw away working analysis logic merely to redesign the interface.

However, if an existing architecture is responsible for recurring failures, refactor it properly instead of adding another temporary patch.

The final result should feel like a REAL developer security product, not a college-project dashboard.

============================================================
                    PRODUCT VISION
============================================================

CodeGuardian AI should provide a complete pipeline:

SOURCE CODE
      ↓
CODE INGESTION
      ↓
LANGUAGE DETECTION
      ↓
AST PARSING
      ↓
STRUCTURAL FEATURE EXTRACTION
      ↓
SECURITY ANALYSIS
      ↓
BUG / CORRECTNESS ANALYSIS
      ↓
ML DEFECT PREDICTION
      ↓
CODE QUALITY SCORING
      ↓
FINDING CORRELATION
      ↓
AI EXPLANATION
      ↓
LOCAL CONTEXT EXTRACTION
      ↓
AI PATCH GENERATION
      ↓
PATCH VALIDATION
      ↓
SECURITY RE-ANALYSIS
      ↓
FIX VERIFICATION
      ↓
APPLY PATCH
      ↓
UPDATED SOURCE
      ↓
FINAL VERIFICATION

For repositories:

GITHUB
  ↓
REPOSITORY DISCOVERY
  ↓
COMPLETE FILE TREE
  ↓
SOURCE DOWNLOAD / CACHE
  ↓
FILE CLASSIFICATION
  ↓
PARALLEL ANALYSIS QUEUE
  ↓
PER-FILE ANALYSIS
  ↓
CROSS-FILE AGGREGATION
  ↓
REPOSITORY RISK MAP
  ↓
SECURITY / QUALITY REPORT

============================================================
                    PART 1 — PRODUCT UX
============================================================

Completely redesign the existing UI.

Do NOT simply change colors, borders, cards, or spacing.

The current interface looks like a basic dashboard.

The new interface should look like a professional modern developer-security platform.

Design inspiration should come from the quality and information architecture of modern products such as:

- GitHub Advanced Security
- Snyk
- SonarQube
- Semgrep
- Linear
- Vercel
- modern IDEs

But DO NOT copy their UI.

Create an original CodeGuardian identity.

============================================================
                    NEW PRODUCT STRUCTURE
============================================================

Use a professional application shell:

LEFT SIDEBAR
------------------------------------------------

CodeGuardian AI logo

Workspace

Overview
Analyze
Repository
Findings
Security
Hotspots
Quality
AI Review
Fix Center
Run Code
History
Reports

Developer Tools

VS Code
CI/CD
Settings


TOP BAR
------------------------------------------------

Workspace / Project selector

Current branch

Search

Command Palette

Notifications

Assistant

Engine status

User/profile


MAIN CONTENT
------------------------------------------------

Context-dependent workspace.

============================================================
                    NEW DASHBOARD
============================================================

Create a professional Overview page.

Show:

Security Score
Code Quality
Defect Probability
Open Findings
Critical Issues
High Issues
Fixable Issues
Files Analyzed
Analysis Coverage

Use clean visualizations.

Add:

Security Trend
Quality Trend
Defect Probability Trend
Finding Distribution
Risk by File
Risk by Function
Language Distribution

Add a "Needs Attention" section.

Example:

CRITICAL
SQL Injection
user_service.py
Line 24970

HIGH
Command Injection
user_service.py
Line 24990

MEDIUM
Mutable Default
utils.py
Line 42


Add:

"Recommended Actions"

Examples:

Fix 3 critical vulnerabilities
Review 5 high-risk functions
Analyze 12 skipped files
Run full repository scan


============================================================
                    PART 2 — ANALYZE WORKSPACE
============================================================

Create a professional IDE-like analysis workspace.

Layout:

------------------------------------------------
| FILE TREE | SOURCE EDITOR | ANALYSIS PANEL |
------------------------------------------------

Source editor should support:

- line numbers
- syntax highlighting
- language detection
- minimap where appropriate
- search
- command palette
- go-to-line
- finding markers
- highlighted vulnerable lines
- diff mode
- large-file virtualization

Do not render 100,000 lines directly into the DOM.

Use virtualization.

============================================================
                    CODE EDITOR
============================================================

The editor must handle:

10 lines
100 lines
1,000 lines
10,000 lines
50,000 lines
100,000+ lines

without freezing the browser.

For huge files:

- virtualized rendering
- lazy decorations
- lazy syntax highlighting where required
- lazy analysis annotations
- efficient search
- line-based navigation

The entire source must remain logically available.

Never silently truncate the source.

============================================================
                    PART 3 — ANALYSIS RESULTS
============================================================

Create a professional analysis header.

Example:

SECURITY
94 / 100

QUALITY
82 / 100

DEFECT PROBABILITY
17%

VERDICT
MEDIUM RISK

Show:

Analyzed:
12,482 lines

Total:
100,001 lines

Coverage:
12.48%

Make coverage explicit.

Never pretend a partial analysis is a full analysis.

============================================================
                    PART 4 — FINDINGS
============================================================

Create a dedicated Findings Center.

Filters:

Severity
Language
File
Rule
CWE
Confidence
Status
Fixability

Sort:

Priority
Severity
Confidence
File
Line

Each finding should contain:

Severity
Title
File
Line
Rule ID
CWE
Confidence
Priority
Description
Why it matters
Source
Recommended fix
Fix status

Example:

CRITICAL

Possible SQL Injection

user_service.py
Line 24970

CWE-89

Confidence:
96%

Priority:
92.5


============================================================
                    FINDING DETAILS
============================================================

Clicking a finding must:

1. open the correct file
2. jump to the correct line
3. highlight the vulnerable range
4. display explanation
5. display remediation
6. provide fix controls

Controls:

Explain
Generate Fix
Apply Fix
Reject
Regenerate
Mark Reviewed


============================================================
                    PART 5 — SECURITY ENGINE
============================================================

Preserve and improve the existing security rule engine.

Support rules such as:

- SQL Injection
- Command Injection
- Path Traversal
- Unsafe Deserialization
- Hardcoded Secrets
- Weak Cryptography
- Dangerous eval/exec
- Insecure subprocess usage
- Unsafe file operations
- XSS-related patterns
- Authentication weaknesses
- Authorization weaknesses
- Sensitive data exposure

Use CWE identifiers where appropriate.

Do not claim a vulnerability exists merely because a suspicious string appears.

Use AST/context-aware detection wherever possible.

============================================================
                    PART 6 — AST ENGINE
============================================================

Continue using Tree-sitter where appropriate.

Extract structural features including:

- functions
- classes
- calls
- imports
- assignments
- loops
- conditionals
- exception handling
- nesting
- complexity
- variables
- arguments
- literals
- operators
- control flow
- dangerous API usage

Do not calculate fake metrics.

============================================================
                    PART 7 — MACHINE LEARNING
============================================================

Preserve the XGBoost defect prediction pipeline.

Model:

XGBoost

Use AST-derived structural features.

Provide:

per-file defect probability

per-function defect probability

repository defect probability

confidence

feature signals

Do NOT present ML probability as proof of a vulnerability.

Clearly distinguish:

RULE DETECTION

from:

ML PREDICTION

Example:

Security Rule:
CWE-89 detected

ML:
73% predicted defect probability

These are different signals.

============================================================
                    PART 8 — CODE QUALITY
============================================================

Create quality scoring using:

Security
Maintainability
Reliability
Complexity
Documentation

Show:

overall score

category scores

trend

explanation

Do not allow:

NaN
Infinity
undefined
null

to appear in the UI.

If a metric cannot be calculated:

"N/A"

Never display:

NaN%

============================================================
                    PART 9 — AI CODE REVIEW
============================================================

Create an AI Review section.

The AI should summarize:

WHAT IS WRONG

WHY IT MATTERS

WHAT TO DO

WHAT WAS VERIFIED

Example:

WHAT IS WRONG
Possible SQL injection through dynamic query construction.

WHY IT MATTERS
User-controlled input may alter SQL query structure.

WHAT TO DO
Use a parameterized query.

VERIFICATION
Patch generated and security rule re-run.

The AI must use actual analysis results.

Do not hallucinate findings.

============================================================
                    PART 10 — VERIFIED AI REPAIR
============================================================

This is one of the most important modules.

Implement:

GENERATE
↓
VALIDATE
↓
PREVIEW
↓
APPLY
↓
RE-ANALYZE
↓
VERIFY

Never directly overwrite the entire file with AI-generated output.

Use PATCHES.

Example:

File:
user_service.py

Lines:
24968–24972

BEFORE:

unsafe code

AFTER:

secure code

Buttons:

[Apply Fix]
[Reject]
[Regenerate]


============================================================
                    LARGE FILE REPAIR
============================================================

This is mandatory.

A 100,000-line file must NOT be sent completely to an LLM for every fix.

If finding:

user_service.py
line 24970

extract only relevant context:

- finding
- surrounding lines
- containing function
- required imports
- related variables
- class context if required

Generate a local patch.

Example:

{
  file,
  startLine,
  endLine,
  originalText,
  replacementText,
  findingId,
  confidence
}

============================================================
                    PATCH VALIDATION
============================================================

Before applying:

1. Verify original text.
2. Verify line range.
3. Apply patch to a copy.
4. Parse patched code.
5. Run relevant security rules.
6. Run correctness analysis.
7. Run ML analysis if appropriate.
8. Compare before/after findings.

Only then:

FIX VERIFIED

If verification fails:

FIX REJECTED

with the exact reason.

============================================================
                    AUTO-FIX ALL
============================================================

Do not attempt to fix 1,888 findings using one request.

Group findings.

Generate independent patches.

Detect overlapping patches.

For example:

Patch A:
100–110

Patch B:
500–510

safe.

But:

Patch A:
100–110

Patch B:
105–115

conflict.

Do not blindly merge conflicting patches.

Show:

Verified fixes:
1,721

Manual review:
167

Then:

[Apply Verified Fixes]


============================================================
                    PART 11 — NO BLACK SCREEN
============================================================

The application previously crashed when Generate Fix was clicked.

Fix the root cause.

Implement:

React error boundaries

async error handling

API validation

AI response validation

patch validation

state guards

loading states

fallback UI

No single malformed response should crash the application.

If a component fails:

show a local error state.

Never crash the entire application.

============================================================
                    PART 12 — ERROR HANDLING
============================================================

NEVER show:

[object Object]

Create a centralized error normalizer.

Handle:

Error
string
object
API error
network error
JSON error
validation error
LLM error
patch error
runtime error

Every error must have:

code
message
details

Example:

PATCH_VALIDATION_FAILED

"Generated patch no longer matches the current source."

Never expose raw internal objects to the UI.

============================================================
                    PART 13 — GITHUB REPOSITORY
============================================================

The Repository module must be completely redesigned.

User enters:

GitHub URL

Example:

https://github.com/Sahilpatil0008/FIFA-2026

The system should:

1. Validate URL.
2. Resolve repository.
3. Resolve branch.
4. Discover complete file tree.
5. Download available source files.
6. Classify files.
7. Analyze supported files.
8. Store source independently.
9. Aggregate results.

============================================================
                    FILE CLASSIFICATION
============================================================

Every discovered file should have:

path
name
extension
language
size
type
content availability
analysis status
skip reason

Statuses:

ANALYZED
AVAILABLE
UNSUPPORTED
BINARY
TOO_LARGE
IGNORED
ERROR

IMPORTANT:

NOT ANALYZED

does NOT mean:

CONTENT UNAVAILABLE.

============================================================
                    REPOSITORY EXPLORER
============================================================

Show every discovered file.

Example:

✓ user_service.py
ANALYZED

○ README.md
AVAILABLE · NOT ANALYZED

⚠ package-lock.json
TOO LARGE

○ logo.svg
UNSUPPORTED

■ favicon.ico
BINARY


Clicking any source file must work.

If source exists:

open it.

If analyzed:

show findings.

If unsupported:

show source with:

"Analysis unavailable for this file type."

If binary:

show metadata.

If too large:

show source if safely retrievable and explain why analysis was skipped.

============================================================
                    REPOSITORY DASHBOARD
============================================================

Show:

Total files
Source files
Analyzed
Skipped
Unsupported
Binary
Large files
Analysis coverage

Languages:

TypeScript 80%
JavaScript 15%
CSS 5%

Top risky files.

Top risky functions.

Security hotspots.

Quality hotspots.

Repository risk score.

============================================================
                    PART 14 — LARGE REPOSITORIES
============================================================

Support repositories containing:

hundreds of files

and large source files.

Do not load every file's full content into the browser simultaneously.

Use:

lazy loading
pagination
virtualization
caching

Repository discovery and analysis must be separate.

============================================================
                    PART 15 — ASSISTANT
============================================================

The Assistant must NOT be a basic chatbot.

It is a CodeGuardian AI Agent.

It must understand the current:

repository
file
finding
line
analysis
security score
quality score
fix state

Example commands:

"Find all critical vulnerabilities."

"Why is the security score low?"

"Fix the highest priority issue."

"Show me risky functions."

"Explain this vulnerability."

"Show all SQL injection findings."

"Analyze this file."

"Run the code."

"Generate a secure fix."

"Re-analyze after the fix."

The Assistant must perform actual application actions where supported.

============================================================
                    ASSISTANT ACTION PIPELINE
============================================================

USER REQUEST
↓
INTENT DETECTION
↓
CURRENT CONTEXT
↓
RELEVANT DATA
↓
ACTION
↓
RESULT
↓
VERIFICATION
↓
RESPONSE

Do not simply describe what the user could do.

============================================================
                    PART 16 — RUN CODE
============================================================

Create a safe sandbox execution interface.

Support:

Python
JavaScript
C where supported

Display:

stdout
stderr
exit code
execution time
memory

Handle:

runtime errors
timeouts
syntax errors
input requests
resource limits

============================================================
                    PROGRAM INPUT
============================================================

Code containing:

input()

must not automatically fail because stdin is unavailable.

Provide:

PROGRAM INPUT

textarea / input panel.

Example:

Enter first number:
10

Enter second number:
20

Then run.

If input is required but missing:

show:

PROGRAM INPUT REQUIRED

instead of an unexplained EOFError.

Never bypass sandbox security.

============================================================
                    RUN CODE SECURITY
============================================================

Sandbox must enforce:

CPU limit
memory limit
timeout
network restriction
process restriction
filesystem restriction

Dangerous code should be blocked safely.

Show:

Execution blocked

Reason:

Network access is disabled in the sandbox.

============================================================
                    PART 17 — HISTORY
============================================================

Create a professional History page.

Store:

analysis
repository
timestamp
security score
quality score
finding count
fixes
status

Allow:

Open
Compare
Delete

Add:

Before / After analysis comparison.

============================================================
                    PART 18 — FIX CENTER
============================================================

NEW FEATURE.

Create a dedicated Fix Center.

It should show:

All generated fixes

Verified fixes

Applied fixes

Rejected fixes

Manual review

Fix success rate

Most common vulnerability types

Example:

127 fixes generated

109 verified

98 applied

11 rejected

18 manual review

This becomes a major differentiating feature.

============================================================
                    PART 19 — SECURITY COMMAND CENTER
============================================================

NEW FEATURE.

Create a Security Command Center.

Show:

Security score

Critical vulnerabilities

High vulnerabilities

CWE distribution

Risk trend

Top vulnerable files

Top vulnerable functions

Security hotspots

Fix progress

Add a visual risk map.

============================================================
                    PART 20 — CODE HEALTH MAP
============================================================

NEW FEATURE.

Create a repository heatmap.

Represent:

files

functions

risk

complexity

defect probability

security findings

Example:

LOW
MEDIUM
HIGH
CRITICAL

Clicking a block opens the exact file/function.

============================================================
                    PART 21 — SMART SEARCH
============================================================

NEW FEATURE.

Global search / command palette.

Examples:

Search:

SQL injection

CWE-89

user_service.py

unsafe_query

critical

unfixed

Use keyboard shortcut:

Cmd/Ctrl + K

Commands:

Analyze current file
Analyze repository
Find critical issues
Generate fix
Run code
Open findings
Open security dashboard

============================================================
                    PART 22 — DIFF REVIEW
============================================================

NEW FEATURE.

Every applied AI fix should have a professional diff viewer.

Show:

BEFORE

AFTER

Changed lines

Finding resolved

Security score:

60 → 91

Quality:

68 → 84

Fix verification:

PASSED

Allow:

Accept
Reject
Revert

============================================================
                    PART 23 — REGRESSION PROTECTION
============================================================

After applying a fix:

re-run relevant analysis.

If a new vulnerability appears:

show:

REGRESSION DETECTED

Do not mark fix verified.

============================================================
                    PART 24 — ANALYSIS QUEUE
============================================================

For repositories:

Do not process everything in one blocking request.

Create an analysis queue.

Example:

Repository scan

69 files

Completed:
40

Queued:
12

Skipped:
16

Failed:
1

Show live progress.

Allow:

Cancel
Retry failed
Analyze skipped

============================================================
                    PART 25 — PARTIAL ANALYSIS
============================================================

Partial scans must be honest.

Example:

100,001 lines

24,998 analyzed

75,003 not analyzed

Display:

PARTIAL ANALYSIS

24.9% coverage

Do not show the repository as fully analyzed.

Allow:

Analyze remaining

if system limits permit.

============================================================
                    PART 26 — PERFORMANCE
============================================================

Performance is mandatory.

Test:

10 lines
100 lines
1,000 lines
10,000 lines
50,000 lines
100,000 lines

Repository:

10 files
50 files
100 files+

The application must remain responsive.

Use:

virtualization
lazy loading
memoization
debouncing
caching
pagination
background processing

Do not optimize by silently deleting information.

============================================================
                    PART 27 — UI DESIGN SYSTEM
============================================================

Create a new professional visual system.

Use:

dark developer-oriented interface

strong visual hierarchy

subtle gradients

professional typography

clean spacing

minimal but meaningful animations

clear severity colors

excellent empty states

excellent loading states

excellent error states

Do not overuse glowing effects.

Do not make everything rounded.

Do not make it look like a gaming dashboard.

Do not make it look childish.

The visual language should communicate:

SECURITY
PRECISION
INTELLIGENCE
TRUST
ENGINEERING

============================================================
                    NEW LANDING / EMPTY STATE
============================================================

When no code is loaded:

Do NOT show a boring empty panel.

Show:

CodeGuardian AI

"Understand your code before attackers do."

Actions:

[Analyze Code]

[Scan GitHub Repository]

[Open Recent Analysis]

Below:

Security
AST Intelligence
ML Prediction
AI Repair
Verified Fixes

============================================================
                    PART 28 — RESPONSIVE UI
============================================================

Support:

desktop
laptop
tablet

For smaller screens:

collapse file tree

collapse analysis panel

use drawers

maintain editor usability.

============================================================
                    PART 29 — ACCESSIBILITY
============================================================

Implement:

keyboard navigation
focus states
ARIA labels
readable contrast
tooltips
screen-reader friendly buttons
non-color-only severity indicators

============================================================
                    PART 30 — DATA ARCHITECTURE
============================================================

Create clear models.

Repository:

id
url
branch
commit
files
status
metrics

File:

id
path
content
size
language
type
analysisStatus
contentStatus
findings

Finding:

id
fileId
ruleId
severity
cwe
line
column
message
confidence
priority
status
fixStatus

Patch:

id
findingId
fileId
startLine
endLine
originalText
replacementText
status
verification

Analysis:

id
timestamp
securityScore
qualityScore
defectProbability
coverage
findings

============================================================
                    PART 31 — SOURCE OF TRUTH
============================================================

Do NOT keep inconsistent versions of source code in multiple places.

Use a clear source model.

Repository source
↓
File source
↓
Editor

Analysis references File source.

Fix references File source.

When Apply Fix occurs:

File source changes.

Then:

analysis becomes STALE.

Re-analysis updates analysis.

============================================================
                    PART 32 — API CONTRACTS
============================================================

All APIs must use consistent responses.

Success:

{
  success: true,
  data: {...},
  error: null
}

Failure:

{
  success: false,
  data: null,
  error: {
    code: "...",
    message: "...",
    details: {...}
  }
}

Never return:

sometimes string

sometimes object

sometimes undefined.

============================================================
                    PART 33 — SECURITY
============================================================

Never expose:

API keys
LLM keys
GitHub tokens
secrets
environment variables

to the frontend.

Validate:

GitHub URLs
repository paths
file sizes
patch ranges
AI output
user input

Sanitize rendered source where necessary.

============================================================
                    PART 34 — TEST DATA
============================================================

Create deterministic test fixtures.

Include:

SAFE CODE

BUGGY CODE

VULNERABLE PYTHON

VULNERABLE JAVASCRIPT

VULNERABLE C

LARGE 100K FILE

MULTI-FINDING FILE

REPOSITORY FIXTURE

INPUT-BASED PROGRAM

RUNTIME-ERROR PROGRAM

============================================================
                    TEST CASE 1
============================================================

Python:

def divide(a, b):
    return a / b

print(divide(10, 0))

Expected:

Runtime error detected.

The analyzer should also identify the risky operation where appropriate.

============================================================
                    TEST CASE 2
============================================================

SQL injection:

query = f"SELECT * FROM users WHERE username = '{username}'"

Expected:

CWE-89

CRITICAL/HIGH depending on scoring.

Generate Fix should produce a parameterized query.

============================================================
                    TEST CASE 3
============================================================

Command injection:

subprocess.run(command, shell=True)

Expected:

command injection finding.

============================================================
                    TEST CASE 4
============================================================

Mutable default:

def process_items(items=[]):
    items.append("item")
    return items

Expected:

mutable default finding.

============================================================
                    TEST CASE 5
============================================================

Undefined variable.

Expected:

correctness finding.

============================================================
                    TEST CASE 6
============================================================

Input:

a = int(input("Enter first number: "))
b = int(input("Enter second number: "))
print(a + b)

Expected:

Run Code opens Program Input.

User enters:

10
20

Expected output:

30

It must NOT fail with:

EOFError

============================================================
                    TEST CASE 7 — 100K
============================================================

Generate or load:

100,001 lines.

Verify:

source intact

editor responsive

analysis coverage visible

finding navigation works

line 90,000+ navigation works

Generate Fix works using local context

patch validation works

Apply Fix modifies actual source

re-analysis works

============================================================
                    TEST CASE 8 — REPOSITORY
============================================================

Test repository:

https://github.com/Sahilpatil0008/FIFA-2026

Verify:

all discovered files visible

source files accessible

unsupported files visible

binary files visible

large files visible

analyzed files marked

skipped files marked

clicking a file opens its content

findings navigate to source

repository metrics are accurate

============================================================
                    PART 35 — NO FAKE RESULTS
============================================================

This is critical.

Do NOT create fake:

security scores

findings

ML probabilities

fix verification

analysis coverage

repository statistics

AI responses

Just to make the UI look populated.

Every displayed result must originate from:

actual analysis

actual repository metadata

actual execution

actual patch validation

or clearly labeled demonstration/test data.

============================================================
                    PART 36 — LOADING STATES
============================================================

Every expensive operation must have a clear state.

Example:

Repository:

DISCOVERING
↓
DOWNLOADING
↓
CLASSIFYING
↓
ANALYZING
↓
AGGREGATING
↓
COMPLETE

Fix:

GENERATING
↓
VALIDATING
↓
VERIFYING
↓
READY TO APPLY

Run:

PREPARING SANDBOX
↓
EXECUTING
↓
COLLECTING OUTPUT
↓
COMPLETE

============================================================
                    PART 37 — EMPTY STATES
============================================================

Every page must have a meaningful empty state.

Examples:

No findings

"No security or correctness findings have been detected."

No history

"Your previous analyses will appear here."

No repository

"Connect a GitHub repository to begin."

No fixes

"Generated and verified fixes will appear here."

============================================================
                    PART 38 — FINAL UI NAVIGATION
============================================================

Final sidebar:

OVERVIEW

ANALYZE

REPOSITORY

FINDINGS

SECURITY

HOTSPOTS

QUALITY

AI REVIEW

FIX CENTER

RUN CODE

HISTORY

REPORTS

DEVELOPER TOOLS

VS CODE
CI/CD

SETTINGS

============================================================
                    PART 39 — REPORTING
============================================================

NEW FEATURE.

Create a professional security report.

Report should contain:

Project
Repository
Branch
Commit
Analysis date

Executive summary

Security score

Quality score

Defect probability

Finding summary

Critical findings

High findings

Medium findings

Low findings

CWE distribution

Risky files

Risky functions

Fix summary

Analysis coverage

Skipped files

Recommendations

Provide:

Export Report

PDF/JSON where supported.

============================================================
                    PART 40 — CI/CD READY ARCHITECTURE
============================================================

Prepare architecture for future:

GitHub Actions

GitLab CI

Jenkins

CI checks should eventually support:

security threshold

quality threshold

new critical finding detection

regression detection

Example:

FAIL BUILD

Critical vulnerabilities:
3

Security score:
54

============================================================
                    PART 41 — VS CODE READY
============================================================

Prepare the system for future VS Code integration.

Architecture should allow:

current file analysis

inline findings

quick fix

AI explanation

security score

without coupling core analysis logic to the web UI.

============================================================
                    PART 42 — CODE QUALITY
============================================================

Follow clean engineering practices.

Avoid:

duplicate logic

huge components

hardcoded analysis data

global mutable state

unhandled promises

unsafe type casts

silent failures

console-only errors

fake loading delays

temporary hacks

Create reusable components and services.

============================================================
                    PART 43 — TYPESCRIPT
============================================================

Use strong types.

Avoid unnecessary:

any

unknown without validation

non-null assertions

unsafe casts

Define explicit interfaces/types for:

AnalysisResult
Finding
Patch
Repository
RepositoryFile
ExecutionResult
AssistantAction
FixResult

============================================================
                    PART 44 — ERROR RECOVERY
============================================================

Every network/AI/analysis operation must support:

retry where safe

cancel where possible

timeout

clear error

recovery

Never leave UI stuck permanently in:

Loading...

============================================================
                    PART 45 — STATE MANAGEMENT
============================================================

Avoid contradictory state such as:

editor says fixed

finding says unresolved

analysis says old

repository says new

After Apply Fix:

source = updated

finding = stale

analysis = stale

After re-analysis:

finding = resolved/unresolved

analysis = current

metrics = recalculated

============================================================
                    PART 46 — FINAL ACCEPTANCE TEST
============================================================

Before declaring the project complete, manually test:

1. Paste safe Python.
2. Analyze.
3. Confirm correct result.

4. Paste vulnerable Python.
5. Analyze.
6. Confirm security findings.

7. Generate Fix.
8. Confirm no crash.
9. Confirm patch preview.
10. Apply Fix.
11. Confirm editor source actually changes.
12. Re-analyze.
13. Confirm finding status updates.

14. Run code without input.
15. Confirm output.

16. Run code requiring input.
17. Provide Program Input.
18. Confirm output.

19. Run code producing runtime error.
20. Confirm readable error.

21. Load 100,000+ line file.
22. Confirm source is not truncated.
23. Confirm editor remains responsive.
24. Navigate to high line number.
25. Generate local fix.
26. Verify patch.

27. Scan GitHub repository.
28. Confirm complete file tree.
29. Open analyzed file.
30. Open unsupported file.
31. Open documentation file.
32. Open binary file metadata.
33. Open large/skipped file.
34. Confirm correct statuses.

35. Open Assistant.
36. Ask:
"Find all critical vulnerabilities."
37. Confirm real findings are returned.

38. Ask:
"Why is my security score low?"
39. Confirm answer uses actual analysis.

40. Ask:
"Fix the highest priority issue."
41. Confirm actual repair pipeline executes.

42. Open History.
43. Confirm analysis is stored.

44. Open Fix Center.
45. Confirm fix statistics.

46. Open Security Command Center.
47. Confirm risk visualization.

============================================================
                    PART 47 — PERFORMANCE ACCEPTANCE
============================================================

The following must not cause a browser crash:

100,000-line source

1,888 findings

69-file repository

large repository tree

large diff

large Assistant context

Use virtualization and pagination.

============================================================
                    PART 48 — IMPORTANT EXISTING FAILURES
============================================================

The following failures have previously occurred and MUST be eliminated:

1. Generate Fix caused black screen.

2. Auto-Fix returned:

[object Object]

3. Fix verification returned:

NaN%

4. Generated fix was rejected despite a valid remediation.

5. Auto-Fix failed on 100,000-line files.

6. Editor handled only a partial large file.

7. Repository explorer displayed files but source content was unavailable.

8. Repository showed:

40 analyzed
29 skipped

but file visibility/content handling was inconsistent.

9. input() caused:

EOFError

because Program Input was not correctly connected.

10. Runtime errors were not integrated properly into findings.

11. Assistant fix action failed.

12. Run Code failed for valid programs requiring input.

13. UI became cluttered and visually weak.

These are NOT acceptable in the final build.

============================================================
                    PART 49 — DEVELOPMENT PROCESS
============================================================

Follow this exact order.

PHASE 1
AUDIT

Inspect entire project.

Document:

what works

what fails

what is incomplete

what can be reused

what must be refactored

PHASE 2
ARCHITECTURE

Define:

frontend architecture

backend architecture

analysis architecture

repository architecture

AI architecture

repair architecture

state architecture

PHASE 3
DESIGN SYSTEM

Build new:

layout

navigation

components

cards

tables

charts

editor

findings

modals

drawers

notifications

empty states

loading states

error states

PHASE 4
CORE ANALYSIS

Verify:

Tree-sitter

AST

security rules

ML

metrics

findings

PHASE 5
REPOSITORY ENGINE

Fix:

file discovery

source retrieval

classification

caching

analysis queue

partial analysis

file explorer

PHASE 6
REPAIR ENGINE

Implement:

local context

patch generation

patch validation

verification

apply

re-analysis

rollback

PHASE 7
RUNNER

Implement:

sandbox

program input

stdout

stderr

runtime errors

timeouts

resource limits

PHASE 8
ASSISTANT

Connect assistant to actual application actions.

PHASE 9
NEW FEATURES

Implement:

Fix Center

Security Command Center

Code Health Map

Command Palette

Diff Review

Reports

PHASE 10
PERFORMANCE

Test:

large files

large findings

large repositories

PHASE 11
QA

Run all acceptance tests.

PHASE 12
FINAL POLISH

Fix:

spacing

typography

responsiveness

accessibility

animations

error messages

loading states

empty states

============================================================
                    FINAL REQUIREMENT
============================================================

Do not stop after making the UI look better.

The final application must be functionally connected end-to-end.

Every major button must perform a real action.

Every displayed metric must have a source.

Every finding must map to real source code.

Every fix must be validated before being called verified.

Every repository file must have an explicit state.

Every error must be human-readable.

Large files must be handled architecturally rather than hidden or truncated.

The application must never crash because of a malformed AI response, large file, failed repository request, invalid patch, or runtime error.

============================================================
                    FINAL PRODUCT
============================================================

The final CodeGuardian AI should feel like:

        "GitHub Security + Snyk + AI Code Review
         + ML Bug Prediction + Verified Auto-Repair"

but with its own identity and architecture.

The product should demonstrate:

✓ Static Code Analysis
✓ AST-based Analysis
✓ Security Vulnerability Detection
✓ CWE Mapping
✓ ML Defect Prediction
✓ Per-function Hotspots
✓ Code Quality Scoring
✓ AI Code Review
✓ AI Explanation
✓ Verified AI Repair
✓ Patch-based Auto-Fix
✓ Fix Verification
✓ Safe Code Execution
✓ Program Input
✓ GitHub Repository Analysis
✓ Complete Repository Explorer
✓ Large File Support
✓ Analysis Coverage
✓ Security Command Center
✓ Fix Center
✓ Code Health Map
✓ AI Assistant
✓ History
✓ Reports
✓ CI/CD-ready architecture
✓ VS Code-ready architecture

DO NOT declare success until the complete workflow has been tested.

If you encounter an architectural limitation, fix the architecture.

Do not hide the limitation in the UI.

Build CodeGuardian AI as a real, demonstrable software engineering product.
