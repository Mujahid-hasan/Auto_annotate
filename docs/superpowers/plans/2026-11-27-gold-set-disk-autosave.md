# Gold set disk autosave Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the standalone gold-set annotation page write every change to a local JSON file with rolling backups, so a stopped server or lost browser storage can never lose annotation work again.

**Architecture:** A self-contained `DiskStore` module inside `reports/annotation/gold_set/annotate.html`. It remembers a Chromium directory handle in IndexedDB, writes `gold_annotation.json` on every `save()` after a 300 ms debounce, rotates three backups, and compares `saved_at` on load so the newer of disk/browser state wins. No dashboard or server files change.

**Tech Stack:** HTML/CSS, vanilla JavaScript, File System Access API (`showDirectoryPicker`), IndexedDB, Playwright browser check (Python).

---

## File structure

- Modify: `reports/annotation/gold_set/annotate.html` — markup, CSS, `DiskStore`, save/load/import wiring.
- Create: `tests/gold_disk_autosave_check.py` — manual Playwright behavioural check with an in-memory fake directory handle.

---

### Task 1: Write the failing browser check

**Files:**
- Create: `tests/gold_disk_autosave_check.py`

- [ ] **Step 1: Write the check**

```python
"""Manual Playwright check for standalone gold-set disk autosave.

The 8766 server must already be running. The fake directory handle keeps the
check hermetic: no real folder or owner browser profile is written.
"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8766/reports/annotation/gold_set/annotate.html"
CHROME = (os.environ.get("CHROME_EXECUTABLE_PATH")
          or r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe")
BACKUP = Path(r"G:\C\backup\gold_annotation (1).json")

FAKE_FS = r"""
(() => {
  const files = new Map();
  function fh(name) {
    return {
      name,
      async getFile() { return new File([files.get(name) || ""], name); },
      async createWritable() {
        return {
          async write(data) { files.set(name, String(data)); },
          async close() {}
        };
      }
    };
  }
  const root = {
    async getFileHandle(name) { return fh(name); },
    async getDirectoryHandle(name) {
      return {
        async getFileHandle(n) { return fh(name + "/" + n); },
        async removeEntry(n) { files.delete(name + "/" + n); }
      };
    },
    async removeEntry(name) { files.delete(name); }
  };
  window.showDirectoryPicker = async () => root;
  window.__goldFakeFiles = files;
})();
"""


def disk_json(page, name="gold_annotation.json"):
    raw = page.evaluate("(n) => window.__goldFakeFiles.get(n)", name)
    return None if raw is None else __import__("json").loads(raw)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        ctx = browser.new_context()
        ctx.add_init_script(FAKE_FS)
        page = ctx.new_page()
        page.goto(BASE, wait_until="domcontentloaded")

        # Fails before Task 3–4: the button does not exist yet.
        page.wait_for_selector("#diskBtn", timeout=5000)
        page.click("#diskBtn")
        page.wait_for_function(
            "() => document.getElementById('diskChip').dataset.state === 'ok'",
            timeout=5000)

        first = disk_json(page)
        assert first is not None, "gold_annotation.json was not written"
        assert first["schema"] == 1
        assert len(first["frames"]) == 30
        assert first["saved_at"].endswith("Z")

        # A state change must reach disk within the 300 ms debounce.
        page.click(".nonebtn[data-c='mixer']")
        page.wait_for_timeout(900)
        second = disk_json(page)
        assert second["saved_at"] > first["saved_at"], "saved_at did not advance"
        assert any(r["none"]["mixer"] for r in second["frames"].values())

        # Reload must prefer the disk copy over browser storage.
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function(
            "() => document.getElementById('diskChip').dataset.state === 'ok'",
            timeout=5000)
        page.wait_for_selector(".nonebtn[data-c='mixer'].on", timeout=5000)

        # Import still works and reaches disk.
        page.set_input_files("#importFile", str(BACKUP))
        page.wait_for_function(
            "() => document.getElementById('progress').textContent.trim() === '13 / 30 done'",
            timeout=5000)
        page.wait_for_timeout(900)
        imported = disk_json(page)
        assert sum(1 for r in imported["frames"].values() if r["done"]) == 13

        # Three rolling backups exist after the writes above.
        for n in (1, 2, 3):
            assert disk_json(page, "gold_annotation.backups/gold_annotation.%d.json" % n) is not None

        browser.close()
    print("gold disk autosave check: PASS")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run the check and confirm it fails**

Run: `& "C:\Python314\python.exe" tests/gold_disk_autosave_check.py`
Expected: FAIL with a timeout waiting for `#diskBtn` (the button does not exist yet).

---

### Task 2: Add the autosave controls to the page

**Files:**
- Modify: `reports/annotation/gold_set/annotate.html:104-105`, `:117`

- [ ] **Step 1: Add CSS for the status chip**, immediately before `</style>`:

```css
  #diskChip[data-state="ok"]{color:#57b8a5;border-color:#57b8a5}
  #diskChip[data-state="warn"]{color:#f0a13c;border-color:#f0a13c}
  #diskChip[data-state="bad"]{color:#e8735a;border-color:#e8735a}
```

