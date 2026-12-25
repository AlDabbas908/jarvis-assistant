// The one thing Jarvis changes on Toddle: handing a file in, after the user has said yes (hand_in.py). It runs in a
// web.toddleapp.com page beside toddle.js, which itself can only read, and does what the site does for "Upload files" and then "Mark as done".
// It can send only the four calls in MAY, and each only about the one submission it was given.
(() => {
  if (window.__jarvisHandIn) return;
  const T = window.__jarvis, H = (window.__jarvisHandIn = { file: null, at: null });
  const put = window.fetch.bind(window);
  let quit = null;
  let one = null;     // the submission this is about, and what was put on it
  const MAY = {
    signS3URL: () => true,  // a place to put a file, which nobody sees until it is on a submission
    createAttachmentGroups: v => v.input.length === 1 && v.input[0].parentId === one.id && v.input[0].parentType === 'STUDENT_ASSIGNMENT_SUBMISSION',
    deleteAttachmentGroups: v => v.attachmentGroupIds.length === 1 && v.attachmentGroupIds[0] === one.added,  // only what this has just put there
    editStudentAssignmentSubmission: v => v.id === one.id && v.status === 'SUBMITTED',  // never back to a draft
  };

  const send = async (op, variables) => {
    if (!one || !Object.prototype.hasOwnProperty.call(MAY, op) || !MAY[op](variables)) throw new Error('not allowed: ' + op);
    const d = T.doc(op, variables);
    if (!d) throw new Error('no document for ' + op);
    const query = T.print(d);
    if (!new RegExp('^mutation ' + op + '\\b').test(query) || (query.match(/(^|\n)(query|mutation|subscription)\b/g) || []).length !== 1) throw new Error('not what was expected: ' + op);
    const a = T.auth();
    const r = await put(a.endpoint, { method: 'POST', headers: a.headers, body: JSON.stringify({ operationName: op, query, variables }), signal: quit.signal });
    if (r.status === 401) throw new Error('SIGNED_OUT');
    const j = await r.json(), got = ((j.data || {}).platform || {})[op === 'signS3URL' ? 'signS3URLV2' : op];
    if ((j.errors || []).length || !got) throw new Error(op + ': ' + (j.errors || []).map(e => e.message).join('; ').slice(0, 300));
    return got;
  };

  // Whether Toddle first wants an agreement about its similarity check accepted. That is for the user to read, never for Jarvis.
  H.agreement = async program => {
    const query = T.print(T.doc('getIsTurnitinEulaRequired', { input: {} })), a = T.auth();
    if (!/^query /.test(query)) throw new Error('read only');
    const r = await put(a.endpoint, { method: 'POST', headers: a.headers, body: JSON.stringify({ operationName: 'getIsTurnitinEulaRequired', query, variables: { input: { curriculumProgramId: program } } }) });
    const j = await r.json();
    return ((j.data || {}).integration || {}).isTurnitinEulaRequired !== false;  // when that can't be told, it is taken to be wanted
  };

  // A box for the file. Jarvis hands it over through the browser, so nothing of it passes through here.
  H.box = () => { H.file = document.createElement('input'); H.file.type = 'file'; return H.file; };

  // want: { submission, response, similarity, size, name }. Without a file (no name), what is on it already goes in.
  // H.at says how far it has got: signing, uploading, attaching, submitting, then done, or failed at one of them.
  H.go = want => {
    const at = (H.at = { step: 'signing', failed: '', cleaned: null });
    one = { id: want.submission, added: '' };
    quit = new AbortController();
    const mine = quit;
    (async () => {
      if (want.name) {
        const f = H.file && H.file.files && H.file.files[0];
        if (!f || f.size !== want.size) throw new Error('the file changed');
        const dot = want.name.lastIndexOf('.'), ext = dot > 0 ? want.name.slice(dot + 1) : '', name = dot > 0 ? want.name.slice(0, dot) : want.name;
        const mime = want.mime || f.type || 'application/octet-stream';
        const to = await send('signS3URL', { fileMimeType: mime, fileGroup: 'content', fileExtension: ext, fileName: name, doVirusScanning: true });
        if (!to.uploadURL || !to.displayURL) throw new Error('no place to put it');
        at.step = 'uploading';
        const headers = { 'Content-Type': mime };
        if (to.tag) headers['x-amz-tagging'] = to.tag;
        if (to.enforceIfNoneMatch) headers['If-None-Match'] = '*';
        const r = await put(to.uploadURL, { method: 'PUT', headers, body: f, signal: quit.signal });
        if (!r.ok) throw new Error('upload ' + r.status);
        at.step = 'attaching';
        const kind = /^(image|video|audio)\//.exec(mime);
        const made = await send('createAttachmentGroups', { input: [{ parentId: one.id, parentType: 'STUDENT_ASSIGNMENT_SUBMISSION',
          attachments: [{ url: to.displayURL, name, mimeType: mime, type: kind ? kind[1].toUpperCase() : 'FILE', metadata: { size: f.size, fileExtension: ext, webkitRelativePath: '' } }] }] });
        one.added = ((Array.isArray(made) ? made[0] : made) || {}).id || '';
      }
      if (mine.signal.aborted) throw new Error('stopped');
      at.step = 'submitting';
      try {
        await send('editStudentAssignmentSubmission', { id: one.id, response: (want.response || '').trim(), status: 'SUBMITTED', checkForSimilarity: !!want.similarity, isWorksheet: false });
      } catch (e) {
        at.refused = /^editStudentAssignmentSubmission: /.test(e.message);  // else the answer was lost, and it may have gone in
        throw e;
      }
      at.step = 'done';
    })().catch(e => { at.failed = String(e && e.message || e).slice(0, 300) || 'failed'; });
    return true;
  };

  // It took too long: nothing more goes, unless it is being submitted at this moment.
  H.stop = () => { if (H.at && H.at.step !== 'submitting' && H.at.step !== 'done') { quit.abort(); H.at.failed = H.at.failed || 'took too long'; } return H.at; };

  // Take off again the file this put on, when it was not handed in after all.
  H.clean = async () => {
    if (!one || !one.added) return false;
    quit = new AbortController();
    await send('deleteAttachmentGroups', { attachmentGroupIds: [one.added] });
    one.added = '';
    return true;
  };
})();
