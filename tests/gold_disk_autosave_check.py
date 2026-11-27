"""Manual Playwright check for standalone gold-set disk autosave.

The 8766 server must already be running. The fake directory handle keeps the
check hermetic: no real folder or owner browser profile is written.
"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8766/reports/annotation/gold_set/annotate.html"
_env_chrome = os.environ.get("CHROME_EXECUTABLE_PATH")
CHROME = (_env_chrome if _env_chrome and Path(_env_chrome).is_file()
          else r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe")
BACKUP = Path(r"G:\C\backup\gold_annotation (1).json")

FAKE_FS = r"""
(() => {
  // sessionStorage keeps the fake disk across reloads within this browser context.
  const files = {
    get(n) { const v = sessionStorage.getItem("fake:" + n); return v === null ? undefined : v; },
    set(n, v) { sessionStorage.setItem("fake:" + n, String(v)); },
    delete(n) { sessionStorage.removeItem("fake:" + n); }
  };
  function fh(name) {
    return {
      name,
      async getFile() {
        if (files.get(name) === undefined) throw new Error("not found");
        return new File([files.get(name)], name);
      },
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
  // The fake handle has methods, so real IndexedDB cannot clone it. Stub IDB
  // with a request shim so the remembered handle survives a reload.
  function req(value) {
    const r = { result: value };
    Object.defineProperty(r, "onsuccess", {
      configurable: true, set(fn) { queueMicrotask(() => fn && fn()); }, get() { return null; }
    });
    Object.defineProperty(r, "onerror", {
      configurable: true, set(fn) {}, get() { return null; }
    });
    return r;
  }
  const fakeDb = {
    createObjectStore() {},
    transaction() {
      return {
        objectStore() {
          return { get() { return req(root); }, put() { return req(undefined); } };
        },
        set oncomplete(fn) { queueMicrotask(() => fn && fn()); },
        set onerror(fn) {}
      };
    }
  };
  Object.defineProperty(window, "indexedDB", {
    configurable: true, value: { open() { return req(fakeDb); } }
  });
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
        assert second["saved_at"] >= first["saved_at"], "saved_at went backwards"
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

        # A fourth save fills the third backup slot.
        page.click(".nonebtn[data-c='telehandler']")
        page.wait_for_timeout(900)

        # Three rolling backups exist after the writes above.
        for n in (1, 2, 3):
            assert disk_json(page, "gold_annotation.backups/gold_annotation.%d.json" % n) is not None

        browser.close()
    print("gold disk autosave check: PASS")


if __name__ == "__main__":
    main()
