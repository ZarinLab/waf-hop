// Only the copy on main runs in the decision job. Treat every PR field as data.
import { pathToFileURL } from 'node:url';
import { appendFileSync, readFileSync } from 'node:fs';

function patch(oldVersion, newVersion) {
  const stable = /^([1-9]\d{0,5}\.(?:0|[1-9]\d{0,5}))\.(0|[1-9]\d{0,5})$/;
  const from = stable.exec(oldVersion);
  const to = stable.exec(newVersion);
  return from && to && from[1] === to[1] && Number(to[2]) > Number(from[2]);
}

// Reject truncated diffs, renames, added files and edits outside the allowlist.
function edits(file, sign) {
  const lines = file.patch.split('\n').filter(line => line.startsWith(sign));
  return lines.map(line => line.slice(1));
}

async function dependency(files, build, get) {
  if (!files.length || files.some(f => f.status !== 'modified' || !f.patch ||
      edits(f, '+').length !== f.additions || edits(f, '-').length !== f.deletions)) return;

  if (build === 'build' && files.length === 2 && files.every(f => ['go.mod', 'go.sum'].includes(f.filename))) {
    const mod = files.find(f => f.filename === 'go.mod');
    const sum = files.find(f => f.filename === 'go.sum');
    if (mod.additions !== 1 || mod.deletions !== 1) return;
    const requirement = /^\t((?:github\.com|golang\.org|go\.uber\.org)\/[\w./-]+) v([\d.]+)( \/\/ indirect)?$/;
    const [, name, from, suffix] = requirement.exec(edits(mod, '-')[0]) || [];
    const [, next, to, flag] = requirement.exec(edits(mod, '+')[0]) || [];
    if (!name || name !== next || suffix !== flag || !patch(from, to)) return;
    function sums(sign, version) {
      return edits(sum, sign).every(line => {
        const [pkg, v, hash] = line.split(' ');
        return pkg === name && [`v${version}`, `v${version}/go.mod`].includes(v) &&
          /^h1:[A-Za-z0-9+/]{43}=$/.test(hash) && line === `${pkg} ${v} ${hash}`;
      });
    }
    if (sum.additions && sums('-', from) && sums('+', to)) return { ecosystem: 'go', name, from, to };
    return;
  }

  // Only the pinned checkout step in the two read-only CI workflows.
  const allowed = [build, 'security'].map(w => `.github/workflows/${w}.yml`);
  if (files.length !== 2 || files.some(f => !allowed.includes(f.filename))) return;
  const tags = await get('/repos/actions/checkout/tags?per_page=100');
  function version(sign) {
    const lines = files.flatMap(f => edits(f, sign));
    const uses = /^      - uses: actions\/checkout@([a-f0-9]{40})(?: # v[\d.]+)?$/;
    const sha = uses.exec(lines[0])?.[1];
    if (!sha || !lines.every(line => uses.exec(line)?.[1] === sha)) return;
    const matching = tags.filter(t => t.commit.sha === sha && /^v\d+\.\d+\.\d+$/.test(t.name));
    if (matching.length === 1) return matching[0].name.slice(1);
  }
  if (files.some(f => !f.additions || f.additions !== f.deletions)) return;
  const from = version('-');
  const to = version('+');
  if (patch(from, to)) return { ecosystem: 'actions', name: 'actions/checkout', from, to };
}

async function securityFix(dep, get) {
  if (!dep) return false;
  const { ecosystem, name, from, to } = dep;
  const alerts = version => get('/advisories?' + new URLSearchParams({
    type: 'reviewed', ecosystem, affects: `${name}@${version}`, per_page: 100
  }));
  const old = await alerts(from);
  return old.some(a => a.withdrawn_at === null && a.vulnerabilities.some(v =>
    v.package.name === name && v.package.ecosystem === ecosystem && v.first_patched_version === to
  )) && (await alerts(to)).length === 0;
}

export async function green(api, sha, build) {
  const required = {
    [`.github/workflows/${build}.yml`]: ['verify'],
    '.github/workflows/security.yml': ['source', build === 'build' ? 'published' : 'runtime']
  };
  const success = item => item.status === 'completed' && item.conclusion === 'success';
  const runs = await api(`/actions/runs?head_sha=${sha}&event=pull_request&per_page=100`);
  if (runs.total_count !== runs.workflow_runs.length || !runs.workflow_runs.every(success)) return false;
  for (const [path, names] of Object.entries(required)) {
    const matches = runs.workflow_runs.filter(r => r.path === path && r.head_sha === sha && r.event === 'pull_request');
    if (matches.length !== 1) return false;
    const result = await api(`/actions/runs/${matches[0].id}/jobs?filter=latest&per_page=100`);
    if (result.total_count !== names.length || result.jobs.length !== names.length ||
        !names.every(name => result.jobs.some(job => job.name === name && success(job)))) return false;
  }
  const checks = await api(`/commits/${sha}/check-runs?per_page=100`);
  return checks.total_count === checks.check_runs.length && checks.check_runs.every(success) &&
    Object.values(required).flat().every(name =>
      checks.check_runs.some(check => check.name === name && check.app.slug === 'github-actions'));
}

export async function candidate(event, get) {
  const repo = event.repository.full_name;
  const run = event.workflow_run;
  const sha = run.head_sha;
  const branch = run.head_branch;
  const bot = user => user?.id === 49699333 && user.login === 'dependabot[bot]' && user.type === 'Bot';
  if (run.head_repository?.full_name !== repo || !branch.startsWith('dependabot/') ||
      run.event !== 'pull_request' || run.conclusion !== 'success' || !/^[0-9a-f]{40}$/.test(sha)) return;
  const api = path => get(`/repos/${repo}${path}`);
  const prs = await api('/pulls?state=open&base=main&head=' + encodeURIComponent(repo.split('/')[0] + ':' + branch));
  if (prs.length !== 1 || !bot(prs[0].user)) return;
  const number = prs[0].number;
  const pr = await api(`/pulls/${number}`);
  if (!bot(pr.user) || pr.head.repo.full_name !== repo || pr.head.sha !== sha || pr.head.ref !== branch ||
      pr.base.ref !== 'main' || pr.base.repo.full_name !== repo || pr.state !== 'open' || pr.draft ||
      pr.commits !== 1 || pr.requested_reviewers.length || pr.requested_teams.length ||
      pr.labels.some(l => !['dependencies', 'go', 'github_actions'].includes(l.name))) return;
  const base = (await api('/git/ref/heads/main')).object.sha;
  if (pr.base.sha !== base || (await api(`/pulls/${number}/reviews`)).length) return;
  const diff = await api(`/compare/${base}...${sha}`);
  if (diff.merge_base_commit.sha !== base || diff.commits.length !== 1 ||
      diff.commits[0].sha !== sha || !bot(diff.commits[0].author) ||
      !diff.commits[0].commit.verification.verified || diff.files.length !== pr.changed_files) return;
  const build = repo.endsWith('/shieldwarden') ? 'inspection' : 'build';
  if (!await securityFix(await dependency(diff.files, build, get), get)) return;
  if (await green(api, sha, build)) return number;
}

async function request(path) {
  const response = await fetch('https://api.github.com' + path, {
    redirect: 'error', headers: { Authorization: `Bearer ${process.env.GH_TOKEN}` }
  });
  if (!response.ok) throw new Error(`GitHub API returned ${response.status}`);
  return response.json();
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const event = JSON.parse(readFileSync(process.env.GITHUB_EVENT_PATH, 'utf8'));
  const number = await candidate(event, request);
  if (Number.isSafeInteger(number) && number > 0) {
    appendFileSync(process.env.GITHUB_OUTPUT, `number=${number}\n`);
  } else {
    console.log('No eligible security patch with all checks passing.');
  }
}
