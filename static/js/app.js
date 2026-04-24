'use strict';

// ── DOM ───────────────────────────────────────────────────
const fileInput      = document.getElementById('resume-file');
const dropZone       = document.getElementById('drop-zone');
const fileChosen     = document.getElementById('file-chosen');
const spinner        = document.getElementById('spinner');
const errorBanner    = document.getElementById('error-banner');
const dashboard      = document.getElementById('dashboard');
const placeholder    = document.getElementById('placeholder-state');
const analyzeBtn     = document.getElementById('analyze-btn');

// ── Drag & drop ───────────────────────────────────────────
dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.classList.add('dragover'); });
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
dropZone.addEventListener('drop', e => {
  e.preventDefault(); dropZone.classList.remove('dragover');
  if (e.dataTransfer.files.length) { fileInput.files = e.dataTransfer.files; showFile(fileInput.files[0].name); }
});
fileInput.addEventListener('change', () => { if (fileInput.files.length) showFile(fileInput.files[0].name); });
function showFile(name) { fileChosen.textContent = '📄 ' + name; fileChosen.style.display = 'block'; }

// ── Tab switching ─────────────────────────────────────────
document.getElementById('tab-bar').addEventListener('click', e => {
  const btn = e.target.closest('.tab-btn');
  if (!btn) return;
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.querySelectorAll('.tab-panel').forEach(p => p.style.display = 'none');
  btn.classList.add('active');
  document.getElementById('tab-' + btn.dataset.tab).style.display = 'block';
});

