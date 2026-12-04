/*
 * Optional frontend test for templates/login.html (runs the page's real JavaScript in jsdom
 * against the real Flask app; e-mail is MOCKED by serve_test_app.py).
 *
 *   npm install --no-save jsdom          (in any folder; or set NODE_PATH)
 *   python tests/frontend/serve_test_app.py 5055 <workdir>      (in another terminal)
 *   BASE_URL=http://127.0.0.1:5055 WORKDIR=<workdir> node tests/frontend/login_page.test.js
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const { JSDOM, VirtualConsole } = require('jsdom');

const BASE = process.env.BASE_URL || 'http://127.0.0.1:5055';
const WORKDIR = process.env.WORKDIR;
const OUTBOX = path.join(WORKDIR, 'outbox.jsonl');
const FAIL_FLAG = path.join(WORKDIR, 'smtp_fail');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const results = [];
async function test(name, fn) {
    try { await fn(); results.push(['PASS', name]); console.log('PASS', name); }
    catch (e) { results.push(['FAIL', name]); console.log('FAIL', name, '\n   ', e.message); }
}

function lastOtp() {
    const lines = fs.readFileSync(OUTBOX, 'utf8').trim().split('\n');
    return JSON.parse(lines[lines.length - 1]).body.match(/\b(\d{6})\b/)[1];
}
const outboxCount = () => (fs.existsSync(OUTBOX) ? fs.readFileSync(OUTBOX, 'utf8').trim().split('\n').filter(Boolean).length : 0);

async function openPage({ networkDown = false } = {}) {
    const html = await (await fetch(BASE + '/login')).text();
    const navigations = [];
    const vc = new VirtualConsole();
    vc.on('jsdomError', (e) => { if (/navigation/i.test(e.message)) navigations.push(e.message); });
    const dom = new JSDOM(html, { url: BASE + '/login', runScripts: 'dangerously', virtualConsole: vc,
        beforeParse(window) {
            let cookie = '';
            window.__requests = [];
            window.__networkDown = networkDown;
            window.fetch = async (url, opts = {}) => {
                window.__requests.push(url);
                if (window.__networkDown) throw new window.TypeError('Failed to fetch');
                const headers = Object.assign({}, opts.headers || {}, cookie ? { Cookie: cookie } : {});
                const res = await fetch(new URL(url, BASE), { method: opts.method, headers, body: opts.body, redirect: 'manual' });
                const set = res.headers.getSetCookie ? res.headers.getSetCookie() : [];
                if (set.length) cookie = set.map((c) => c.split(';')[0]).join('; ');
                const text = await res.text();
                return { ok: res.ok, status: res.status, json: async () => JSON.parse(text) };
            };
        } });
    const { window } = dom;
    // jsdom cannot navigate; record assignments to location.href via the error hook above.
    const $ = (id) => window.document.getElementById(id);
    const submit = () => $('loginForm').dispatchEvent(new window.Event('submit', { cancelable: true, bubbles: true }));
    return { window, $, submit, navigations };
}

async function waitFor(cond, ms = 5000) {
    const start = Date.now();
    while (Date.now() - start < ms) { if (cond()) return; await sleep(25); }
    throw new Error('timed out waiting for condition');
}

(async () => {
    await test('requires a role before sending', async () => {
        const p = await openPage();
        p.$('username').value = 'qa_admin';
        p.submit();
        assert.match(p.$('errorMessage').textContent, /select a role/i);
        assert.strictEqual(p.window.__requests.length, 0);
    });

    await test('requires a username', async () => {
        const p = await openPage();
        p.window.selectRole('Patient');
        p.$('username').value = '    ';
        p.submit();
        assert.match(p.$('errorMessage').textContent, /enter your username/i);
        assert.strictEqual(p.window.__requests.length, 0);
    });

    await test('loading state, duplicate-submit guard, trimmed payload, success flow and redirect', async () => {
        const p = await openPage();
        p.window.selectRole('Administrator');
        p.$('username').value = '   QA_ADMIN  ';
        const before = outboxCount();
        p.submit(); p.submit(); p.submit();                         // rapid triple click
        assert.strictEqual(p.$('submitBtn').disabled, true);
        assert.match(p.$('submitBtn').innerHTML, /Sending/);
        assert.match(p.$('submitBtn').innerHTML, /animate-spin/);
        await waitFor(() => !p.$('otpBlock').classList.contains('hidden'));
        assert.strictEqual(p.window.__requests.filter((u) => u.includes('send-otp')).length, 1);
        assert.strictEqual(outboxCount(), before + 1);
        assert.strictEqual(p.$('username').value, 'QA_ADMIN');
        assert.match(p.$('errorMessage').className, /teal/);          // success styling
        assert.match(p.$('resendBtn').textContent, /Resend OTP in \ds/);
        assert.strictEqual(p.$('resendBtn').disabled, true);
        assert.strictEqual(p.$('submitBtn').textContent.trim(), 'Verify & Sign In');

        p.$('otp').value = '12';                                    // client-side validation
        p.submit();
        assert.match(p.$('errorMessage').textContent, /6-digit/);

        const otp = lastOtp();
        p.$('otp').value = otp === '000000' ? '111111' : '000000';   // wrong code
        p.submit();
        await waitFor(() => /Invalid or expired/.test(p.$('errorMessage').textContent));
        assert.match(p.$('errorMessage').className, /rose/);
        assert.strictEqual(p.$('submitBtn').disabled, false);

        p.$('otp').value = otp;                                     // correct code
        p.submit();
        await waitFor(() => p.navigations.length > 0 || /Signing you in/.test(p.$('errorMessage').textContent));
        assert.match(p.$('errorMessage').textContent, /Signing you in/);
    });

    await test('resend cooldown then resend sends a new code', async () => {
        const p = await openPage();
        p.window.selectRole('Patient');
        p.$('username').value = 'qa_patient';
        p.submit();
        await waitFor(() => !p.$('otpBlock').classList.contains('hidden'));
        const count = outboxCount();
        p.$('resendBtn').click();                                   // disabled during cooldown
        await sleep(100);
        assert.strictEqual(outboxCount(), count);
        await waitFor(() => !p.$('resendBtn').disabled, 6000);       // server cooldown = 2s in test server
        p.$('resendBtn').click();
        await waitFor(() => outboxCount() === count + 1);
    });

    await test('SMTP failure is shown as an error, never as success', async () => {
        fs.writeFileSync(FAIL_FLAG, '1');
        try {
            const p = await openPage();
            p.window.selectRole('Lab');
            p.$('username').value = 'qa_lab';
            p.submit();
            await waitFor(() => !p.$('errorMessage').classList.contains('hidden'));
            assert.match(p.$('errorMessage').textContent, /could not send/i);
            assert.match(p.$('errorMessage').className, /rose/);
            assert.ok(p.$('otpBlock').classList.contains('hidden'));
            assert.strictEqual(p.$('submitBtn').disabled, false);
            assert.strictEqual(p.$('submitBtn').textContent.trim(), 'Send OTP');
        } finally { fs.unlinkSync(FAIL_FLAG); }
    });

    await test('network failure handled', async () => {
        const p = await openPage({ networkDown: true });
        p.window.selectRole('Doctor');
        p.$('username').value = 'qa_doctor';
        p.submit();
        await waitFor(() => !p.$('errorMessage').classList.contains('hidden'));
        assert.match(p.$('errorMessage').textContent, /network|offline/i);
        assert.strictEqual(p.$('submitBtn').disabled, false);
    });

    await test('unsupported role value rejected client-side', async () => {
        const p = await openPage();
        p.$('role').value = 'Superuser';
        p.$('username').value = 'qa_admin';
        p.submit();
        assert.match(p.$('errorMessage').textContent, /select a role/i);
    });

    await test('"Use a different account" resets the form', async () => {
        const p = await openPage();
        p.window.selectRole('Doctor');
        p.$('username').value = 'QA_Doctor';
        p.submit();
        await waitFor(() => !p.$('otpBlock').classList.contains('hidden'));
        p.$('changeAccountBtn').click();
        assert.ok(p.$('otpBlock').classList.contains('hidden'));
        assert.strictEqual(p.$('username').disabled, false);
        assert.strictEqual(p.$('submitBtn').textContent.trim(), 'Send OTP');
    });

    const failed = results.filter((r) => r[0] === 'FAIL').length;
    console.log(`\n${results.length - failed} passed, ${failed} failed`);
    process.exit(failed ? 1 : 0);
})();