- [ ] **Step 2: Add the buttons to the header after the Export button**:

```html
  <button class="ghost" id="diskBtn">Enable autosave</button>
  <button class="ghost" id="resumeBtn" hidden>Resume autosave</button>
  <span class="tag" id="diskChip" data-state="warn">BROWSER STORAGE ONLY</span>
```

---

### Task 3: Implement `DiskStore` and wire it into save/load/import

**Files:**
- Modify: `reports/annotation/gold_set/annotate.html:200`, `:221`, `:466-478`

- [ ] **Step 1: Change the initial state declaration at line 200**

Replace:
```js
  let state=loadState();
```
with:
```js
  let state={schema:1,saved_at:"",frames:{}};
```

- [ ] **Step 2: Replace `save()` at line 221 with the timestamped version**

```js
  function nowIso(){return new Date().toISOString().replace(/\.\d{3}Z$/,"Z");}
  function save(){
    state.saved_at=nowIso();
    try{localStorage.setItem(KEY,JSON.stringify(state));}catch(e){}
    DiskStore.write(state);
  }
```

- [ ] **Step 3: Insert the `DiskStore` module immediately after `save()` and before `function rec(f)`**

```js
  const DiskStore=(function(){
    const DB="gold_disk_store", STORE="handles";
    const MAIN="gold_annotation.json", BAKDIR="gold_annotation.backups", NBAK=3;
    let dir=null, granted=false, chain=Promise.resolve(), timer=null, pending=null;
    function chip(text,state){const el=$("diskChip");el.textContent=text;el.dataset.state=state;}
    function buttons(){$("resumeBtn").hidden=!dir||granted;}
    function openDb(){return new Promise((res,rej)=>{
      const q=indexedDB.open(DB,1);
      q.onupgradeneeded=()=>q.result.createObjectStore(STORE);
      q.onsuccess=()=>res(q.result); q.onerror=()=>rej(q.error);
    });}
    function getHandle(){return openDb().then(db=>new Promise((res,rej)=>{
      const q=db.transaction(STORE,"readonly").objectStore(STORE).get("folder");
      q.onsuccess=()=>res(q.result||null); q.onerror=()=>rej(q.error);
    }));}
    function setHandle(h){return openDb().then(db=>new Promise((res,rej)=>{
      const tx=db.transaction(STORE,"readwrite");
      tx.objectStore(STORE).put(h,"folder");
      tx.oncomplete=()=>res(); tx.onerror=()=>rej(tx.error);
    }));}
    function perm(h){return h.queryPermission?h.queryPermission({mode:"readwrite"}):Promise.resolve("granted");}
    async function writeFile(d,name,text){
      const fh=await d.getFileHandle(name,{create:true});
      const w=await fh.createWritable(); await w.write(text); await w.close();
    }
    async function readFile(d,name){
      try{return await (await (await d.getFileHandle(name)).getFile()).text();}catch(e){return null;}
    }
    async function rotate(d){
      const b=await d.getDirectoryHandle(BAKDIR,{create:true});
      const texts=[];
      for(let i=1;i<=NBAK;i++)texts.push(await readFile(b,"gold_annotation."+i+".json"));
      for(let i=NBAK;i>=1;i--){
        const name="gold_annotation."+i+".json";
        if(i===NBAK){try{await b.removeEntry(name);}catch(e){}}
        else if(texts[i-1]!=null)await writeFile(b,"gold_annotation."+(i+1)+".json",texts[i-1]);
      }
      const main=await readFile(d,MAIN);
      if(main!=null)await writeFile(b,"gold_annotation.1.json",main);
    }
    async function doWrite(s){
      if(!dir){chip("BROWSER STORAGE ONLY","warn");return;}
      try{
        const p=await perm(dir);
        granted=p==="granted";
        if(!granted){chip("RESUME AUTOSAVE","warn");buttons();return;}
        await rotate(dir);
        await writeFile(dir,MAIN,JSON.stringify({schema:1,saved_at:nowIso(),frames:s.frames},null,2)+"\n");
        chip("DISK AUTOSAVE ON","ok");
      }catch(e){chip("DISK SAVE FAILED — EXPORT NOW","bad");}
    }
    function queue(s){chain=chain.then(()=>doWrite(s)).catch(()=>{});}
    return {
      async read(){
        try{
          const h=await getHandle(); if(!h)return {status:"no_handle"};
          const p=await perm(h); granted=p==="granted"; dir=h; buttons();
          if(!granted){chip("RESUME AUTOSAVE","warn");return {status:"permission"};}
          const txt=await readFile(h,MAIN); if(txt==null)return {status:"no_file"};
          const obj=JSON.parse(txt);
          if(!obj||obj.schema!==1||!obj.frames||typeof obj.frames!=="object")return {status:"invalid"};
          chip("DISK AUTOSAVE ON","ok");
          return {status:"ok",state:obj};
        }catch(e){chip("DISK READ FAILED — EXPORT NOW","bad");return {status:"error",error:e};}
      },
      async enable(h){
        dir=h;
        try{await setHandle(h);}catch(e){}
        const p=await perm(h); granted=p==="granted"; buttons();
        chip(granted?"DISK AUTOSAVE ON":"RESUME AUTOSAVE",granted?"ok":"warn");
        if(granted)queue(state);
      },
      async resume(){
        if(!dir)dir=await getHandle();
        if(!dir)return;
        try{
          const p=await dir.requestPermission({mode:"readwrite"});
          granted=p==="granted"; buttons();
          chip(granted?"DISK AUTOSAVE ON":"DISK SAVE FAILED — EXPORT NOW",granted?"ok":"bad");
          if(granted&&pending)queue(pending);
        }catch(e){chip("DISK SAVE FAILED — EXPORT NOW","bad");}
      },
      write(s){
        pending=s;
        if(timer)clearTimeout(timer);
        timer=setTimeout(()=>{timer=null;queue(pending);},300);
      }
    };
  })();
```

