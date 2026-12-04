# Design QA — 亲友健康明细

- Source visual truth: `E:\qkeer\ui-playground\home-v1-demo\family-care-detail-demo.html`
- Source capture: `E:\qkeer\ui-playground\home-v1-demo\family-care-detail-source-full.png`
- Implementation: `src/pages/family/careDetail.vue`
- Entry point: `src/pages/family/family.vue`
- Target viewport: WeChat Mini Program mobile viewport, 750rpx layout width
- Implementation screenshot: unavailable

## Comparison evidence

The reference page was opened at a 390x844 mobile viewport and inspected before implementation. The implementation follows its visible hierarchy: custom navigation, gradient background, large-radius person hero, shared-permission chips, freshness notice, sticky four-module tabs, metric cards, sleep-stage strip, trend bars and empty states.

A rendered side-by-side comparison could not be completed. The WeChat DevTools window was minimized and rejected automated capture while user input was active. The H5 fallback build was also unavailable because the existing project does not currently resolve the optional `@vue/devtools-api` dependency used by Pinia.

## Static fidelity findings

- Typography and hierarchy: title, person identity, sync text, module headings and KPI hierarchy match the source structure.
- Spacing and layout: 28rpx page gutters, large white cards, 4-column tabs, 3-column KPI rows and rounded data surfaces are implemented.
- Colors: source blue, mint, sleep purple, warm awake color and pale gray data surfaces are retained.
- Data integrity: no demo values were copied into production. All modules use the selected family member's authorized API data, with real empty states and last-success cache fallback.
- Interaction: detail entry, back navigation, module switching and pull-to-refresh are implemented.

## Verification

- `npm run type-check`: passed.
- `npm run build:mp-weixin`: passed.
- Built page artifacts: `careDetail.js/json/wxml/wxss` present and registered in `app.json`.
- Python compile check for the additive family response fields: passed.

## Remaining visual check

- Open `pages/family/careDetail` in WeChat DevTools with an authenticated family relation.
- Compare the hero, sticky tabs, first-fold sleep panel and the heart/oxygen/steps tabs against the source capture at the same viewport.

final result: blocked (rendered screenshot comparison only)

## 2026-11-05 P060 Mine source comparison
- Opened authoritative P060.png in V.2 main delivery. Source shows left labels/right metadata and two-line normal-weight introduction. Adjusted V13Mine account/device/menu hierarchy and wrapping accordingly; retained actual account/device/battery values and existing navigation, no sample service status copied.
- Runtime capture attempt: cua.getApp window987088 reported minimized. Documented surface did not provide requested activation operation; no implementation screenshot obtained. Source-file/typecheck/build checks do not prove matching visual state.
- Required follow-up: same390px view and 1/1.25/1.5 text scales, long nickname, disconnected/connected/battery states, menu navigation and root return position.
final result: blocked (P060 rendered comparison not captured)

## 2026-11-05 P066 account form source implementation
- Source P066.png opened and compared with actual phone-login source. Labels, input surfaces, opt-in order and checkbox treatment adjusted for selected appearance; real authentication retained.
- No matching native screenshot captured. Required comparison:390px phone form,1/1.25/1.5 scales, keyboard/code countdown/error/agreement states and task return. Build and existing behavioral checks do not establish visual fidelity.
final result: blocked (P066 rendered comparison pending)

## 2026-11-05 P067/P068 hierarchy
- Opened source P067/P068 images. P067 four grouped entries, disclosure and primary message action implemented; P068 title/list sizing adjusted. Real permission and approval guards retained.
- Matching rendered captures still required:390px and large text, collapsed/expanded groups, unavailable permissions, closed/approved AI and return state.
final result: blocked (P067/P068 rendered comparison pending)

## 2026-11-05 P069/P070 source hierarchy
- Opened P069/P070 image targets. Help FAQ/feedback hierarchy and sync recovery-action first fold adjusted, detail/search controls remain available without automatic sending or syncing.
- Pending same-viewport rendered comparison, text scaling, keyboard feedback and expanded sync states.
final result: blocked (P069/P070 implementation captures pending)

## 2026-11-05 P071/P073 source implementation
- Source images opened. Observation semantics corrected; next-step heading/action wrapping and sleep-duration value/unit hierarchy adjusted with real data and explicit absent reference.
- Pending matching native capture at390px and readability scales, observation failure and missing-duration states.
final result: blocked (P071/P073 rendered comparison pending)

