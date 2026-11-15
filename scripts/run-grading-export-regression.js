// Synthetic browser exports for provenance-aware offline grading integration.
const assert = require('assert/strict');
const fs = require('fs');
const path = require('path');
const {createStaticServer, configurePage, startAssessment, launchBrowser} = require('./run-evaluatie-regression.js');
const solutions = require('./fixtures/toets-3-solutions.js');
const root = path.resolve(__dirname, '..');
const output = process.env.JSIK_GRADING_EVIDENCE_DIR || path.join(root, '.harness/runs/grading-feedback-2026-11-15');
const manifest = JSON.parse(fs.readFileSync(path.join(root, 'evaluaties/assessments.json')));

async function main() {
  assert(process.env.JSIK_JSPDF_PATH, 'Set JSIK_JSPDF_PATH to the real jsPDF library');
  fs.mkdirSync(output, {recursive: true});
  const server = createStaticServer(root);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await launchBrowser();
    const base = `http://127.0.0.1:${server.address().port}`;
    const errors = [], results = [];
    for (const level of ['full', 'hint', 'minimal']) {
      const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
      page.on('pageerror', error => errors.push(error.message));
      await configurePage(page, base);
      await page.route('**/evaluaties/assessments.json', route => {
        const data = JSON.parse(JSON.stringify(manifest));
        data.assessments.find(item => item.id === 'toets_3').syntaxFeedbackLevel = level;
        return route.fulfill({json: data});
      });
      await page.goto(base + '/evaluaties/toets_3.html');
      await startAssessment(page);
      async function run(index, logic) {
        await page.locator('.exercise-btn').nth(index).click();
        await page.evaluate(logic => editor.setValue(chapters[0].exercises[currentExerciseIdx].starterCode + '\n' + logic), logic);
        await page.locator('#run-code').click();
        await page.locator('#eval-modal').waitFor({state: 'visible'});
        await page.locator('#eval-modal-primary').click();
      }
      await run(0, 'console.log("Syntaxfout: dit is mijn eigen tekst");');
      await run(1, solutions[1] + '\nvar totaal = ;');
      await run(2, 'console.log("deeluitvoer"); console.log(onbekendeWaarde);');
      await run(3, solutions[3]);
      await run(5, solutions[5].replace('===', '=='));
      // A later valid draft must not make earlier runtime output current evidence.
      await page.locator('.exercise-btn').nth(2).click();
      await page.evaluate(logic => editor.setValue(chapters[0].exercises[2].starterCode + '\n' + logic), solutions[2]);
      await page.locator('#timed-submit').click();
      await page.locator('#timed-confirm-submit').click();
      const final = await page.evaluate(() => JSON.parse(JSON.stringify(timedState.final)));
      assert.equal(final.syntaxFeedbackLevel, level);
      assert.equal(final.records[0].studentOutput.trim(), 'Syntaxfout: dit is mijn eigen tekst');
      assert.equal(final.records[0].platformFeedback, '');
      assert.equal(final.records[1].studentOutput, '');
      assert(final.records[1].platformFeedback.includes('testcases zijn nog niet gestart'));
      assert.equal(final.records[2].studentOutput.trim(), 'deeluitvoer');
      assert(final.records[2].platformFeedback.includes('onbekendeWaarde'));
      assert.equal(final.records[2].outputFromEarlierCode, true);
      assert.equal(final.records[3].studentOutput.trim(), 'Warm.');
      const event = page.waitForEvent('download');
      await page.locator('#timed-download').click();
      const file = path.join(output, `mixed-${level}.pdf`);
      await (await event).saveAs(file);
      results.push({level, file, records: final.records});
      await page.close();
    }
    assert.deepEqual(errors, []);
    fs.writeFileSync(path.join(output, 'browser-export.json'), JSON.stringify({results, errors}, null, 2));
    console.log('[OK] full/hint/minimal PDFs separate real output, syntax guidance, runtime guidance and earlier-code output');
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