- [ ] **Step 4: Stamp imported state as newest**, inside the `reader.onload` handler. Replace:

```js
try{const o=JSON.parse(reader.result);state=o.annotation&&o.annotation.frames?o.annotation:o;Object.keys(history).forEach(k=>delete history[k]);save();renderList();loadFrame(current);}
```

with:

```js
try{const o=JSON.parse(reader.result);state=o.annotation&&o.annotation.frames?o.annotation:o;state.saved_at=nowIso();Object.keys(history).forEach(k=>delete history[k]);save();renderList();loadFrame(current);}
```

- [ ] **Step 5: Wire the buttons and replace the startup call** near lines 475–478. Replace:

```js
  $("helpBtn").onclick=()=>$("help").showModal();
  $("closeHelp").onclick=()=>$("help").close();

  renderList(); loadFrame(0);
```

with:

```js
  $("helpBtn").onclick=()=>$("help").showModal();
  $("closeHelp").onclick=()=>$("help").close();
  $("diskBtn").onclick=async()=>{
    if(!window.showDirectoryPicker){alert("Disk autosave needs Chromium. Use Export instead.");return;}
    try{const h=await window.showDirectoryPicker({mode:"readwrite"});await DiskStore.enable(h);}catch(e){}
  };
  $("resumeBtn").onclick=()=>DiskStore.resume();

  async function bootDisk(){
    const browser=loadState();
    const disk=await DiskStore.read();
    if(disk.status==="ok"&&String(disk.state.saved_at||"")>=String(browser.saved_at||"")){
      state=disk.state;
      try{localStorage.setItem(KEY,JSON.stringify(state));}catch(e){}
    }else{
      state=browser;
    }
    if(!state.saved_at)state.saved_at=nowIso();
    renderList(); loadFrame(0);
  }
  bootDisk();
```

---

### Task 4: Run the browser check

- [ ] **Step 1: Run it**

Run: `& "C:\Python314\python.exe" tests/gold_disk_autosave_check.py`
Expected: `gold disk autosave check: PASS`

- [ ] **Step 2: If it fails, read the assertion** — do not add fixes on top of each other. Return to the failing step in Task 3.

---

### Task 5: Real-browser verification with a server restart

**Files:** none

- [ ] **Step 1: Open the page in the real browser**

Open `http://127.0.0.1:8766/reports/annotation/gold_set/annotate.html`.

- [ ] **Step 2: Enable autosave**

Click **Enable autosave** and choose `G:\C\backup`. The chip must read `DISK AUTOSAVE ON`.

- [ ] **Step 3: Import the real backup**

Click **Import progress**, choose `G:\C\backup\gold_annotation (1).json`. The header must read `13 / 30 done`.

- [ ] **Step 4: Prove a change is written**

Press **None TH** on the current frame, wait one second, and confirm `G:\C\backup\gold_annotation.json` exists and contains the change.

- [ ] **Step 5: Prove the server crash is survivable**

Stop the process listening on 8766, restart it with the command in §7 of the README, reopen the page, and confirm `13 / 30 done` and the **None TH** decision are still present.

- [ ] **Step 6: Prove backups rotate**

Make three more changes and confirm `G:\C\backup\gold_annotation.backups\` contains `gold_annotation.1.json`, `.2.json`, `.3.json`.

---

### Task 6: Commit

- [ ] **Step 1: Stage and commit**

```bash
git add reports/annotation/gold_set/annotate.html tests/gold_disk_autosave_check.py
git commit -m "feat: disk autosave with rolling backups for gold-set annotation"
```

Expected: a single commit touching exactly those two files.

---

## Self-review notes

- Every spec requirement has a task: folder handle (Task 3.3), debounced disk write (Task 3.3/3.2), three backups (Task 3.3), newer-of-two load (Task 3.5), failure chip (Task 3.3), import compatibility (Task 3.4), verification (Tasks 4–5).
- No placeholder text; all code is literal.
- Interface names are consistent: `DiskStore.read/enable/resume/write`, `nowIso`, `save`, `state.saved_at`.
- Browser assertions use rendered selectors and allowed chip states, not source strings.
