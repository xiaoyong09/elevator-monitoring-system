# 联调完成清单卡片 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a prominent “联调完成清单（至少留档）” card on the dashboard with static checklist text and local document entry links.

**Architecture:** Add a small backend download endpoint with a strict whitelist to serve local docs, then add a static card on `Dashboard.vue` that links to those endpoints. Keep data static; no state or API calls needed on the frontend.

**Tech Stack:** FastAPI, Vue 3, Element Plus, Vite build output served by backend.

---

### Task 1: Backend field-docs download endpoint

**Files:**
- Modify: `C:\Users\Administrator\Desktop\电梯监控系统\backend\main.py`
- Test: `C:\Users\Administrator\Desktop\电梯监控系统\tests\backend\test_acceptance_docs.py` (add new test or new file under tests/backend)

**Step 1: Write the failing test**

```python
from fastapi.testclient import TestClient
from backend.main import app


def test_field_docs_rtsp_runbook_download():
    client = TestClient(app)
    response = client.get("/api/field-docs/rtsp-runbook")
    assert response.status_code == 200
    assert "rtsp-field-runbook.md" in response.headers.get("content-disposition", "")
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_acceptance_docs.py::test_field_docs_rtsp_runbook_download -v`  
Expected: FAIL with 404 or missing route.

**Step 3: Write minimal implementation**

Add to `backend/main.py`:
- A map `FIELD_DOCS = {"rtsp-runbook": Path("docs/rtsp-field-runbook.md"), ...}` using `PROJECT_ROOT` to build absolute paths.
- New route `@app.get("/api/field-docs/{doc_key}")` that:
  - Validates `doc_key` in whitelist
  - Returns `FileResponse` if the file exists
  - Raises 404 if not found

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_acceptance_docs.py::test_field_docs_rtsp_runbook_download -v`  
Expected: PASS.

**Step 5: Commit**

```bash
git add backend/main.py tests/backend/test_acceptance_docs.py
git commit -m "feat: add field-docs download endpoint"
```

---

### Task 2: Dashboard card UI (static checklist + links)

**Files:**
- Modify: `C:\Users\Administrator\Desktop\电梯监控系统\frontend\src\views\Dashboard.vue`

**Step 1: Write the failing test**

No automated frontend test exists. Add a manual check entry in:

```markdown
Add a manual check to tests/frontend/manual_api_alignment.md:
- Dashboard shows "联调完成清单（至少留档）" card with three links.
```

**Step 2: Run test to verify it fails**

Run: `npm --prefix frontend run dev`  
Expected: Card does not exist yet.

**Step 3: Write minimal implementation**

Update `Dashboard.vue`:
- Insert a new `<el-card>` after the stat row and before the elevator grid.
- Static checklist items (8 items).
- Links using `buildApiUrl("/api/field-docs/rtsp-runbook")`, etc.
- Small helper text if link fails (static line).

Add scoped styles for the card to increase visibility.

**Step 4: Run test to verify it passes**

Open `http://localhost:8000/` (or Vite dev URL) and confirm:
- The card is visible and readable.
- Links open documents in new tabs.

**Step 5: Commit**

```bash
git add frontend/src/views/Dashboard.vue tests/frontend/manual_api_alignment.md
git commit -m "feat: add dashboard field checklist card"
```

---

### Task 3: Manual verification + capture

**Files:**
- Modify: `C:\Users\Administrator\Desktop\电梯监控系统\tests\frontend\manual_api_alignment.md`

**Step 1: Add manual check line**

```markdown
- [ ] Dashboard shows "联调完成清单（至少留档）" and links open runbook/checklist/test record.
```

**Step 2: Verify manually**

Run: open the dashboard and click each link.  
Expected: documents open in a new tab or download successfully.

**Step 3: Commit**

```bash
git add tests/frontend/manual_api_alignment.md
git commit -m "docs: add manual checklist for field checklist card"
```

