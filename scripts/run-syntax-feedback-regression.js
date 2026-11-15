// Three-level syntax feedback: real execution paths and student-facing data.
const assert = require('assert/strict');
const fs = require('fs');
const path = require('path');
const { createStaticServer, configurePage, startAssessment, launchBrowser } = require('./run-evaluatie-regression.js');
const root = path.resolve(__dirname, '..');
const manifest = JSON.parse(fs.readFileSync(path.join(root, 'evaluaties/assessments.json'), 'utf8'));
const evidence = process.env.JSIK_SYNTAX_EVIDENCE_DIR;
const badCode = 'var bedrag = 46;\nvar totaal = ;';
const forbidden = ['Unexpected token', 'Kolom', 'var totaal = ;', 'Waarde na het gelijkteken ontbreekt', 'JavaScript meldt', 'Voorbeeld:', 'SECRET_LEGACY'];

async function main() {
  const server = createStaticServer(root);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await launchBrowser();
    const base = `http://127.0.0.1:${server.address().port}`;
    const errors = [], results = [];
    if (evidence) fs.mkdirSync(evidence, { recursive: true });
    async function newPage(assessment, configOverride) {
      const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
      page.on('pageerror', error => errors.push(error.message));
      await configurePage(page, base);
      if (configOverride) await page.route('**/evaluaties/assessments.json', route => {
        const data = JSON.parse(JSON.stringify(manifest));
        configOverride(data);
        return route.fulfill({ json: data });
      });
      await page.goto(base + '/platform.html' + (assessment ? `?assessment=${assessment}&syntaxFeedbackLevel=full&syntaxFeedback=full` : ''));
      if (assessment) await startAssessment(page);
      else {
        await page.waitForFunction(() => typeof editor !== 'undefined' && editor && chapters.length);
        await page.evaluate(() => clearActiveTour());
      }
      return page;
    }
    async function runSyntax(page) {
      await page.evaluate(code => {
        editor.setValue(code);
        window.__syntaxRuns = 0; window.__syntaxTests = 0;
        const originalRun = window.runStudentCode, originalEvaluate = window.evaluateExercise;
        window.runStudentCode = (...args) => { window.__syntaxRuns++; return originalRun(...args); };
        window.evaluateExercise = (...args) => { window.__syntaxTests++; return originalEvaluate(...args); };
      }, badCode);
      await page.locator('#run-code').click();
      await page.locator('#eval-modal').waitFor({ state: 'visible' });
      return page.evaluate(() => ({
        evaluation: window._lastEvalResult,
        console: document.getElementById('console-output').textContent,
        modal: document.getElementById('eval-modal').textContent,
        panel: document.getElementById('feedback-panel').textContent,
        runs: window.__syntaxRuns, tests: window.__syntaxTests,
        state: typeof timedState !== 'undefined' && timedState ? JSON.parse(JSON.stringify(timedState)) : null,
      }));
    }
    for (const [label, assessment, level] of [['class', null, 'full'], ['test', 'toets_3', 'hint'], ['exam', 'kerstexamen2025', 'minimal']]) {
      const page = await newPage(assessment);
      const result = await runSyntax(page);
      assert.equal(result.evaluation.mode, 'syntax');
      assert.equal(result.evaluation.total, 0);
      assert.equal(result.runs, 0); assert.equal(result.tests, 0);
      assert.equal(result.evaluation.syntaxDetails.level, level);
      assert.equal(result.evaluation.syntaxDetails.lineNumber, 2);
      assert(result.console.includes('testcases zijn nog niet gestart'));
      if (level === 'full') {
        assert(result.evaluation.syntaxDetails.columnNumber > 0);
        assert(result.modal.includes('Waarde na het gelijkteken ontbreekt'));
        assert(result.modal.includes('var leeftijd = 12;'));
      } else {
        const studentFeedback = result.console + result.modal + result.panel + JSON.stringify(result.evaluation);
        for (const text of forbidden) assert(!studentFeedback.includes(text), `${label} leaked ${text}`);
        assert.equal(result.state.syntaxFeedbackLevel, level);
        const savedRun = Object.values(result.state.runs)[0];
        for (const text of forbidden) assert(!savedRun.console.includes(text), `Stored ${label} leaked ${text}`);
        assert(!savedRun.evalSummary.includes('0/0'));
      }
      if (level === 'minimal') assert(result.modal.includes('Controleer het aanmaken van jouw variabele.'));
      results.push({ label, level, console: result.console, diagnostic: result.evaluation.syntaxDetails });
      if (evidence) await page.screenshot({ path: path.join(evidence, `${label}-syntax.png`), fullPage: true });
      await page.keyboard.press('Escape');
      await page.waitForFunction(() => document.activeElement.id === 'run-code');
      await page.locator('#feedback-tab').click();
      if (label === 'exam') {
        await page.setViewportSize({ width: 390, height: 900 });
        await page.emulateMedia({ reducedMotion: 'reduce' });
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        if (evidence) await page.screenshot({ path: path.join(evidence, 'exam-mobile.png'), fullPage: true });
      }
      if (assessment && evidence && process.env.JSIK_JSPDF_PATH) {
        await page.locator('#timed-submit').click();
        await page.locator('#timed-confirm-submit').click();
        const download = page.waitForEvent('download');
        await page.locator('#timed-download').click();
        await (await download).saveAs(path.join(evidence, `${label}-syntax.pdf`));
      } else if (!assessment && evidence && process.env.JSIK_JSPDF_PATH) {
        const bytes = await page.evaluate(() => Array.from(new Uint8Array(
          buildExerciseBatchPdf('Synthetische leerling', 'TEST', getSavedSnapshotsForDate(_dateKeyLocal())).output('arraybuffer'))));
        fs.writeFileSync(path.join(evidence, 'class-syntax.pdf'), Buffer.from(bytes));
      }
      if (!assessment) {
        await page.evaluate(() => editor.setValue('console.log("hersteld");'));
        await page.locator('#run-code').click();
        await page.waitForFunction(() => !document.getElementById('run-code').disabled);
        const recovered = await page.locator('#feedback-panel').textContent();
        assert(recovered.includes('geen automatische testcases'), 'Manual exercise did not replace old syntax feedback after recovery');
        assert(!recovered.includes('Waarde na het gelijkteken ontbreekt'), 'Old syntax diagnosis remained after valid manual run');
      }
      await page.close();
    }
    console.log('[OK] full practice, hint test and minimal exam; same rejection, no execution, all feedback surfaces filtered');

    let configuredLevel = 'minimal';
    const resume = await newPage('toets_3', data => {
      data.assessments.find(item => item.id === 'toets_3').syntaxFeedbackLevel = configuredLevel;
    });
    const initial = await runSyntax(resume);
    assert.equal(initial.evaluation.syntaxDetails.level, 'minimal', 'Teacher override ignored');
    const deadline = initial.state.deadline;
    await resume.keyboard.press('Escape');
    configuredLevel = 'full';
    await resume.reload();
    await resume.waitForFunction(() => timedState && !document.getElementById('timed-start').open);
    assert.equal(await resume.evaluate(() => timedState.deadline), deadline);
    assert.equal((await runSyntax(resume)).evaluation.syntaxDetails.level, 'minimal', 'Resume changed pinned level');
    await resume.keyboard.press('Escape');
    // A legacy attempt has no level and may contain old full diagnostics.
    configuredLevel = 'hint';
    await resume.evaluate(() => {
      const copy = JSON.parse(JSON.stringify(timedState));
      delete copy.syntaxFeedbackLevel;
      for (const run of Object.values(copy.runs)) {
        run.console = 'Syntaxfout: Waarde na het gelijkteken ontbreekt.\nKolom: 14.\nJavaScript meldt: SECRET_LEGACY';
        run.syntaxDetails = {issueTitle: 'SECRET_LEGACY', jsMessage: 'SECRET_LEGACY', columnNumber: 14};
        run.evalResult = {mode: 'syntax', info: 'SECRET_LEGACY', syntaxDetails: run.syntaxDetails};
        delete run.mode;
      }
      localStorage.setItem(`jsik-attempt:${timedAssessment.id}:${timedAssessment.contentRevision}`, JSON.stringify(copy));
    });
    await resume.reload();
    await resume.waitForFunction(() => timedState && !document.getElementById('timed-start').open);
    assert.equal(await resume.evaluate(() => timedState.syntaxFeedbackLevel), 'hint');
    assert.equal(await resume.evaluate(() => timedState.deadline), deadline);
    assert(!await resume.evaluate(() => JSON.stringify(timedState).includes('SECRET_LEGACY')), 'Legacy raw diagnostics remain in saved state');
    // The PDF must filter the earlier syntax run, even after a valid edit.
    await resume.evaluate(() => editor.setValue('var bedrag = 46; console.log("later bewerkt");'));
    await resume.locator('#timed-submit').click();
    await resume.locator('#timed-confirm-submit').click();
    const final = await resume.evaluate(() => timedState.final);
    for (const record of final.records) if (record.console) for (const text of forbidden) assert(!record.console.includes(text), `Legacy final record leaked ${text}`);
    if (evidence && process.env.JSIK_JSPDF_PATH) {
      const download = resume.waitForEvent('download');
      await resume.locator('#timed-download').click();
      await (await download).saveAs(path.join(evidence, 'legacy-resumed-syntax.pdf'));
    }
    const frozen = await resume.evaluate(() => ({
      finishedAt: timedState.final.finishedAt,
      codes: timedState.final.records.map(record => [record.code, record.runCode]),
    }));
    await resume.evaluate(() => {
      const copy = JSON.parse(JSON.stringify(timedState));
      delete copy.syntaxFeedbackLevel;
      for (const record of copy.final.records) if (record.savedAt) {
        record.console = 'Syntaxfout: SECRET_LEGACY';
        record.syntaxDetails = {issueTitle: 'SECRET_LEGACY', jsMessage: 'SECRET_LEGACY', columnNumber: 14};
        record.evalResult = {mode: 'syntax', info: 'SECRET_LEGACY', syntaxDetails: record.syntaxDetails};
      }
      delete copy.final.syntaxFeedbackLevel;
      localStorage.setItem(`jsik-attempt:${timedAssessment.id}:${timedAssessment.contentRevision}`, JSON.stringify(copy));
    });
    await resume.reload();
    await resume.locator('#timed-complete[open]').waitFor({ state: 'visible' });
    const migrated = await resume.evaluate(() => ({
      finishedAt: timedState.final.finishedAt,
      codes: timedState.final.records.map(record => [record.code, record.runCode]),
      storage: localStorage.getItem(`jsik-attempt:${timedAssessment.id}:${timedAssessment.contentRevision}`),
    }));
    assert.deepEqual(migrated.codes, frozen.codes, 'Frozen answer code changed during migration');
    assert.equal(migrated.finishedAt, frozen.finishedAt, 'Frozen completion time changed');
    assert(!migrated.storage.includes('SECRET_LEGACY'), 'Frozen legacy feedback remains in storage');
    if (evidence && process.env.JSIK_JSPDF_PATH) {
      const download = resume.waitForEvent('download');
      await resume.locator('#timed-download').click();
      await (await download).saveAs(path.join(evidence, 'legacy-unknown-help.pdf'));
    }
    await resume.close();
    const invalid = await browser.newPage();
    invalid.on('pageerror', error => errors.push(error.message));
    await configurePage(invalid, base);
    await invalid.route('**/evaluaties/assessments.json', route => {
      const data = JSON.parse(JSON.stringify(manifest));
      data.assessments.find(item => item.id === 'toets_3').syntaxFeedbackLevel = 'unsupported';
      return route.fulfill({ json: data });
    });
    await invalid.goto(base + '/platform.html?assessment=toets_3');
    await invalid.locator('#course-loading.has-error').waitFor({state: 'visible'});
    assert((await invalid.locator('#course-loading').innerText()).includes('ongeldig'), 'Bad mode did not show configuration error');
    await invalid.close();
    console.log('[OK] teacher override, fixed resumed level, legacy redaction and unchanged deadline');
    assert.deepEqual(errors, []);
    if (evidence) fs.writeFileSync(path.join(evidence, 'verification.json'), JSON.stringify({ results, errors }, null, 2));
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
