# CodeGuardian AI — VS Code Extension

Analyzes the active file with your local CodeGuardian AI backend and shows
every finding in the **Problems** panel with the AI explanation and fix.

## Option A — Run instantly (no packaging)

1. Start the backend:
   ```bash
   cd ../backend && python -m uvicorn app.main:app --port 8000
   ```
2. Open this `ide-extension` folder in **a separate VS Code window**
   (File → Open Folder → `codeguardian-ai/ide-extension`) and press **F5**
   → an *Extension Development Host* window opens.
3. In that window, open any `.py` / `.js` / `.c` file and run
   **CodeGuardian: Analyze Current File** from the Command Palette
   (`Ctrl/Cmd+Shift+P`). With `analyzeOnSave` enabled it also runs on save.

## Option B — Install as a real extension (.vsix)

```bash
npm install -g @vscode/vsce
cd ide-extension
vsce package          # creates codeguardian-ai-1.1.0.vsix
code --install-extension codeguardian-ai-1.1.0.vsix
```

## Settings

| Setting | Default | Description |
|---|---|---|
| `codeguardian.apiUrl` | `http://127.0.0.1:8000` | Backend URL |
| `codeguardian.analyzeOnSave` | `true` | Auto-analyze on save |
