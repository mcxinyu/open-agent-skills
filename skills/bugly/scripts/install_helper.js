// Bugly helper —— 作为 tab.evaluate 的 source 执行（函数体，含显式 return）
// 在 bugly.qq.com 页面上注入 window.__bl(cmd, args)，之后用 `return await window.__bl('issues', {...})` 调用。
// 同一页面只注入一次；页面刷新后需重新注入。

if (!window.__bl) {
  const enc = (o) => Object.keys(o || {})
    .filter((k) => o[k] !== undefined && o[k] !== null && o[k] !== '')
    .map((k) => encodeURIComponent(k) + '=' + encodeURIComponent(o[k]))
    .join('&');

  const request = async (path, params, headers) => {
    const full = path.charAt(0) === '/' ? path : '/v4/api/old/' + path;
    const qs = enc(Object.assign({}, params, { fsn: crypto.randomUUID() }));
    const url = full + (qs ? (full.indexOf('?') >= 0 ? '&' : '?') + qs : '');
    let r;
    try {
      r = await fetch(url, {
        credentials: 'include',
        headers: Object.assign({ Accept: 'application/json, text/plain, */*' }, headers || {}),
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

  const call = (path, params) => request(path, params);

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
          if (!a.token) return { code: -1, msg: 'NO_TOKEN（先按 SKILL.md 的「拿 token」步骤抓一次 X-token）' };
          const params = Object.assign({
            appId: appId,
            pid: pid,
            platformId: pid,
            start: a.start || 0,
            rows: a.rows || 20,
            startDateStr: a.startDate,
            endDateStr: a.endDate,
            date: a.date || 'custom',
            sortOrder: a.sortOrder || 'desc',
            sortField: a.sortField || 'matchCount',
            useSearchTimes: a.useSearchTimes || 99,
            userSearchPage: '/v2/crash-reporting/crashes/' + appId,
            version: a.version,
            issueId: a.issueId,
            osVersion: a.osVersion,
            searchType: a.searchType,
            exceptionTypeList: a.exceptionTypeList,
          }, a.extra || {});
          const j = await request('/v2/search', params, {
            'Content-Type': 'application/json;charset=utf-8',
            Accept: 'application/json;charset=utf-8',
            'X-token': a.token,
          });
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
        case 'crash':
          return await call('get-last-crash', { appId: appId, pid: pid, issueId: a.issueId });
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