// ── Scroll helper ─────────────────────────────────────────
function scrollToSection(id) {
  const el = document.getElementById(id);
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// ── Analyze ───────────────────────────────────────────────
async function submitForm() {
  clearError();
  const jd = document.getElementById('job-desc').value.trim();
  if (!fileInput.files.length) return showError('Please upload a PDF resume.');
  if (!jd) return showError('Please paste a job description.');

  const fd = new FormData();
  fd.append('resume', fileInput.files[0]);
  fd.append('job_description', jd);

  setLoading(true);
  try {
    const res = await fetch('/analyze', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok) return showError(data.error || 'Server error. Try again.');
    renderDashboard(data);
  } catch { showError('Network error. Make sure Flask is running on port 5000.'); }
  finally { setLoading(false); }
}

// ── Render ────────────────────────────────────────────────
function renderDashboard(d) {
  // Score hero
  const score = d.ats_score;
  document.getElementById('ats-score-display').textContent = score;
  document.getElementById('score-grade').textContent = grade(score);
  document.getElementById('pill-match').textContent  = 'Match: ' + d.match_percentage + '%';
  document.getElementById('pill-ai').textContent     = 'AI: ' + d.ai_detection.level;
  document.getElementById('pill-skills').textContent = 'Skills: ' + d.resume_skills.length;

  // Metric cards
  document.getElementById('m-match').textContent       = d.match_percentage + '%';
  document.getElementById('m-skills-found').textContent = d.resume_skills.length;
  document.getElementById('m-missing').textContent      = d.missing_skills.length;

  // Breakdown bars
  animateBar('bar-kw',  document.getElementById('val-kw'),  d.breakdown.keyword,    40, 'm-green');
  animateBar('bar-sk',  document.getElementById('val-sk'),  d.breakdown.skills,     30, 'm-blue');
  animateBar('bar-fmt', document.getElementById('val-fmt'), d.breakdown.formatting, 30, 'm-orange');

  // Formatting issues
  const fi = document.getElementById('fmt-issues');
  fi.innerHTML = '';
  if (!d.formatting_issues.length) {
    fi.innerHTML = '<div class="issue-item" style="color:var(--primary);background:var(--primary-light)">✅ No formatting issues detected!</div>';
  } else {
    d.formatting_issues.forEach(i => {
      const div = document.createElement('div'); div.className = 'issue-item';
      div.textContent = i; fi.appendChild(div);
    });
  }

  // Skills
  renderChips('resume-skills', d.resume_skills, 'chip-green', '✅ No skills detected');
  renderChips('missing-skills', d.missing_skills, 'chip-red', '🎉 All key skills present!');

  // Suggestions
  const sl = document.getElementById('suggestions-list');
  sl.innerHTML = '';
  d.suggestions.forEach(s => {
    const div = document.createElement('div'); div.className = 'suggestion-item';
    div.innerHTML = `<span class="sug-icon">${s.slice(0,2)}</span><span>${s.slice(2).trim()}</span>`;
    sl.appendChild(div);
  });

  // AI detection
  const lvl = d.ai_detection.level;
  const aiBadge = document.getElementById('ai-badge-main');
  aiBadge.textContent = 'AI Writing: ' + lvl;
  aiBadge.className = 'ai-badge ' + lvl;
  document.getElementById('pill-ai').textContent = 'AI: ' + lvl;

  const fp = document.getElementById('flagged-phrases');
  fp.innerHTML = '';
  if (d.ai_detection.flagged_phrases.length) {
    d.ai_detection.flagged_phrases.forEach(p => {
      const sp = document.createElement('span'); sp.className = 'flagged-phrase'; sp.textContent = p; fp.appendChild(sp);
    });
  } else fp.innerHTML = '<span class="empty-state">No generic phrases detected 👍</span>';

  document.getElementById('ai-notes').innerHTML =
    (d.ai_detection.low_variance_sentences ? '⚠️ Sentence structure appears repetitive.<br>' : '') +
    (d.ai_detection.repetitive_starters    ? '⚠️ Many sentences start with the same word.' : '');

  // Show dashboard
  placeholder.style.display = 'none';
  dashboard.style.display = 'block';
  dashboard.style.opacity = '0'; dashboard.style.transform = 'translateY(16px)';
  dashboard.style.transition = 'opacity .4s ease, transform .4s ease';
  requestAnimationFrame(() => requestAnimationFrame(() => {
    dashboard.style.opacity = '1'; dashboard.style.transform = 'translateY(0)';
  }));

  // Scroll to dashboard on mobile
  if (window.innerWidth < 860) scrollToSection('dashboard');
}

// ── Helpers ───────────────────────────────────────────────
function animateBar(barId, valEl, value, max, colorClass) {
  const fill = document.getElementById(barId);
  fill.style.width = '0%';
  valEl.textContent = value + '/' + max;
  valEl.className = 'progress-val ' + colorClass;
  setTimeout(() => { fill.style.width = ((value / max) * 100) + '%'; }, 200);
}

function renderChips(containerId, items, cls, emptyMsg) {
  const el = document.getElementById(containerId);
  el.innerHTML = '';
  if (!items.length) { el.innerHTML = `<span class="empty-state">${emptyMsg}</span>`; return; }
  items.forEach(item => {
    const chip = document.createElement('span');
    chip.className = 'chip ' + cls; chip.textContent = item; el.appendChild(chip);
  });
}

function grade(score) {
  if (score >= 85) return '🏆 Excellent';
  if (score >= 70) return '👍 Good';
  if (score >= 50) return '⚠️ Needs Work';
  return '❌ Poor Match';
}

function setLoading(on) {
  spinner.classList.toggle('active', on);
  analyzeBtn.disabled = on;
  analyzeBtn.textContent = on ? 'Analyzing…' : '🔍 Analyze My Resume';
}
function showError(msg) { errorBanner.textContent = msg; errorBanner.classList.add('show'); }
function clearError() { errorBanner.classList.remove('show'); }

function resetAll() {
  fileInput.value = '';
  fileChosen.style.display = 'none';
  document.getElementById('job-desc').value = '';
  clearError();
  dashboard.style.display = 'none';
  placeholder.style.display = 'block';
}

// ── Humanize ──────────────────────────────────────────────
async function humanizeText() {
  const text = document.getElementById('humanize-input').value.trim();
  if (!text) { alert('Paste some text first.'); return; }

  const btn = document.getElementById('humanize-btn');
  const sp  = document.getElementById('humanize-spinner');
  btn.disabled = true; sp.classList.add('active');
  document.getElementById('humanize-result').style.display = 'none';

  try {
    const res = await fetch('/humanize', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text })
    });
    const data = await res.json();
    if (!res.ok) { alert(data.error || 'Error'); return; }
    document.getElementById('orig-box').textContent = data.original;
    document.getElementById('hum-box').textContent  = data.humanized;
    document.getElementById('humanize-result').style.display = 'block';
  } catch { alert('Network error.'); }
  finally { btn.disabled = false; sp.classList.remove('active'); }
}

function clearHumanize() {
  document.getElementById('humanize-input').value = '';
  document.getElementById('humanize-result').style.display = 'none';
}

document.getElementById('copy-btn').addEventListener('click', () => {
  const text = document.getElementById('hum-box').textContent;
  navigator.clipboard.writeText(text).then(() => {
    const btn = document.getElementById('copy-btn');
    btn.textContent = '✅ Copied!';
    setTimeout(() => btn.textContent = '📋 Copy Result', 1600);
  });
});
