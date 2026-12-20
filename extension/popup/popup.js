(() => {
  if (window.__talentFlowPopupInitialized) return;
  window.__talentFlowPopupInitialized = true;

  const el = (id) => document.getElementById(id);

  let state = {
    apiBaseUrl: "http://localhost:8000",
    authenticated: false,
    profile: null,
    activeTabId: null,
    pageContext: null,
    scannedFields: [],
    preparedApp: null,
    existingApp: null,
    isInitializing: false,
    isPreparing: false,
    listenersBound: false,
  };

  function updateLetterStats() {
    const area = el("cover-letter-preview");
    const stats = el("letter-stats");
    if (!area || !stats) return;
    const txt = (area.value || "").trim();
    const words = txt ? txt.split(/\s+/).length : 0;
    stats.textContent = txt ? `${words}w · ${txt.length}c` : "";
  }

  function renderDuplicateStatus(d) {
    const dupEl = el("duplicate-app-banner");
    const dupText = el("duplicate-app-text");
    const stageRow = el("duplicate-stage-row");
    const stageSel = el("quick-stage-select");
    const dlExistingBtn = el("btn-download-existing-cv");
    const forceBtn = el("btn-force-regen");
    const prepBtn = el("btn-prepare-fill");
    const stepBtn = el("btn-fill-step");
    const gmailBtn = el("btn-open-gmail-draft");

    state.existingApp = d && d.already_tracked ? d : null;
    if (!dupEl || !d || !d.already_tracked) {
      dupEl?.classList.add("hidden");
      stageRow?.classList.add("hidden");
      dlExistingBtn?.classList.add("hidden");
      forceBtn?.classList.add("hidden");
      if (prepBtn && state.profile?.profile_uploaded) {
        prepBtn.disabled = false;
        prepBtn.textContent = "⚡ Analyze, Build CV & Auto-Fill";
      }
      if (stepBtn && state.profile?.profile_uploaded) stepBtn.disabled = false;
      if (gmailBtn) gmailBtn.disabled = false;
      return;
    }

    const datePart = d.applied_date ? ` on ${d.applied_date}` : "";
    const isApplied = Boolean(d.already_applied);
    if (dupText) {
      dupText.textContent = isApplied
        ? `✅ Already Applied to ${d.company_name || "this employer"} (${d.status}${datePart}) — CV already sent; duplicate CV creation locked.`
        : `🔖 Saved on Tracker (${d.status}${datePart} · ${d.portal || "portal"})`;
    }
    dupEl.style.borderColor = isApplied ? "#10b981" : "#38bdf8";
    dupEl.style.background = isApplied ? "#064e3b" : "#0c4a6e";
    dupEl.style.color = isApplied ? "#a7f3d0" : "#bae6fd";
    dupEl.classList.remove("hidden");

    if (stageRow && stageSel && d.application_id) {
      stageRow.classList.remove("hidden");
      const validOpts = Array.from(stageSel.options).map((o) => o.value);
      if (validOpts.includes(d.status)) stageSel.value = d.status;
    }

    if (dlExistingBtn) {
      if (d.existing_cv_pdf_url) {
        dlExistingBtn.dataset.fileUrl = d.existing_cv_pdf_url;
        dlExistingBtn.dataset.filename = d.existing_cv_filename || "Sent_CV.pdf";
        dlExistingBtn.classList.remove("hidden");
      } else {
        dlExistingBtn.classList.add("hidden");
      }
    }

    if (isApplied) {
      forceBtn?.classList.remove("hidden");
      if (prepBtn) {
        prepBtn.disabled = true;
        prepBtn.textContent = "✅ Already Applied — CV Already Sent";
      }
      if (stepBtn) stepBtn.disabled = true;
      if (gmailBtn) gmailBtn.disabled = true;
    } else {
      forceBtn?.classList.add("hidden");
      if (prepBtn && state.profile?.profile_uploaded) {
        prepBtn.disabled = false;
        prepBtn.textContent = "⚡ Analyze, Build CV & Auto-Fill";
      }
      if (stepBtn && state.profile?.profile_uploaded) stepBtn.disabled = false;
      if (gmailBtn) gmailBtn.disabled = false;
    }
  }

  function showStatus(msg, kind = "info") {
    const banner = el("status-banner");
    if (!banner) return;
    banner.textContent = msg;
    banner.className = `status-banner ${kind === "error" ? "error" : kind === "success" ? "success" : ""}`;
    banner.classList.remove("hidden");
  }

  function hideStatus() {
    el("status-banner")?.classList.add("hidden");
  }

  function sendBg(message) {
    return new Promise((resolve) => {
      chrome.runtime.sendMessage(message, (res) => {
        if (chrome.runtime.lastError) {
          resolve({ ok: false, error: chrome.runtime.lastError.message });
          return;
        }
        resolve(res || { ok: false, error: "No response from service worker" });
      });
    });
  }

  function sendTabMessage(tabId, message) {
    return new Promise((resolve) => {
      chrome.tabs.sendMessage(tabId, message, (res) => {
        if (chrome.runtime.lastError) {
          resolve({ ok: false, error: chrome.runtime.lastError.message });
          return;
        }
        resolve(res || { ok: false, error: "No response from page content script" });
      });
    });
  }

  async function ensureContentScriptAndScrape(tabId) {
    const pingTab = async () => {
      const res = await sendTabMessage(tabId, { type: "SCRAPE_CONTEXT" });
      return res?.ok ? res : null;
    };

    let scraped = await pingTab();
    if (!scraped) {
      try {
        await chrome.scripting.insertCSS({ target: { tabId }, files: ["content/content.css"] });
        await chrome.scripting.executeScript({ target: { tabId }, files: ["shared/extractors.js", "content/content.js"] });
        scraped = await pingTab();
      } catch {
        return null;
      }
    }
    return scraped;
  }

  function renderProfile(profile) {
    if (!profile) return;
    const uploaded = Boolean(profile.profile_uploaded);
    const name = profile.full_name || "Upload skills.md";
    const initials = name
      .split(/\s+/)
      .filter((w) => w && !w.startsWith("("))
      .slice(0, 2)
      .map((s) => s[0].toUpperCase())
      .join("") || "TF";
    el("cand-avatar").textContent = initials;
    el("cand-name").textContent = uploaded ? name : `${name} (Profile Missing)`;
    el("cand-role").textContent = uploaded
      ? `${profile.primary_role || "Specialist"} · ${
          profile.years_of_experience != null ? `${profile.years_of_experience} yrs` : "Exp unconfirmed"
        }`
      : "Upload skills.md to enable tailored CV & cover letter generation";

    const skillsBox = el("cand-skills");
    skillsBox.innerHTML = "";
    (profile.verified_skills || []).slice(0, 7).forEach((sk) => {
      const chip = document.createElement("span");
      chip.className = "skill-chip";
      chip.textContent = sk;
      skillsBox.appendChild(chip);
    });

    if (uploaded) {
      el("profile-upload-banner")?.classList.add("hidden");
      el("skills-upload-box")?.classList.add("hidden");
      if (el("btn-prepare-fill")) el("btn-prepare-fill").disabled = false;
      if (el("btn-fill-step")) el("btn-fill-step").disabled = false;
    } else {
      el("profile-upload-banner")?.classList.remove("hidden");
      el("skills-upload-box")?.classList.remove("hidden");
      if (el("btn-prepare-fill")) el("btn-prepare-fill").disabled = true;
      if (el("btn-fill-step")) el("btn-fill-step").disabled = true;
    }
  }

  function renderAuthView() {
    if (state.authenticated) {
      el("auth-section").classList.add("hidden");
      el("copilot-section").classList.remove("hidden");
      renderProfile(state.profile);
    } else {
      el("auth-section").classList.remove("hidden");
      el("copilot-section").classList.add("hidden");
    }
  }

  function renderPreparedResult(data) {
    state.preparedApp = data;
    const matchBadge = el("match-badge");
    matchBadge.classList.remove("hidden", "warn");
    matchBadge.textContent = `${data.match_score}% ${data.match_tier || "FIT"}`;
    if (data.seniority_blocked) {
      matchBadge.classList.add("warn");
    }

    if (data.extraction_failed) {
      el("extraction-warn").classList.remove("hidden");
    } else {
      el("extraction-warn").classList.add("hidden");
    }

    if (data.seniority_blocked && data.seniority_warning) {
      el("seniority-warn").textContent = `⚠️ Seniority Guard: ${data.seniority_warning}`;
      el("seniority-warn").classList.remove("hidden");
    } else {
      el("seniority-warn").classList.add("hidden");
    }

    el("job-title-input").value = data.job_title || el("job-title-input").value;
    el("company-input").value = data.company_name || el("company-input").value;
    el("salary-text").textContent = data.salary_info?.display || "Not specified";

    el("results-card").classList.remove("hidden");
    el("company-intel-text").textContent = data.company_intel?.summary || "";

    const tpList = el("talking-points-list");
    tpList.innerHTML = "";
    (data.company_intel?.talking_points || []).forEach((pt) => {
      const li = document.createElement("li");
      li.textContent = pt;
      tpList.appendChild(li);
    });

    if (data.tailored_cv?.pdf_url) {
      const dlBar = el("cv-download-bar");
      dlBar.classList.remove("hidden");
      el("cv-filename-label").textContent = data.tailored_cv.pdf_filename || "Tailored_CV.pdf";
      const pdfLink = el("cv-download-link");
      pdfLink.dataset.fileUrl = data.tailored_cv.pdf_url;
      pdfLink.dataset.filename = data.tailored_cv.pdf_filename || "Tailored_CV.pdf";
    }

    if (data.tailored_cv?.docx_url && el("cv-docx-download-link")) {
      const docxLink = el("cv-docx-download-link");
      docxLink.dataset.fileUrl = data.tailored_cv.docx_url;
      docxLink.dataset.filename = data.tailored_cv.docx_filename || "Tailored_CV.docx";
      docxLink.classList.remove("hidden");
    }

    const contactEmail = state.pageContext?.contact_email || "";
    if (el("contact-email-bar")) {
      el("contact-email-bar").classList.remove("hidden");
      if (el("contact-email-input") && contactEmail) {
        el("contact-email-input").value = contactEmail;
      }
    }

    const gatesBox = el("match-gates-box");
    const gateItems = Array.isArray(data.match_explanation) ? data.match_explanation : [];
    if (gatesBox) {
      gatesBox.innerHTML = "";
      gateItems.forEach((g) => {
        const pill = document.createElement("span");
        pill.className = "skill-chip";
        pill.style.borderColor = g.passed ? "#10b981" : "#f43f5e";
        pill.style.color = g.passed ? "#6ee7b7" : "#fda4af";
        const label = String(g.gate || "gate").replace(/_gate$/i, "").replace(/_/g, " ");
        pill.textContent = g.passed ? `✓ ${label}` : `✗ ${label}`;
        if (g.reason) pill.title = g.reason;
        gatesBox.appendChild(pill);
      });
    }

    const matchedSkills = data.matched_skills || [];
    const missingSkills = data.missing_skills || [];
    const gapItems = Array.isArray(data.gaps) ? data.gaps : [];
    if ((matchedSkills.length > 0 || missingSkills.length > 0 || gateItems.length > 0 || gapItems.length > 0) && el("matched-skills-box")) {
      el("matched-skills-section")?.classList.remove("hidden");
      const box = el("matched-skills-box");
      box.innerHTML = "";
      matchedSkills.slice(0, 6).forEach((sk) => {
        const chip = document.createElement("span");
        chip.className = "skill-chip";
        chip.textContent = `✓ ${sk}`;
        box.appendChild(chip);
      });
      missingSkills.slice(0, 4).forEach((sk) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "skill-chip";
        chip.style.borderColor = "#f59e0b";
        chip.style.color = "#fcd34d";
        chip.style.cursor = "pointer";
        chip.style.background = "transparent";
        chip.title = `Click to add "${sk}" to your 7-day Skill Action Plan`;
        chip.textContent = `△ ${sk} +Plan`;
        chip.addEventListener("click", async () => {
          chip.disabled = true;
          const res = await sendBg({
            type: "ADD_SKILL_TO_PLAN",
            skillName: sk,
            targetRole: data.job_title || el("job-title-input").value.trim() || "Specialist",
          });
          if (res?.ok) {
            chip.style.borderColor = "#10b981";
            chip.style.color = "#6ee7b7";
            chip.textContent = `✓ ${sk} in Plan`;
            showStatus(`Added "${sk}" to your 7-day Skill Action Plan!`, "success");
          } else {
            chip.disabled = false;
            showStatus(res?.error || `Could not add "${sk}" to Action Plan.`, "error");
          }
        });
        box.appendChild(chip);
      });
      gapItems
        .filter((g) => String(g.category || "").toLowerCase() !== "skills")
        .slice(0, 4)
        .forEach((g) => {
          const pill = document.createElement("span");
          pill.className = "skill-chip";
          pill.style.borderColor = g.severity === "high" ? "#f43f5e" : "#f59e0b";
          pill.style.color = g.severity === "high" ? "#fda4af" : "#fde68a";
          pill.textContent = `⚠ ${g.category}: ${g.detail}`;
          pill.title = g.detail || "";
          box.appendChild(pill);
        });
    }

    if (data.applicant_summary && el("applicant-summary-preview")) {
      el("summary-box-wrap")?.classList.remove("hidden");
      el("applicant-summary-preview").textContent = data.applicant_summary;
    }

    const letterEl = el("cover-letter-preview");
    if (letterEl) {
      letterEl.value = data.cover_letter || data.motivational_letter || "";
      updateLetterStats();
    }
    el("btn-mark-applied").classList.remove("hidden");

    const answersWrap = el("field-answers-wrap");
    const answersList = el("field-answers-list");
    if (answersWrap && answersList) {
      const answers = Array.isArray(data.field_answers) ? data.field_answers : [];
      answersList.innerHTML = "";
      if (answers.length > 0) {
        answersWrap.classList.remove("hidden");
        answers.forEach((item, idx) => {
          const row = document.createElement("div");
          row.style.cssText = "background:#0f172a; padding:6px; border-radius:6px; border:1px solid #1e293b;";
          const lbl = document.createElement("div");
          lbl.style.cssText = "font-size:10px; color:#94a3b8; margin-bottom:3px; display:flex; justify-content:space-between;";
          lbl.textContent = `${item.label || item.field_id} (${Math.round((item.confidence || 0.9) * 100)}%)`;
          const isLong = String(item.value || "").length > 90 || item.field_type === "textarea";
          const ctrl = document.createElement(isLong ? "textarea" : "input");
          ctrl.className = "input-field";
          ctrl.style.cssText = "width:100%; margin:0; font-size:11px; padding:4px 6px;";
          if (isLong) ctrl.rows = 3;
          else ctrl.type = "text";
          ctrl.value = item.value || "";
          ctrl.dataset.fieldId = item.field_id || `field-${idx}`;
          ctrl.dataset.answerIndex = String(idx);
          ctrl.addEventListener("input", () => {
            if (state.preparedApp?.field_answers?.[idx]) {
              state.preparedApp.field_answers[idx].value = ctrl.value;
            }
          });
          row.appendChild(lbl);
          row.appendChild(ctrl);
          answersList.appendChild(row);
        });
      } else {
        answersWrap.classList.add("hidden");
      }
    }
  }

  async function initPopup() {
    if (state.isInitializing) return;
    state.isInitializing = true;
    try {
      const health = await sendBg({ type: "CHECK_HEALTH" });
      const badge = el("conn-badge");
      if (health?.ok) {
        badge.classList.add("online");
        el("conn-text").textContent = "Backend Online";
      } else {
        badge.classList.remove("online");
        el("conn-text").textContent = health?.status === 504 ? "Waking / Timeout" : "Offline";
        if (health?.error) {
          showStatus(health.error, "error");
        }
      }

      const auth = await sendBg({ type: "GET_AUTH_STATE" });
      if (auth?.apiBaseUrl) {
        state.apiBaseUrl = auth.apiBaseUrl;
        el("api-base-url").value = auth.apiBaseUrl;
      }
      state.authenticated = Boolean(auth?.authenticated);
      state.profile = auth?.profile || null;
      renderAuthView();

      const [activeTab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (activeTab?.id) {
        state.activeTabId = activeTab.id;
        state.activeTabUrl = activeTab.url || "";
        el("site-access-banner")?.classList.add("hidden");
        el("extraction-warn")?.classList.add("hidden");
        el("captcha-warn")?.classList.add("hidden");

        const isHttpTab = !state.activeTabUrl || /^https?:\/\//i.test(state.activeTabUrl);
        if (!isHttpTab) {
          el("portal-badge").textContent = "BROWSER TAB";
        } else {
          const scraped = await ensureContentScriptAndScrape(activeTab.id);
          if (scraped?.ok) {
            state.pageContext = scraped.context;
            state.scannedFields = scraped.fields || [];
            el("portal-badge").textContent = (scraped.context?.portal || "generic").toUpperCase();
            if (!el("job-title-input").value.trim()) {
              el("job-title-input").value = scraped.context?.job_title || "";
            }
            if (!el("company-input").value.trim()) {
              el("company-input").value = scraped.context?.company_name || "";
            }

            if (!el("job-title-input").value.trim() || !el("company-input").value.trim()) {
              el("extraction-warn")?.classList.remove("hidden");
            }
            if (scraped.captcha?.detected) {
              el("captcha-warn").textContent = scraped.captcha.reason;
              el("captcha-warn").classList.remove("hidden");
            }
            if (state.authenticated && scraped.context?.url) {
              const dup = await sendBg({
                type: "CHECK_DUPLICATE_URL",
                url: scraped.context.url,
                company: scraped.context.company_name || "",
                title: scraped.context.job_title || "",
              });
              renderDuplicateStatus(dup?.ok ? dup.data : null);
            }
          } else {
            el("portal-badge").textContent = "GRANT ACCESS";
            el("site-access-banner")?.classList.remove("hidden");
          }
        }
      }
    } finally {
      state.isInitializing = false;
    }
  }

  async function runPrepareAndFill(attachCv, forceRegenerate = false) {
    if (state.isPreparing) return;
    if (state.existingApp?.already_applied && !forceRegenerate) {
      showStatus(
        `Already applied to ${state.existingApp.company_name || "this job"} (${state.existingApp.status}). Skipped creating a duplicate CV.`,
        "info"
      );
      return;
    }
    if (!state.activeTabId) {
      showStatus("No active browser tab found.", "error");
      return;
    }
    state.isPreparing = true;
    const btn = attachCv ? el("btn-prepare-fill") : el("btn-fill-step");
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = "⏳ Working...";
    try {
      hideStatus();
      const scraped = await ensureContentScriptAndScrape(state.activeTabId);
      if (!scraped?.ok) {
        showStatus("Cannot inspect this page tab. Navigate to a job portal and try again.", "error");
        return;
      }
      if (scraped.captcha?.detected) {
        el("captcha-warn").textContent = scraped.captcha.reason;
        el("captcha-warn").classList.remove("hidden");
        showStatus("CAPTCHA detected — auto-fill paused for manual human action.", "error");
        return;
      }

      const payload = {
        url: scraped.context?.url || "",
        portal: scraped.context?.portal || "generic",
        job_title: el("job-title-input").value.trim() || scraped.context?.job_title || "",
        company_name: el("company-input").value.trim() || scraped.context?.company_name || "",
        location: scraped.context?.location || "",
        job_description: scraped.context?.job_description || "",
        raw_page_text: scraped.context?.raw_page_text || "",
        cv_language: el("lang-select").value || null,
        fields: scraped.fields || [],
        force_regenerate: Boolean(forceRegenerate),
      };

      const res = await sendBg({ type: "PREPARE_APPLICATION", payload });

      if (!res?.ok) {
        if (res?.status === 401) {
          state.authenticated = false;
          renderAuthView();
        } else if (res?.status === 400 && String(res?.error || "").includes("PROFILE_REQUIRED")) {
          el("profile-upload-banner")?.classList.remove("hidden");
          el("skills-upload-box")?.classList.remove("hidden");
        }
        showStatus(res?.error || "Failed to prepare application.", "error");
        return;
      }

      const data = res.data;
      if (data?.already_applied) {
        renderDuplicateStatus(data.existing_application);
        showStatus(
          data.company_intel?.summary || "You already applied to this vacancy — duplicate CV creation skipped.",
          "success"
        );
        return;
      }
      renderPreparedResult(data);

      const hasFormFields = Array.isArray(scraped.fields) && scraped.fields.length > 0;
      const hasFileInput = hasFormFields && scraped.fields.some((f) => f.field_type === "file");

      let filledCount = 0;
      if (hasFormFields) {
        const fillRes = await sendTabMessage(state.activeTabId, {
          type: "APPLY_FIELD_ANSWERS",
          fieldAnswers: data.field_answers || [],
        });
        filledCount = fillRes?.filledCount || 0;
      }

      let attachedCv = false;
      if (attachCv && hasFileInput && data.tailored_cv?.pdf_url) {
        const pdfRes = await sendBg({
          type: "FETCH_CV_BLOB",
          pdfUrl: data.tailored_cv.pdf_url,
          filename: data.tailored_cv.pdf_filename || "",
        });
        if (pdfRes?.ok && pdfRes.base64) {
          const attRes = await sendTabMessage(state.activeTabId, {
            type: "ATTACH_PDF",
            base64: pdfRes.base64,
            filename: data.tailored_cv.pdf_filename || pdfRes.filename,
          });
          attachedCv = Boolean(attRes?.attached);
        }
      }

      if (!hasFormFields) {
        showStatus(
          "Tailored CV & Cover Letter ready! No web form on this page — download PDF / Word or copy the cover letter below.",
          "success"
        );
      } else if (attachedCv) {
        showStatus(
          `Ready: Filled ${filledCount} fields & attached tailored PDF CV. Verify everything before Submit.`,
          "success"
        );
      } else {
        showStatus(
          `Ready: Filled ${filledCount} fields cleanly. Download PDF / Word below if needed, and verify before Submit.`,
          "success"
        );
      }
    } finally {
      state.isPreparing = false;
      if (state.existingApp?.already_applied) {
        renderDuplicateStatus(state.existingApp);
      } else {
        btn.disabled = false;
        btn.textContent = origText;
      }
    }
  }

  function bindEventListenersOnce() {
    if (state.listenersBound) return;
    state.listenersBound = true;

    el("btn-grant-site-access")?.addEventListener("click", async () => {
      try {
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        if (!tab?.url || !/^https?:\/\//i.test(tab.url)) {
          showStatus("Navigate to an http:// or https:// job posting page first.", "error");
          return;
        }
        const originPattern = `${new URL(tab.url).origin}/*`;
        const granted = await chrome.permissions.request({ origins: [originPattern] });
        if (granted) {
          el("site-access-banner")?.classList.add("hidden");
          showStatus("Site access granted! Rescanning active vacancy page...", "success");
          el("job-title-input").value = "";
          el("company-input").value = "";
          initPopup();
        } else {
          showStatus("Permission was dismissed. You can still type Job Title & Company manually below.", "error");
        }
      } catch (err) {
        showStatus(`Could not request site access: ${err?.message || err}`, "error");
      }
    });

    if (chrome.tabs?.onActivated && !state.tabListenersBound) {
      state.tabListenersBound = true;
      chrome.tabs.onActivated.addListener(() => {
        el("job-title-input").value = "";
        el("company-input").value = "";
        initPopup();
      });
      chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
        if (tab?.active && changeInfo.status === "complete") {
          el("job-title-input").value = "";
          el("company-input").value = "";
          initPopup();
        }
      });
    }

    el("btn-open-tracker")?.addEventListener("click", () => sendBg({ type: "OPEN_WEB_TRACKER" }));
    el("btn-toggle-token")?.addEventListener("click", () => el("token-box")?.classList.toggle("hidden"));
    el("btn-toggle-api")?.addEventListener("click", () => el("api-settings-card")?.classList.toggle("hidden"));
    el("btn-toggle-settings")?.addEventListener("click", () => el("api-settings-card")?.classList.toggle("hidden"));
    el("btn-toggle-upload")?.addEventListener("click", () => el("skills-upload-box")?.classList.toggle("hidden"));
    el("cover-letter-preview")?.addEventListener("input", updateLetterStats);
    el("btn-force-regen")?.addEventListener("click", () => runPrepareAndFill(true, true));
    el("btn-update-stage")?.addEventListener("click", async () => {
      const appId = state.existingApp?.application_id;
      const newStage = el("quick-stage-select")?.value;
      if (!appId || !newStage) return;
      const btn = el("btn-update-stage");
      if (btn) btn.disabled = true;
      try {
        const res = await sendBg({ type: "UPDATE_TRACKER_STAGE", applicationId: appId, status: newStage });
        if (res?.ok) {
          const isAppliedNow = !["Discovered", "Saved"].includes(newStage);
          renderDuplicateStatus({ ...state.existingApp, status: newStage, already_applied: isAppliedNow });
          showStatus(`Updated stage to "${newStage}" on your Kanban Tracker!`, "success");
        } else {
          showStatus(res?.error || "Could not update stage.", "error");
        }
      } finally {
        if (btn) btn.disabled = false;
      }
    });

    el("btn-upload-skills")?.addEventListener("click", async () => {
      const fileInput = el("skills-file-input");
      const file = fileInput?.files?.[0];
      if (!file) {
        showStatus("Select your .pdf, .docx, .md, or .txt CV file first.", "error");
        return;
      }
      const btn = el("btn-upload-skills");
      btn.disabled = true;
      btn.textContent = "⏳ Uploading...";
      try {
        const lowerName = (file.name || "").toLowerCase();
        let msgPayload;
        if (lowerName.endsWith(".pdf") || lowerName.endsWith(".docx") || lowerName.endsWith(".doc")) {
          const dataUrl = await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result || ""));
            reader.onerror = () => reject(reader.error || new Error("File read failed"));
            reader.readAsDataURL(file);
          });
          msgPayload = {
            type: "UPLOAD_SKILLS_MD",
            contentBase64: dataUrl,
            filename: file.name || "cv.pdf",
          };
        } else {
          const content = await file.text();
          msgPayload = {
            type: "UPLOAD_SKILLS_MD",
            content,
            filename: file.name || "skills.md",
          };
        }
        const res = await sendBg(msgPayload);
        if (!res?.ok) {
          showStatus(res?.error || "Failed to upload CV / skills profile.", "error");
          return;
        }
        state.profile = res.data;
        renderProfile(state.profile);
        fileInput.value = "";
        const scoreNote = res.data?.completeness_score !== undefined ? ` · ${res.data.completeness_score}% complete` : "";
        showStatus(`Profile synced for ${res.data?.full_name || "candidate"} (${file.name}${scoreNote}).`, "success");
      } catch (err) {
        showStatus(`Could not read file: ${err?.message || err}`, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "⬆️ Upload & Sync Profile";
      }
    });

    el("btn-reapply-edited")?.addEventListener("click", async () => {
      if (!state.activeTabId || !state.preparedApp?.field_answers?.length) return;
      const fillRes = await sendTabMessage(state.activeTabId, {
        type: "APPLY_FIELD_ANSWERS",
        fieldAnswers: state.preparedApp.field_answers,
      });
      showStatus(`Re-applied ${fillRes?.filledCount || 0} edited answers to page.`, "success");
    });

    el("btn-save-api")?.addEventListener("click", async () => {
      const url = el("api-base-url").value.trim();
      const res = await sendBg({ type: "SET_API_BASE", apiBaseUrl: url });
      if (res?.ok) {
        state.apiBaseUrl = res.apiBaseUrl;
        el("api-settings-card")?.classList.add("hidden");
        showStatus(`Synced backend URL to ${res.apiBaseUrl}`, "success");
        initPopup();
      }
    });

  el("btn-login")?.addEventListener("click", async () => {
    const email = el("login-email").value.trim();
    const password = el("login-password").value;
    if (!email || !password) {
      showStatus("Enter your email and password.", "error");
      return;
    }
    el("btn-login").disabled = true;
    const res = await sendBg({ type: "LOGIN", email, password });
    el("btn-login").disabled = false;
    if (!res?.ok) {
      showStatus(res?.error || "Login failed.", "error");
      return;
    }
    state.authenticated = true;
    state.profile = res.profile;
    hideStatus();
    renderAuthView();
  });

  el("btn-save-token")?.addEventListener("click", async () => {
    const token = el("manual-jwt").value.trim();
    const res = await sendBg({ type: "SET_TOKEN", token });
    if (!res?.ok) {
      showStatus(res?.error || "Invalid JWT token.", "error");
      return;
    }
    state.authenticated = true;
    state.profile = res.profile;
    hideStatus();
    renderAuthView();
  });

  el("btn-sync-web-session")?.addEventListener("click", async () => {
    const btn = el("btn-sync-web-session");
    if (btn) btn.disabled = true;
    const res = await sendBg({ type: "SYNC_FROM_OPEN_WEB_TAB" });
    if (btn) btn.disabled = false;
    if (!res?.ok) {
      showStatus(res?.error || "Could not sync session from Web Portal tab.", "error");
      return;
    }
    state.authenticated = true;
    state.profile = res.profile;
    hideStatus();
    renderAuthView();
    showStatus("Synced active session from TalentFlow Web Portal!", "success");
  });

  el("btn-logout")?.addEventListener("click", async () => {
    await sendBg({ type: "LOGOUT" });
    state.authenticated = false;
    state.profile = null;
    state.preparedApp = null;
    renderAuthView();
    showStatus("Signed out.", "info");
  });

  el("btn-prepare-fill")?.addEventListener("click", () => runPrepareAndFill(true));
  el("btn-fill-step")?.addEventListener("click", () => runPrepareAndFill(false));

    async function downloadAuthenticatedCv(btnEl) {
      const fileUrl = btnEl?.dataset?.fileUrl;
      const filename = btnEl?.dataset?.filename || "Tailored_CV.pdf";
      if (!fileUrl) {
        showStatus("Generate a tailored CV first before downloading.", "error");
        return;
      }
      const origText = btnEl.textContent;
      btnEl.disabled = true;
      btnEl.textContent = "⏳...";
      try {
        const res = await sendBg({ type: "DOWNLOAD_CV_FILE", fileUrl, filename });
        if (res?.ok && !res.fallbackRequired) {
          showStatus(`Downloaded ${res.filename || filename} to your Downloads folder.`, "success");
          return;
        }
        if (res?.base64) {
          const bin = atob(res.base64);
          const bytes = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
          const blob = new Blob([bytes], { type: res.mimeType || "application/pdf" });
          const blobUrl = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = blobUrl;
          a.download = res.filename || filename;
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
          showStatus(`Downloaded ${res.filename || filename}.`, "success");
          return;
        }
        showStatus(res?.error || "Could not download CV file.", "error");
      } catch (err) {
        showStatus(`CV download error: ${err?.message || err}`, "error");
      } finally {
        btnEl.disabled = false;
        btnEl.textContent = origText;
      }
    }

    el("cv-download-link")?.addEventListener("click", (e) => {
      e.preventDefault();
      downloadAuthenticatedCv(el("cv-download-link"));
    });
    el("cv-docx-download-link")?.addEventListener("click", (e) => {
      e.preventDefault();
      downloadAuthenticatedCv(el("cv-docx-download-link"));
    });
    el("btn-download-existing-cv")?.addEventListener("click", (e) => {
      e.preventDefault();
      downloadAuthenticatedCv(el("btn-download-existing-cv"));
    });
    el("btn-copy-email")?.addEventListener("click", async () => {
      const addr = el("contact-email-input")?.value?.trim() || "";
      if (!addr) {
        showStatus("Enter a recruiter email address first.", "error");
        return;
      }
      await navigator.clipboard.writeText(addr);
      showStatus(`Copied ${addr} to clipboard.`, "success");
    });

    el("btn-open-gmail-draft")?.addEventListener("click", async () => {
      const btn = el("btn-open-gmail-draft");
      const recipient = el("contact-email-input")?.value?.trim() || "";
      if (!recipient || !recipient.includes("@")) {
        showStatus("Enter a valid recruiter email address (e.g. cv@company.ge) first.", "error");
        return;
      }
      const app = state.preparedApp || {};
      const jobUrl = state.pageContext?.url || state.activeTabUrl || "";
      const origText = btn?.textContent;
      if (btn) {
        btn.disabled = true;
        btn.textContent = "⏳ Preparing Gmail Draft...";
      }
      try {
        const res = await sendBg({
          type: "PREPARE_GMAIL_DRAFT",
          payload: {
            recipient_email: recipient,
            company_name: el("company-input").value.trim() || app.company_name || "Hiring Company",
            job_title: el("job-title-input").value.trim() || app.job_title || "Specialist",
            job_url: jobUrl || `mailto:${recipient}`,
            portal: state.pageContext?.portal || app.portal || "jobs.ge",
            cover_letter: el("cover-letter-preview")?.value?.trim() || app.cover_letter || "",
            pdf_filename: app.tailored_cv?.pdf_filename || null,
            docx_filename: app.tailored_cv?.docx_filename || null,
            salary_offered: app.salary_info?.display || null,
          },
        });
        if (!res?.ok || !res.data) {
          showStatus(res?.error || "Could not prepare Gmail draft.", "error");
          return;
        }
        const d = res.data;
        if (!d.gmail_draft_saved && app.tailored_cv?.pdf_url) {
          // Download tailored PDF locally so the user can attach it immediately into Gmail Compose
          await sendBg({
            type: "DOWNLOAD_CV_FILE",
            fileUrl: app.tailored_cv.pdf_url,
            filename: app.tailored_cv.pdf_filename || "Tailored_CV.pdf",
          });
        }
        if (d.open_url) {
          chrome.tabs.create({ url: d.open_url });
        }
        const note = d.gmail_draft_saved
          ? `Gmail draft created${d.attached_filename ? ` with ${d.attached_filename} attached` : ""}. Confirm submission separately in your Tracker after you send it.`
          : `Opened Gmail Compose + downloaded CV (${app.tailored_cv?.pdf_filename || "PDF"}). Confirm submission separately in your Tracker after you send it.`;
        showStatus(note, "success");
        renderDuplicateStatus({
          already_tracked: true,
          already_applied: false,
          application_id: d.tracker?.application_id || state.existingApp?.application_id,
          status: "Draft ready",
          applied_date: null,
          portal: state.pageContext?.portal || app.portal || "jobs.ge",
          company_name: el("company-input").value.trim() || app.company_name,
          job_title: el("job-title-input").value.trim() || app.job_title,
          existing_cv_filename: app.tailored_cv?.pdf_filename || null,
          existing_cv_pdf_url: app.tailored_cv?.pdf_url || null,
        });
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.textContent = origText;
        }
      }
    });

    async function logApplication(status, triggerBtn) {
      const app = state.preparedApp || {};
      const jobUrl = state.pageContext?.url || state.activeTabUrl || "";
      if (!jobUrl || !/^https?:\/\//i.test(jobUrl)) {
        showStatus("Open a valid http(s) vacancy page before saving to your Tracker.", "error");
        return;
      }
      const payload = {
        company_name: el("company-input").value.trim() || app.company_name || "Unknown Company",
        job_title: el("job-title-input").value.trim() || app.job_title || (status === "SAVED" ? "Saved Role" : "Unknown Title"),
        job_url: jobUrl,
        portal: state.pageContext?.portal || app.portal || "custom",
        salary_offered: app.salary_info?.display || null,
        cv_pdf_path: app.tailored_cv?.pdf_url || app.tailored_cv?.pdf_filename || null,
        cover_letter_text: app.cover_letter || null,
        status,
      };
      const origText = triggerBtn?.textContent;
      if (triggerBtn) {
        triggerBtn.disabled = true;
        triggerBtn.textContent = "⏳ Saving...";
      }
      try {
        const res = await sendBg({ type: "LOG_APPLICATION", payload });
        if (res?.ok) {
          const verb = res.data?.status === "updated" ? "Updated" : "Saved";
          const label = status === "SAVED" ? "Saved" : "Applied";
          showStatus(
            `${verb} "${payload.job_title}" at "${payload.company_name}" on your Application Tracker board (${label})!`,
            "success"
          );
          renderDuplicateStatus({
            already_tracked: true,
            already_applied: status !== "SAVED",
            application_id: res.data?.application_id || state.existingApp?.application_id,
            status: label === "Saved" ? "Discovered" : "Applied",
            applied_date: new Date().toISOString().slice(0, 10),
            portal: payload.portal,
            company_name: payload.company_name,
            job_title: payload.job_title,
            existing_cv_filename: app.tailored_cv?.pdf_filename || null,
            existing_cv_pdf_url: app.tailored_cv?.pdf_url || null,
          });
        } else {
          showStatus(res?.error || "Could not save application to Kanban tracker.", "error");
        }
      } finally {
        if (triggerBtn) {
          triggerBtn.disabled = false;
          triggerBtn.textContent = origText;
        }
      }
    }

    el("btn-mark-applied")?.addEventListener("click", () => logApplication("APPLIED", el("btn-mark-applied")));
    el("btn-save-job-later")?.addEventListener("click", () => logApplication("SAVED", el("btn-save-job-later")));

    el("btn-copy-letter")?.addEventListener("click", async () => {
      const txt = el("cover-letter-preview")?.value || "";
      if (!txt) return;
      await navigator.clipboard.writeText(txt);
      showStatus("Copied cover letter to clipboard.", "success");
    });

    el("btn-copy-summary")?.addEventListener("click", async () => {
      const txt = el("applicant-summary-preview")?.textContent || "";
      if (!txt) return;
      await navigator.clipboard.writeText(txt);
      showStatus("Copied applicant pitch to clipboard.", "success");
    });
  }

  function startPopup() {
    bindEventListenersOnce();
    initPopup();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startPopup, { once: true });
  } else {
    startPopup();
  }
})();
