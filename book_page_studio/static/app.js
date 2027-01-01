const byId = (id) => document.getElementById(id);

const state = {
  sessionId: null,
  config: null,
  uploads: [],
  preparedText: null,
  candidates: [],
  decisions: {},
  rendering: false,
};

async function api(url, options = {}) {
  const response = await fetch(url, options);
  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await response.json() : null;
  if (!response.ok) {
    const detail = data && data.detail ? data.detail : `Request failed (${response.status}).`;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return data;
}

function setStatus(id, message, type = "") {
  const element = byId(id);
  element.textContent = message;
  element.className = `status${type ? ` ${type}` : ""}`;
}

async function ensureSession() {
  if (state.sessionId) return state.sessionId;
  const data = await api("/api/sessions", { method: "POST" });
  state.sessionId = data.session_id;
  return state.sessionId;
}

function clearResults() {
  byId("results").classList.add("hidden");
  byId("rendered-previews").replaceChildren();
  byId("download-list").replaceChildren();
  byId("browser-preview").classList.remove("hidden");
  byId("preview-mode").textContent = "Browser approximation";
}

function updateRenderButton() {
  const metadataReady = ["book-title", "author", "year", "chapter"].every(
    (id) => byId(id).value.trim().length > 0,
  );
  const margin = Number(byId("bottom-margin").value);
  const marginReady = Number.isInteger(margin) && margin >= 120 && margin <= 600;
  const confirmed = ["confirm-metadata", "confirm-boundaries", "confirm-text"].every(
    (id) => byId(id).checked,
  );
  byId("render-button").disabled = !(
    state.preparedText && metadataReady && marginReady && confirmed && !state.rendering
  );
}

function updateBrowserPreview() {
  byId("preview-title").textContent = byId("book-title").value.trim() || "Book title";
  byId("preview-author").textContent = byId("author").value.trim() || "Author";
  byId("preview-year").textContent = byId("year").value.trim() || "Year";
  byId("preview-chapter").textContent = byId("chapter").value.trim() || "Chapter";
  byId("preview-body").textContent = state.preparedText
    ? `\u201c${state.preparedText}\u201d`
    : "Prepare a passage to see its text here. Final wrapping and pagination are computed only after confirmation.";
}

function invalidatePreparedText(message = "No passage prepared yet.") {
  state.preparedText = null;
  byId("normalized-text").textContent = message;
  byId("confirm-text").checked = false;
  byId("confirm-text").disabled = true;
  clearResults();
  updateBrowserPreview();
  updateRenderButton();
}

function invalidateSource() {
  state.candidates = [];
  state.decisions = {};
  byId("hyphen-review").classList.add("hidden");
  byId("hyphen-review").replaceChildren();
  byId("confirm-boundaries").checked = false;
  invalidatePreparedText();
  setStatus("prepare-status", "Source changed. Review the passage again.");
}

function sourcePayload() {
  return {
    source_text: byId("source-text").value,
    start_phrase: byId("start-phrase").value,
    end_phrase: byId("end-phrase").value,
    hyphen_decisions: { ...state.decisions },
  };
}

async function preparePassage() {
  setStatus("prepare-status", "Checking exact boundaries and printed line wraps…");
  byId("prepare-button").disabled = true;
  try {
    const sessionId = await ensureSession();
    const data = await api(`/api/sessions/${sessionId}/prepare`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sourcePayload()),
    });
    state.candidates = data.hyphen_candidates;
    renderHyphenReview();
    if (data.ready) {
      state.preparedText = data.confirmed_text;
      byId("normalized-text").textContent = data.confirmed_text;
      byId("confirm-text").disabled = false;
      setStatus("prepare-status", data.message, "success");
    } else {
      invalidatePreparedText("Hyphen review is required before a final passage can be prepared.");
      setStatus("prepare-status", data.message, "error");
    }
    updateBrowserPreview();
    updateRenderButton();
  } catch (error) {
    invalidatePreparedText("The passage could not be prepared.");
    setStatus("prepare-status", error.message, "error");
  } finally {
    byId("prepare-button").disabled = false;
  }
}

