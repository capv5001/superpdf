const form = document.querySelector("#compress-form");
const workspace = document.querySelector(".workspace");
const dropZone = document.querySelector("#drop-zone");
const fileInput = document.querySelector("#file-input");
const browseButton = document.querySelector("#browse-button");
const fileLabel = document.querySelector("#file-label");
const fileHint = document.querySelector("#file-hint");
const submitButton = document.querySelector("#submit-button");
const errorMessage = document.querySelector("#form-error");
const progressView = document.querySelector("#progress-view");
const progressFilename = document.querySelector("#progress-filename");
const progressNumber = document.querySelector("#progress-number");
const progressBar = document.querySelector("#progress-bar");
const progressPhase = document.querySelector("#progress-phase");
const progressSize = document.querySelector("#progress-size");
const resultView = document.querySelector("#result-view");
const resultSummary = document.querySelector("#result-summary");
const originalSize = document.querySelector("#original-size");
const compressedSize = document.querySelector("#compressed-size");
const savingPercent = document.querySelector("#saving-percent");
const downloadButton = document.querySelector("#download-button");
const restartButton = document.querySelector("#restart-button");

let selectedFile = null;
let fakeProgress = 0;
let progressTimer = null;

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** index).toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

function setFile(file) {
  errorMessage.textContent = "";
  if (!file) return;
  if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
    errorMessage.textContent = "Selecciona un archivo PDF.";
    return;
  }
  if (file.size > 100 * 1024 * 1024) {
    errorMessage.textContent = "El archivo supera el limite de 100 MB.";
    return;
  }
  selectedFile = file;
  fileLabel.textContent = file.name;
  fileHint.textContent = formatBytes(file.size);
  dropZone.classList.add("has-file");
  submitButton.disabled = false;
}

function showProgress() {
  workspace.hidden = true;
  resultView.hidden = true;
  progressView.hidden = false;
  progressFilename.textContent = selectedFile.name;
  progressSize.textContent = formatBytes(selectedFile.size);
  fakeProgress = 8;
  renderProgress("Subiendo archivo");
  progressTimer = window.setInterval(() => {
    if (fakeProgress < 86) {
      fakeProgress += Math.max(1, Math.round((88 - fakeProgress) / 10));
      renderProgress(progressPhase.textContent);
    }
  }, 650);
}

function renderProgress(phase) {
  progressNumber.textContent = `${Math.min(fakeProgress, 99)}%`;
  progressBar.style.width = `${Math.min(fakeProgress, 99)}%`;
  progressPhase.textContent = phase;
  progressBar.classList.toggle("is-indeterminate", fakeProgress >= 86);
}

function finishProgress() {
  window.clearInterval(progressTimer);
  fakeProgress = 100;
  progressNumber.textContent = "100%";
  progressBar.style.width = "100%";
  progressBar.classList.remove("is-indeterminate");
}

function showResult(job) {
  finishProgress();
  window.setTimeout(() => {
    progressView.hidden = true;
    resultView.hidden = false;
    const saved = Math.max(0, job.saved_percent || 0);
    resultSummary.textContent = `${job.filename} se redujo ${saved.toFixed(1)}%.`;
    originalSize.textContent = formatBytes(job.original_bytes);
    compressedSize.textContent = formatBytes(job.compressed_bytes);
    savingPercent.textContent = `${saved.toFixed(1)}%`;
    downloadButton.href = job.download_url;
  }, 350);
}

async function pollJob(jobId) {
  for (;;) {
    await new Promise((resolve) => window.setTimeout(resolve, 900));
    const response = await fetch(`/api/jobs/${jobId}`);
    if (!response.ok) throw new Error("Se perdio el estado de la compresion.");
    const job = await response.json();
    if (job.status === "processing") renderProgress(job.phase);
    if (job.status === "done") return job;
    if (job.status === "error") throw new Error(job.error || "No se pudo comprimir el PDF.");
  }
}

function reset() {
  selectedFile = null;
  fileInput.value = "";
  fileLabel.textContent = "Selecciona un archivo PDF";
  fileHint.textContent = "o arrastralo aqui · maximo 100 MB";
  dropZone.classList.remove("has-file");
  submitButton.disabled = true;
  errorMessage.textContent = "";
  progressView.hidden = true;
  resultView.hidden = true;
  workspace.hidden = false;
}

browseButton.addEventListener("click", (event) => {
  event.stopPropagation();
  fileInput.click();
});
dropZone.addEventListener("click", () => fileInput.click());
dropZone.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    fileInput.click();
  }
});
fileInput.addEventListener("change", () => setFile(fileInput.files[0]));
["dragenter", "dragover"].forEach((name) => dropZone.addEventListener(name, (event) => {
  event.preventDefault();
  dropZone.classList.add("is-dragging");
}));
["dragleave", "drop"].forEach((name) => dropZone.addEventListener(name, (event) => {
  event.preventDefault();
  dropZone.classList.remove("is-dragging");
}));
dropZone.addEventListener("drop", (event) => setFile(event.dataTransfer.files[0]));

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!selectedFile) return;
  errorMessage.textContent = "";
  showProgress();

  const data = new FormData();
  data.append("file", selectedFile);
  data.append("profile", new FormData(form).get("profile"));
  data.append("grayscale", document.querySelector("#grayscale").checked ? "true" : "false");

  try {
    const response = await fetch("/api/jobs", { method: "POST", body: data });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || "No se pudo subir el PDF.");
    fakeProgress = Math.max(fakeProgress, 30);
    renderProgress("Esperando turno");
    showResult(await pollJob(payload.id));
  } catch (error) {
    window.clearInterval(progressTimer);
    reset();
    errorMessage.textContent = error.message;
  }
});

restartButton.addEventListener("click", reset);
