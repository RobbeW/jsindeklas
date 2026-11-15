// Synthetic coverage and student-facing feedback regression.
const assert = require('assert/strict');
const fs = require('fs');
const path = require('path');
const { createStaticServer, configurePage, startAssessment, launchBrowser } = require('./run-evaluatie-regression.js');
const solutions = require('./fixtures/toets-3-solutions.js');
const root = path.resolve(__dirname, '..');
const evidence = process.env.JSIK_FEEDBACK_EVIDENCE_DIR;

async function main() {
  const server = createStaticServer(root);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await launchBrowser();
    const base = `http://127.0.0.1:${server.address().port}`;
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await configurePage(page, base);
    await page.goto(base + '/evaluaties/toets_3.html');
    await startAssessment(page);
    const coverage = await page.evaluate(async solutions => {
      const results = [];
      for (let i = 0; i < solutions.length; i++) {
        currentExerciseIdx = i;
        const exercise = chapters[0].exercises[i];
        const correct = exercise.starterCode + '\n' + solutions[i];
        const good = await evaluateExercise(correct, '', '');
        const hardcoded = exercise.starterCode + '\nconsole.log(' + JSON.stringify(exercise.tests[0].stdout) + ');';
        const bad = await evaluateExercise(hardcoded, '', '');
        results.push({ exercise: i + 1, total: good.total, correct: good.success, hardcoded: bad.success, failures: good.caseResults.filter(item => !item.passed) });
      }
      const mutants = [
        [1, solutions[1].replace('>= 50', '> 50')],
        [3, solutions[3].replace('< 18', '<= 18')],
        [4, solutions[4].replace('<= 5', '< 5')],
        [5, solutions[5].replace('===', '==')],
        [7, 'if (lengte >= 140) { console.log("Toegang toegestaan."); } else { console.log("Geen toegang."); }'],
        [8, solutions[8].replace('/ max', '/ 50')],
      ];
      const mutations = [];
      for (const [index, logic] of mutants) {
        currentExerciseIdx = index;
        const exercise = chapters[0].exercises[index];
        const result = await evaluateExercise(exercise.starterCode + '\n' + logic, '', '');
        mutations.push({ exercise: index + 1, success: result.success, failed: result.failedCount });
      }
      currentExerciseIdx = 1;
      loadExercise(); renderExerciseProgress();
      return { results, mutations, reveal: structuredShouldRevealEvaluationDetails() };
    }, solutions);
    assert.equal(coverage.reveal, true);
    for (const result of coverage.results) {
      assert.equal(result.correct, true, `Correct exercise ${result.exercise}: ${JSON.stringify(result.failures)}`);
      assert.equal(result.hardcoded, false, `Hardcoded exercise ${result.exercise} passed`);
      assert(result.total >= 3, `Exercise ${result.exercise} needs alternate scenarios`);
    }
    for (const mutation of coverage.mutations) assert.equal(mutation.success, false, `Wrong logic in exercise ${mutation.exercise} passed`);
    console.log('[OK] all nine reference programs pass; hardcoded answers and six logic mutations fail');

    async function run(code) {
      await page.evaluate(code => editor.setValue(code), code);
      await page.locator('#run-code').click();
      await page.locator('#eval-modal').waitFor({ state: 'visible' });
      return page.evaluate(() => ({ result: window._lastEvalResult, text: document.getElementById('eval-modal').innerText }));
    }
    const syntax = await run('var bedrag = 46;\nvar totaal = ;');
    assert.equal(syntax.result.mode, 'syntax');
    assert.equal(syntax.result.syntaxDetails.lineNumber, 2);
    assert(syntax.text.includes('waarde') || syntax.text.includes('Waarde'));
    assert.equal(await page.locator('#eval-modal-primary').evaluate(el => document.activeElement === el), true, 'Failure dialog must receive focus');
    await page.keyboard.press('Tab');
    assert(await page.locator('#eval-modal').evaluate(el => el.contains(document.activeElement)), 'Tab escaped modal');
    await page.keyboard.press('Shift+Tab');
    assert(await page.locator('#eval-modal').evaluate(el => el.contains(document.activeElement)), 'Shift+Tab escaped modal');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#run-code').evaluate(el => document.activeElement === el), true, 'Escape must restore run focus');
    const runtime = await run('var bedrag = 46;\nconsole.log(bedrg);');
    assert(runtime.text.includes('bedrg'), 'Runtime variable name lost');
    await page.locator('#eval-modal-primary').click();
    const failingCode = await page.evaluate(logic => chapters[0].exercises[1].starterCode + '\n' + logic.replace('>= 50', '> 50'), solutions[1]);
    const failure = await run(failingCode);
    assert.equal(failure.result.success, false);
    assert(failure.text.includes('50'), 'Boundary scenario is not explained');
    assert(failure.text.includes('Verwachte uitvoer') && failure.text.includes('Jouw uitvoer'), 'Comparison missing');
    if (evidence) {
      fs.mkdirSync(evidence, { recursive: true });
      await page.screenshot({ path: path.join(evidence, 'desktop-feedback.png'), fullPage: true });
    }
    await page.locator('#eval-modal-primary').click();
    await page.locator('#feedback-tab').click();
    assert(await page.locator('#feedback-panel').isVisible(), 'Retained feedback unavailable');
    assert((await page.locator('#feedback-panel').innerText()).includes('50'), 'Feedback disappeared after modal close');
    if (evidence) await page.screenshot({ path: path.join(evidence, 'desktop-panel.png'), fullPage: true });
    await page.evaluate(() => editor.setValue(editor.getValue() + '\n// gewijzigd'));
    assert(await page.locator('#feedback-panel .feedback-stale').isVisible(), 'Edited code lacks stale-feedback notice');
    await page.locator('.exercise-btn').first().click();
    assert(await page.locator('#feedback-panel .feedback-empty').isVisible(), 'Feedback from another exercise leaked');
    await page.locator('.exercise-btn').nth(1).click();
    assert((await page.locator('#feedback-panel').innerText()).includes('50'), 'Matching feedback not restored');
    await page.locator('#feedback-tab').focus();
    await page.keyboard.press('Home');
    assert.equal(await page.locator('#console-tab').getAttribute('aria-selected'), 'true');
    await page.keyboard.press('End');
    assert.equal(await page.locator('#feedback-tab').getAttribute('aria-selected'), 'true');
    await page.setViewportSize({ width: 390, height: 900 });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Mobile horizontal overflow');
    if (evidence) await page.screenshot({ path: path.join(evidence, 'mobile-panel.png'), fullPage: true });
    await page.locator('#toggle-theme').click();
    await page.locator('#feedback-panel .eval-case.fail').scrollIntoViewIfNeeded();
    if (evidence) await page.screenshot({ path: path.join(evidence, 'mobile-dark-feedback.png'), fullPage: true });
    await page.setViewportSize({ width: 320, height: 800 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Narrow mobile horizontal overflow');
    await page.evaluate(result => { openStructuredEvaluationModal(result, 'Gratis verzending'); }, failure.result);
    const dialogBounds = await page.locator('#eval-modal .eval-modal-box').boundingBox();
    assert(dialogBounds.x >= 0 && dialogBounds.x + dialogBounds.width <= 320 && dialogBounds.y >= 0 && dialogBounds.y + dialogBounds.height <= 800, 'Feedback dialog exceeds narrow viewport');
    assert.equal(await page.locator('#eval-modal .eval-modal-box').evaluate(el => el.scrollTop), 0, 'Dialog opened below its heading');
    if (evidence) await page.screenshot({ path: path.join(evidence, 'mobile-dark-modal.png'), fullPage: true });
    await page.locator('#eval-modal-primary').click();
    console.log('[OK] syntax locations, runtime names, full scenario comparison, retained feedback, keyboard and mobile layout');

    const hidden = await browser.newPage();
    hidden.on('pageerror', error => errors.push(error.message));
    await configurePage(hidden, base);
    await hidden.goto(base + '/evaluaties/toets_2.html');
    await startAssessment(hidden);
    const hiddenText = await hidden.evaluate(async () => {
      const result = await evaluateExercise('console.log("onjuist");', '', '');
      openStructuredEvaluationModal(result, 'Controle');
      return { reveal: structuredShouldRevealEvaluationDetails(), text: document.getElementById('eval-modal').innerText };
    });
    assert.equal(hiddenText.reveal, false);
    assert(!hiddenText.text.includes('Verwachte uitvoer'), 'Other assessment disclosure changed');
    await hidden.locator('#eval-modal-primary').click();
    const sensitiveFeedback = await hidden.evaluate(() => {
      const testcase = _buildCaseResult({index: 0, label: 'SECRET_LABEL', stdin: 'SECRET_INPUT', expected: 'SECRET_EXPECTED', actual: 'SECRET_ACTUAL', explanation: 'SECRET_RULE', hint: 'SECRET_HINT', info: 'Getal SECRET_EXPECTED wijkt af.', passed: false});
      const result = {applicable: true, success: false, total: 1, passedCount: 0, failedCount: 1, caseResults: [testcase], firstFailCase: testcase};
      handleStructuredEvaluationFeedback(result, 'console.log("onjuist");');
      return document.getElementById('eval-modal').innerText + document.getElementById('feedback-panel').textContent;
    });
    assert(!sensitiveFeedback.includes('SECRET_'), 'Hidden metadata leaked through modal or retained feedback');
    if (evidence && process.env.JSIK_JSPDF_PATH) {
      await page.locator('#timed-submit').click();
      await page.locator('#timed-confirm-submit').click();
      const downloadEvent = page.waitForEvent('download');
      await page.locator('#timed-download').click();
      await (await downloadEvent).saveAs(path.join(evidence, 'synthetic-toets-3-v2.pdf'));
      console.log('[OK] real revised assessment PDF downloaded');
    }
    assert.deepEqual(errors, []);
    if (evidence) fs.writeFileSync(path.join(evidence, 'verification.json'), JSON.stringify({ coverage, syntax, runtime, hiddenText, errors }, null, 2));
    console.log('[OK] other assessment disclosure preserved; no unhandled page errors');
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