function renderHyphenReview() {
  const container = byId("hyphen-review");
  container.replaceChildren();
  if (!state.candidates.length) {
    container.classList.add("hidden");
    return;
  }
  container.classList.remove("hidden");
  const heading = document.createElement("h3");
  heading.textContent = "Line-end hyphen review";
  const instructions = document.createElement("p");
  instructions.textContent = "Choose remove only for printing hyphenation. Choose keep for a genuine hyphenated word. No decision is inferred.";
  container.append(heading, instructions);

  state.candidates.forEach((candidate) => {
    const wrapper = document.createElement("div");
    wrapper.className = "hyphen-candidate";
    const example = document.createElement("div");
    example.className = "hyphen-example";
    example.textContent = `${candidate.left}  /  ${candidate.right}`;
    const options = document.createElement("div");
    options.className = "hyphen-options";

    [
      ["remove", "Remove hyphen (printed wrap)"],
      ["keep", "Keep hyphen (genuine compound)"],
    ].forEach(([value, labelText]) => {
      const label = document.createElement("label");
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = candidate.id;
      radio.value = value;
      radio.checked = state.decisions[candidate.id] === value;
      radio.addEventListener("change", () => {
        state.decisions[candidate.id] = value;
        invalidatePreparedText("Hyphen decision changed. Review the passage again.");
        setStatus("prepare-status", "Decision recorded. Select Review passage to rebuild the final text.");
      });
      label.append(radio, document.createTextNode(` ${labelText}`));
      options.append(label);
    });
    wrapper.append(example, options);
    container.append(wrapper);
  });
}

function uploadResponseItem(upload) {
  const item = document.createElement("div");
  item.className = "upload-item";
  const image = document.createElement("img");
  image.src = upload.content_url;
  image.alt = `Uploaded source: ${upload.filename}`;
  const details = document.createElement("div");
  const name = document.createElement("div");
  name.className = "upload-name";
  name.textContent = upload.filename;
  const meta = document.createElement("div");
  meta.className = "upload-meta";
  meta.textContent = `${upload.format} · ${upload.width} × ${upload.height} px`;
  details.append(name, meta);
  item.append(image, details);

  if (state.config && state.config.ocr_available) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "secondary";
    button.textContent = "Create OCR draft";
    button.addEventListener("click", () => runOcr(upload, button));
    item.append(button);
  } else {
    const manual = document.createElement("span");
    manual.className = "hint";
    manual.textContent = "Manual transcription";
    item.append(manual);
  }
  return item;
}

function renderUploads() {
  const list = byId("upload-list");
  list.replaceChildren(...state.uploads.map(uploadResponseItem));
}

async function uploadImages() {
  const input = byId("images");
  if (!input.files.length) {
    setStatus("upload-status", "Choose one or more images first.", "error");
    return;
  }
  const form = new FormData();
  Array.from(input.files).forEach((file) => form.append("files", file, file.name));
  byId("upload-button").disabled = true;
  setStatus("upload-status", "Validating and storing originals temporarily…");
  try {
    const sessionId = await ensureSession();
    const data = await api(`/api/sessions/${sessionId}/uploads`, { method: "POST", body: form });
    state.uploads.push(...data.uploads);
    renderUploads();
    input.value = "";
    setStatus("upload-status", `${data.uploads.length} image(s) added in reading order. Originals are unchanged.`, "success");
  } catch (error) {
    setStatus("upload-status", error.message, "error");
  } finally {
    byId("upload-button").disabled = false;
  }
}

async function runOcr(upload, button) {
  button.disabled = true;
  setStatus("upload-status", `Creating an OCR draft for ${upload.filename}…`);
  try {
    const data = await api(upload.ocr_url, { method: "POST" });
    const draft = data.draft_text.trim();
    const existing = byId("source-text").value.trimEnd();
    byId("source-text").value = existing ? `${existing}\n\n${draft}` : draft;
    byId("source-text").dispatchEvent(new Event("input"));
    setStatus("upload-status", "OCR draft added. Review every word and boundary manually; OCR is not confirmed text.", "error");
  } catch (error) {
    setStatus("upload-status", error.message, "error");
  } finally {
    button.disabled = false;
  }
}