## 2026-11-05 P074/P076 alternatives
- Opened source images P074-P076. P074 heading/information density adjusted. Added independent P076 grouped alternatives with real existing navigation and qualification gate; source sample availability not copied.
- Matching native captures and refusal→alternative→original-task paths remain unverified; P075 V3 comparison deferred to its product directory.
final result: blocked (P074/P076 rendered comparison pending)

### 2026-11-05 P015-P017 partial source alignment
Compared authoritative source images for women overview, cycle history and voluntary self-report. Adjusted navigation metadata, date field and explicit checkbox/form hierarchy. Production preference regression, type-check and build passed. CUA queried the actual developer-tool window 987088, which is minimized; rendered visual checks and all-state runtime acceptance remain unverified. No deployment.

### 2026-11-05 P018 measurement states — partial source implementation
Inspected P018 source image and current measurement/result templates. Removed remaining V2 classic hero/glow, aligned typography/action hierarchy, added enlarged-text wrapping and idle device/sync link. Production measurement-entry regression, type-check and mp-weixin build passed. No rendered-state or physical-device acceptance claimed; these checks remain pending.

### 2026-11-05 P019 calendar — partial source implementation
Compared P019 source image with historyDate.vue. Added horizontal month gesture and source-shaped selection while retaining actual cached-record indicators, unknown-date semantics and explicit date confirmation. Gesture/index regression, type-check and build passed. Native rendered layout and touch interaction remain unverified.

### 2026-11-05 P039 application — partial source implementation
Compared P039 source and actual application component. Explicit opt-in checkbox, normal heading, wrapping primary and truthful pending/approved labels implemented. Pending-state repeat submission blocked. Production checkbox/application regressions, type-check and build passed. Native rendered and real server-state acceptance remain pending; no actual application submitted.

### 2026-11-05 P040 / P041 — partial source implementation
Compared plan editor/receipt source images with V2SmallPlan.vue. Labeled multiline content and separate white fields implemented; receipt action hierarchy follows reminder-first source. Removed unsupported fixed reminder-state text. Relevant production regressions, type-check and build passed. Native visual and reminder-state acceptance remain unverified.

### 2026-11-05 P042 / P044 — partial source implementation
Compared both source images. Weekly details are explicit separate disclosures; reminder no-reminder action retains separate confirmation and return-to-plan. Actual week/reminder regressions, type-check and build passed. Native visual and real reminder-state acceptance remain pending.

### 2026-11-05 P050 / P051 — partial source implementation
Compared both source images. Report/detection guide hierarchy, optional requirements disclosure and report sample/source/time metadata aligned. Existing production regressions, type-check and build passed. Native matched-state visual and service acceptance remain pending; no new camera/upload or real detection submission.

### 2026-11-05 P052-P054 — partial source implementation
Compared photo/requirements/pending source images. Added phase captions, unselected-image area, project/quality status rows and previous-step navigation; report information action promoted. Actual closed capability and unsubmitted status preserved. Capability regression, type-check and build passed; native visual and actual service acceptance remain pending.

### 2026-11-05 P055 / P056 — partial source implementation
Compared both report source images. Result/unit ordering, source disclosures, normal typography and independent explanation stage implemented. Explicit explanation return preserves selected report. Source/report regression, type-check and build passed. Native visual and all back-navigation paths remain pending.

## 2026-12-02 — 顶部月历样式

- Scope: `src/components/RecordDateCalendar.vue`, used by the Mini Program home, sleep, activity, vital signs and stress pages.
- Reference: user-supplied `codex-clipboard-1f8bb4fd-e9ed-479d-9053-663874444ad9.jpg`.
- Visual evidence: in-app browser rendered the actual component in a local synthetic-data harness; comparison page `http://127.0.0.1:8767/compare.html` displayed source and implementation side by side at 390px CSS width. No production account or health data was used.
- Reference density normalized to 390px width. Header positioning intentionally reserves the Mini Program status/navigation area; device chrome and the surrounding home page are outside this component scope.
- Initial comparison found date rows too compact and date weight too light. Changed row height from 104rpx to 128rpx and date weight from 500 to 600; captured and compared again.
- Post-fix check: white top panel, rounded lower corners, centered Chinese month title, existing library arrow icons in circular controls, Monday-first columns, solid blue record dots and lower-right today button match the requested design direction. No invented pale markers for dates without indexed data.
- Browser interaction: next/previous month worked; selecting 2026-03-09 closed the panel and returned that exact date; browser console errors: none.
- Generated Mini Program regression: validates date payload, panel closure, future-date guard, Monday-first March layout, record markers and stale-response exclusion.
- Visual QA result: passed for the component preview. Native WeChat/device visual verification remains required; browser preview does not certify native scrolling or device safe-area behavior.
- final result: passed
