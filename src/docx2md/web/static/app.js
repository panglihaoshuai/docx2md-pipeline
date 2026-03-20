const dropZone = document.getElementById("dropZone");
const fileInput = document.getElementById("fileInput");
const jobList = document.getElementById("jobList");
const riskList = document.getElementById("riskList");
const repairBtn = document.getElementById("repairBtn");
const repairOutput = document.getElementById("repairOutput");
const apiKeyInput = document.getElementById("apiKey");
const outputsList = document.getElementById("outputsList");

let selectedJobId = null;

dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("dragover");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("dragover");
});

dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("dragover");
  const files = e.dataTransfer.files;
  handleFiles(files);
});

fileInput.addEventListener("change", (e) => {
  handleFiles(e.target.files);
});

function handleFiles(files) {
  for (const file of files) {
    uploadFile(file);
  }
}

async function uploadFile(file) {
  const formData = new FormData();
  formData.append("file", file);
  const resp = await fetch("/upload", { method: "POST", body: formData });
  if (!resp.ok) {
    alert("Upload failed");
    return;
  }
  await refreshJobs();
}

async function refreshJobs() {
  const resp = await fetch("/jobs");
  const data = await resp.json();
  renderJobs(data.jobs || []);
}

function renderJobs(jobs) {
  jobList.innerHTML = "";
  jobs.forEach((job) => {
    const div = document.createElement("div");
    div.className = "job";
    
    const title = document.createElement("div");
    title.className = "job-title";
    title.textContent = `${job.id} - ${job.status} (${job.stage})`;
    
    // Show error details for failed jobs
    if (job.status === "failed" && job.error) {
      title.style.color = "#dc3545";
      const errorDiv = document.createElement("div");
      errorDiv.className = "job-error";
      errorDiv.textContent = `Error: ${job.error}`;
      div.appendChild(errorDiv);
    }
    
    const progress = document.createElement("div");
    progress.className = "progress";
    const bar = document.createElement("div");
    bar.className = "progress-bar";
    if (job.status === "failed") {
      bar.style.backgroundColor = "#dc3545";
    } else if (job.status === "done") {
      bar.style.backgroundColor = "#28a745";
    }
    bar.style.width = `${job.progress || 0}%`;
    progress.appendChild(bar);

    const btn = document.createElement("button");
    btn.textContent = job.status === "failed" ? "View Error" : "View Risks";
    btn.onclick = () => job.status === "failed" ? showError(job) : loadRisks(job.id);
    if (job.status === "failed") {
      btn.className = "btn-error";
    }

    if (job.status === "done" && job.output_dir) {
      const outDiv = document.createElement("div");
      outDiv.className = "job-output";
      outDiv.innerHTML = `📁 <strong>输出目录:</strong> <code style="font-size: 11px;">${job.output_dir}</code>`;
      div.appendChild(outDiv);
    }

    div.appendChild(title);
    div.appendChild(progress);
    div.appendChild(btn);
    jobList.appendChild(div);
  });
}

function showError(job) {
  const errorMsg = job.error || "Unknown error";
  alert(`转换失败!\n\n错误信息:\n${errorMsg}`);
}

async function loadRisks(jobId) {
  selectedJobId = jobId;
  const resp = await fetch(`/results/${jobId}`);
  const data = await resp.json();
  renderOutputs(data);
  const risks = data.risks || [];
  renderRisks(risks);
  repairBtn.disabled = risks.length === 0;
}

function renderOutputs(data) {
  if (!outputsList) return;
  if (!data || !data.outputs) {
    outputsList.textContent = "No outputs available.";
    return;
  }
  
  const outputDir = document.getElementById("outputDir");
  const outputs = data.outputs;
  const lines = [];
  
  // Show output directory prominently
  if (data.output_dir) {
    outputDir.textContent = data.output_dir;
  } else {
    outputDir.textContent = "Unknown";
  }
  
  // List all output files
  if (outputs.final_md) {
    lines.push(`📝 Final markdown:\n   ${outputs.final_md}`);
  }
  if (outputs.s5_fixed_md) {
    lines.push(`✨ S5 修复后 markdown:\n   ${outputs.s5_fixed_md}`);
  }
  if (outputs.restored_md) {
    lines.push(`📄 Restored markdown:\n   ${outputs.restored_md}`);
  }
  if (outputs.pictures_dir) {
    lines.push(`🖼️  Pictures:\n   ${outputs.pictures_dir}`);
  }
  if (outputs.s5_quality_report) {
    lines.push(`🔍 S5 Quality report:\n   ${outputs.s5_quality_report}`);
  }
  if (outputs.integrity_report) {
    lines.push(`✅ Integrity report:\n   ${outputs.integrity_report}`);
  }
  if (outputs.review_list) {
    lines.push(`📋 Review list:\n   ${outputs.review_list}`);
  }
  
  outputsList.textContent = lines.join("\n\n");
  
  // Render S5 quality report if available
  renderS5QualityReport(data.s5_quality_report);
}

function renderS5QualityReport(s5Report) {
  // Remove existing S5 section if any
  const existing = document.getElementById("s5QualitySection");
  if (existing) existing.remove();
  
  if (!s5Report) return;
  
  const resultsSection = document.getElementById("results");
  const s5Div = document.createElement("div");
  s5Div.id = "s5QualitySection";
  s5Div.className = "s5-quality";
  
  const stats = s5Report.stats || {};
  const status = s5Report.status || "unknown";
  
  let statusText = "✅ 通过";
  let statusColor = "#4caf50";
  if (status === "skipped") {
    statusText = "⏭️ 跳过 (LM Studio 未运行)";
    statusColor = "#ff9800";
  } else if (status === "issues_found") {
    statusText = "⚠️ 发现问题";
    statusColor = "#ff5722";
  }
  
  s5Div.innerHTML = `
    <div class="s5-quality-summary">🔍 S5 AI 质量检查</div>
    <div style="margin-bottom: 8px;">
      <strong>状态:</strong> <span style="color: ${statusColor}">${statusText}</span>
    </div>
    <div style="font-size: 12px; color: #666;">
      <div>📊 检查 Bundle: ${stats.total_bundles_checked || 0}</div>
      <div>❌ 问题总数: ${stats.total_issues || 0} 
        (高: ${stats.high_issues || 0} | 
         中: ${stats.medium_issues || 0} | 
         低: ${stats.low_issues || 0})</div>
      <div>🔧 自动修复: ${stats.auto_fixed || 0}</div>
      <div>👤 需人工处理: ${stats.manual_fix_required || 0}</div>
    </div>
  `;
  
  resultsSection.insertBefore(s5Div, document.getElementById("riskList"));
}

function renderRisks(risks) {
  riskList.innerHTML = "";
  risks.forEach((risk) => {
    const div = document.createElement("div");
    div.className = "risk-item";
    const title = document.createElement("div");
    title.textContent = `${risk.source} ${risk.severity} @ line ${risk.line}`;
    const pre = document.createElement("pre");
    pre.textContent = `${risk.context_before}\n${risk.context_line}\n${risk.context_after}`;
    div.appendChild(title);
    div.appendChild(pre);
    riskList.appendChild(div);
  });
}

repairBtn.addEventListener("click", async () => {
  if (!selectedJobId) return;
  const apiKey = apiKeyInput.value.trim();
  const resp = await fetch("/repair", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ job_id: selectedJobId, risk_ids: [], api_key: apiKey || null }),
  });
  const data = await resp.json();
  repairOutput.textContent = data.suggestions || "No suggestions";
});

setInterval(refreshJobs, 1000);
refreshJobs();
