// Runs inside a web.toddleapp.com page (see toddle.py). Toddle has no public API, so this asks the
// questions the student site asks, with the sign-in that page already has. The sign-in never leaves
// the page: only the answers go back to Jarvis. It can only read: T.send refuses anything but a query.
// Handing work in, after the user's yes, is in toddle_hand_in.js, which is only loaded for that.
(() => {
  if (window.__jarvis) return;
  const T = (window.__jarvis = { mods: null, req: null, cache: {} });
  const nativeFetch = window.fetch.bind(window);
  const LS = k => { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (e) { return null; } };

  // The programme they are in (IB Diploma, MYP, American...). The site forgets which one is open on its home page, and then takes their first too.
  const program = () => {
    const all = (LS('userInfo') || {}).userCurriculumPrograms || [], open = LS('currentCurriculumProgram') || {};
    const own = open.id ? { ...all.find(p => p.id === open.id), ...open } : all.find(p => p.type === 'IB_DP') || all[0] || {};  // the Diploma is the last one, for whoever has been through several
    return { id: own.id, type: own.type || 'IB_DP' };
  };
  // out, parent or staff (whose questions these aren't), none (signed in, with no programme) or in.
  T.state = () => {
    const ui = LS('userInfo') || {};
    return !ui.token ? 'out' : ['parent', 'staff'].includes(ui.user_type) ? ui.user_type : program().id ? 'in' : 'none';
  };
  T.signedIn = () => T.state() === 'in';
  T.auth = () => {
    const ui = LS('userInfo');
    let region = ui.orgRegion;
    try { region = JSON.parse(atob(ui.token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).region || region; } catch (e) {}
    if (region === 'me-central-1') region = 'eu-central-1'; // the site's own alias
    return { endpoint: T.endpoint || 'https://' + region + '-production-apis.toddleapp.com/graphql',
      headers: { 'content-type': 'application/json', accept: '*/*', authorization: 'Bearer ' + ui.token, 'x-tod-source': 'WEB' } };
  };
  T.me = () => {
    const ui = LS('userInfo') || {}, own = program();
    return { userId: ui.id, orgId: ui.org_id, name: [ui.first_name, ui.middle_name, ui.last_name].filter(Boolean).join(' '),
      program: own.id, type: own.type, groups: own.type === 'IB_DP' ? (ui.projectGroups || []).map(g => g.id) : [] };
  };

  // ---- printer for the query ASTs the bundle ships (it has no query text) ----
  const args = n => (n.arguments && n.arguments.length ? '(' + n.arguments.map(P).join(', ') + ')' : '');
  const dirs = n => { const d = (n.directives || []).filter(x => x.name.value !== 'connection'); return d.length ? ' ' + d.map(P).join(' ') : ''; };
  const sel = (ss, root) => {
    const parts = ss.selections.filter(s => !(s.directives || []).some(x => x.name.value === 'client')).map(P);
    if (!root && !ss.selections.some(s => s.kind === 'Field' && s.name.value === '__typename')) parts.push('__typename');
    return '{ ' + parts.join(' ') + ' }';
  };
  function P(n) {
    switch (n.kind) {
      case 'Name': return n.value;
      case 'Variable': return '$' + n.name.value;
      case 'OperationDefinition':
        return n.operation + ' ' + (n.name ? n.name.value : '') +
          (n.variableDefinitions && n.variableDefinitions.length ? '(' + n.variableDefinitions.map(P).join(', ') + ')' : '') + dirs(n) + ' ' + sel(n.selectionSet, true);
      case 'VariableDefinition': return P(n.variable) + ': ' + P(n.type) + (n.defaultValue ? ' = ' + P(n.defaultValue) : '');
      case 'Field': return (n.alias ? n.alias.value + ': ' : '') + n.name.value + args(n) + dirs(n) + (n.selectionSet ? ' ' + sel(n.selectionSet) : '');
      case 'Argument': case 'ObjectField': return n.name.value + ': ' + P(n.value);
      case 'FragmentSpread': return '...' + n.name.value + dirs(n);
      case 'InlineFragment': return '... ' + (n.typeCondition ? 'on ' + P(n.typeCondition) : '') + dirs(n) + ' ' + sel(n.selectionSet);
      case 'FragmentDefinition': return 'fragment ' + n.name.value + ' on ' + P(n.typeCondition) + dirs(n) + ' ' + sel(n.selectionSet);
      case 'Directive': return '@' + n.name.value + args(n);
      case 'NamedType': return n.name.value;
      case 'ListType': return '[' + P(n.type) + ']';
      case 'NonNullType': return P(n.type) + '!';
      case 'IntValue': case 'FloatValue': case 'EnumValue': return n.value;
      case 'StringValue': return JSON.stringify(n.value);
      case 'BooleanValue': return String(n.value);
      case 'NullValue': return 'null';
      case 'ListValue': return '[' + n.values.map(P).join(', ') + ']';
      case 'ObjectValue': return '{' + n.fields.map(P).join(', ') + '}';
    }
    throw new Error('print: unknown node kind ' + n.kind);
  }
  T.print = doc => {
    const seen = new Set();
    return doc.definitions.filter(d => d.kind !== 'FragmentDefinition' || (!seen.has(d.name.value) && seen.add(d.name.value))).map(P).join('\n');
  };

  // ---- registry: every operation in the loaded bundle, looked up by name ----
  const OPRE = /operation:"(query|mutation|subscription)",name:\{kind:"Name",value:"([A-Za-z0-9_]+)"\}/g;
  const srcOf = id => Function.prototype.toString.call(T.req.m[id]);
  const opDef = d => d && d.kind === 'Document' && Array.isArray(d.definitions) ? d.definitions.find(x => x.kind === 'OperationDefinition') : null;
  const opName = d => { const o = opDef(d); return o && o.name ? o.name.value : null; };
  T.index = force => {
    if (T.mods && !force) return T.mods;
    const key = Object.keys(window).find(k => /^webpackChunk/.test(k));
    if (!key) throw new Error('no webpackChunk global');
    let req = null;
    window[key].push([[Symbol('tdl')], {}, r => { req = r; }]);
    if (!req || !req.m) throw new Error('webpack require not exposed');
    T.req = req; T.mods = {}; T.cache = {};
    for (const id in req.m) {
      const s = srcOf(id);
      if (s.indexOf('kind:"Document"') < 0) continue;
      let m; OPRE.lastIndex = 0;
      while ((m = OPRE.exec(s))) { const a = (T.mods[m[2]] = T.mods[m[2]] || []); if (a.indexOf(id) < 0) a.push(id); }
    }
    return T.mods;
  };
  // a document that is not exported: cut the literal out of the module source and evaluate only that
  const literals = (id, op) => {
    const s = srcOf(id), needle = 'name:{kind:"Name",value:"' + op + '"}', out = [];
    for (let at = s.indexOf(needle); at >= 0; at = s.indexOf(needle, at + 1)) {
      const i = s.lastIndexOf('{kind:"Document"', at);
      if (i < 0) continue;
      let depth = 0, q = null, end = -1;
      for (let j = i; j < s.length; j++) {
        const c = s[j];
        if (q) { if (c === '\\') j++; else if (c === q) q = null; continue; }
        if (c === '"' || c === "'" || c === '`') q = c;
        else if (c === '{') depth++;
        else if (c === '}' && --depth === 0) { end = j; break; }
      }
      if (end < 0) continue;
      try { const d = new Function('return ' + s.slice(i, end + 1))(); if (opName(d) === op) out.push(d); } catch (e) {}
    }
    return out;
  };
  // every usable variant of an operation (the bundle often holds several with different fields)
  T.docs = op => {
    if (T.cache[op]) return T.cache[op];
    const byText = new Map();
    const add = d => {
      let t; try { t = T.print(d); } catch (e) { return; }
      const have = new Set(d.definitions.filter(x => x.kind === 'FragmentDefinition').map(x => x.name.value));
      const need = (t.match(/\.\.\.[A-Za-z_]\w*/g) || []).map(x => x.slice(3));
      if (need.every(x => have.has(x)) && !byText.has(t)) byText.set(t, d);
    };
    for (const id of T.index()[op] || []) {
      let ex = null; try { ex = T.req(id); } catch (e) {}
      if (ex) for (const k of Object.keys(ex)) { let v; try { v = ex[k]; } catch (e) { continue; } if (opName(v) === op) add(v); }
      literals(id, op).forEach(add);
    }
    return (T.cache[op] = [...byText.values()]);
  };
  const required = d => opDef(d).variableDefinitions.filter(v => v.type.kind === 'NonNullType' && !v.defaultValue).map(v => v.variable.name.value);
  const declared = d => opDef(d).variableDefinitions.map(v => v.variable.name.value);
  // the variant that declares every variable you pass and needs the fewest you did not
  T.doc = (op, vars) => {
    const ds = T.docs(op), keys = Object.keys(vars || {});
    if (!ds.length) return null;
    const score = d => { const dec = declared(d); return [keys.filter(k => dec.indexOf(k) < 0).length, required(d).filter(k => keys.indexOf(k) < 0).length, dec.length]; };
    return ds.map(d => [score(d), d]).sort((a, b) => a[0][0] - b[0][0] || a[0][1] - b[0][1] || a[0][2] - b[0][2])[0][1];
  };

  // ---- asking ----
  T.queries = {};  // operation -> its text, handed back to Jarvis so next time the big page needn't load
  T.send = async (op, query, variables) => {
    if (!/^\s*query\b/.test(query) || /(^|\n)\s*(mutation|subscription)\b/.test(query)) throw new Error('read only');
    const a = T.auth();
    const r = await nativeFetch(a.endpoint, { method: 'POST', headers: a.headers, body: JSON.stringify({ operationName: op, query, variables }) });
    if (r.status === 401) throw new Error('SIGNED_OUT');
    const j = await r.json();
    if (!j.data || !j.data.node) throw new Error(op + ': ' + (j.errors || []).map(e => e.message).join('; ').slice(0, 300));
    return j.data.node;
  };
  T.ask = async (op, variables) => {
    if (!T.queries[op]) {
      const d = T.doc(op, variables);
      if (!d) throw new Error('no document for ' + op);
      T.queries[op] = T.print(d);
    }
    return T.send(op, T.queries[op], variables);
  };

  // The user's classes, the school year, and what every question about their work has to name.
  T.classes = async me => {
    const all = (await T.ask('getUserCourses', { id: me.userId, type: 'STUDENT',
      filters: { curriculumProgramIds: [me.program], archivalState: 'ACTIVE' },
      enabledModulesFilters: { moduleNames: ['CLASS_STREAM', 'CLASS_FLOW'], userType: 'student' } })).courses;
    const courses = all.filter(c => !c.isArchived && !c.isRemovedCourseForLoggedInUser);
    const years = courses.flatMap(c => c.academicYears || []), now = years.find(a => a.isCurrentAcademicYear) || years[years.length - 1];  // none is current in the summer
    if (!now) throw new Error('NO_CLASSES');
    const year = now.id;
    const base = { academicYearId: year, courseIds: courses.map(c => c.id), entityTypes: ['PROJECT_DEADLINE', 'STUDENT_ASSIGNMENT'],
      searchText: '', excludedAssessmentTypes: ['dp_pa', 'dp_ep'], curriculumProgramIds: [me.program], projectGroupIds: me.groups };
    return { courses, year, base };
  };

  // Everything Jarvis reads out, in one go. want: { queries, now, until, past, lessonsFrom, lessonsTo, eventsTo }
  T.gather = async want => {
    T.endpoint = want.endpoint;  // only set by the tests
    Object.assign(T.queries, want.queries || {});
    const me = T.me();
    const { courses, year, base } = await T.classes(me);
    const tasks = async more => (await T.ask('getStudentTasks', { userId: me.userId, type: 'STUDENT', first: 100,
      orderByDirection: 'ASC', filters: { ...base, completionStatus: 'TODO', ...more } })).tasks.edges.map(e => {
      const i = e.item || {}, a = i.assignment || i;
      return { id: i.id || '', state: (i.submission || {}).statusV2 || i.status || '', title: ((a.content || {}).title || {}).value || a.title || a.label || a.name || '', due: a.deadline || i.deadline || null,
        course: ((a.course || i.course) || {}).title || '', overdue: more.status === 'OVERDUE' };
    });
    const events = async () => {
      const tags = (await T.ask('getCalendarEventTags', { id: me.orgId, includeCurriculumPrograms: false })).calendarEventTags;
      return (await T.ask('getCalendarEventsDataQuery', { id: me.userId, type: 'STUDENT', filters: {
        type: ['COURSE', 'PRIMARY'], academicYearId: year, calendarIds: courses.map(c => 'COURSE_CALENDAR=>' + c.id),
        contentTypes: ['ASSESSMENT', 'PROJECT_DEADLINE', 'RECURRING_MEETING', 'SCHOOL_CALENDAR'], curriculumProgramId: me.program,
        curriculumType: me.type, startDate: want.lessonsFrom, endDate: want.eventsTo, excludedAssessmentTypes: ['dp_ep', 'dp_pa'],
        folderIds: [], projectGroupIds: me.groups, schoolCalendarTagIds: tags.map(t => t.id),
        assessmentTypes: ['fmt', 'le', 'qt', 'smt', 'worksheet'] } })).calendarEvents.map(e => {
        const i = e.item || {}, own = e.itemType === 'ASSIGNMENT';
        return { start: e.startTime, end: e.endTime, own, tag: (i.tag || {}).label || '', course: (i.course || {}).title || '',
          label: own ? ((i.content || {}).title || {}).value || '' : i.label || '' };
      });
    };
    const lessons = async () => (await T.ask('getTeacherTimetablePeriods', { id: me.userId, type: 'STUDENT',
      periodsFilters: { startDate: want.lessonsFrom, endDate: want.lessonsTo, academicYearId: year, isAllDayPeriods: false, onlySelectedSlots: true },
      attendanceFilters: { academicYearId: year }, isToddleV2TimetableEnabled: false })).enrolledPeriodsV2.map(p => (
      { date: p.date, start: p.startTime, end: p.endTime, period: (p.period || {}).label || '', course: (p.course || {}).title || '', room: p.location || '' }));
    const parts = [tasks({ status: 'OVERDUE' }), tasks({ status: 'UPCOMING', startDate: want.now, endDate: want.until }), lessons(), events()];
    const got = await Promise.allSettled(parts);
    const failed = got.filter(g => g.status === 'rejected').map(g => String(g.reason && g.reason.message || g.reason));
    if (failed.includes('SIGNED_OUT') || failed.length === got.length) throw new Error(failed[0]);
    const val = i => (got[i].status === 'fulfilled' ? got[i].value : null);
    return { name: me.name, courses: courses.map(c => c.title), overdue: val(0), upcoming: val(1), lessons: val(2), events: val(3),
      failed, queries: failed.length ? {} : T.queries };
  };

  // ---- for handing in and for marks (hand_in.py, marks.py) ----
  // want: { queries, lists: [filters of the to-do page], most }. One row for each piece of work, with the ids the other questions need.
  T.work = async want => {
    T.endpoint = want.endpoint;
    Object.assign(T.queries, want.queries || {});
    const me = T.me(), { base } = await T.classes(me), rows = new Map(), failed = [];
    for (const list of want.lists) {
      try {
        let after = null;
        for (let page = 0; page < (want.pages || 5); page++) {
          const got = (await T.ask('getStudentTasks', { userId: me.userId, type: 'STUDENT', first: 100, orderByDirection: list.completionStatus === 'COMPLETED' ? 'DESC' : 'ASC',
            filters: { ...base, ...list }, ...(after ? { after } : {}) })).tasks;
          for (const e of got.edges || []) {
            const i = e.item || {}, a = i.assignment, d = i.deadline && typeof i.deadline === 'object' ? i.deadline : null, talk = i.conversation || (i.project || {}).conversation || {};
            const row = a ? { kind: 'work', id: i.id, assignment: a.id, state: (i.submission || {}).statusV2 || i.status || '', title: ((a.content || {}).title || {}).value || (a.content || {}).label || a.label || '',
              due: a.deadline || null, course: (a.course || {}).title || '', takes: a.isStudentSubmissionEnabled !== false, marked: !!i.isEvaluated, shared: !!i.isSharedWithStudent } : { kind: 'project', id: i.id, state: '',
              title: ((i.project || {}).projectGroup || {}).name || (d || {}).title || '', due: (d || {}).deadlineDate || null,
              course: ((((((i.project || {}).projectGroup || {}).courses || {}).edges || [])[0] || {}).node || {}).title || '' };
            Object.assign(row, { talk: talk.id || '', unread: talk.unreadMessageCount || 0, done: list.completionStatus === 'COMPLETED' });
            if (row.id && !rows.has(row.id)) rows.set(row.id, row);
          }
          const on = got.pageInfo || {};
          if (!on.hasNextPage || !on.endCursor) break;
          after = on.endCursor;
        }
      } catch (e) { failed.push(String(e.message || e)); }
    }
    if (failed.includes('SIGNED_OUT')) throw new Error('SIGNED_OUT');
    if (failed.length === want.lists.length) throw new Error(failed[0]);
    return { rows: [...rows.values()], failed, queries: T.queries };
  };

  const files = s => [...(s.attachmentGroups || []).flatMap(g => (g.attachments || []).map(a => ({ group: g.id, name: a.title || a.name || '', type: a.type || '' }))),
    ...(s.attachments || []).map(a => ({ group: '', name: a.title || a.name || '', type: a.type || '' }))];

  // Every label in the marking tools by its id, so that "row 12, column 7" is a criterion and what was given for it.
  const labels = (x, out, deep) => {
    if (!x || typeof x !== 'object' || deep > 12) return out;
    if (Array.isArray(x)) { x.forEach(y => labels(y, out, deep + 1)); return out; }
    const name = x.label || x.title || x.value || x.abbreviation;
    if (x.id && typeof name === 'string' && !out[x.id]) out[x.id] = name;
    for (const k of Object.keys(x)) if (k !== 'createdBy' && k !== 'updatedBy') labels(x[k], out, deep + 1);
    return out;
  };

  // One piece of work as it stands now: what it takes, what is on it, whether it is in, and any marks the teacher has let the user see.
  T.one = async id => {
    const n = await T.ask('getAssignmentDetails', { id, studentIds: [T.me().userId], userFilter: 'ALL', showOnlySubmitted: false });
    const mine = (n.assignedStudents || [])[0] || {}, s = mine.submission || {}, shared = !!mine.isSharedWithStudent;
    const tools = (((n.content || {}).assessmentTools || {}).edges || []).map(e => e.node || {});
    const name = labels(tools, {}, 0), theirs = r => r && !r.isDeleted && !/student|family/i.test(r.creatorType || '');
    const most = {};
    for (const t of tools) { const i = t.assessmentToolItem || {}; most[i.id] = most[t.id] = (i.scoreToolData || {}).maxScore; }
    const given = !shared ? [] : (mine.toolResponses || []).flatMap(t => (t.toolResponses || []).filter(theirs).map(r => (
      { tool: t.toolType || '', of: name[r.rowId] || '', got: r.subjectiveResponse || name[r.columnId] || '', most: most[t.toolId] || null, why: (r.evaluationJustification || {}).message || '' })))
      .concat((mine.ibPYPElementRatings || []).filter(theirs).map(r => ({ tool: 'rating', of: name[r.ibPYPElementId] || '',
        got: (r.academicCriteriaValue || {}).label || String(r.value || ''), most: null, why: (r.evaluationJustification || {}).message || '' })));
    return { id: n.id, title: ((n.content || {}).title || {}).value || (n.content || {}).assignmentTitle || '', course: (n.course || {}).title || '', program: (n.curriculumProgram || {}).id || '', due: n.deadline || null,
      closes: n.closeSubmissionDate || null, state: (n.state || {}).state || '', gone: !!n.isDeleted, takes: n.isStudentSubmissionEnabled !== false,
      similarity: !!n.isSimilarityCheckEnabled, type: n.contentType || '',
      special: !!(n.isTimedTestEnabled || n.isSafeBrowserEnabled || n.isLockScreenEnabled || (s.questionSubmissions || {}).totalQuestionCount),
      mine: mine.id || '', locked: (mine.lockingState || {}).state === 'LOCKED', talk: (mine.conversation || {}).id || '', marked: !!mine.isEvaluated, shared, marked_at: mine.evaluatedAt || null,
      submission: s.id || '', response: s.response || '', status: s.status || '', in: /^TURNED_IN/.test(s.statusV2 || '') || (s.status === 'SUBMITTED' && !/RESUBMISSION/.test(s.statusV2 || '')), late: s.statusV2 === 'TURNED_IN_LATE', at: s.submittedAt || null, files: files(s),
      given, remarks: shared ? (mine.elementRemarks || []).filter(theirs).map(r => r.message || '').filter(Boolean) : [] };
  };

  // What teachers have written about one piece of work, newest last: comments only, not the notes Toddle adds by itself.
  T.talk = async id => {
    const n = await T.ask('getConversations', { id, first: 30, filters: { showInstructionMessage: false, includeDeletedMessage: false } });
    const line = m => ({ id: m.id, at: m.createdAt, text: String(m.label || '').trim(), who: [(m.createdBy || {}).prefix, (m.createdBy || {}).preferredName || (m.createdBy || {}).firstName, (m.createdBy || {}).lastName].filter(Boolean).join(' '),
      staff: /staff|teacher/i.test((m.createdBy || {}).type || ''), files: (((m.item || {}).attachments) || []).length });
    return ((n.messages || {}).edges || []).map(e => e.node || {}).filter(m => !m.isDeleted && m.type === 'NORMAL')
      .flatMap(m => [line(m), ...(((m.messageReplies || {}).edges) || []).map(e => line(e.node || {}))]).filter(m => m.staff && (m.text || m.files)).sort((a, b) => (a.at < b.at ? -1 : 1));
  };
})();