async function renderPages() {
  if (!state.preparedText) return;
  state.rendering = true;
  updateRenderButton();
  byId("render-button").textContent = "Rendering and verifying…";
  setStatus("render-status", "Rendering with Pillow, reopening every PNG, and comparing the wrapped text…");
  try {
    const payload = {
      ...sourcePayload(),
      book_title: byId("book-title").value,
      author: byId("author").value,
      year: byId("year").value,
      chapter: byId("chapter").value,
      confirmed_text: state.preparedText,
      bottom_margin: Number(byId("bottom-margin").value),
      confirm_metadata: byId("confirm-metadata").checked,
      confirm_boundaries: byId("confirm-boundaries").checked,
      confirm_text: byId("confirm-text").checked,
    };
    const data = await api(`/api/sessions/${state.sessionId}/render`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showRenderedPages(data);
    setStatus("render-status", `${data.page_count} PNG page(s) rendered and verified.`, "success");
  } catch (error) {
    setStatus("render-status", error.message, "error");
  } finally {
    state.rendering = false;
    byId("render-button").textContent = "Verify and render PNG pages";
    updateRenderButton();
  }
}

function showRenderedPages(data) {
  byId("browser-preview").classList.add("hidden");
  byId("preview-mode").textContent = "Actual verified PNG";
  const previews = data.pages.map((page) => {
    const figure = document.createElement("figure");
    figure.className = "rendered-page";
    const image = document.createElement("img");
    image.src = page.preview_url;
    image.alt = `Verified rendered page ${page.number}`;
    const caption = document.createElement("figcaption");
    caption.textContent = `Page ${page.number} of ${data.page_count}`;
    figure.append(image, caption);
    return figure;
  });
  byId("rendered-previews").replaceChildren(...previews);

  const downloads = data.pages.map((page) => {
    const link = document.createElement("a");
    link.href = page.download_url;
    link.download = page.filename;
    const label = document.createElement("span");
    label.textContent = `Download page ${page.number}`;
    const format = document.createElement("span");
    format.textContent = "PNG";
    link.append(label, format);
    return link;
  });
  byId("download-list").replaceChildren(...downloads);
  byId("verification-summary").textContent = `${data.verification.page_count} page(s) reopened and decoded; exact text, paragraphs, quotes, 76 px spacing, dimensions, DPI, and margin bounds verified.`;
  byId("results").classList.remove("hidden");
}

byId("upload-button").addEventListener("click", uploadImages);
byId("prepare-button").addEventListener("click", preparePassage);
byId("render-button").addEventListener("click", renderPages);
["source-text", "start-phrase", "end-phrase"].forEach((id) => {
  byId(id).addEventListener("input", invalidateSource);
});
["book-title", "author", "year", "chapter"].forEach((id) => {
  byId(id).addEventListener("input", () => {
    byId("confirm-metadata").checked = false;
    clearResults();
    updateBrowserPreview();
    updateRenderButton();
  });
});
byId("bottom-margin").addEventListener("input", () => {
  clearResults();
  updateRenderButton();
});
["confirm-metadata", "confirm-boundaries", "confirm-text"].forEach((id) => {
  byId(id).addEventListener("change", updateRenderButton);
});

async function initialize() {
  try {
    state.config = await api("/api/config");
    byId("upload-limits").textContent = `Up to ${state.config.max_uploads} images, 20 MB each.`;
    byId("bottom-margin").value = state.config.default_bottom_margin;
    byId("ocr-fallback").classList.toggle("hidden", state.config.ocr_available);
    await ensureSession();
  } catch (error) {
    setStatus("upload-status", error.message, "error");
  }
}

initialize();
