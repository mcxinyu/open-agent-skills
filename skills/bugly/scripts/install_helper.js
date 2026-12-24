// Bugly helper —— 作为 tab.evaluate 的 source 执行（函数体，含显式 return）
// 在 bugly.qq.com 页面上注入 window.__bl(cmd, args)，之后用 `return await window.__bl('issues', {...})` 调用。
// 同一页面只注入一次；页面刷新后需重新注入。

if (!window.__bl) {
  const enc = (o) => Object.keys(o || {})
    .filter((k) => o[k] !== undefined && o[k] !== null && o[k] !== '')
    .map((k) => encodeURIComponent(k) + '=' + encodeURIComponent(o[k]))
    .join('&');

  // 页面 <meta name="token"> 直接内嵌了当前会话的 X-token，无需钩 XHR 即可读取
  const getMetaToken = () => {
    const el = document.querySelector('meta[name="token"]');
    return el ? (el.getAttribute('content') || '') : '';
  };

  const request = async (path, params, method, extraHeaders, bodyObj) => {
    const full = path.charAt(0) === '/' ? path : '/v4/api/old/' + path;
    const qs = enc(Object.assign({}, params, { fsn: crypto.randomUUID() }));
    const url = full + (qs ? (full.indexOf('?') >= 0 ? '&' : '?') + qs : '');
    let r;
    try {
      r = await fetch(url, {
        method: method || 'GET',
        credentials: 'include',
        headers: Object.assign({ Accept: 'application/json, text/plain, */*' }, extraHeaders || {}),
        body: bodyObj ? JSON.stringify(bodyObj) : undefined,
        signal: AbortSignal.timeout(15000),
      });
    } catch (e) {
      return { code: -1, msg: 'NETWORK_ERROR: ' + String(e && e.message || e), data: null, url };
    }
    const text = await r.text();
    if (text.trim().charAt(0) === '<') {
      return { code: -1, msg: 'LOGIN_REQUIRED（返回 HTML，登录态可能失效）', data: null, httpStatus: r.status, url };
    }
    let json;
    try {
      json = JSON.parse(text);
    } catch (e) {
      return { code: -1, msg: 'BAD_JSON: ' + text.slice(0, 200), data: null, httpStatus: r.status, url };
    }
    json.httpStatus = r.status;
    json.url = url;
    return json;
  };

  const call = (path, params) => request(path, params, 'GET');
  const post = (path, bodyObj) => {
    const token = getMetaToken();
    if (!token) return { code: -1, msg: 'NO_TOKEN（页面 meta[name=token] 不存在）' };
    return request(path, null, 'POST', {
      'Content-Type': 'application/json;charset=utf-8',
      'X-token': token,
    }, bodyObj);
  };

  window.__bl = async function (cmd, a) {
    a = a || {};
    const appId = a.appId;
    const pid = a.pid || 2;
    try {
      switch (cmd) {
        case 'apps':
          return await call('/v4/api/old/app-list', { userId: a.userId });
        case 'summary':
          return await call('get-summary-stat', {
            appId: appId, pid: pid, startHour: a.startHour, endHour: a.endHour,
            type: a.type || 'crash', version: a.version || '-1',
          });
        case 'hourly':
          return await call('get-real-time-hourly-stat', {
            appId: appId, pid: pid, type: a.type || 'crash',
            dataType: a.dataType || 'realTimeTrendData', version: a.version || '-1',
            startHour: a.startHour, endHour: a.endHour,
          });
        case 'issues':
          return await call('get-issue-list', {
            searchType: a.searchType || 'errorType',
            exceptionTypeList: a.exceptionTypeList || 'Crash,ExtensionCrash',
            date: a.date || 'last_7_day',
            sortOrder: a.sortOrder || 'desc',
            sortField: a.sortField || 'uploadTime',
            appId: appId, platformId: pid,
            rows: a.rows || 10,
            page: a.page,
            version: a.version,
          });
        case 'search': {
          const token = a.token || getMetaToken();
          if (!token) return { code: -1, msg: 'NO_TOKEN（页面 meta[name=token] 不存在）' };
          const params = Object.assign({
            appId: appId,
            pid: pid,
            platformId: pid,
            start: a.start || 0,
            rows: a.rows || 20,
            sortOrder: a.sortOrder || 'desc',
            sortField: a.sortField || 'matchCount',
            useSearchTimes: a.useSearchTimes || 99,
            userSearchPage: '/v2/crash-reporting/crashes/' + appId,
            version: a.version,
            issueId: a.issueId ? String(a.issueId) : undefined,
            osVersion: a.osVersion,
            searchType: a.searchType,
            exceptionTypeList: a.exceptionTypeList,
          }, a.extra || {});
          if (a.activeDays) {
            params.date = 'last_' + a.activeDays + '_day';
          } else if (a.startDate && a.endDate) {
            // 注意：startDateStr/endDateStr 过滤的是问题首次上报时间 firstUploadTime
            params.startDateStr = a.startDate;
            params.endDateStr = a.endDate;
            params.date = a.date || 'custom';
          } else if (!a.issueId) {
            params.date = a.date || 'last_30_day';
          }
          const j = await request('/v2/search', params, 'GET', { 'X-token': token });
          if (j.ret) {
            return { code: j.status || 200, msg: j.msg, data: j.ret, url: j.url, httpStatus: j.httpStatus };
          }
          return j;
        }
        case 'issue':
          return await call('get-issue-info', {
            appId: appId, pid: pid, issueId: a.issueId,
            exceptionTypeList: a.exceptionTypeList || 'Crash,Native,ExtensionCrash',
          });
        case 'crash': {
          // get-last-crash 必须带 crashHash；先用 get-crash-list 取最近实例再查，查不到回退聚合栈
          const cl = await call('get-crash-list', { appId: appId, pid: pid, platformId: pid, issueId: a.issueId, rows: 20, start: 0 });
          const cd = (cl.data && cl.data.crashDatas) || {};
          const hashes = Object.keys(cd).sort((x, y) =>
            String((cd[y] || {}).uploadTime || '').localeCompare(String((cd[x] || {}).uploadTime || '')));
          for (const h of hashes.slice(0, 5)) {
            const r = await call('get-last-crash', { appId: appId, pid: pid, issueId: a.issueId, crashHash: h });
            if (r.code === 200 && r.data && r.data.callStack) return r;
            const d = await call('get-crash-detail', { appId: appId, pid: pid, crashHash: h });
            if (d.data && d.data.reponseDesc === 'success' && d.data.detailMap && d.data.detailMap.callStack) return d;
          }
          const info = await call('get-issue-info', {
            appId: appId, pid: pid, issueId: a.issueId,
            exceptionTypeList: 'Crash,Native,ExtensionCrash',
          });
          return { code: 200, msg: 'no crash instance detail (pure system stack or expired); fallback to issue aggregate', data: (info.data && info.data.issueList && info.data.issueList[0]) || null };
        }
        case 'set-status': {
          // status: 0 待处理 / 1 已处理 / 2 处理中。可选字段（processors/newUserId）为空必须省略，否则报 501004
          const ids = String(a.issueId || a.issueIds || '').split(',').map(s => s.trim()).filter(Boolean);
          const out = [];
          for (const id of ids) {
            const body = { appId: appId, issueIds: id, status: Number(a.status), platformId: pid, page: 'crashes' };
            if (a.note) body.note = a.note;
            if (a.processors) body.processors = a.processors;
            out.push({ issueId: id, result: await post('/v2/updateIssueStatus', body) });
          }
          return { code: 200, data: out };
        }
        case 'crashByHash':
          return await call('get-crash-detail', { appId: appId, pid: pid, crashHash: a.crashHash });
        case 'notes':
          return await call('get-note-list', { appId: appId, pid: pid, issueId: a.issueId });
        case 'appInfo':
          return await call('get-app-info', {
            appId: appId, pid: pid, types: a.types || 'version,member,tag,channel',
          });
        case 'symbol':
          return await call('get-symbol-info', {
            appId: appId, pid: pid, version: a.version, channel: a.channel || 'Unknown', uuid: a.uuid,
          });
        case 'raw':
          return await call(a.path || '', a.params || {});
        default:
          return { code: -1, msg: 'UNKNOWN_CMD: ' + cmd };
      }
    } catch (e) {
      return { code: -1, msg: 'HELPER_ERROR: ' + String(e && e.message || e) };
    }
  };
}
return 'ok';
