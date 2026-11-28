import os
import unittest


ROOT = os.path.dirname(os.path.dirname(__file__))


class FrontendSourceFragmentTests(unittest.TestCase):
    def test_search_hits_can_expand_index_source_fragment(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function toggleSourceFragment", html)
        self.assertIn("renderMatchItem", html)
        self.assertIn("data-doc-id", html)
        self.assertIn("索引原文片段", html)
        self.assertIn("/api/retrieve", html)

    def test_interactive_actions_show_click_feedback(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("CLICK_FEEDBACK_SELECTOR", html)
        self.assertIn("function handleClickFeedback", html)
        self.assertIn("click-feedback-active", html)
        self.assertIn("@keyframes clickFeedbackPulse", html)
        self.assertIn("document.addEventListener('click', handleClickFeedback, true)", html)
        self.assertIn("button:not(:disabled)", html)
        self.assertIn(".match-clickable", html)
        self.assertIn("查看原页", html)

    def test_failed_index_jobs_can_be_retried_from_frontend(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function retryJob", html)
        self.assertIn("/api/jobs/${encodeURIComponent(jobId)}/retry", html)
        self.assertIn("重试任务", html)
        self.assertIn("manual_retry_count", html)

    def test_document_business_metadata_can_be_edited_from_frontend(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function saveDocumentMetadata", html)
        self.assertIn("metadataEditor", html)
        self.assertIn("编辑元数据", html)
        self.assertIn("保存元数据", html)
        self.assertIn("business_category", html)
        self.assertIn("metadataTagsText", html)
        self.assertIn("/api/documents/${encodeURIComponent(currentDocId)}/metadata", html)

    def test_frontend_supports_optional_login_sessions_and_project_scope(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("pageindexSessionToken", html)
        self.assertIn("pageindexProjectId", html)
        self.assertIn("/api/login", html)
        self.assertIn("/api/me", html)
        self.assertIn("/api/logout", html)
        self.assertIn("X-Session-Token", html)
        self.assertIn("X-Project-ID", html)
        self.assertIn("identityStatus", html)
        self.assertIn("projectSelect", html)
        self.assertIn("function changeProject", html)

    def test_page_preview_urls_include_session_query_params(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function appendSessionParams", html)
        self.assertIn("session_token", html)
        self.assertIn("params.set('project_id'", html)
        self.assertIn("pageImageUrl", html)
        self.assertIn("appendSessionParams(new URLSearchParams())", html)

    def test_frontend_renders_stage_seven_evaluation_metrics(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderAcceptanceMetrics", html)
        self.assertIn("阶段 7 评测指标", html)
        self.assertIn("固定样本准确率", html)
        self.assertIn("人工召回率", html)
        self.assertIn("OCR 缺口率", html)
        self.assertIn("平均耗时", html)

    def test_frontend_renders_index_status_and_controlled_storage_metadata(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("索引状态", html)
        self.assertIn("文件存储", html)
        self.assertIn("原始文件", html)
        self.assertIn("controlled_directory", html)
        self.assertIn("storage_status", html)
        self.assertIn("index_status_label", html)

    def test_open_source_fragment_has_selected_visual_state(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("match-fragment-selected", html)
        self.assertIn("fragment-state", html)
        self.assertIn("已选中", html)
        self.assertIn("itemEl.classList.toggle('match-fragment-selected'", html)
        self.assertIn(".match-fragment.open", html)

    def test_frontend_declares_inline_favicon_to_avoid_browser_404(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('rel="icon"', html)
        self.assertIn("data:image/svg+xml", html)

    def test_search_hits_can_preview_source_page_image(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="pagePreview"', html)
        self.assertIn("function showPagePreview", html)
        self.assertIn("function openPagePreviewModal", html)
        self.assertIn("查看原页", html)
        self.assertIn("/pages/", html)
        self.assertIn("/image", html)

    def test_page_preview_click_gives_visible_loading_and_failure_feedback_without_forced_scroll(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("正在加载原页图片", html)
        self.assertIn("原页图片加载失败", html)
        self.assertNotIn("scrollIntoView", html)
        self.assertIn("放大查看", html)

    def test_hidden_floating_page_preview_collapses_instead_of_keeping_preview_height(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn(".page-preview.page-preview-hidden { min-height: 0; height: auto; max-height: none;", html)
        self.assertIn(".preview-column.preview-floating .page-preview.page-preview-hidden { height: auto; max-height: none; min-height: 0;", html)

    def test_hidden_page_preview_uses_small_hover_rail_to_avoid_covering_results(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="pagePreviewRail"', html)
        self.assertIn("page-preview-rail", html)
        self.assertIn("page-preview-rail-action", html)
        self.assertIn(".preview-column.preview-hidden-rail .page-preview { display: none;", html)
        self.assertIn(".preview-column.preview-hidden-rail { width: auto;", html)
        self.assertIn(".preview-column.preview-hidden-rail:hover .page-preview-rail-action", html)
        self.assertIn("previewColumnEl.classList.toggle('preview-hidden-rail'", html)
        self.assertIn("打开原页预览", html)

    def test_page_preview_click_shows_inline_notice_next_to_match(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function showInlinePreviewNotice", html)
        self.assertIn("preview-inline-notice", html)
        self.assertIn("原图已打开，在右侧展示", html)
        self.assertIn("setTimeout", html)

    def test_page_preview_sits_next_to_research_area(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        layout_start = html.index('class="research-preview-grid"')
        research_start = html.index("<h2>Research</h2>", layout_start)
        preview_start = html.index('id="pagePreview"', layout_start)
        keyword_start = html.index("<h2>结果内筛选</h2>", layout_start)

        self.assertLess(research_start, preview_start)
        self.assertLess(research_start, keyword_start)
        self.assertIn(".research-preview-grid", html)
        self.assertIn(".research-flow", html)

    def test_page_preview_has_breathing_room_from_search_panel(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("--preview-gap: clamp(14px, 1.4vw, 18px)", html)
        self.assertIn(".preview-column { position: sticky; top: var(--preview-top, 20px); margin-top: var(--preview-gap);", html)
        self.assertIn(".preview-column.preview-floating { position: fixed;", html)
        self.assertIn("const PAGE_PREVIEW_TRIGGER_GAP", html)
        self.assertIn("const PAGE_PREVIEW_MIN_VISIBLE_HEIGHT", html)
        self.assertIn("const PAGE_PREVIEW_DESIRED_HEIGHT", html)
        self.assertIn("const PAGE_PREVIEW_VIEWPORT_MARGIN", html)
        self.assertIn("--preview-max-height", html)
        self.assertIn("window.innerHeight - desiredHeight - PAGE_PREVIEW_VIEWPORT_MARGIN", html)
        self.assertIn("window.innerHeight - targetTop - PAGE_PREVIEW_VIEWPORT_MARGIN", html)
        self.assertIn("const previewGap", html)
        self.assertIn("- previewGap", html)
        self.assertIn("previewColumnEl.style.setProperty('--preview-max-height'", html)
        self.assertIn(".preview-column.preview-floating .page-preview { height: var(--preview-max-height", html)
        self.assertIn(".preview-column.preview-floating .page-preview-body { min-height: 0; overflow: auto;", html)
        self.assertNotIn("triggerRect.top + PAGE_PREVIEW_TRIGGER_GAP", html)
        self.assertNotIn("triggerRect.top - 8", html)
        self.assertNotIn("pagePreviewEl.offsetHeight || 360", html)

    def test_page_preview_alignment_uses_stable_layout_anchor(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function measurePagePreviewAnchor", html)
        self.assertIn("document.querySelector('.research-preview-grid')", html)
        self.assertIn("document.querySelector('.research-flow')", html)
        self.assertIn("const anchor = measurePagePreviewAnchor()", html)
        self.assertIn("previewColumnEl.style.setProperty('--preview-left'", html)
        self.assertIn("previewColumnEl.style.removeProperty('--preview-left')", html)
        self.assertNotIn("const columnRect = previewColumnEl.getBoundingClientRect();", html)

    def test_page_preview_floating_stays_below_retrieve_panel(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function measurePagePreviewTopBoundary", html)
        self.assertIn("document.getElementById('queryInput')", html)
        self.assertIn("closest('.panel')", html)
        self.assertIn("retrievePanelRect.bottom + Math.max(PAGE_PREVIEW_TRIGGER_GAP, previewGap)", html)
        self.assertIn("const minTop = measurePagePreviewTopBoundary(previewGap)", html)
        self.assertIn("window.innerHeight - minTop - PAGE_PREVIEW_VIEWPORT_MARGIN - previewGap", html)
        self.assertIn("Math.max(minTop, Math.min(rawTargetTop, maxTop))", html)
        self.assertIn("预览浮动区域限制在检索内容下方", html)

    def test_page_preview_rechecks_retrieve_boundary_while_scrolling(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let pagePreviewFloatingTriggerEl = null", html)
        self.assertIn("function refreshPagePreviewFloatingPosition", html)
        self.assertIn("function schedulePagePreviewFloatingRefresh", html)
        self.assertIn("pagePreviewFloatingTriggerEl = trigger", html)
        self.assertIn("previewColumnEl.classList.contains('preview-floating')", html)
        self.assertIn("document.contains(pagePreviewFloatingTriggerEl)", html)
        self.assertIn("z-index: 30; transition: none;", html)
        self.assertIn("document.addEventListener('scroll', schedulePagePreviewFloatingRefresh, { passive: true, capture: true })", html)
        self.assertIn("window.addEventListener('scroll', schedulePagePreviewFloatingRefresh, { passive: true })", html)
        self.assertIn("sectionScrollEl.addEventListener('scroll', schedulePagePreviewFloatingRefresh, { passive: true })", html)

    def test_layout_uses_responsive_constraints_for_browser_zoom(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("overflow-x: hidden", html)
        self.assertIn("max-width: 100vw", html)
        self.assertIn("grid-template-columns: clamp(260px, 22vw, 360px) minmax(0, 1fr)", html)
        self.assertIn("aside { min-width: 0;", html)
        self.assertIn("section { min-width: 0;", html)
        self.assertIn("padding: clamp(14px, 1.4vw, 18px)", html)
        self.assertIn("padding: clamp(16px, 2vw, 24px)", html)
        self.assertIn("grid-template-columns: minmax(360px, 1fr) minmax(300px, min(32vw, 480px))", html)
        self.assertIn("flex: 1 1 260px", html)
        self.assertIn("grid-template-columns: repeat(auto-fit, minmax(150px, 1fr))", html)
        self.assertIn("min-height: clamp(220px, 42vh, 420px)", html)
        self.assertIn("@media (max-width: 1100px)", html)
        self.assertIn(".preview-column { position: static; }", html)
        self.assertIn(".preview-column.preview-floating { position: static; width: auto; max-width: none; margin-top: var(--preview-gap); }", html)
        self.assertIn("const PAGE_PREVIEW_FLOATING_BREAKPOINT = 1100", html)
        self.assertIn("window.addEventListener('resize', resetPagePreviewAlignment)", html)
        self.assertIn(".research-preview-grid { grid-template-columns: 1fr; }", html)

    def test_frontend_renders_credibility_evidence_panel(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="researchEvidence"', html)
        self.assertIn('id="keywordEvidence"', html)
        self.assertIn("function renderEvidencePanel", html)
        self.assertIn("可信度证据", html)
        self.assertIn("检索范围", html)
        self.assertIn("来源分布", html)
        self.assertIn("已索引文本", html)

    def test_frontend_renders_index_coverage_and_no_hit_explanation(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderIndexCoverageText", html)
        self.assertIn("function renderNoHitDiagnostic", html)
        self.assertIn("no-hit-diagnostic", html)
        self.assertIn("index_coverage", html)
        self.assertIn("索引覆盖", html)
        self.assertIn("可检索文本页", html)
        self.assertIn("索引文本为空", html)
        self.assertIn("no_hit_explanation", html)
        self.assertIn("未命中说明", html)
        self.assertIn("本次不是空搜", html)
        self.assertIn("文献覆盖清单", html)

    def test_frontend_shows_backend_connection_status(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="backendHealthStatus"', html)
        self.assertIn("function setBackendHealthStatus", html)
        self.assertIn("function checkBackendHealth", html)
        self.assertIn("/api/health", html)
        self.assertIn("正在连接后端", html)
        self.assertIn("后端已连接", html)
        self.assertIn("后端连接失败", html)
        self.assertIn("setInterval(checkBackendHealth", html)

    def test_frontend_can_request_all_keyword_matches_when_truncated(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let lastKeywordSearchRequest", html)
        self.assertIn("function showAllKeywordMatches", html)
        self.assertIn("include_all", html)
        self.assertIn("查看全部", html)
        self.assertIn("全部命中已展示", html)

    def test_all_keyword_matches_action_is_next_to_keyword_status(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        status_start = html.index('id="keywordStatus"')
        actions_start = html.index('id="keywordStatusActions"', status_start)
        result_start = html.index('id="keywordResult"', status_start)
        evidence_start = html.index("function renderEvidencePanel")
        evidence_end = html.index("function clearKeywordStatusActions", evidence_start)

        self.assertLess(actions_start, result_start)
        self.assertIn("const keywordStatusActionsEl", html)
        self.assertIn("function renderKeywordStatusActions", html)
        self.assertIn("function clearKeywordStatusActions", html)
        self.assertIn("renderKeywordStatusActions(data)", html)
        self.assertIn("clearKeywordStatusActions()", html)
        self.assertNotIn("showAllKeywordMatches()", html[evidence_start:evidence_end])

    def test_frontend_separates_verifiable_hits_from_structure_clues(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderSourceCountSummary", html)
        self.assertIn("shown_source_counts", html)
        self.assertIn("可复核原文", html)
        self.assertIn("结构摘要线索", html)
        self.assertIn("结构线索", html)

    def test_frontend_explains_why_each_match_is_shown(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function matchExplanation", html)
        self.assertIn("function renderMatchExplanation", html)
        self.assertIn("match-explanation", html)
        self.assertIn("命中原因", html)
        self.assertIn("可复核原文", html)
        self.assertIn("忽略换行、空格或标点差异", html)
        self.assertIn("不等于正文逐字出现", html)
        self.assertIn("renderMatchExplanation(item)", html)

    def test_frontend_renders_evidence_answer_flow_and_report(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="answerBtn"', html)
        self.assertIn("function evidenceAnswer", html)
        self.assertIn("/api/evidence-answer", html)
        self.assertIn("function renderEvidenceAnswerCard", html)
        self.assertIn("function appendEvidenceAnswerReportLines", html)
        self.assertIn("证据约束回答", html)
        self.assertIn("answerBtnEl.addEventListener('click', evidenceAnswer)", html)

    def test_frontend_renders_manual_research_evaluation_summary(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderManualResearchEvaluation", html)
        self.assertIn("function renderManualResearchEvaluationCase", html)
        self.assertIn("manual_research_evaluation", html)
        self.assertIn("人工标注 Research 评测", html)
        self.assertIn("召回率", html)
        self.assertIn("误命中控制", html)

    def test_frontend_renders_document_ranking_explanation(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderDocumentRankingExplanation", html)
        self.assertIn("ranking_explanation", html)
        self.assertIn("ranking_tier_label", html)
        self.assertIn("research-ranking", html)
        self.assertIn("排序依据", html)

    def test_frontend_explains_relevance_review_for_research_matches(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("relevance_explanation", html)
        self.assertIn("相关性复核", html)
        self.assertIn("matchExplanation(item)", html)
        self.assertIn("命中原因", html)

    def test_frontend_can_export_search_report(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let lastResearchReportData", html)
        self.assertIn("let lastKeywordReportData", html)
        self.assertIn("function buildSearchReportMarkdown", html)
        self.assertIn("function exportSearchReport", html)
        self.assertIn("function reportFilenameKindPart", html)
        self.assertIn("PageIndex检索报告-${reportFilenameKindPart(kind)}-${reportFilenamePart(query)}-${reportTimestamp()}.md", html)
        self.assertIn("return kind === 'research' ? 'Research' : '结果内筛选';", html)
        self.assertIn("const researchReportExportBtnEl", html)
        self.assertIn("const keywordReportExportBtnEl", html)
        self.assertIn("function setReportExportButton", html)
        self.assertIn("function clearReportExportButton", html)
        self.assertIn("downloadTextFile", html)
        self.assertIn("Blob", html)
        self.assertIn("URL.createObjectURL", html)
        self.assertIn("导出检索报告", html)
        self.assertIn("PageIndex 检索报告", html)
        self.assertIn("命中原因", html)
        self.assertIn("索引覆盖", html)
        self.assertIn("文献覆盖", html)
        self.assertNotIn("function renderReportExportAction", html)
        self.assertNotIn("renderReportExportAction('research'", html)
        self.assertNotIn("renderReportExportAction('keyword'", html)

    def test_report_export_buttons_are_next_to_each_search_title_and_enabled_after_search(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        research_start = html.index("<h2>Research</h2>")
        research_export_button_start = html.index('id="researchReportExportBtn"', research_start)
        mode_row_start = html.index('class="mode-row"', research_start)
        keyword_start = html.index("<h2>结果内筛选</h2>")
        keyword_export_button_start = html.index('id="keywordReportExportBtn"', keyword_start)
        keyword_scope_start = html.index('id="keywordScopeState"', keyword_start)

        self.assertLess(research_export_button_start, mode_row_start)
        self.assertLess(keyword_export_button_start, keyword_scope_start)
        self.assertIn('disabled', html[research_export_button_start:html.index("</button>", research_export_button_start)])
        self.assertIn('disabled', html[keyword_export_button_start:html.index("</button>", keyword_export_button_start)])
        self.assertIn("const researchReportExportBtnEl", html)
        self.assertIn("const keywordReportExportBtnEl", html)
        self.assertIn("function reportExportButton", html)
        self.assertIn("function setReportExportButton", html)
        self.assertIn("function clearReportExportButton", html)
        self.assertIn("function reportExportButtonText", html)
        self.assertIn("function showReportExportButtonFeedback", html)
        self.assertIn("report-export-done", html)
        self.assertIn("已导出", html)
        self.assertIn("showReportExportButtonFeedback(kind)", html)
        self.assertIn("setTimeout", html)
        self.assertIn("导出Research报告", html)
        self.assertIn("导出筛选报告", html)
        self.assertIn("暂无可导出的检索报告", html)
        self.assertIn("报告已生成，可点击导出", html)
        self.assertIn("setReportExportButton('research', data)", html)
        self.assertIn("setReportExportButton('keyword', data)", html)
        self.assertIn("clearReportExportButton('research')", html)
        self.assertIn("clearReportExportButton('keyword')", html)
        self.assertNotIn("activeReportExportBtn", html)
        self.assertNotIn("exportActiveSearchReport", html)

    def test_frontend_surfaces_traceable_search_id_in_audit_and_report(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderTraceabilitySummary", html)
        self.assertIn("检索编号", html)
        self.assertIn("生成时间", html)
        self.assertIn("search_id", html)
        self.assertIn("generated_at", html)
        self.assertIn("本次检索编号", html)
        self.assertIn("后端生成时间", html)
        self.assertIn("evidence.search_id", html)

    def test_frontend_records_recent_search_history(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="searchHistory"', html)
        self.assertIn("SEARCH_HISTORY_STORAGE_KEY", html)
        self.assertIn("function loadSearchHistory", html)
        self.assertIn("function recordSearchHistory", html)
        self.assertIn("function renderSearchHistory", html)
        self.assertIn("function clearSearchHistory", html)
        self.assertIn("最近检索记录", html)
        self.assertIn("检索编号", html)
        self.assertIn("覆盖风险", html)
        self.assertIn("localStorage", html)
        self.assertIn("recordSearchHistory('keyword'", html)
        self.assertIn("recordSearchHistory('research'", html)

    def test_frontend_supports_manual_review_marks_on_matches(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("REVIEW_MARK_STORAGE_KEY", html)
        self.assertIn("REVIEW_MARK_OPTIONS", html)
        self.assertIn("function loadReviewMarks", html)
        self.assertIn("function reviewMarkKey", html)
        self.assertIn("function renderReviewMarkControls", html)
        self.assertIn("function setReviewMark", html)
        self.assertIn("function reportReviewMarkText", html)
        self.assertIn("人工复核", html)
        self.assertIn("已核验", html)
        self.assertIn("疑似误命中", html)
        self.assertIn("疑似漏检", html)
        self.assertIn("OCR/高亮不准", html)
        self.assertIn("renderReviewMarkControls(item, keyword, docId)", html)
        self.assertIn("人工复核结论", html)

    def test_frontend_summarizes_manual_review_marks_for_current_search_and_report(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function reviewMarkSummaryForEntries", html)
        self.assertIn("function renderReviewMarkSummary", html)
        self.assertIn("function refreshReviewMarkSummaries", html)
        self.assertIn("function appendReviewMarkSummaryReportLines", html)
        self.assertIn("人工复核汇总", html)
        self.assertIn("当前返回片段", html)
        self.assertIn("复核进度", html)
        self.assertIn("data-review-summary-kind", html)
        self.assertIn("refreshReviewMarkSummaries()", html)
        self.assertIn("renderReviewMarkSummary(reportDocuments('keyword', data), 'keyword')", html)
        self.assertIn("renderReviewMarkSummary(reportDocuments('research', data), 'research')", html)
        self.assertIn("appendReviewMarkSummaryReportLines(lines, entries)", html)

    def test_frontend_can_filter_current_results_by_manual_review_status(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let reviewMarkFilters", html)
        self.assertIn("function currentReviewMarkFilter", html)
        self.assertIn("function reviewMarkMatchesFilter", html)
        self.assertIn("function filterMatchesForReview", html)
        self.assertIn("function countFilteredKeywordResultItems", html)
        self.assertIn("function renderReviewMarkFilterNotice", html)
        self.assertIn("function setReviewMarkFilter", html)
        self.assertIn("function refreshReviewFilteredResults", html)
        self.assertIn("data-review-filter", html)
        self.assertIn("review-mark-filter-actions", html)
        self.assertIn("查看全部", html)
        self.assertIn("只看未复核", html)
        self.assertIn("只看已核验", html)
        self.assertIn("只看疑点", html)
        self.assertIn("当前人工复核筛选", html)
        self.assertIn("renderReviewMarkFilterNotice('keyword'", html)
        self.assertIn("renderReviewMarkFilterNotice('research'", html)

    def test_frontend_can_navigate_to_next_manual_review_target(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderReviewNavigationActions", html)
        self.assertIn("function reviewNavigationContainer", html)
        self.assertIn("function firstReviewNavigationTarget", html)
        self.assertIn("function focusReviewNavigationTarget", html)
        self.assertIn("function navigateReviewMarkTarget", html)
        self.assertIn("data-review-nav", html)
        self.assertIn("data-review-state", html)
        self.assertIn("data-review-issue", html)
        self.assertIn("review-focus-target", html)
        self.assertIn("review-mark-navigation-actions", html)
        self.assertIn("定位下一条未复核", html)
        self.assertIn("定位下一条疑点", html)
        self.assertIn("container.scrollTop", html)
        self.assertIn("requestAnimationFrame", html)

    def test_frontend_records_manual_review_notes_and_timestamps_in_report(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function normalizeReviewMarkRecord", html)
        self.assertIn("function reviewMarkValue", html)
        self.assertIn("function reviewMarkNote", html)
        self.assertIn("function reviewMarkUpdatedAt", html)
        self.assertIn("function setReviewMarkNote", html)
        self.assertIn("function reportReviewMarkUpdatedAtText", html)
        self.assertIn("review-note-input", html)
        self.assertIn("复核备注", html)
        self.assertIn("复核时间", html)
        self.assertIn("reviewMarks[key] = { mark: value, note, updated_at", html)
        self.assertIn("typeof record === 'string'", html)
        self.assertIn("人工复核备注", html)
        self.assertIn("人工复核时间", html)

    def test_exported_search_report_includes_coverage_checklist_and_no_hit_diagnostic(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function appendCoverageChecklistReportLines", html)
        self.assertIn("function appendNoHitDiagnosticReportLines", html)
        self.assertIn("## 本次检索覆盖核对", html)
        self.assertIn("## 文献参与清单", html)
        self.assertIn("## 零命中诊断", html)
        self.assertIn("建议复核动作", html)
        self.assertIn("coverage_checklist", html)
        self.assertIn("no_hit_diagnostic", html)
        self.assertIn("participation_label", html)
        self.assertIn("coverage_risk_reason", html)

    def test_frontend_renders_operational_workflow_loop(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="workflowLoop"', html)
        self.assertIn("const WORKFLOW_STEPS", html)
        self.assertIn("function updateWorkflowState", html)
        self.assertIn("function renderWorkflowLoop", html)
        self.assertIn("文献准备", html)
        self.assertIn("索引体检", html)
        self.assertIn("开始检索", html)
        self.assertIn("原文复核", html)
        self.assertIn("报告导出", html)
        self.assertIn("可信度检查", html)
        self.assertIn("闭环完成", html)
        self.assertIn("documentReady", html)
        self.assertIn("coverageReady", html)
        self.assertIn("searchReady", html)
        self.assertIn("reviewReady", html)
        self.assertIn("reportReady", html)
        self.assertIn("evaluationReady", html)
        self.assertIn("updateWorkflowState({ documentReady: true", html)
        self.assertIn("updateWorkflowState({ searchReady: true", html)
        self.assertIn("updateWorkflowState({ reviewReady: true", html)
        self.assertIn("updateWorkflowState({ reportReady: true", html)
        self.assertIn("updateWorkflowState({ evaluationReady: true", html)

    def test_frontend_workflow_loop_guides_next_action(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function currentWorkflowStep", html)
        self.assertIn("function workflowStepAction", html)
        self.assertIn("function renderWorkflowGuidance", html)
        self.assertIn("function handleWorkflowAction", html)
        self.assertIn("workflow-guidance", html)
        self.assertIn("workflow-next-action", html)
        self.assertIn("data-workflow-action", html)
        self.assertIn("下一步建议", html)
        self.assertIn("直接处理", html)
        self.assertIn("检查索引覆盖", html)
        self.assertIn("开始 Research", html)
        self.assertIn("定位未复核片段", html)
        self.assertIn("导出当前报告", html)
        self.assertIn("运行可信度测试", html)
        self.assertIn("runCoverageReport()", html)
        self.assertIn("runEvaluation()", html)
        self.assertIn("exportSearchReport", html)

    def test_frontend_workflow_loop_has_new_user_quick_start(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("WORKFLOW_ONBOARDING_STORAGE_KEY", html)
        self.assertIn("let workflowOnboardingDismissed", html)
        self.assertIn("function loadWorkflowOnboardingDismissed", html)
        self.assertIn("function renderWorkflowOnboardingGuide", html)
        self.assertIn("function dismissWorkflowOnboardingGuide", html)
        self.assertIn("function applyWorkflowExampleSearch", html)
        self.assertIn("workflow-onboarding", html)
        self.assertIn("workflow-example-action", html)
        self.assertIn("新手快速开始", html)
        self.assertIn("这是一个面向文献库的可信检索 demo", html)
        self.assertIn("不是只给答案，而是让每个命中都能回到原文验证", html)
        self.assertIn("选择或上传文献", html)
        self.assertIn("输入关键词或问题", html)
        self.assertIn("查看命中片段、原页并导出报告", html)
        self.assertIn("试试搜索：数据", html)
        self.assertIn("试试搜索：部署", html)
        self.assertIn("我知道了", html)
        self.assertIn("localStorage.setItem(WORKFLOW_ONBOARDING_STORAGE_KEY", html)
        self.assertIn("renderWorkflowOnboardingGuide()", html)

    def test_frontend_workflow_onboarding_can_be_reopened_after_dismiss(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function reopenWorkflowOnboardingGuide", html)
        self.assertIn("function renderWorkflowOnboardingRecall", html)
        self.assertIn("workflow-onboarding-recall", html)
        self.assertIn("workflow-onboarding-icon", html)
        self.assertIn("打开新手指南", html)
        self.assertIn("新手指南", html)
        self.assertIn("localStorage.removeItem(WORKFLOW_ONBOARDING_STORAGE_KEY", html)
        self.assertIn("renderWorkflowOnboardingRecall()", html)
        self.assertIn("onclick=\"reopenWorkflowOnboardingGuide()\"", html)

    def test_frontend_confirms_search_scope_before_search(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="researchScopePreflight"', html)
        self.assertIn('id="keywordScopePreflight"', html)
        self.assertIn("const researchScopePreflightEl", html)
        self.assertIn("const keywordScopePreflightEl", html)
        self.assertIn("function searchScopePreflightData", html)
        self.assertIn("function renderSearchScopePreflightCard", html)
        self.assertIn("function refreshSearchScopePreflight", html)
        self.assertIn("scope-preflight-card", html)
        self.assertIn("检索前范围确认", html)
        self.assertIn("本次将检索", html)
        self.assertIn("当前文献", html)
        self.assertIn("全库", html)
        self.assertIn("Research 结果文献", html)
        self.assertIn("refreshSearchScopePreflight()", html)

    def test_frontend_shows_trust_overview_above_search_results(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderResultTrustOverview", html)
        self.assertIn("result-trust-overview", html)
        self.assertIn("检索可信度总览", html)
        self.assertIn("已检索文献", html)
        self.assertIn("可检索页", html)
        self.assertIn("总命中", html)
        self.assertIn("当前展示", html)
        self.assertIn("索引缺口", html)
        self.assertIn("OCR 文献", html)
        self.assertIn("renderResultTrustOverview(data) + renderSearchInterpreter(data) + renderSearchAssuranceCard(data)", html)

    def test_frontend_has_demo_mode_for_new_users(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let demoModeActive", html)
        self.assertIn("function startDemoMode", html)
        self.assertIn("function stopDemoMode", html)
        self.assertIn("function renderDemoModeGuide", html)
        self.assertIn("workflow-demo-start", html)
        self.assertIn("demo-mode-guide", html)
        self.assertIn("演示模式", html)
        self.assertIn("演示模式已准备", html)
        self.assertIn("自动填入示例词", html)
        self.assertIn("按下一步建议依次完成", html)
        self.assertIn("startDemoMode()", html)
        self.assertIn("stopDemoMode()", html)

    def test_frontend_demo_mode_guides_users_through_traceable_workflow(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let demoModeStepIndex", html)
        self.assertIn("const DEMO_MODE_STEPS", html)
        self.assertIn("function currentDemoModeStep", html)
        self.assertIn("function renderDemoModeSteps", html)
        self.assertIn("function demoModeTargetElement", html)
        self.assertIn("function highlightDemoModeTarget", html)
        self.assertIn("function moveDemoModeStep", html)
        self.assertIn("function handleDemoModePrimaryAction", html)
        self.assertIn("demo-step-current", html)
        self.assertIn("demo-mode-primary-action", html)
        self.assertIn("demo-target-highlight", html)
        self.assertIn("演示步骤", html)
        self.assertIn("选择演示范围", html)
        self.assertIn("执行全库检索", html)
        self.assertIn("查看可信度总览", html)
        self.assertIn("打开命中片段", html)
        self.assertIn("查看原页", html)
        self.assertIn("导出报告", html)
        self.assertIn("下一步演示", html)

    def test_frontend_demo_mode_explains_result_credibility_after_search(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderDemoModeCredibilityNote", html)
        self.assertIn("demo-credibility-note", html)
        self.assertIn("不是模型凭空生成", html)
        self.assertIn("本次演示检索", html)
        self.assertIn("已检索", html)
        self.assertIn("命中", html)
        self.assertIn("当前展示", html)
        self.assertIn("renderDemoModeCredibilityNote()", html)

    def test_frontend_demo_mode_shows_start_notice_before_auto_jumping(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let demoModeIntroVisible", html)
        self.assertIn("function renderDemoModeStartNotice", html)
        self.assertIn("demo-start-notice", html)
        self.assertIn("请先看这里", html)
        self.assertIn("已为你填入示例词“数据”", html)
        self.assertIn("点击“确认全库范围”后再带你到检索区", html)
        self.assertIn("demoModeIntroVisible = true", html)
        self.assertIn("demoModeIntroVisible = false", html)
        self.assertIn("renderDemoModeStartNotice()", html)

    def test_frontend_renders_search_audit_report(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderAuditReport", html)
        self.assertIn("evidence.audit", html)
        self.assertIn("检索审计报告", html)
        self.assertIn("文献覆盖", html)
        self.assertIn("命中返回", html)
        self.assertIn("如需查看全部命中，请继续结果内筛选", html)
        self.assertIn("document_coverage_statement", html)
        self.assertIn("match_return_statement", html)
        self.assertIn("match_return_hint", html)
        self.assertIn("function renderAuditDocuments", html)
        self.assertIn("文献覆盖清单", html)
        self.assertIn("audit.documents", html)

    def test_frontend_renders_coverage_checklist_and_no_hit_actions(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderCoverageChecklist", html)
        self.assertIn("function renderNoHitDiagnosticActions", html)
        self.assertIn("本次检索覆盖核对", html)
        self.assertIn("已检索有命中", html)
        self.assertIn("已检索无命中", html)
        self.assertIn("未参与检索", html)
        self.assertIn("为什么没有命中", html)
        self.assertIn("建议复核动作", html)
        self.assertIn("coverage_checklist", html)
        self.assertIn("no_hit_diagnostic", html)
        self.assertIn("participation_label", html)

    def test_frontend_renders_search_assurance_card_above_results(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderSearchAssuranceCard", html)
        self.assertIn("data.search_assurance", html)
        self.assertIn("本次检索可信度", html)
        self.assertIn("遗漏风险", html)
        self.assertIn("下一步复核", html)
        self.assertIn("renderSearchInterpreter(data) + renderSearchAssuranceCard(data) + scopeBanner", html)
        self.assertIn("renderSearchInterpreter(data) + renderSearchAssuranceCard(data) + renderEvidenceAnswerCard(data) + renderReviewMarkSummary(reportDocuments('research', data), 'research') + renderReviewMarkFilterNotice('research'", html)

    def test_frontend_renders_search_interpreter_before_assurance(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderSearchInterpreter", html)
        self.assertIn("search-interpreter", html)
        self.assertIn("本次检索解释器", html)
        self.assertIn("系统实际查了什么", html)
        self.assertIn("为什么这些结果可信", html)
        self.assertIn("还可能漏在哪里", html)
        self.assertIn("下一步怎么确认", html)
        self.assertIn("renderResultTrustOverview(data) + renderSearchInterpreter(data) + renderSearchAssuranceCard(data)", html)

    def test_frontend_no_hit_diagnostic_has_clickable_recovery_actions(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderNoHitDiagnosticQuickActions", html)
        self.assertIn("function handleNoHitDiagnosticAction", html)
        self.assertIn("no-hit-quick-actions", html)
        self.assertIn("data-no-hit-action", html)
        self.assertIn("扩大到全库重试", html)
        self.assertIn("检查索引覆盖", html)
        self.assertIn("缩短关键词重试", html)
        self.assertIn("selectedResearchMode() !== 'all'", html)
        self.assertIn("runCoverageReport()", html)

    def test_frontend_demo_mode_shows_hint_next_to_highlighted_target(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let demoModeTargetHintEl", html)
        self.assertIn("function clearDemoModeTargetHint", html)
        self.assertIn("function showDemoModeTargetHint", html)
        self.assertIn("function demoModeStepHint", html)
        self.assertIn("demo-target-hint", html)
        self.assertIn("现在看这里", html)
        self.assertIn("getBoundingClientRect", html)
        self.assertIn("document.body.appendChild(demoModeTargetHintEl)", html)

    def test_frontend_shows_live_keyword_scope_state_before_filtering(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="keywordScopeState"', html)
        self.assertIn("const keywordScopeStateEl", html)
        self.assertIn("function renderKeywordScopeState", html)
        self.assertIn("function currentDocumentName", html)
        self.assertIn("当前检索范围", html)
        self.assertIn("当前文献全文", html)
        self.assertIn("全库已索引全文", html)
        self.assertIn("Research 结果内继续筛选", html)
        self.assertIn("覆盖当前结果中的", html)
        self.assertIn("筛选路径：", html)
        self.assertIn("keywordScopeStateEl.innerHTML", html)
        self.assertIn("renderKeywordScopeState()", html)

    def test_search_assurance_actions_are_clickable(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function handleAssuranceAction", html)
        self.assertIn("data-action-key", html)
        self.assertIn("onclick=\"handleAssuranceAction(event)\"", html)
        self.assertIn("runCoverageReport()", html)
        self.assertIn("showAllKeywordMatches()", html)
        self.assertIn("repair_index", html)
        self.assertIn("refine_results", html)

    def test_frontend_renders_credibility_evaluation_runner(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="evaluationSampleSize"', html)
        self.assertIn('id="evaluationBtn"', html)
        self.assertIn('id="evaluationResult"', html)
        self.assertIn("可信度验收中心", html)
        self.assertIn("/api/acceptance-test/run", html)
        self.assertIn("function runEvaluation", html)
        self.assertIn("function renderEvaluationReport", html)
        self.assertIn("function renderAcceptancePolicy", html)
        self.assertIn("function exportAcceptanceReport", html)
        self.assertIn("验收编号", html)
        self.assertIn("样本策略", html)
        self.assertIn("失败原因", html)
        self.assertIn("导出可信度验收报告", html)
        self.assertIn("单文献精确检索", html)
        self.assertIn("全库检索", html)
        self.assertIn("结果内范围复检", html)

    def test_frontend_can_save_and_replay_acceptance_baseline(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="acceptanceBaselineSaveBtn"', html)
        self.assertIn('id="acceptanceBaselineRunBtn"', html)
        self.assertIn('id="acceptanceBaselineStatus"', html)
        self.assertIn("保存当前样本为基准集", html)
        self.assertIn("复跑基准集", html)
        self.assertIn("/api/acceptance-baseline", html)
        self.assertIn("function saveAcceptanceBaseline", html)
        self.assertIn("function runAcceptanceBaseline", html)
        self.assertIn("function loadAcceptanceBaselineStatus", html)
        self.assertIn("基准集编号", html)
        self.assertIn("基准集样本", html)
        self.assertIn("use_baseline: true", html)

    def test_frontend_renders_index_coverage_report(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="coverageBtn"', html)
        self.assertIn('id="coverageResult"', html)
        self.assertIn("索引覆盖总览", html)
        self.assertIn("/api/index-coverage", html)
        self.assertIn("function runCoverageReport", html)
        self.assertIn("function renderCoverageReport", html)
        self.assertIn("coverage_complete", html)
        self.assertIn("索引缺口", html)
        self.assertIn("function renderCoverageEmptyPages", html)
        self.assertIn("empty_page_summary", html)
        self.assertIn("空白页码", html)
        self.assertIn("function showCoverageEmptyPagePreview", html)
        self.assertIn("function renderPlainPagePreview", html)
        self.assertIn("查看第", html)
        self.assertIn("该页索引文本为空", html)
        self.assertIn("function markEmptyPagesIgnored", html)
        self.assertIn("function restoreIgnoredEmptyPages", html)
        self.assertIn("function reindexCoverageDocument", html)
        self.assertIn("/ignored-empty-pages", html)
        self.assertIn("/ignored-empty-pages/remove", html)
        self.assertIn("/reindex", html)
        self.assertIn("标记为空白/无需检索", html)
        self.assertIn("恢复为索引缺口", html)
        self.assertIn("重新索引文献", html)
        self.assertIn("window.confirm", html)
        self.assertIn("该操作会生成新索引并隐藏旧版本", html)
        self.assertIn("item.ocr_review_status !== 'accepted'", html)

    def test_frontend_renders_document_intake_acceptance_center(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("文献入库验收中心", html)
        self.assertIn('id="intakeAcceptanceBtn"', html)
        self.assertIn('id="intakeAcceptanceResult"', html)
        self.assertIn("function runIntakeAcceptance", html)
        self.assertIn("function renderIntakeAcceptanceCenter", html)
        self.assertIn("function renderIntakeAcceptanceDocument", html)
        self.assertIn("function intakeAcceptanceStatus", html)
        self.assertIn("function buildIntakeAcceptanceMarkdown", html)
        self.assertIn("function exportIntakeAcceptanceReport", html)
        self.assertIn("/api/index-coverage", html)
        self.assertIn("入库验收结论", html)
        self.assertIn("已验收", html)
        self.assertIn("需复核", html)
        self.assertIn("抽取失败", html)
        self.assertIn("OCR需抽样", html)
        self.assertIn("导出验收报告", html)
        self.assertIn("验收风险清单", html)

    def test_frontend_can_mark_ocr_sampling_review(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function markOcrReview", html)
        self.assertIn("/ocr-review", html)
        self.assertIn("标记OCR已抽检", html)
        self.assertIn("标记OCR需重做", html)
        self.assertIn("ocr_review_status", html)
        self.assertIn("OCR复核", html)

    def test_frontend_renders_intake_handling_policy(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderHandlingPolicy", html)
        self.assertIn("handling_policy", html)
        self.assertIn("policy.policies", html)
        self.assertIn("item.label", html)
        self.assertIn("item.detection", html)
        self.assertIn("item.handling", html)
        self.assertIn("item.action", html)
        self.assertIn("入库异常处理策略", html)

    def test_frontend_prevents_duplicate_reindex_clicks_for_same_document(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("const pendingReindexDocIds = new Set()", html)
        self.assertIn("pendingReindexDocIds.has(docId)", html)
        self.assertIn("该文献正在重新索引，请勿重复提交。", html)
        self.assertIn("pendingReindexDocIds.add(docId)", html)
        self.assertIn("pendingReindexDocIds.delete(docId)", html)
        self.assertIn("let keepPending = false", html)
        self.assertIn("keepPending = data.job && !['completed', 'failed'].includes(data.job.status)", html)
        self.assertIn("if (!keepPending) pendingReindexDocIds.delete(docId)", html)
        self.assertIn("data-reindex-doc-id", html)
        self.assertIn("refreshReindexButtons()", html)
        self.assertIn("syncPendingReindexJobs", html)
        self.assertIn("job.force_reindex", html)
        self.assertIn("job.source_doc_id", html)
        self.assertIn("!['completed', 'failed'].includes(job.status)", html)
        self.assertIn("data.reused", html)
        self.assertIn("已有重新索引任务正在执行", html)

    def test_frontend_adds_hover_tooltips_for_interactive_controls(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("const TOOLTIP_TEXT_BY_ID", html)
        self.assertIn("const TOOLTIP_TEXT_BY_TEXT", html)
        self.assertIn("function inferHelpfulTooltip", html)
        self.assertIn("function attachHelpfulTooltip", html)
        self.assertIn("function handleTooltipIntent", html)
        self.assertIn("mouseover", html)
        self.assertIn("focusin", html)
        self.assertIn("上传 PDF 或 Markdown", html)
        self.assertIn("打开 PDF 原页预览", html)
        self.assertIn("将确认空白页重新计入索引缺口风险", html)
        self.assertIn("applyHelpfulTooltips(document)", html)

    def test_frontend_localizes_network_and_response_errors(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function friendlyRequestPath", html)
        self.assertIn("function friendlyFetchErrorMessage", html)
        self.assertIn("无法连接后端服务", html)
        self.assertIn("后端返回内容格式异常", html)
        self.assertIn("请求失败：HTTP", html)
        self.assertIn("Failed to fetch", html)
        self.assertIn("fetch failed", html)
        self.assertIn("function friendlyBackendErrorMessage", html)
        self.assertIn("文献不存在或索引文件缺失", html)
        self.assertIn("读取页内容失败", html)
        self.assertIn("data.error ? friendlyBackendErrorMessage(data.error, url)", html)

    def test_frontend_aligns_preview_and_renders_page_highlights(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function alignPagePreviewToTrigger", html)
        self.assertIn("preview-floating", html)
        self.assertIn("--preview-left", html)
        self.assertIn("position: fixed", html)
        self.assertIn("function pageHighlightUrl", html)
        self.assertIn("function loadPageHighlights", html)
        self.assertIn("function renderHighlightedPagePreview", html)
        self.assertIn("page-highlight-stage", html)
        self.assertIn("page-highlight-layer", html)
        self.assertIn("page-highlight-rect", html)
        self.assertIn("暂未获取到原图坐标高亮", html)
        self.assertIn("highlightOccurrenceForMatch", html)
        self.assertIn("params.set('occurrence'", html)
        self.assertIn("item.page_match_index", html)

    def test_page_preview_only_renders_for_single_page_source_hits(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("const SINGLE_PAGE_LOCATION_RE", html)
        self.assertIn("function canPreviewOriginalPage", html)
        self.assertIn("item.source === 'page'", html)
        self.assertIn("SINGLE_PAGE_LOCATION_RE.test(String(page || ''))", html)
        self.assertIn("const canPreview = canPreviewOriginalPage(item, page, docId);", html)
        self.assertIn("const previewAction = canPreview", html)

    def test_page_preview_explains_highlight_box_limitations(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderHighlightGuidance", html)
        self.assertIn("page-highlight-guidance", html)
        self.assertIn("黄色框为辅助定位", html)
        self.assertIn("PDF 文字层坐标", html)
        self.assertIn("OCR 识别", html)
        self.assertIn("同页多次出现相同词", html)
        self.assertIn("索引原文片段、页码和原页内容共同复核", html)
        self.assertIn("children.push(renderHighlightGuidance())", html)

    def test_page_preview_can_be_hidden_and_reopened(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn('id="pagePreviewToggleBtn"', html)
        self.assertIn("let pagePreviewHidden", html)
        self.assertIn("function setPagePreviewHidden", html)
        self.assertIn("function togglePagePreviewVisibility", html)
        self.assertIn("page-preview-hidden", html)
        self.assertIn("aria-pressed", html)
        self.assertIn("隐藏原页预览", html)
        self.assertIn("显示原页预览", html)
        self.assertIn("setPagePreviewHidden(false)", html)

    def test_overall_keyword_search_can_start_from_full_library(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertNotIn("请先用上方整体 Research 做一次广泛检索", html)
        self.assertIn("const body = mode === 'all'", html)
        self.assertIn("researchScopeDocIds.length ? { mode, keyword, doc_ids: researchScopeDocIds } : { mode, keyword }", html)
        self.assertIn("查全库关键词", html)

    def test_keyword_results_render_in_batches(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("const KEYWORD_RENDER_BATCH_SIZE", html)
        self.assertIn("let keywordRenderState", html)
        self.assertIn("function renderKeywordResultsPage", html)
        self.assertIn("function showMoreKeywordResults", html)
        self.assertIn("继续展示", html)
        self.assertIn("已展示全部当前返回命中", html)

    def test_filter_trail_can_rollback_to_previous_keyword_scope(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let researchFilterScopes", html)
        self.assertIn("function rollbackFilterTrail", html)
        self.assertIn("data-filter-index", html)
        self.assertIn("onclick=\"rollbackFilterTrail(event, ", html)
        self.assertIn("filterTrailEl.style.display = 'block'", html)
        self.assertIn("已回退到筛选路径", html)

    def test_filter_trail_renders_as_rollback_tree(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("筛选路径树", html)
        self.assertIn("filter-trail-title", html)
        self.assertIn("filter-trail-steps", html)
        self.assertIn("filter-step", html)
        self.assertIn("filter-separator", html)
        self.assertIn("点击任意节点回退", html)

    def test_keyword_results_group_hits_by_credibility(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function credibilityGroupKey", html)
        self.assertIn("function renderGroupedKeywordItems", html)
        self.assertIn("source === 'page' && item.match_type === 'normalized'", html)
        self.assertIn("原文逐字命中", html)
        self.assertIn("原文规范化命中", html)
        self.assertIn("结构摘要线索", html)
        self.assertIn("文献信息线索", html)
        self.assertIn("credibility-group", html)

    def test_keyword_results_show_search_scope_banner(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function keywordScopeBannerText", html)
        self.assertIn("function formatIndexedRange", html)
        self.assertIn("function renderKeywordScopeBanner", html)
        self.assertIn("keyword-scope-banner", html)
        self.assertIn("当前文献全文", html)
        self.assertIn("当前结果文献全文", html)
        self.assertIn("全库已索引全文", html)
        self.assertIn("不是仅筛选当前屏幕片段", html)
        self.assertIn("parts.push(`${searchedLines} 行`)", html)
        self.assertIn("renderKeywordScopeBanner(data)", html)

    def test_keyword_results_show_pageindex_tree_trace(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function treePathForMatch", html)
        self.assertIn("function renderKeywordTreeTrace", html)
        self.assertIn("keyword-tree-trace", html)
        self.assertIn("PageIndex 路径", html)
        self.assertIn("树索引定位", html)
        self.assertIn("renderKeywordTreeTrace(doc.results)", html)
        self.assertIn("function isRepeatedFilterKeyword", html)
        self.assertIn("结果范围不会继续收窄", html)

    def test_evidence_panel_shows_trust_summary_and_document_distribution(self):
        with open(os.path.join(ROOT, "frontend", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function renderSearchTrustSummary", html)
        self.assertIn("function renderDocumentHitDistribution", html)
        self.assertIn("function renderTrustMetric", html)
        self.assertIn("检索可信度总览", html)
        self.assertIn("文献级命中分布", html)
        self.assertIn("无命中但已检索", html)
        self.assertIn("trust-summary", html)
        self.assertIn("doc-hit-distribution", html)
        self.assertIn("renderSearchTrustSummary(evidence)", html)
        self.assertIn("renderDocumentHitDistribution(evidence.audit)", html)


if __name__ == "__main__":
    unittest.main()
