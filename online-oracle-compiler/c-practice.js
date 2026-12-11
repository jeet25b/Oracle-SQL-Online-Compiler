(() => {
  const root = document.querySelector(".c-practice[data-user-id]");
  const configElement = document.getElementById("cPracticeConfig");
  if (!root || !configElement) return;

  const config = JSON.parse(configElement.textContent);
  const prefixHost = document.getElementById("practicePrefixEditor");
  const codeHost = document.getElementById("practiceCodeEditor");
  const suffixHost = document.getElementById("practiceSuffixEditor");
  const submitButton = document.getElementById("practiceSubmit");
  const feedback = document.getElementById("practiceFeedback");
  const diagnostics = document.getElementById("practiceDiagnostics");
  const runnerStatus = document.getElementById("practiceRunnerStatus");
  let codeEditor;
  let busy = false;

  function currentTheme() {
    return document.documentElement.dataset.theme === "light" ? "vs" : "vs-dark";
  }

  async function responseData(response) {
    const type = response.headers.get("content-type") || "";
    if (!type.includes("application/json")) throw new Error("Your portal login may have expired. Sign in again.");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "The practice request failed.");
    return data;
  }

  async function checkRunner() {
    try {
      const data = await responseData(await fetch("/api/compiler/native/status", {
        credentials: "same-origin",
        cache: "no-store",
      }));
      runnerStatus.textContent = data.message;
    } catch (error) {
      runnerStatus.textContent = error.message;
    }
  }

  function setFeedback(message, state) {
    feedback.textContent = message;
    feedback.dataset.state = state || "";
  }

  async function submit() {
    if (busy || !codeEditor) return;
    busy = true;
    submitButton.disabled = true;
    diagnostics.hidden = true;
    setFeedback("Compiling and checking your code…", "working");
    try {
      const csrf = root.querySelector("[name=csrfmiddlewaretoken]").value;
      const data = await responseData(await fetch("/api/portal/c-practice/submit", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrf,
        },
        body: JSON.stringify({
          slug: config.slug,
          editableCode: codeEditor.getValue(),
        }),
      }));
      setFeedback(`${data.feedback} (${data.passedCases}/${data.totalCases} checks)`, data.passed ? "passed" : "failed");
      if (data.diagnostics) {
        diagnostics.textContent = data.diagnostics;
        diagnostics.hidden = false;
      }
    } catch (error) {
      setFeedback(error.message, "failed");
    } finally {
      busy = false;
      submitButton.disabled = !codeEditor;
    }
  }

  function initializeEditors() {
    const monaco = window.monaco;
    if (!monaco) {
      setFeedback("The code editor could not be loaded. Refresh the page and try again.", "failed");
      return;
    }
    const savedKey = `c-practice-draft:${root.dataset.userId}:${config.slug}`;
    let starter = config.starterCode;
    try {
      const saved = localStorage.getItem(savedKey);
      if (saved !== null) starter = saved;
    } catch {}

    const shared = {
      language: "c",
      theme: currentTheme(),
      fontFamily: "DM Mono, Consolas, monospace",
      fontSize: 14,
      automaticLayout: true,
      minimap: { enabled: false },
      folding: false,
      scrollBeyondLastLine: false,
      wordWrap: "on",
      tabSize: 4,
      glyphMargin: false,
      lineNumbersMinChars: 2,
      readOnlyMessage: { value: "This scaffold section is locked." },
    };
    monaco.editor.create(prefixHost, {
      ...shared,
      value: config.prefix,
      readOnly: true,
      domReadOnly: true,
      ariaLabel: "Read-only program prefix",
    });
    codeEditor = monaco.editor.create(codeHost, {
      ...shared,
      value: starter,
      readOnly: false,
      domReadOnly: false,
      ariaLabel: "Editable C code",
    });
    monaco.editor.create(suffixHost, {
      ...shared,
      value: config.suffix,
      readOnly: true,
      domReadOnly: true,
      ariaLabel: "Read-only program suffix",
    });
    codeEditor.onDidChangeModelContent(() => {
      try {
        localStorage.setItem(savedKey, codeEditor.getValue());
      } catch {}
    });
    codeEditor.addAction({
      id: "c-practice-submit",
      label: "Check solution",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter],
      run: submit,
    });
    submitButton.disabled = false;
    document.addEventListener("ooc-theme-change", () => monaco.editor.setTheme(currentTheme()));
  }

  submitButton.addEventListener("click", submit);
  if (window.require && window.require.config) {
    window.require.config({ paths: { vs: "/portal/vendor/monaco/vs" } });
    window.require(["vs/editor/editor.main"], initializeEditors, () => {
      setFeedback("The code editor could not be loaded. Refresh the page and try again.", "failed");
    });
  } else {
    setFeedback("The code editor could not be loaded. Refresh the page and try again.", "failed");
  }
  checkRunner();
})();
