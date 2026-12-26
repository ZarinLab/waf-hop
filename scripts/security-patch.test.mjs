import assert from 'node:assert/strict';
import test from 'node:test';
import { candidate } from './security-patch.mjs';

const sha = 'a'.repeat(40);
const base = 'b'.repeat(40);
const bot = { id: 49699333, login: 'dependabot[bot]', type: 'Bot' };
const pin = hash => '      - uses: actions/checkout@' + hash;

function edit(filename, before, after) {
  return { filename, status: 'modified', additions: 1, deletions: 1, patch: `-${before}\n+${after}` };
}

function fixture(waf = false) {
  const repo = { full_name: waf ? 'ZarinLab/shieldwarden' : 'ZarinLab/smartsync' };
  const build = waf ? 'inspection' : 'build';
  const ok = { status: 'completed', conclusion: 'success' };
  const run = { ...ok, event: 'pull_request', head_repository: repo, head_sha: sha, head_branch: 'dependabot/test' };
  const event = { repository: repo, workflow_run: run };
  const pr = {
    user: { ...bot }, number: 17, commits: 1, changed_files: 2, state: 'open', draft: false,
    labels: [], requested_teams: [], requested_reviewers: [],
    head: { repo, ref: run.head_branch, sha }, base: { repo, ref: 'main', sha: base }
  };
  const mod = 'github.com/example/module';
  const sum = v => `${mod} v${v} h1:${'a'.repeat(43)}=`;
  const paths = [build, 'security'].map(w => `.github/workflows/${w}.yml`);
  const diff = {
    merge_base_commit: { sha: base },
    commits: [{ sha, author: bot, commit: { verification: { verified: true } } }],
    files: waf ? paths.map(path => edit(path, pin(base), pin(sha))) : [
      edit('go.mod', `\t${mod} v1.2.3 // indirect`, `\t${mod} v1.2.4 // indirect`),
      edit('go.sum', sum('1.2.3'), sum('1.2.4'))
    ]
  };
  const advisory = { withdrawn_at: null, vulnerabilities: [{
    package: waf ? { ecosystem: 'actions', name: 'actions/checkout' } : { ecosystem: 'go', name: mod },
    first_patched_version: '1.2.4'
  }] };
  const runs = paths.map((path, id) => ({ ...run, id, path }));
  const jobs = ['verify', 'source', waf ? 'runtime' : 'published'].map(name =>
    ({ ...ok, name, app: { slug: 'github-actions' } }));
  const reviews = [];
  async function get(url) {
    if (url.startsWith('/advisories?')) return url.includes('1.2.3') ? [advisory] : [];
    if (url.startsWith('/repos/actions/checkout/tags?')) {
      return [{ name: 'v1.2.3', commit: { sha: base } }, { name: 'v1.2.4', commit: { sha } }];
    }
    assert.ok(url.startsWith('/repos/' + repo.full_name + '/'));
    const path = url.slice(('/repos/' + repo.full_name).length).split('?')[0];
    if (path === '/pulls') return [pr];
    if (path === '/pulls/17') return pr;
    if (path === '/pulls/17/reviews') return reviews;
    if (path === '/git/ref/heads/main') return { object: { sha: base } };
    if (path === `/compare/${base}...${sha}`) return diff;
    if (path === '/actions/runs') return { total_count: runs.length, workflow_runs: runs };
    if (path === '/actions/runs/0/jobs') return { total_count: 1, jobs: jobs.slice(0, 1) };
    if (path === '/actions/runs/1/jobs') return { total_count: 2, jobs: jobs.slice(1) };
    if (path === `/commits/${sha}/check-runs`) return { total_count: jobs.length, check_runs: jobs };
    assert.fail('Unexpected API request');
  }
  return { event, get, pr, diff, runs, jobs, advisory, reviews };
}

for (const waf of [false, true]) {
  test(waf ? 'verified checkout patch' : 'verified Go patch', async () => {
    const { event, get } = fixture(waf);
    assert.equal(await candidate(event, get), 17);
  });
}

for (const [reason, change] of Object.entries({
  'wrong actor': f => { f.pr.user.id = 42; },
  'fork': f => { f.pr.head.repo = { full_name: 'other/project' }; },
  'different head': f => { f.pr.head.sha = base; },
  'stale base': f => { f.diff.merge_base_commit.sha = sha; },
  'unsigned commit': f => { f.diff.commits[0].commit.verification.verified = false; },
  'extra file': f => { f.diff.files.push(edit('Dockerfile', 'old', 'new')); f.pr.changed_files++; },
  'manual hold': f => f.pr.labels.push({ name: 'hold' }),
  'human review': f => f.reviews.push({ state: 'CHANGES_REQUESTED' }),
  'no matching fix': f => { f.advisory.vulnerabilities[0].first_patched_version = '1.2.5'; },
  'missing workflow': f => f.runs.pop(),
  'failed run': f => { f.runs[0].conclusion = 'failure'; },
  'wrong commit': f => { f.runs[0].head_sha = base; },
  'missing scan': f => f.jobs.pop(),
  'skipped scan': f => { f.jobs[1].conclusion = 'skipped'; },
  'failed scan': f => { f.jobs[2].conclusion = 'failure'; },
  'unfinished build': f => { f.jobs[0].status = 'in_progress'; },
  'wrong job': f => { f.jobs[1].name = 'unrelated'; }
})) {
  test('blocks ' + reason, async () => {
    for (const waf of [false, true]) {
      const f = fixture(waf);
      change(f);
      assert.equal(await candidate(f.event, f.get), undefined);
    }
  });
}

test('rejects minor, major and prerelease changes even if recommended', async () => {
  for (const version of ['1.3.0', '2.0.0', '1.2.4-rc.1']) {
    const f = fixture();
    f.advisory.vulnerabilities[0].first_patched_version = version;
    for (const file of f.diff.files) file.patch = file.patch.replace('1.2.4', version);
    assert.equal(await candidate(f.event, f.get), undefined);
  }
});

test('rejects edits to the merge workflow and extra shell commands', async () => {
  const f = fixture(true);
  f.diff.files[0].filename = '.github/workflows/security-patch.yml';
  assert.equal(await candidate(f.event, f.get), undefined);
  const other = fixture(true);
  other.diff.files[0].patch += '\n+      - run: echo extra';
  other.diff.files[0].additions++;
  assert.equal(await candidate(other.event, other.get), undefined);
});
